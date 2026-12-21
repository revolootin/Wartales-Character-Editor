"""Dismiss a unit of the troop, with the steps of the game's own "Dismiss" (UnitInfo menu: st.Unit.dismiss, then
st.State.remove -> st.Unit.remove__impl -> removeFromPlayer, Unit.hx 2992-3137, read from hlboot.dat):
  - equipment goes to the party chest, except items with the flag KeepOnRemove;
  - out of allUnits, uiPrefs.orderedUnits, the camp and the tools; rider and mount let go of each other;
  - salaryDelayDays shrinks by the unit's share of the wages due; a Captain leaves the rank free;
  - the unit's goals are removed, and the others lose their relationship and their counters with it;
  - persist becomes None. The unit then leaves the save, unless something still names it (the confession log, a story
    NPC): the game keeps such a unit too, as a shell with no owner (seen in a real save: a dismissed Fated Twin).
Differences: the links Pet / Couple / Fated Twin are removed from the other unit (the game leaves them pointing at the
shell), and best friends do not get the trait Depressed.
"""
from i18n import tr
import bench
import hxs
import ops
import traitrules
from edit import Refuse
from recruit import bit

ITEM_KEEP_ON_REMOVE = 1 << 8   # item props.flags
SLOTS = ('weapon',) + ops.PRISONER_SLOTS


def _children(v, out):
    """uids of the objects directly inside a value."""
    if isinstance(v, (hxs.Obj, hxs.Ref)):
        out.append(v.uid)
    elif isinstance(v, (list, tuple)):
        for x in v:
            _children(x, out)
    elif isinstance(v, dict):
        for k, x in v.items():
            _children(k, out)
            _children(x, out)
    elif isinstance(v, hxs.Dyn):
        _children(v.v, out)


def _reach(ss, stop=None):
    """uids of every object the save still holds, walking from its root without entering `stop`."""
    seen, todo = set(), [ss.g.root.uid]
    while todo:
        uid = todo.pop()
        if uid in seen:
            continue
        seen.add(uid)
        if uid == stop:
            continue
        for fv in ss.objs[uid].f.values():
            _children(fv.v, todo)
    return seen


def why_not(ss, gd, uid):
    """Why the unit cannot be dismissed, or None."""
    u = ops.unit(ss, uid)
    if u['flags'] & bit('Accompany'):   # st.Unit.canDismissOrKill
        return tr('%s only accompanies the troop for a quest: the game does not let you dismiss them', u['name'] or uid)

    def companion(x):
        _, base, _ = ops.class_objs(ss, x)
        kind = base['kind'] if base is not None else x.get('kind')
        return not ops.is_prisoner(x) and not x['flags'] & bit('Accompany') and traitrules.body(gd, kind) == 'human'
    others = [ss.obj(x) for x in ss.obj(ss.g.root['player'])['allUnits'] or []]
    if companion(u) and not any(companion(x) for x in others if x.uid != uid):
        return tr('the troop needs at least one companion')
    if bench.fights(ss, gd, u) and not bench.others_fight(ss, gd, uid):
        return tr('the troop needs at least one unit that fights')
    return None


def dismiss(ss, gd, uid):
    why = why_not(ss, gd, uid)
    if why:
        raise Refuse(why)
    u = ops.unit(ss, uid)
    pl = ss.obj(ss.g.root['player'])
    if not any(ss.obj(x).uid == uid for x in pl['allUnits'] or []):
        raise Refuse(tr('unit #%d not found', uid))
    _, base, _ = ops.class_objs(ss, u)
    name = u['name'] or gd.name('unitClass', base['kind'] if base is not None else u.get('kind')) or uid
    before = _reach(ss)
    is_u = lambda x: isinstance(x, (hxs.Obj, hxs.Ref)) and x.uid == uid

    def without(o, field, test):
        """Remove from a list field the entries that test true."""
        v = o.get(field) if field in o.f else None
        if isinstance(v, list) and any(test(x) for x in v):
            ops._lst(ss, o, field)[:] = [x for x in v if not test(x)]

    for f in SLOTS:
        it = ss.obj(u.get(f)) if f in u.f else None
        if it is not None and not ((gd.items.get(it['kind']) or {}).get('props') or {}).get('flags', 0) & ITEM_KEEP_ON_REMOVE:
            ss.set(u, f, None)
            ops._to_inventory(ss, gd, it)
    if u.get('assignedTool') is not None:
        ss.set(u, 'assignedTool', None)

    if 'dueSalary' in u.f and pl.get('salaryDelayDays'):
        total = sum(ss.obj(x).get('dueSalary') or 0 for x in pl['allUnits'])
        if total > 0:
            ss.set(pl, 'salaryDelayDays', pl['salaryDelayDays'] * (1.0 - (u['dueSalary'] or 0) / total))
    without(pl, 'allUnits', is_u)
    prefs = pl['uiPrefs']
    if isinstance(prefs, dict) and any(is_u(x) for x in prefs.get('orderedUnits') or []):
        ss.touch(pl, 'uiPrefs')
        prefs['orderedUnits'][:] = [x for x in prefs['orderedUnits'] if not is_u(x)]
    without(ss.g.root, 'persistStates', is_u)

    for o in list(ss.objs.values()):
        if o.uid not in before or o is u:
            continue
        if o.cls == 'st.player.Simulation' and u.get('rank') == 'Captain' and o.get('allowChooseRank'):
            ss.set(o, 'allowChooseRank', None)
        elif o.cls == 'st.Group':
            without(o, 'units', is_u)
            without(o, 'renforts', is_u)
        elif o.cls == 'st.player.GoalManager':
            without(o, 'goals', lambda g: is_u(ss.obj(ss.obj(g)['def']).get('unit')))
        elif o.cls == 'st.unit.UnitClassDataHorseman':
            for f in ('mount', 'lastMount'):
                if is_u(o.get(f)):
                    ss.set(o, f, None)
        elif o.cls == 'st.Unit':
            without(o, 'relations', lambda r: is_u(r['unit']))
            without(o, 'traits', lambda t: is_u(ss.obj(t).get('target')))
            cm = o.get('counterMap')
            if cm and any(is_u(e.get('unit')) for _, es in cm for e in es):
                cm[:] = [(k, [e for e in es if not is_u(e.get('unit'))]) for k, es in cm]
                cm[:] = [x for x in cm if x[1]]
                ss.touch(o, 'counterMap')
        if isinstance(o.f.get('entries') and o['entries'], list):   # the camp and the other grids
            without(o, 'entries', lambda e: isinstance(e, dict) and isinstance(e.get('content'), tuple)
                    and e['content'][0] == 'Unit' and is_u(e['content'][1][0]))
        without(o, 'selectedUnits', is_u)

    ss.set(u, 'persist', 'None')
    ss.set(u, 'owner', None)
    if uid in _reach(ss, stop=uid):   # still named somewhere: an empty shell, as the game leaves it
        for f, v in (('relations', []), ('counterMap', None), ('status', [])):
            if u.get(f):
                ss.set(u, f, v)
    for x in before - _reach(ss):
        o = ss.objs[x]
        if o.cls.startswith(('st.item.', 'st.Item')) and o.uid not in ss.gone and not (
                (gd.items.get(o.get('kind')) or {}).get('props') or {}).get('flags', 0) & ITEM_KEEP_ON_REMOVE:
            raise Refuse(tr('the item %s would be lost with the unit', gd.name('item', o.get('kind'))))
        ss.drop(x)
    ss.note(tr('%s was dismissed from the troop', name))
