"""Recruit tab: list units outside the troop and bring them in, the way the game's own ent.BasePlayer.recruitUnit
does (src/ent/Player.hx 1500-1611, read from hlboot.dat):
  flags -Recruitable +PlayerUnit, persist World, playerJoinedTime = game time, owner = player,
  status Leader removed, allUnits + uiPrefs.orderedUnits, a camp entry (st.Unit.addToCamp).
wasElement is kept (the game clears it only for special NPCs, and it can be the only link to that NPC).
The editor also turns a null learntSkills into an empty list (a null list breaks learning skills).

Sources (where the game keeps them):
  group    st.Group.units / renforts            map groups (Take a beast or boss); "cut" removes it from the group
  tavern   ent.p.Npc.unit with flag Recruitable  hire NPCs of the place the troop is in (Npc.onRecruit empties it)
  stable   the same for the Pony / War Horse NPCs; the editor can also make a new one there (stable_unit below)
  handed   ent.Place.stockedUnits               prisoners handed over to a town (kept 1-3 days)
  estate   st.player.Fief.droppedMercenaries    left at the estate (Fief.pickUpMercenaries does the same steps)
"""
from i18n import tr
import math
import random
import re

import classrules
import hxs
import ops
import spec
import traitrules
from edit import Refuse

F = {n: i for i, n in enumerate(
    ['Dead', 'Prisoner', 'SkinSetArmor', 'SkinSetColor', 'FixedClass', 'WasStocked', 'LockName', 'Accompany',
     'IsReserve', 'ForsakenVillageTroop', '__Unused', 'WasRenamed', 'AllowInvertClass', 'WasCaptured', 'SportTeam',
     'UseSecondaryWeapon', 'PlayerUnit', 'HideHelmet', 'HideBackpack', 'Recruitable', 'SpecialUnit',
     'AssignedToContextualTool', 'CampReserve', 'IsPatroller', 'FromGuardCulprit', 'HideArmor'])}


def bit(name):
    return 1 << F[name]


def _player(ss):
    return ss.player()


def _troop_uids(ss):
    return {ss.obj(u).uid for p in ss.players() for u in p['allUnits'] or []}   # of every player


def _ref(ss, o, field):
    return ss.obj(o.get(field)) if field in getattr(o, 'f', ()) else None


def _region_name(gd, place):
    """ent.Place 'Region_Alazar_Aneding' -> the region's name as the game shows it ('Tiltren County')."""
    pid = place.get('id') if place is not None else None
    if not isinstance(pid, str) or not pid.startswith('Region_'):
        return ''
    return gd.name('region', pid[7:])


def _group_origin(ss, gd, g):
    """A map group as the game names it, and the region it is in. Texts from the game data only:
    designed groups: their groupType ('Bandits', "Lord Laheart's Army"); caravans: group.props.name ('Merchant Caravan');
    hunts ('HuntBoars'): the matching hunt groupType ('BoarsHunt' -> 'Boars'). The raw id only when the game has no name."""
    kind = g['kind']
    args = kind[1] if isinstance(kind, tuple) else []
    places = [x for x in (ss.obj(a) if not isinstance(a, (str, int, float, bool)) and a is not None else None for a in args)
              if x is not None and 'id' in x.f]
    el = _ref(ss, g, 'element')
    region = _region_name(gd, _ref(ss, el, 'place') if el is not None else None) or (_region_name(gd, places[0]) if places else '')
    si = _ref(ss, g, 'storedInf')
    props = si.get('props') if si is not None else None
    t = props.get('type') if isinstance(props, dict) else None
    if isinstance(t, str) and gd.text('groupType', t):
        return gd.text('groupType', t), region
    strs = [x for x in args if isinstance(x, str)]
    gid = strs[-1] if strs else None
    if gid:
        n = gd.text('group', gid, 'props.name')
        if n:
            return n, region
        if gid.startswith('Hunt') and gd.text('groupType', gid[4:] + 'Hunt'):
            return gd.text('groupType', gid[4:] + 'Hunt'), region
        return gid, region
    return (kind[0] if isinstance(kind, tuple) else str(kind)), region


def candidates(ss, gd):
    """Every unit that can be brought in, with where it is. One entry per unit (first place found)."""
    troop = _troop_uids(ss)
    out, seen = [], set()

    def add(u, source, holder, field, where, who=None, region=None):
        u = ss.obj(u)
        if u is None or u.cls != 'st.Unit' or u.uid in troop or u.uid in seen:
            return
        if u['flags'] & bit('Dead'):
            return
        seen.add(u.uid)
        _, base, prog = ops.class_objs(ss, u)
        kind = (base or u)['kind'] if base is not None else u.get('kind')
        if classrules.unsafe(gd, kind):
            return  # civilians, merchants, objects, giant or spectral story creatures
        level = (prog or u).get('level') if prog is not None else u.get('level')
        boss = gd.class_flag(kind, 'IsBoss') or gd.class_flag(kind, 'IsChampion')
        animal = gd.class_flag(kind, 'CanCapture') and not gd.class_flag(kind, 'CanRecruit')
        named = bool(u['flags'] & (bit('LockName') | bit('SpecialUnit'))) or (source != 'stable' and u.get('wasElement') is not None)
        out.append({'uid': u.uid, 'name': u['name'] or gd.name('unitClass', kind), 'kind': kind, 'class_name': gd.name('unitClass', kind),
                    'level': level, 'source': source, 'holder': holder.uid, 'field': field, 'where': where,
                    'who': who or where, 'region': region or '',
                    'animal': bool(animal), 'boss': bool(boss), 'named': named,
                    'known_class': kind in gd.classes})

    for o in ss.objs.values():
        c = o.cls
        if c == 'st.Group':
            who, region = _group_origin(ss, gd, o)
            where = '%s · %s' % (who, region) if region else who
            for f in ('units', 'renforts'):
                for u in o[f] or []:
                    add(u, 'group', o, f, where, who, region)
        elif c == 'ent.p.Npc':
            u = ss.obj(o['unit'])
            if u is not None and u['flags'] & bit('Recruitable'):
                pl = _ref(ss, o, 'place')
                who = gd.name('place', pl.get('id')) if pl is not None and isinstance(pl.get('id'), str) else o['id']
                base = ops.class_objs(ss, u)[1]
                kind = (base or u).get('kind')
                add(u, 'stable' if traitrules.body(gd, kind) in ('horse', 'pack') else 'tavern', o, 'unit', who, who)
        elif 'stockedUnits' in o.f:
            who = gd.name('place', o.get('id')) if isinstance(o.get('id'), str) else c
            for u in o['stockedUnits'] or []:
                add(u, 'handed', o, 'stockedUnits', who, who)
        elif c == 'st.player.Fief':
            for u in o['droppedMercenaries'] or []:
                add(u, 'estate', o, 'droppedMercenaries', tr('Estate'))
    return out


def _camp_entry(ss, uid):
    camps = [o for o in ss.objs.values() if o.cls == 'st.player.Camp']
    if not camps:
        return
    camp = camps[0]
    lst = camp['entries']
    if lst is None:
        return
    for e in lst:
        c = e['content']
        if isinstance(c, tuple) and c[0] == 'Unit' and ss.obj(c[1][0]).uid == uid:
            return
    used = {(e['gridX'], e['gridY']) for e in lst}
    units = [e for e in lst if isinstance(e['content'], tuple) and e['content'][0] == 'Unit'] or lst
    cx = sum(e['gridX'] for e in units) // max(1, len(units)) if units else 18
    cy = sum(e['gridY'] for e in units) // max(1, len(units)) if units else 18
    # free cell near the others, 2 cells apart from every entry (the game keeps them spaced)
    for r in range(2, 14):
        for dx in range(-r, r + 1, 2):
            for dy in (-r, r) if abs(dx) != r else range(-r, r + 1, 2):
                x, y = cx + dx, cy + dy
                if 2 <= x <= 34 and 2 <= y <= 34 and all(abs(x - a) >= 2 or abs(y - b) >= 2 for a, b in used):
                    ss.touch(camp, 'entries')
                    lst.append({'content': ('Unit', [ss.ref(uid)]), 'gridX': x, 'gridY': y, 'gridZ': 0,
                                'rotation': 0, 'slotIdx': -1})
                    return


def _join(ss, u, prisoner=False):
    pl = _player(ss)
    fl = u['flags'] & ~bit('Recruitable') & ~bit('WasStocked') & ~bit('CampReserve')
    fl |= bit('PlayerUnit')
    if prisoner:
        fl |= bit('Prisoner')
    else:
        fl &= ~bit('Prisoner')
    ss.set(u, 'flags', fl)
    ss.set(u, 'persist', 'World')
    if 'playerJoinedTime' in u.f:
        ss.set(u, 'playerJoinedTime', float(ss.g.root['time']))
    ss.set(u, 'owner', ss.ref(pl.uid))
    if u.get('learntSkills') is None:
        ss.set(u, 'learntSkills', [])
    st = [x for x in (u.get('status') or []) if ss.obj(x)['kind'] == 'Leader']
    if st:
        lst = ops._lst(ss, u, 'status')
        for x in st:
            lst.remove(x)
            ss.drop(x.uid)
    # registered as a World state, like the troop
    root = ss.g.root
    ps = root['persistStates']
    if ps is not None and not any(ss.obj(x).uid == u.uid for x in ps):
        ss.touch(root, 'persistStates')
        ps.append(ss.ref(u.uid))
    ops._lst(ss, pl, 'allUnits').append(ss.ref(u.uid))
    prefs = pl['uiPrefs']
    if isinstance(prefs, dict) and isinstance(prefs.get('orderedUnits'), list):
        ss.touch(pl, 'uiPrefs')
        prefs['orderedUnits'].append(ss.ref(u.uid))
    _camp_entry(ss, u.uid)


def outside(ss, gd):
    """Units that were in the troop and are not now ("Show all units").
    dead    st.GameState.deadUnits (the estate Graveyard). st.Unit.setDead (Unit.hx 3099-3120) puts a unit there when it
            was a PlayerUnit and not a prisoner: flag Dead, deathTime, deathRegion, deathPlayerColor.
    estate  st.player.Fief.droppedMercenaries (left at the estate).
    A dismissed or deserting unit is removed from the save by the game (st.Unit.dismiss -> State.remove), so it is not
    in the save any more."""
    troop = _troop_uids(ss)
    out = []
    for u in ss.g.root.get('deadUnits') or []:
        u = ss.obj(u)
        if u is None or u.cls != 'st.Unit' or u.uid in troop:
            continue
        _, base, prog = ops.class_objs(ss, u)
        kind = base['kind'] if base is not None else u.get('kind')
        level = prog['level'] if prog is not None else u.get('level')
        out.append({'uid': u.uid, 'name': u['name'] or gd.name('unitClass', kind), 'kind': kind,
                    'class_name': gd.name('unitClass', kind), 'level': level, 'source': 'dead',
                    'where': gd.name('region', u.get('deathRegion')) if u.get('deathRegion') else '',
                    'named': u.get('wasElement') is not None, 'known_class': kind in gd.classes,
                    'gear': any(u.get(f) is not None for f in ('weapon', 'secondaryWeapon', 'left', 'armor', 'helmet'))})
    for c in candidates(ss, gd):
        if c['source'] == 'estate':
            out.append(c)
    return out


def _mentioned(ss, uid, skip):
    """Is object `uid` referenced anywhere but `skip`.persist, itself and the objects stored inside its body
    (they leave with it)?"""
    so = ss.save.objs.get(uid)
    inside = {k for k, x in ss.save.objs.items() if so is not None and so.b <= x.b and x.e <= so.e}
    def has(v):
        if isinstance(v, hxs.Obj) or isinstance(v, hxs.Ref):
            return v.uid == uid
        if isinstance(v, (list, tuple)):
            return any(has(x) for x in v)
        if isinstance(v, dict):
            return any(has(x) for x in v.values())
        if isinstance(v, hxs.Dyn):
            return has(v.v)
        return False
    for o in ss.objs.values():
        if o.uid == uid or o.uid in ss.gone or o.uid in inside:
            continue
        if any(has(fv.v) for k, fv in o.f.items() if not (o.uid == skip and k == 'persist')):
            return True
    return False


def revive(ss, gd, uid):
    """A unit of the Graveyard back in the troop, alive: the steps of st.Unit.setDead undone, then the same join as
    recruiting. Equipment the game moved to the inventory at death stays there."""
    gs = ss.g.root
    u = ss.objs.get(uid)
    dead = gs.get('deadUnits') or []
    if u is None or not any(ss.obj(x).uid == uid for x in dead):
        raise Refuse(tr('unit #%d is not in the Graveyard', uid))
    lst = ops._lst(ss, gs, 'deadUnits')
    lst[:] = [x for x in lst if ss.obj(x).uid != uid]
    # still listed in a map group (died while that group was around): taken out, as recruiting does
    for o in list(ss.objs.values()):
        if o.cls == 'st.Group':
            for f in ('units', 'renforts'):
                if any(ss.obj(x).uid == uid for x in o[f] or []):
                    g = ops._lst(ss, o, f)
                    g[:] = [x for x in g if ss.obj(x).uid != uid]
    ss.set(u, 'flags', u['flags'] & ~bit('Dead'))
    if 'deathTime' in u.f:
        ss.set(u, 'deathTime', 0.0)
    if 'deathRegion' in u.f:
        ss.set(u, 'deathRegion', None)
    if 'deathPlayerColor' in u.f:
        ss.set(u, 'deathPlayerColor', 0)
    # a dead unit is often kept by an owner (its old map group...). Joining sets persist World; an owner that only
    # this unit still mentioned leaves the save with it, as the game would drop it.
    old = u.get('persist')
    _join(ss, u)
    if isinstance(old, tuple) and old[0] == 'Owner' and old[1]:
        o = ss.obj(old[1][0])
        if o is not None and o.uid != ss.g.root.uid and not _mentioned(ss, o.uid, skip=u.uid):
            ss.drop(o.uid)
    ss.note(tr('%s came back to life and rejoined the troop', u['name'] or u.uid))


def recruit(ss, gd, uid, cut=True, as_prisoner=False, prison_tree=None):
    """Bring one candidate in. cut=False leaves map-group units also in their group (risky, the user chose it)."""
    cand = {c['uid']: c for c in candidates(ss, gd)}.get(uid)
    if cand is None:
        raise Refuse(tr('unit #%d is not available to recruit', uid))
    u = ss.objs[uid]
    holder = ss.objs[cand['holder']]
    f = cand['field']
    if cand['source'] in ('tavern', 'stable'):
        ss.set(holder, 'unit', None)
    elif cand['source'] != 'group' or cut:
        lst = ops._lst(ss, holder, f)
        lst[:] = [x for x in lst if ss.obj(x).uid != uid]
    _join(ss, u, prisoner=as_prisoner)
    if cand['source'] == 'handed' and not as_prisoner and prison_tree is not None:
        ops.set_prisoner_tree(ss, uid, prison_tree)
    ss.note(tr('%s (%s) joined the troop from %s', u['name'], cand['kind'], cand['where']))
    return cand


# ---------- Stables: a new Pony or War Horse, made the way the game fills its stables
# ent.p.Npc.getUnit (src/ent/p/Npc.hx 1006-1026) + st.Unit constructor, setClassLevel, genRecruit and genTraits
# (src/st/Unit.hx 175-366, 422-552, 1786-1909), read from hlboot.dat:
#   level      RecruitLevelGenFactor (0.9) x the level of the troop's middle unit, rounded down, 1 to MaxLevelLock
#   attribute  points level - 1, none spent; no skill learnt; Willpower +/- 1 to MoraleRandomization
#   salary     DailySalaryMin + r * r * (Max - Min) (animals are not paid)
#   traits     1 positive (2 with RandomTrait2Positive), 1 negative with RandomTrait1Positive1Negative
#   name       the class's own name; coat: the player's choice here, a roll in the game
# Left out: the four "...Lover" traits of a kingdom, as the save does not say which region the stables would be in.
STABLE_KINDS = ('Pony', 'WarHorse')
LEGENDARY = 1 << 2   # trait flag Legendary: never rolled


def _trait_pools(gd, kind):
    """(positive, negative) traits the game can roll for this class: [(id, weight, ids it cannot be with)]. A new
    companion holds nothing, so the traits that ask for a one-handed or two-handed weapon or a shield stay out
    (st.Unit.canGetTrait looks at what is held); the bow and fist ones go by the class."""
    human = traitrules.body(gd, kind) == 'human'
    G = traitrules.GEN
    may = G['Animal']
    if human:
        wp = spec.weapon(gd, kind)
        may = G['NotAnimal'] | (G['Bow'] if wp == 'Bow' else 0) | (G['FistWeapon'] if wp == 'FistWeapon' else 0)
    sheet = gd.sheets['trait']
    marks = {s['id'] for s in sheet.get('separators') or [] if not s.get('level')}
    pools, group = ([], []), -1
    for t in sheet.get('lines') or []:
        if t.get('id') in marks:
            group += 1
        p, gen = t.get('props') or {}, t.get('gen') or 0
        if t.get('done') is False or p.get('personality') not in (0, 1) or p.get('kingdomCondition'):
            continue
        if kind == 'WarHorse':
            if group != 4 or (p.get('flags') or 0) & LEGENDARY or gen & ~(traitrules.GEN['Animal'] | traitrules.GEN['HorseOnly']):
                continue
        elif (group not in (0, 2) and p.get('recruitWeight') is None) or gen & ~may:
            continue
        w = p.get('recruitWeight')
        pools[p['personality']].append((t['id'], 1.0 if w is None else float(w),
                                        {x.get('kind') for x in p.get('cantBeWith') or []}))
    return pools


def _stable_level(ss, gd, c):
    """st.GameState.getReferenceLevel(0.5): the middle level of the units that count as the army (st.Unit.isInArmy: no
    horses, no prisoners, none of the reserve but a Pony that learnt War Pony)."""
    lv = []
    for x in _player(ss)['allUnits'] or []:
        u = ss.obj(x)
        if u['flags'] & (bit('Dead') | bit('Prisoner')):
            continue
        _, base, prog = ops.class_objs(ss, u)
        kind = (base or u).get('kind')
        if traitrules.body(gd, kind) == 'horse':
            continue
        if (gd.class_flag(kind, 'IsReserve') or u['flags'] & bit('IsReserve')) and not (
                kind == 'Pony' and 'WarHorse' in (u.get('learntSkills') or [])):
            continue
        lv.append((prog or u).get('level') or 1)
    if not lv:
        return 1
    lv.sort()
    i = math.ceil(len(lv) * 0.5)
    ref = lv[i - 1 if i == len(lv) else i]
    return max(1, min(int(ref * c.get('RecruitLevelGenFactor', 0.9)), int(c.get('MaxLevelLock', 15))))


def stable_roll(ss, gd, kind, seed):
    """What the game would roll for a new animal. The seed keeps the roll the same when an edit is played again."""
    if kind not in STABLE_KINDS or kind not in gd.classes:
        raise Refuse(tr('class %s is not sold at the stables', kind))
    c = {x.get('id'): x.get('value') for x in gd.lines('constant') if x.get('value') is not None}
    rnd = random.Random(int(seed))
    drawn = _draw(gd, c, kind, rnd)
    return dict(drawn, level=_stable_level(ss, gd, c), woman=rnd.random() < 0.5)


def _draw(gd, c, kind, rnd):
    """Traits, first Willpower and base salary, as the game draws them."""
    own = _class_trait(gd, kind)
    good = 2 if rnd.random() < c.get('RandomTrait2Positive', 0.25) else 1
    bad = 1 if rnd.random() < c.get('RandomTrait1Positive1Negative', 0.4) else 0
    out = {x.get('kind') for x in (gd.traits[own].get('props') or {}).get('cantBeWith') or []} | {own} if own else set()
    got = []
    for pool, n in zip(_trait_pools(gd, kind), (good, bad)):
        while n > 0 and pool:
            t = rnd.choices(pool, [x[1] for x in pool])[0]
            pool.remove(t)
            if t[0] in out or own in t[2] or any(t[0] in g[2] or g[0] in t[2] for g in got):
                continue
            got.append(t)
            n -= 1
    lo, hi = c.get('DailySalaryMin', 14), c.get('DailySalaryMax', 19)
    morale = rnd.choice((1, -1)) * rnd.randint(1, int(c.get('MoraleRandomization', 5)))
    return {'traits': [own] * bool(own) + [t[0] for t in got], 'morale': morale,
            'salary': int(lo + rnd.random() * rnd.random() * (hi - lo) + 0.5)}


def _blank(t):
    """Empty value of a save field, by its type."""
    return {'Bool': False, 'Int': 0, 'Float': 0.0, 'Flags': 0, 'Array': [], 'Map': []}.get(t[0])


def _class_trait(gd, kind):
    """The trait a class always has (Carnivorous, Infected...): the game gives it with the class (st.Unit.setClassLevel)."""
    t = ((gd.classes.get(kind) or {}).get('props') or {}).get('trait')
    return t if t in gd.traits else None


def _new_unit(ss, gd, kind, roll, name, woman, tex=None, skin=None):
    """A unit that did not exist, with what `roll` drew for it, joins the troop. It wears nothing."""
    system = next((k for x in _player(ss)['allUnits'] or [] for k, v in (ss.obj(x).get('systemData') or [])
                   if ss.obj(v) is not None and ss.obj(v).cls == 'st.unit.UnitClassesData'), None)
    if system is None:
        raise Refuse(tr('this save keeps its units in an older format: load and save it once in the game first'))
    system = ss.ref(ss.obj(system).uid)

    def make(cls, **fields):
        sc = ss.g.h.schemas.get(cls)
        if sc is None:
            raise Refuse(tr('class %s is not used by this save, cannot create one', cls))
        return ss.new(cls, {**{n: _blank(t) for n, t in sc['fields']}, **fields})
    u = make('st.Unit', persist='World', name=name, woman=woman,
             flags=bit('AllowInvertClass'), originRegion='Worldwide', skinTextureIndex=tex, skinData=skin,
             upgrades=[{'a': 'Willpower', 'base': True, 'v': roll['morale']}], aptitudePoints=roll['level'] - 1,
             baseSalary=roll['salary'], counterMap=None, relations=None, rank='None')   # rank: the game's word for no rank
    me = ss.ref(u.uid)
    base = make('st.unit.UnitClassDataBase', unit=me, kind=kind)
    prog = make('st.unit.ClassProgressXP', unitClass=ss.ref(base.uid), level=roll['level'])
    base.f['_progress'] = hxs.Value(ss.ref(prog.uid), None, None)
    data = make('st.unit.UnitClassesData', unit=me, system=system, base=ss.ref(base.uid))
    u.f['systemData'] = hxs.Value([(system, ss.ref(data.uid))], None, None)
    u.f['traits'] = hxs.Value([ss.ref(ops._new_trait(ss, u, t).uid) for t in roll['traits']], None, None)
    _join(ss, u)
    return u


def stable_unit(ss, gd, kind, look, seed, counts):
    """A new Pony or War Horse joins the troop, with the coat `look` ({'tex'} or the keys HORSE_KEYS)."""
    roll, name = stable_roll(ss, gd, kind, seed), gd.name('unitClass', kind)
    tex = skin = None
    if kind == 'Pony':
        tex = int((look or {}).get('tex') or 0)
        if not 0 <= tex < counts['pony_coats']:
            raise Refuse(tr('pony coat %s does not exist', tex + 1))
    else:
        skin = ops.horse_look({}, look or {}, counts)
    u = _new_unit(ss, gd, kind, roll, name, roll['woman'], tex, skin)
    ss.note(tr('%s joined the troop from the stables', name))
    return u.uid


# ---------- a new companion, by the rules the game has for its own recruits (st.Unit.genRecruit)
NAMES = 'content/systemic/names.yml'   # lib.NameGenerator: rules made of other rules, "+" joins, [2] is a weight


def _name_rules(gd):
    got = getattr(gd, '_name_rules', None)
    if got is None:
        got, cur = {}, None
        for line in gd.paks.read(NAMES).decode('utf-8').splitlines():
            t = line.strip()
            if not t or t.startswith('#'):
                continue
            m = re.match(r'^([A-Za-z0-9_]+):$', line)
            if m:
                cur = got.setdefault(m.group(1), [])
            elif cur is not None:
                m = re.search(r'\[([0-9.]+)\]$', t)
                cur.append((t[:m.start()] if m else t, float(m.group(1)) if m else 1.0))
        gd._name_rules = got
    return got


def _name_part(rules, rule, rnd, done):
    """The text of one rule after the text `done`, or None when it does not fit ([V] / [^V]: what comes before must /
    must not end in one of V's lines; [mnl]: one of these letters)."""
    text = rnd.choices(rules[rule], [w for _, w in rules[rule]])[0][0]
    out = ''
    for p in text.split('+'):
        m = re.match(r'^\[(\^?)([A-Za-z0-9_]+)\]$', p)
        if m and m.group(2) in rules:
            ends = (done + out).lower().endswith(tuple(x.lower() for x, _ in rules[m.group(2)]))
            if ends == bool(m.group(1)):
                return None
        elif m:
            out += rnd.choice(m.group(2))
        elif p in rules:
            got = _name_part(rules, p, rnd, done + out)
            if got is None:
                return None
            out += got
        else:
            out += p
    return out


def _human_name(gd, woman, rnd):
    try:
        rules = _name_rules(gd)
        for _ in range(200):
            n = _name_part(rules, 'name_f' if woman else 'name', rnd, '')
            if n and 5 <= len(n) < 10:   # st.Unit.genName draws again outside these lengths
                return n
    except (KeyError, IndexError, UnicodeDecodeError):
        pass
    return tr('Companion')


def human_classes(ss, gd):
    """The human classes Change class offers, in its order, without those of a DLC the save does not have and without
    the Snow Crawler, whose body is not a human one."""
    return [k for k, g, _ in classrules.class_choices(gd) if g in ('base', 'faction') and not spec.needs_dlc(ss, gd, k)
            and '/Plagued/' not in (gd.classes[k].get('model') or '')]


def animal_classes(ss, gd):
    """The animals Change class offers, without the two lycanthrope forms: those come from a trait of a human unit."""
    return [k for k, g, _ in classrules.class_choices(gd) if g == 'animal' and not spec.needs_dlc(ss, gd, k)
            and k not in ('Werewolf', 'WerewolfBear')]


def animal_roll(ss, gd, kind, seed, counts):
    """What the game would roll for a new animal of this class: level, traits, the class's own trait and a coat."""
    if kind not in animal_classes(ss, gd):
        raise Refuse(tr('class %s cannot be recruited', kind))
    c = {x.get('id'): x.get('value') for x in gd.lines('constant') if x.get('value') is not None}
    rnd = random.Random(int(seed))
    out = dict(_draw(gd, c, kind, rnd), level=_stable_level(ss, gd, c), top=int(c.get('MaxLevelLock', 15)),
               woman=rnd.random() < 0.5, name=gd.name('unitClass', kind), tex=None, skin=None)
    if kind == 'Pony':
        out['tex'] = rnd.randrange(counts['pony_coats'])
    elif traitrules.body(gd, kind) == 'horse':
        out['skin'] = ops.horse_look({}, {'coatColor': rnd.randint(1, 12)}, counts)
    return out


def animal_unit(ss, gd, kind, want, seed, counts):
    """A new animal joins the troop. want: {'name', 'level'}; the rest is what the seed rolls."""
    roll = animal_roll(ss, gd, kind, seed, counts)
    name = _checked(gd, roll, want)
    u = _new_unit(ss, gd, kind, roll, name, roll['woman'], roll['tex'], roll['skin'])
    ss.note(tr('%s (%s) joined the troop as a new companion', name, gd.name('unitClass', kind)))
    return u.uid


def _checked(gd, roll, want):
    """The name asked for; the level and the Willpower roll, if chosen, go to the roll."""
    name, level = str(want.get('name') or '').strip(), int(want.get('level') or 0)
    if not 1 <= len(name) <= 40:
        raise Refuse(tr('the name must be 1–40 characters long'))
    if not 1 <= level <= roll['top']:
        raise Refuse(tr('level must be 1-%s', roll['top']))
    roll['level'] = level
    if want.get('will') is not None:
        roll['morale'] = ops.check_will(gd, want['will'])
    return name


def _human_skin(gd, woman, rnd):
    """A look as ent.UnitView rolls it for a unit of origin Worldwide: its faces, no hair or beard kept for a region or
    for the other sex, no tattoo or war paint; one man in four without a beard."""
    pop = next((r for r in gd.lines('region') if r.get('id') == 'Worldwide'), {}).get('props', {}).get('population') or {}
    a = gd.appearance()
    faces = gd.set_faces(woman, 0)
    some = [f for f in faces if any(r['min'] <= f + 1 <= r['max'] for r in pop.get('faceRepartition') or [])]
    face = rnd.choice(some or faces)
    pal = a['face_palette'].get(face, 0)
    opts = gd.appearance_options(woman, face, pal)
    no_hair = {h['id'] - 1 for h in pop.get('hairs') or [] if (h.get('forbidden') or 0) & (2 if woman else 1)}
    no_beard = {b['id'] - 1 for b in pop.get('beards') or [] if b.get('forbidden')}
    beard = -2 if woman else -1 if rnd.random() < 0.25 else rnd.choice([b for b in opts['beards'] if b >= 0 and b not in no_beard])
    return {'skinPalette': pal, 'skinColor': rnd.choice(opts['skin_colors']), 'hairColor': rnd.choice(opts['hair_colors']),
            'beard': beard, 'hair': rnd.choice([h for h in opts['hairs'] if h not in no_hair]), 'face': face, 'tattoo': 0,
            'warpaint': 0, 'tattooColor': rnd.choice(opts['mark_colors']), 'warpaintColor': rnd.choice(opts['mark_colors'])}


def human_roll(ss, gd, kind, seed):
    """What the game would roll for a new recruit of this class: sex, name, look, traits, profession, wage."""
    if kind not in human_classes(ss, gd):
        raise Refuse(tr('class %s cannot be recruited', kind))
    c = {x.get('id'): x.get('value') for x in gd.lines('constant') if x.get('value') is not None}
    rnd = random.Random(int(seed))
    woman = rnd.random() < 0.5
    out = {'level': _stable_level(ss, gd, c), 'top': int(c.get('MaxLevelLock', 15)), 'woman': woman}
    out['names'] = [_human_name(gd, w, rnd) for w in (False, True)]
    out['looks'] = [_human_skin(gd, w, rnd) for w in (False, True)]
    out.update(_draw(gd, c, kind, rnd))
    prog = next((o for o in ss.objs.values() if o.cls == 'st.player.Progress'), None)
    jobs = [j for j in ((prog.get('unlockedJobs') if prog else None) or []) if j in gd.professions]
    out['job'] = None
    if jobs:   # st.Unit.genJob: a profession the troop has unlocked, up to the best level it reached in it
        job = rnd.choice(jobs)
        out['job'] = (job, rnd.randint(0, max(0, min(5, dict(prog.get('maxLevelJobs') or []).get(job) or 0))))
    # a faction class joins as a prisoner the troop recruited (ops.recruit_prisoner): its faction's tree and Freed Prisoner
    out['tree'] = None if gd.class_flag(kind, 'CanRecruit') else classrules.home_tree(gd, kind)
    if out['tree'] and 'Freed' in gd.traits:
        out['traits'].append('Freed')
    return out


def human_unit(ss, gd, kind, want, seed):
    """A new companion joins the troop. want: {'woman', 'name', 'level', 'look'}; the rest is what the seed rolls."""
    roll = human_roll(ss, gd, kind, seed)
    woman, name = bool(want.get('woman')), _checked(gd, roll, want)
    # every choice goes through the barber's rules once more
    base = roll['looks'][woman]
    look = {k: v for k, v in (want.get('look') or {}).items() if k in ops.APPEARANCE_KEYS and k not in ('woman', 'set')}
    if 'face' in look:
        look['set'] = gd.face_set(int(look['face']))
    _, skin = ops.human_look(gd, base, woman, look)
    u = _new_unit(ss, gd, kind, roll, name, woman, skin=skin)
    if roll['tree']:
        ops.set_prisoner_tree(ss, u.uid, roll['tree'])
    if roll['job']:
        ops.set_profession(ss, u.uid, *roll['job'])
    ss.note(tr('%s (%s) joined the troop as a new companion', name, gd.name('unitClass', kind)))
    return u.uid
