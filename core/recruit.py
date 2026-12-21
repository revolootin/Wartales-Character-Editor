"""Recruit tab: list units outside the troop and bring them in, the way the game's own ent.BasePlayer.recruitUnit
does (src/ent/Player.hx 1500-1611, read from hlboot.dat):
  flags -Recruitable +PlayerUnit, persist World, playerJoinedTime = game time, owner = player,
  status Leader removed, allUnits + uiPrefs.orderedUnits, a camp entry (st.Unit.addToCamp).
wasElement is kept (the game clears it only for special NPCs, and it can be the only link to that NPC).
The editor also turns a null learntSkills into an empty list (a null list breaks learning skills).

Sources (where the game keeps them):
  group    st.Group.units / renforts            map groups (Take a beast or boss); "cut" removes it from the group
  tavern   ent.p.Npc.unit with flag Recruitable  hire NPCs of the place the troop is in (Npc.onRecruit empties it)
  handed   ent.Place.stockedUnits               prisoners handed over to a town (kept 1-3 days)
  estate   st.player.Fief.droppedMercenaries    left at the estate (Fief.pickUpMercenaries does the same steps)
"""
from i18n import tr
import classrules
import hxs
import ops
from edit import Refuse

F = {n: i for i, n in enumerate(
    ['Dead', 'Prisoner', 'SkinSetArmor', 'SkinSetColor', 'FixedClass', 'WasStocked', 'LockName', 'Accompany',
     'IsReserve', 'ForsakenVillageTroop', '__Unused', 'WasRenamed', 'AllowInvertClass', 'WasCaptured', 'SportTeam',
     'UseSecondaryWeapon', 'PlayerUnit', 'HideHelmet', 'HideBackpack', 'Recruitable', 'SpecialUnit',
     'AssignedToContextualTool', 'CampReserve', 'IsPatroller', 'FromGuardCulprit', 'HideArmor'])}


def bit(name):
    return 1 << F[name]


def _player(ss):
    return ss.obj(ss.g.root['player'])


def _troop_uids(ss):
    return {ss.obj(u).uid for u in (_player(ss)['allUnits'] or [])}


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
        named = bool(u['flags'] & (bit('LockName') | bit('SpecialUnit'))) or u.get('wasElement') is not None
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
                add(u, 'tavern', o, 'unit', who, who)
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
    if cand['source'] == 'tavern':
        ss.set(holder, 'unit', None)
    elif cand['source'] != 'group' or cut:
        lst = ops._lst(ss, holder, f)
        lst[:] = [x for x in lst if ss.obj(x).uid != uid]
    _join(ss, u, prisoner=as_prisoner)
    if cand['source'] == 'handed' and not as_prisoner and prison_tree is not None:
        ops.set_prisoner_tree(ss, uid, prison_tree)
    ss.note(tr('%s (%s) joined the troop from %s', u['name'], cand['kind'], cand['where']))
    return cand
