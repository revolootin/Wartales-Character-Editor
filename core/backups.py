"""The copies Save makes (edit.backup_and_write): listed, deleted by hand, and cleaned by age.

A backup is <folder of the save>/chareditor_backups/<date>_<time>_<save>.dat, with the .meta.sav beside it. Its age is
the date in its name: the file's own date is the date of the save it copies. Only files named that way are ever
touched, and the cleaning by age always keeps the newest backup of each save.
"""
import datetime
import os
import re

FOLDER = 'chareditor_backups'
DAYS = (7, 15, 30, 0)   # 0 = kept for good
DEFAULT_DAYS = 15
_NAME = re.compile(r'(\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d)_([^\\/:]+\.dat)', re.I)


def rows(save_folder):
    """Newest first: [{name, save, time, size}] (size with the .meta.sav)."""
    d, out = os.path.join(save_folder, FOLDER), []
    try:
        names = os.listdir(d)
    except OSError:
        return out
    for n in names:
        m = _NAME.fullmatch(n)
        if not m:
            continue
        try:
            t = datetime.datetime.strptime(m.group(1), '%Y-%m-%d_%H-%M-%S').timestamp()
            size = os.path.getsize(os.path.join(d, n))
        except (ValueError, OSError):
            continue
        try:
            size += os.path.getsize(os.path.join(d, n + '.meta.sav'))
        except OSError:
            pass
        out.append({'name': n, 'save': m.group(2), 'time': t, 'size': size})
    out.sort(key=lambda r: r['name'], reverse=True)
    return out


def old(save_folder, days):
    """Names of the backups older than `days`, without the newest one of each save."""
    if not days:
        return []
    limit = datetime.datetime.now().timestamp() - days * 86400
    out, seen = [], set()
    for r in rows(save_folder):
        k = r['save'].lower()
        if k in seen and r['time'] < limit:
            out.append(r['name'])
        seen.add(k)
    return out


def target(save_folder, name):
    """(the backup's file, the save it goes back to) of a backup in the list, or None."""
    r = next((r for r in rows(save_folder) if r['name'] == name), None)
    return (os.path.join(save_folder, FOLDER, name), os.path.join(save_folder, r['save'])) if r else None


def delete(save_folder, names):
    """Deletes backups by name; returns how many went."""
    d, n = os.path.join(save_folder, FOLDER), 0
    known = {r['name'] for r in rows(save_folder)}
    for name in names:
        if name not in known:
            continue
        try:
            os.remove(os.path.join(d, name))
        except OSError:
            continue
        n += 1
        try:
            os.remove(os.path.join(d, name + '.meta.sav'))
        except OSError:
            pass
    return n
