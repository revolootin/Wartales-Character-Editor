"""Add-ons: plain JSON files that teach the editor about a mod. Nothing in an add-on runs code.

The editor already reads the game's data the way the game does (res.pak, then res1.pak, res2.pak... on top), so a mod
installed as a resN.pak is seen without any add-on. An add-on is for the rest:

{
  "name": "My Mod",                     required
  "version": "1.0",
  "author": "someone",
  "paks": ["MyMod/data.pak"],           extra pak files, relative to the game folder, read on top of resN.pak
  "names": {"trait": {"MyTrait": "Shown name"}},          names for ids that have no translation
  "notes": {"skill": {"MySkill": "Warning or tip shown on the info card"}},
  "hide":  {"traits": ["DebugTrait"], "items": [], "skills": [], "statuses": [], "classes": []},
  "item_classes": {"MyItemType": "st.item.Weapon"}         save class of a new item type (st.Item, st.item.Weapon,
                                                           st.item.Armor, st.item.Helmet, st.item.Consumable)
}
A language add-on has "language" and "texts" instead (core/i18n.py).

Sheets for names/notes: trait, skill, status, item, unitClass, groupType.
Files go in the "addons" folder next to the editor. See docs/ADDONS.md.
"""
import json
import os
import sys

ITEM_CLASSES = ('st.Item', 'st.item.Weapon', 'st.item.Armor', 'st.item.Helmet', 'st.item.Consumable',
                'st.item.Tool')


def folder():
    base = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else \
        os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
    return os.path.join(base, 'addons')


def _read_all():
    out = []
    d = folder()
    if not os.path.isdir(d):
        return out
    for fn in sorted(os.listdir(d)):
        if not fn.lower().endswith('.json'):
            continue
        p = os.path.join(d, fn)
        try:
            with open(p, encoding='utf-8-sig') as f:
                a = json.load(f)
            if not isinstance(a, dict) or not a.get('name'):
                raise ValueError('"name" is missing')
            a['_file'] = fn
            out.append(a)
        except Exception as ex:
            out.append({'name': fn, '_file': fn, '_error': str(ex)})
    return out


def extra_paks(game_dir):
    paks = []
    for a in _read_all():
        for p in a.get('paks') or []:
            full = os.path.normpath(os.path.join(game_dir, p))
            if os.path.isfile(full):
                paks.append(full)
    return paks


def load(gd):
    """Apply every add-on to the game data; returns [{name, version, author, file, error?}]."""
    gd.name_override = {}
    gd.notes = {}
    gd.hidden = {}
    gd.item_class_override = {}
    out = []
    for a in _read_all():
        info = {'name': a.get('name'), 'version': a.get('version'), 'author': a.get('author'), 'file': a['_file'],
                'language': bool(a.get('language'))}  # a language add-on (core/i18n.py)
        if a.get('_error'):
            info['error'] = a['_error']
            out.append(info)
            continue
        for sheet, d in (a.get('names') or {}).items():
            for k, v in (d or {}).items():
                gd.name_override[(sheet, k)] = str(v)
        for sheet, d in (a.get('notes') or {}).items():
            for k, v in (d or {}).items():
                gd.notes[(sheet, k)] = str(v)
        for what, ids in (a.get('hide') or {}).items():
            gd.hidden.setdefault(what, set()).update(ids or [])
        for t, cls in (a.get('item_classes') or {}).items():
            if cls in ITEM_CLASSES:
                gd.item_class_override[t] = cls
        out.append(info)
    return out
