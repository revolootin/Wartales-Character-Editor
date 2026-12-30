"""Order of the troop, as the player arranges it in the game by dragging the portraits (ui.GameUI, GameUI.hx:862).

ent.Player.uiPrefs.orderedUnits holds it; allUnits is only the order the units joined in. The game completes the list
by itself (getUiPrefsOrderedUnits, Player.hx:1618): units not in it go to the end, humans before animals, and units no
longer there are taken out. Besides the display, the order says who walks first on the world map (getFollowers).
"""
from i18n import tr
import ops
import recruit
import traitrules


def _prefs(ss):
    """uiPrefs when it has the list, else None (a save the game has not filled yet)."""
    p = ss.player().get('uiPrefs')
    return p if isinstance(p, dict) and isinstance(p.get('orderedUnits'), list) else None


def _uid(ref):
    return ref.uid if ref is not None else None


def units(ss, gd):
    """uids of the troop in the game's order."""
    pl, prefs = ss.player(), _prefs(ss)
    joined = [ss.obj(x) for x in pl['allUnits'] or []]
    left = {u.uid: u for u in joined}
    out = []
    for r in prefs['orderedUnits'] if prefs else ():
        if left.pop(_uid(r), None) is not None:
            out.append(_uid(r))
    if prefs is None:
        return [u.uid for u in joined]

    def rank(u):
        base = ops.class_objs(ss, u)[1]
        if traitrules.body(gd, base['kind'] if base is not None else u.get('kind')) == 'human':
            return 0
        return 2 if u['flags'] & recruit.bit('LockName') else 1
    return out + [u.uid for u in sorted(left.values(), key=rank)]


def can_move(ss):
    return _prefs(ss) is not None


def move(ss, gd, uid, before=None):
    """Put a unit right before another one of the troop, or last."""
    u, prefs = ops.unit(ss, uid), _prefs(ss)
    now = units(ss, gd)
    if prefs is None:
        raise ops.Refuse(tr('this save has no unit order yet: play it once in the game first'))
    if uid not in now or before is not None and before not in now:
        raise ops.Refuse(tr('unit #%d not found', uid if uid not in now else before))
    if before == uid:
        return
    new = [x for x in now if x != uid]
    new.insert(new.index(before) if before is not None else len(new), uid)
    if new == now:
        return
    # guests of a quest may be in the list too (GameState.extraUnits): each stays at its place
    refs = prefs['orderedUnits']
    seen, slots = set(), []
    for r in refs:
        if _uid(r) in now and _uid(r) not in seen:
            seen.add(_uid(r))
            slots.append(None)
        elif _uid(r) not in now:
            slots.append(r)
    slots += [None] * (len(new) - len(seen))
    it = iter(new)
    ss.touch(ss.player(), 'uiPrefs')
    refs[:] = [ss.ref(next(it)) if s is None else s for s in slots]
    ss.note(tr('Units put in a new order'))
