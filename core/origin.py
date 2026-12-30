"""Origin: the faction a unit comes from (st.Unit.wasType, a groupType id; empty for most companions).

The companion sheet of the game shows it under the class (ui.win.UnitInfo, UnitInfo.hx:1697): the group type itself or
the first one above it (parentCategory) with flag 1, or nothing. Changing the class does not touch it. For a recruited
prisoner it also picks the faction skills of the prisoner tree (st.Unit.getPrisonerBaseSkills), so the editor changes
it only on units with the class tree. Empty is a normal value: the game checks for it everywhere it reads the field.
The editor names the exact faction (user, 2026-12-29): the game writes "Outlaws" for Bandits, Deserters and Pirates
alike, although each has skills of its own, and nothing for some others.
"""
from i18n import tr
import classrules, ops

SHOWN = 1   # groupType props.flags bit 0
SPLIT = ('Bandits', 'Deserters', 'Pirates')   # offered one by one, not as Outlaws


def shown(gd, kind):
    """Name the game shows for this origin, or None."""
    seen = set()
    while kind and kind not in seen:
        seen.add(kind)
        p = (gd.group_types.get(kind) or {}).get('props') or {}
        if (p.get('flags') or 0) & SHOWN:
            return gd.name('groupType', kind)
        kind = p.get('parentCategory')
    return None


def choices(gd):
    """[(id to write, name)]: each name the game can show, once, but the three kinds of Outlaws (SPLIT) by their own names.
    The id is one with fighters of its own when there is one, as units met in the game have."""
    own, out = gd.modded('groupType'), {}
    for only_fighters in (True, False):
        for k, v in gd.group_types.items():
            n = None if k in own else shown(gd, k)
            if n and n not in out and (not only_fighters or (v.get('props') or {}).get('pattern')):
                out[n] = k
    split = [k for k in SPLIT if k in gd.group_types]
    names = {gd.name('groupType', k): k for k in split}
    names.update({n: k for n, k in out.items() if k not in split})
    return sorted(((k, n) for n, k in names.items()), key=lambda x: x[1].lower())


def why_not(u):
    if ops.is_prisoner(u):
        return tr('a prisoner keeps its faction: recruit it first')
    if u['flags'] & (ops.FLAG_WAS_CAPTURED | ops.FLAG_GUARD_CULPRIT):
        return tr('the prisoner tree sets it: choose another one in Class and skills')
    return None


def state(gd, u):
    """What the sheet needs: the origin now, the choices, and why it is locked."""
    kind = u.get('wasType')
    name = classrules.tree_name(gd, kind) if kind else None
    return {'kind': kind, 'name': name, 'shown': shown(gd, kind),
            'why': why_not(u), 'choices': [{'id': k, 'name': n} for k, n in choices(gd)]}


def set_origin(ss, gd, uid, kind):
    u = ops.unit(ss, uid)
    why = why_not(u)
    if why:
        raise ops.Refuse(why)
    if kind is not None and kind not in {k for k, _ in choices(gd)}:
        raise ops.Refuse(tr('unknown faction %s', kind))
    ss.set(u, 'wasType', kind)
    ss.note(label(gd, u['name'], kind))


def label(gd, name, kind):
    return tr('%s: origin %s', name, classrules.tree_name(gd, kind)) if kind else tr('%s: no origin', name)
