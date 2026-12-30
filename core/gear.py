"""What a unit wears, for the Equipment tab (user, 2026-12-29): only to look at, and to send to the party chest.

Places as the game's unit window draws them (ui.win.UnitInfo.hx 1157-1206): the helmet on top, then the weapon (the two
weapons of a Second Weapon skill), the armour and the off-hand, and the accessories below.
Which places a unit has: st.unit.UnitClassData.getEquipSlots (UnitClassData.hx 388-474). A place the rules leave out but
that holds something is shown too, so that nothing worn is hidden.
Sending: st.Unit.localEquipSlot with nothing in the item's stead: the item goes to the inventory of the player, and the
skill it gives leaves the skill bar (st.SkillsLayout.removeSkill)."""
from i18n import N, tr
import horseman
import invops
import ops
import spec
import traitrules
from edit import Refuse

ROWS = {'helmet': 'top', 'trinket0': 'low', 'trinket1': 'low', 'trinket2': 'low', 'trinket3': 'low'}   # the rest: 'mid'
ORDER = ('helmet', 'weapon', 'secondaryWeapon', 'horseWeapon', 'armor', 'left', 'trinket0', 'trinket1', 'trinket2', 'trinket3')
TALL = ('weapon', 'secondaryWeapon', 'horseWeapon', 'armor', 'left')     # 1 x 2 cells
OWN_LABELS = {'secondaryWeapon': N('Second weapon'), 'horseWeapon': N('Horseman weapon')}
# itemType whose name the game shows for the place
HUMAN = {'weapon': 'Weapon', 'helmet': 'Helmet', 'left': 'LeftHand', 'trinket0': 'BackPackAccessory', 'trinket1': 'BeltAccessory'}


def _places(ss, gd, u):
    """{field: itemType} of the places the unit has."""
    kind = (ops.class_objs(ss, u)[1] or u)['kind']
    body = traitrules.body(gd, kind)
    flag = lambda f: gd.class_flag(kind, f)
    learnt = u.get('learntSkills') or []
    if body == 'horse':
        return {'armor': 'WarHorseArmor', 'trinket0': 'SaddleAccessory'}
    if body != 'human':
        has = set(learnt) | set(spec.innate(gd, kind))
        out = {'trinket0': 'CollarAccessory'}
        if has & {'Traveler', 'FerociousBeast'}:
            out['trinket2'] = 'CollarAccessory'
        if has & {'Traveler', 'BattleBeast'}:
            out['trinket3'] = 'CollarAccessory'
        if 'WarHorse' in has:
            out['armor'] = 'AnimalArmor'
        return out
    out = {}
    if not flag('NoWeapon'):
        out.update(weapon='Weapon', left='LeftHand')
        if spec._swaps(learnt):
            out['secondaryWeapon'] = 'Weapon'
        if horseman.block(ss, u) is not None:
            out['horseWeapon'] = 'Weapon'
    if not flag('NoArmor'):
        out.update(armor='Armor', helmet='Helmet')
    if not flag('NoAccessory'):
        out.update(trinket0='BackPackAccessory', trinket1='BeltAccessory')
    return out


def _label(gd, field, t):
    if field in OWN_LABELS:
        return tr(OWN_LABELS[field])
    if t == 'Armor':     # the type itself is called Basic Armour
        return gd.name('attribute', 'Armor')
    return gd.text('itemType', t) or t


def item_of(ss, u, field):
    return ss.obj(u.get(field)) if field in ORDER and field in u.f else None


def why_not(u, field):
    """Why the item cannot be taken off, or None. The game keeps the hands of a prisoner closed
    (UnitClassData.getEquipNotActiveReason: Weapon and LeftHand)."""
    if ops.is_prisoner(u) and field in ('weapon', 'secondaryWeapon', 'horseWeapon', 'left'):
        return tr('The game does not let you change the weapon or the off-hand of a prisoner.')
    return None


def state(ss, gd, u):
    """The places with what they hold, in the order of the game's window."""
    places, out = _places(ss, gd, u), []
    for f in ORDER:
        it = item_of(ss, u, f)
        if it is None and f not in places:
            continue
        t = places.get(f)
        if t is None:    # worn where the rules give no place: named after the item
            t = HUMAN.get(f) or (gd.item_chain(it['kind']) or ['Armor'])[0]
        out.append({'field': f, 'label': _label(gd, f, t), 'row': ROWS.get(f, 'mid'), 'tall': f in TALL,
                    'item': None if it is None else dict(invops.describe(ss, gd, {'k': it, 'count': 1}), why=why_not(u, f))})
    return out


def _bar_skills(gd, ss, it):
    """Skills an item puts in the skill bar (st.Unit.iterItemBarSkills): its own, its seal's, its layers'."""
    pat = ss.obj(it.get('pattern')) if 'pattern' in it.f else None
    kinds = [it['kind'], it.get('sealSrc'), pat.get('itemSrc') if pat is not None else None]
    kinds += [ss.obj(s)['kind'] for s in it.get('slots') or []]
    return {((gd.items.get(k) or {}).get('props') or {}).get('skill') for k in kinds if k} - {None}


def to_chest(ss, gd, uid, field):
    u = ops.unit(ss, uid)
    it = item_of(ss, u, field)
    if it is None:
        raise Refuse(tr('item not found'))
    why = why_not(u, field)
    if why:
        raise Refuse(why)
    invops.inventory(ss)     # refuses here when the save has no party chest (saved during a battle)
    kind = it['kind']
    gone = _bar_skills(gd, ss, it)
    ss.set(u, field, None)
    if field == 'secondaryWeapon':
        spec._first_weapon(ss, u)
    for f in ORDER:          # another piece, or the unit itself, gives the same skill: it stays in the bar
        other = item_of(ss, u, f)
        if other is not None:
            gone -= _bar_skills(gd, ss, other)
    gone -= set(u.get('learntSkills') or [])
    for x in (u.get('skillsLayouts') or []) if gone else []:
        lay = ss.obj(x)
        if any(s in gone for bar in lay.get('skillBars') or [] for s in bar or []):
            for bar in lay['skillBars']:
                bar[:] = [None if s in gone else s for s in bar]
            ss.touch(lay, 'skillBars')
    ops._to_inventory(ss, gd, it)
    ss.note(tr('%s: %s sent to the party chest', u['name'] or gd.name('unitClass', (ops.class_objs(ss, u)[1] or u)['kind']), kind))
