"""Wartales Character Editor: starts the window.

python main.py [--game "C:\\...\\Wartales"]

The game folder is found from the command line, then the folder the player chose, then the Steam libraries, then next
to the editor. When none has the game, the window asks for the folder.
"""
import os
import pathlib
import re
import sys
import winreg

HERE = sys._MEIPASS if getattr(sys, 'frozen', False) else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'core'))

import webview  # noqa: E402

import api  # noqa: E402
import i18n  # noqa: E402
import oneapp  # noqa: E402

TITLE = 'Wartales Character Editor'


def steam_libraries():
    roots = [r'C:\Program Files (x86)\Steam', r'C:\Program Files\Steam']
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as k:
            roots.insert(0, os.path.normpath(winreg.QueryValueEx(k, 'SteamPath')[0]))
    except OSError:
        pass
    out = []
    for root in roots:
        out.append(root)
        try:
            with open(os.path.join(root, 'steamapps', 'libraryfolders.vdf'), encoding='utf-8', errors='replace') as f:
                out += [p.replace('\\\\', '\\') for p in re.findall(r'"path"\s+"([^"]+)"', f.read())]
        except OSError:
            pass
    return out


def find_game():
    """The Wartales folder, or None."""
    args = sys.argv[1:]
    if '--game' in args[:-1]:
        return args[args.index('--game') + 1]
    chosen = i18n.setting('game')
    if isinstance(chosen, str) and os.path.isfile(os.path.join(chosen, 'res.pak')):
        return chosen
    for lib in steam_libraries():
        p = os.path.join(lib, 'steamapps', 'common', 'Wartales')
        if os.path.isfile(os.path.join(p, 'res.pak')):
            return p
    exe_dir = os.path.dirname(sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(__file__))
    for p in (exe_dir, os.path.dirname(exe_dir), os.path.dirname(os.path.dirname(exe_dir))):
        if os.path.isfile(os.path.join(p, 'res.pak')):
            return p
    return None


def main():
    if not oneapp.only_one('WartalesCharacterEditor', TITLE):
        return
    a = api.Api(find_game())
    # a file address: with a plain path pywebview would start a web server on a local port
    page = pathlib.Path(HERE, 'ui', 'index.html').as_uri()
    w = webview.create_window(TITLE, page, js_api=a,
                              width=1400, height=900, min_size=(1100, 700), background_color='#17130f')
    # Closing the window left the process running with no window (seen 2026-12-11): the GUI loop or a
    # js_api thread kept it alive and the exe stayed locked. Edits are written to disk only by Save: with edits not
    # saved, confirm_close asks before the window goes; then the process ends at once.
    w.events.closing += lambda: confirm_close(a)
    w.events.closed += lambda: quit_now(a)
    webview.start(debug='--debug' in sys.argv, icon=os.path.join(HERE, 'ui', 'icon.ico'),
                  private_mode=False, storage_path=oneapp.window_folder('WartalesCharacterEditor'))
    quit_now(a)


def confirm_close(a):
    """Closing the window with changes that were not saved asks first; False keeps the window open.
    A plain Windows message box (works from any thread, unlike the webview's own dialogs during close)."""
    if not a.has_changes():
        return True
    import ctypes
    from i18n import tr
    MB_YESNO, MB_ICONWARNING, MB_DEFBUTTON2, MB_TOPMOST, IDYES = 0x4, 0x30, 0x100, 0x40000, 6
    r = ctypes.windll.user32.MessageBoxW(
        None, tr('There are changes that were not saved. Close the editor and lose them?'),
        TITLE, MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2 | MB_TOPMOST)
    return r == IDYES


def quit_now(a):
    """Ends the process. A call still running on the save (a Save writing backup + file + read back, or an edit)
    holds the session lock: wait for it to end, 30 s at most; otherwise the lock is free and this ends at once."""
    a._lock.acquire(timeout=30)
    # TerminateProcess, not os._exit: ExitProcess first lets every loaded library shut down (WebView2, the .NET
    # window), which took ~2 s with the window still on screen (measured 2026-12-16; this: ~0.2 s). Nothing is lost:
    # the save is only written by Save, which holds the lock above; WebView2's own processes end with this one.
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = wintypes.HANDLE
        k.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        k.TerminateProcess(k.GetCurrentProcess(), 0)
    finally:
        os._exit(0)


if __name__ == '__main__':
    main()
