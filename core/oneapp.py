"""What the window needs from Windows: one copy of the program at a time, and one folder for the browser's own files."""
import ctypes
import os
import tempfile
from ctypes import wintypes


def _window(title):
    """The program's window. By title and class: Windows itself keeps a hidden helper window with the same title
    (Windows.Internal.Shell.TabProxyWindow), which a search by title alone finds first (seen 2026-12-21)."""
    u, found = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(h, _):
        name, text = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
        u.GetClassNameW(wintypes.HWND(h), name, 256)
        if name.value.startswith('WindowsForms'):
            u.GetWindowTextW(wintypes.HWND(h), text, 256)
            if text.value == title:
                found.append(wintypes.HWND(h))
        return not found
    u.EnumWindows(look, 0)
    return found[0] if found else None


def only_one(name, title):
    """False when the program is already open; its window then comes to the front."""
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateMutexW.restype = wintypes.HANDLE
    only_one.handle = k.CreateMutexW(None, False, name)     # held until the process ends
    if ctypes.get_last_error() != 183:                      # ERROR_ALREADY_EXISTS
        return True
    u = ctypes.windll.user32
    h = _window(title)
    if h:
        if u.IsIconic(h):
            u.ShowWindow(h, 9)                              # SW_RESTORE
        u.SetForegroundWindow(h)
    return False


def window_folder(name):
    """Where WebView2 keeps its files (6-10 MB). pywebview's default is a new folder in TEMP at every start, never
    removed because the process ends at once: 280 of them were found on 2026-12-21. This one is used again."""
    return os.path.join(tempfile.gettempdir(), name)
