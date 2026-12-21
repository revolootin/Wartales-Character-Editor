"""Keep a unit of the troop out of battles: the unit flag IsReserve.

The game sets it on quest guests that only follow the troop (dialog action Follow: Accompany + IsReserve) and reads it
in one place, st.Unit.isInArmy: such a unit is not deployed and does not count when the game sizes enemy groups
(GameState.getArmy / getArmyCount, Group.getCurrentRatio). It still belongs to the troop: it eats, is paid, works, and
gets the battle XP of units left out (constant XpWinUnitNotInBattle, 80%). Not the camp's Reserve (flag CampReserve),
which only takes the unit off the camp."""

from i18n import tr
import ops
import traitrules
from edit import Refuse
from recruit import bit

CRAFTSMAN = 'S_Captured_5_1'   # prisoner tree: "does not participate in combat" (isInArmy, captured units only)


def _kind(ss, u):
    _, base, _ = ops.class_objs(ss, u)
    return base['kind'] if base is not None else u.get('kind')


def _class_reserve(gd, kind):
    """Pony, Pig: the class itself stays out of battles (class flag IsReserve)."""
    return bool(((gd.classes.get(kind) or {}).get('props') or {}).get('flags', 0) & traitrules.RESERVE)


def is_captured(u):
    """st.Unit.get_isCaptured"""
    return bool(u['flags'] & (bit('WasCaptured') | bit('FromGuardCulprit')))


def fights(ss, gd, u):
    """st.Unit.isInArmy of a unit of the troop."""
    kind, learnt = _kind(ss, u), u.get('learntSkills') or []
    if traitrules.body(gd, kind) == 'horse' or ops.is_prisoner(u) or (is_captured(u) and CRAFTSMAN in learnt):
        return False
    if _class_reserve(gd, kind) or u['flags'] & bit('IsReserve'):
        return kind == 'Pony' and 'WarHorse' in learnt   # War Pony
    return True


def others_fight(ss, gd, uid):
    troop = [ss.obj(x) for x in ss.obj(ss.g.root['player'])['allUnits'] or [] if x.uid != uid]
    return any(fights(ss, gd, x) for x in troop if x is not None and not x['flags'] & bit('Accompany'))


def state(ss, gd, uid):
    """{'on', 'why'} for the Main tab ('why': the button is closed), or None: the unit never fights by itself."""
    u = ops.unit(ss, uid)
    kind = _kind(ss, u)
    if ops.is_prisoner(u) or traitrules.body(gd, kind) == 'horse' or _class_reserve(gd, kind):
        return None
    on, why = bool(u['flags'] & bit('IsReserve')), None
    if u['flags'] & bit('Accompany'):
        why = tr('%s only accompanies the troop for a quest: the game decides whether they fight', u['name'] or uid)
    elif not on and not fights(ss, gd, u):
        why = tr('the skill %s already keeps this unit out of battles', gd.name('skill', CRAFTSMAN))
    elif not on and not others_fight(ss, gd, uid):
        why = tr('the troop needs at least one unit that fights')
    return {'on': on, 'why': why}


def set_out(ss, gd, uid, out):
    u, st = ops.unit(ss, uid), state(ss, gd, uid)
    if st is None:
        raise Refuse(tr('%s does not take part in battles by itself', u['name'] or uid))
    if st['why']:
        raise Refuse(st['why'])
    if bool(out) == st['on']:
        return
    ss.set(u, 'flags', u['flags'] | bit('IsReserve') if out else u['flags'] & ~bit('IsReserve'))
    ss.note(tr('%s: kept out of battles', u['name']) if out else tr('%s: fights again', u['name']))
