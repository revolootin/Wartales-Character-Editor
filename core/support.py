"""The text of the Support info window: what a report of a problem needs, ready to paste in a comment.

Always in English, whatever the language of the editor. Nothing personal goes in: no folder, no file name of a save,
no player, troop or unit name. The user reads it before copying it.
"""
import os
import re
import struct
import sys
import time

VERSION = '1.2'     # the editor's own version: change it at every release
STEAM_APP = '1527950'

_V = rb'(?:[\x00-\x7f]|[\x80-\x9f].|[\xc0-\xdf]...)'     # a HashLink index: 1, 2 or 4 bytes
# "1.0." + build: Int r, build / Ref p, r / Call2 bytes, itos, r, p
_BUILD = re.compile(rb'\x01(' + _V + rb')(' + _V + rb')\x57(' + _V + rb')\1\x1a' + _V + _V + rb'\1\3', re.S)


def _index(b, p):
    c = b[p]
    if not c & 0x80:
        return c, p + 1
    if not c & 0x40:
        return b[p + 1] | (c & 31) << 8, p + 2
    return (c & 31) << 24 | b[p + 1] << 16 | b[p + 2] << 8 | b[p + 3], p + 4


def game_version(game_dir):
    """'1.0.50034' as the title screen shows it, or None. The game writes it nowhere else: its code (hlboot.dat) builds
    the text from a number, the only one of that size turned into text there (checked on 1.0.50034)."""
    try:
        with open(os.path.join(game_dir, 'hlboot.dat'), 'rb') as f:
            b = f.read()
        if b[:3] != b'HLB':
            return None
        ver = b[3]
        p = _index(b, 24 if ver >= 7 else 4)[1]
        n, p = _index(b, p)
        for _ in range(7 + (ver >= 5) + (ver >= 4)):
            p = _index(b, p)[1]
        ints = struct.unpack_from('<%di' % n, b, p)
        found = set()
        for m in _BUILD.finditer(b, p + 4 * n):
            k = _index(m[2], 0)[0]
            if k < n and 20000 < ints[k] < 1000000:
                found.add(ints[k])
        return '1.0.%d' % found.pop() if len(found) == 1 else None
    except (OSError, IndexError, struct.error):
        return None


def steam_build(game_dir):
    try:
        p = os.path.join(game_dir, '..', '..', 'appmanifest_%s.acf' % STEAM_APP)
        with open(p, encoding='utf-8', errors='replace') as f:
            m = re.search(r'"buildid"\s+"(\d+)"', f.read())
        return m.group(1) if m else None
    except OSError:
        return None


def _file(p):
    try:
        st = os.stat(p)
    except OSError:
        return None
    return '%s (%s bytes, %s)' % (os.path.basename(p), format(st.st_size, ','), time.strftime('%Y-%m-%d', time.localtime(st.st_mtime)))


def paks(game_dir):
    """res.pak and the resN.pak files next to it, in the order the game reads them."""
    try:
        names = [(int(m.group(1) or 0), n) for n in os.listdir(game_dir) for m in [re.fullmatch(r'res(\d*)\.pak', n, re.I)] if m]
    except OSError:
        return []
    return [os.path.join(game_dir, n) for _, n in sorted(names)]


def _clean(text):
    """An error message without folders, which can hold the Windows user name, nor the name a player gave a save."""
    text = str(text).replace('\\\\', '\\') if re.search(r'[A-Za-z]:\\\\', str(text)) else str(text)
    text = re.sub(r'(["\'])(?:[A-Za-z]:[\\/]|\\\\)[^"\']*?([^\\/"\']*)\1', r'\1\2\1', text)
    text = re.sub(r'(?:[A-Za-z]:[\\/]|\\\\)(?:[^\\/:*?"<>|\r\n]+[\\/])*', '', text)
    text = re.sub(r'(["\'])(?!(?:hlboot|save\d+|autosave|beta_autosave)\.dat)[^"\']*\.dat\1', '(a save)', text)
    return ' '.join(text.split())[:300]


def describe(ex):
    """One line for the last error: its type, message and the places of the editor's code it went through."""
    out, tb = [], ex.__traceback__
    while tb is not None:
        c = tb.tb_frame.f_code
        out.append('%s:%d %s' % (os.path.basename(c.co_filename), tb.tb_lineno, c.co_name))
        tb = tb.tb_next
    return '%s: %s [%s]' % (type(ex).__name__, _clean(ex), ' > '.join(out[-5:]))


def _windows():
    try:
        v = sys.getwindowsversion()
        return 'Windows %s (build %d)' % ('11' if v.build >= 22000 else v.major, v.build)
    except AttributeError:
        return 'unknown'


def text(game_dir, data=None, addons=(), save=None, language=None, error=None):
    """data: the GameData, None when it was not read; save: (format, beta) of the open save."""
    out = ['Wartales Character Editor %s' % VERSION]
    if game_dir and os.path.isdir(game_dir):
        build = steam_build(game_dir)
        out.append('Wartales: %s%s' % (game_version(game_dir) or 'version not found', ' (Steam build %s)' % build if build else ''))
        out.append('Game files: %s' % ('; '.join(x for x in map(_file, paks(game_dir)) if x) or 'none'))
        if data is None:
            out.append('Game data: could not be read')
        else:
            out.append('Game data: from %s, %s' % (data.data_pak, 'missing tables: ' + ', '.join(data.missing) if data.missing else 'complete'))
    else:
        out.append('Wartales: game folder not found')
    out.append('Add-ons: %s' % (', '.join(addons) or 'none'))
    out.append('Save: %s' % ('format %s%s' % (save[0], ', beta' if save[1] else '') if save else 'none open'))
    out.append('System: %s, editor language %s' % (_windows(), language or 'en'))
    out.append('Last error: %s' % (error or 'none'))
    return '\n'.join(out)
