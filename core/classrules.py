"""Which unit classes the editor offers, for recruiting and for Change class.

Never offered (they break the troop or the camp):
  - civilians, merchants and the Prisoner class (no fighting class, no skill tree, no weapon);
  - objects and set pieces (towers, banners, carts, rams, nests, traps): LockRotation / CantSurround / BattleNotCount /
    InactiveUnit, or no isAnimal and no weapon types;
  - giant and spectral creatures: GhostUnit that cannot be captured (The Beast, its Heralds, Sea Serpent, Nightmare...),
    socleSize 6 or more (Broodmother, The Beast).

Change class also leaves out bosses and champions, the specialisations of the base classes (IsSpecialized: the game
gives them through the class tree), and the Pit and arena classes. It offers the base classes, the classes the factions
field (from the unit patterns of their groups, plus their leaders: Privateer, Captain, Paladin...) and the animals.
"""
import re

SKIP_PATTERNS = {'TestFight', 'SportTeam', 'SportTeamLudern', 'Civilians', 'Merchants', 'Champion'}


def _p(gd, kind):
    return (gd.classes.get(kind) or {}).get('props') or {}


def unsafe(gd, kind):
    """Why a class must not join the troop, or None."""
    c = gd.classes.get(kind)
    if c is None:
        return None  # unknown (mod without data): the recruit list shows it as unknown
    p, f = _p(gd, kind), lambda x: gd.class_flag(kind, x)
    name = gd.name('unitClass', kind)
    if 'Civil' in kind or name == gd.name('unitClass', 'Civil'):
        return 'a civilian'
    if 'Merchant' in kind:
        return 'a merchant'
    if kind == 'Prisoner':
        return 'the prisoner placeholder class'
    if f('InactiveUnit') or f('LockRotation') or f('CantSurround') or f('BattleNotCount'):
        return 'an object or set piece of a battle, not a unit'
    if f('GhostUnit') and not f('CanCapture'):
        return 'a spectral or giant creature of a story fight'
    if (p.get('socleSize') or 0) >= 6:
        return 'a giant creature'
    if not p.get('isAnimal') and not c.get('weaponTypes') and not f('CanRecruit'):
        return 'no weapon and no class tree'
    return None


def is_boss(gd, kind):
    return gd.class_flag(kind, 'IsBoss') or gd.class_flag(kind, 'IsChampion') or gd.class_flag(kind, 'ArenaChampion')


def is_pit(gd, kind):
    return bool(re.match(r'Pit|Arena', kind)) or bool(_p(gd, kind).get('pitStatus'))


def faction_classes(gd):
    """{class: sorted faction names} for the human classes the factions field."""
    out = {}
    for gid, g in gd.group_types.items():
        pat = (g.get('props') or {}).get('pattern')
        if not pat or pat in SKIP_PATTERNS:
            continue
        fname = gd.text('groupType', gid)   # not name(): Pirates, Bandits, Deserters are called exactly like their id
        if not fname:
            continue
        for t in (gd.patterns.get(pat) or {}).get('types') or []:
            k = t.get('unitClass')
            if k and k in gd.classes and not _p(gd, k).get('isAnimal'):
                out.setdefault(k, set()).add(fname)
    for k, names in leader_classes(gd).items():
        out.setdefault(k, names)
    return {k: sorted(v) for k, v in out.items()}


def leader_classes(gd):
    """{class: faction names} of the faction leaders (Ringleader, Captain, Privateer...). The unit patterns list only the
    common soldiers; a leader is a human class of rarity 2 wearing a faction's Rare gear, which names the faction."""
    out = {}
    for k, c in gd.classes.items():
        if c.get('rarity') != 2 or not c.get('weaponTypes') or _p(gd, k).get('isAnimal') or is_boss(gd, k) or is_pit(gd, k):
            continue
        for e in c.get('equipment') or []:
            a = e.get('armor')
            f = ((gd.items.get(a) or {}).get('props') or {}).get('faction') if a and 'Rare' in a else None
            if f and gd.text('groupType', f):
                out.setdefault(k, set()).add(gd.text('groupType', f))
    return out


def class_choices(gd):
    """Rows for Change class: (id, group, factions). group: base / faction / animal."""
    fac = faction_classes(gd)
    rows = []
    for k in gd.classes:
        if unsafe(gd, k) or is_boss(gd, k) or is_pit(gd, k) or gd.class_flag(k, 'IsSpecialized'):
            continue
        if not gd.text('unitClass', k) or k in gd.hidden.get('classes', ()) or k.startswith(('Setting', 'Foe', 'Rioter')):
            continue  # Setting*, Foe* and Rioter* are story and enemy copies of classes listed already
        if gd.class_flag(k, 'CanRecruit'):
            rows.append((k, 'base', []))
        elif _p(gd, k).get('isAnimal'):
            rows.append((k, 'animal', []))
        elif k in fac:
            rows.append((k, 'faction', fac[k]))
    return rows
