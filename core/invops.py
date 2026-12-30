"""Party inventory edits (player.inventory, st.Inventory content = [{chk, count, k: item}]).

chk: for a stack the game writes chk = 0x5B62DB6D xor (31 * count) (checked on 331 stacks of the user's saves, no
exception); some entries hold 0. Any count this editor writes gets a valid chk.
Item class from the cdb type, as the game creates them (checked on the user's saves).
"""
from i18n import N, tr
import math
import re
import gamedata
import hxs
from edit import Refuse

CHK_SALT = 0x5B62DB6D
MAX_COUNT = 9999
# gear, Patterns and Seals stack too when identical (st.item.Quality.canStack: same kind, quality, level, colour,
# pattern; Armor: same layers; Weapon: same oils). The editor's own cap for such a stack, like Copies in Add items.
MAX_GEAR_COUNT = 50
GEAR_CLASSES = ('st.item.Weapon', 'st.item.Armor', 'st.item.Helmet')


def chk(count):
    v = (CHK_SALT ^ (31 * count)) & 0xFFFFFFFF
    return v - (1 << 32) if v >= 1 << 31 else v


def item_class(gd, kind):
    chain = gd.item_chain(kind)
    for t in chain:  # add-ons can name the class of their own item types
        if t in getattr(gd, 'item_class_override', {}):
            return gd.item_class_override[t]
    if not chain:
        return 'st.Item'
    t = chain[0]
    if t == 'Pattern':
        return 'st.item.Pattern'
    if t == 'Seal':
        return 'st.item.Seal'
    if t in ('Shield', 'HorseArmor') or 'Armor' in chain and not t == 'ArmorLayer':
        return 'st.item.Armor'
    if 'Helmet' in chain:
        return 'st.item.Helmet'
    if 'Weapon' in chain:
        return 'st.item.Weapon'
    if t == 'Torch':
        return 'st.item.Consumable'
    if 'Tool' in chain:
        return 'st.item.Tool'
    return 'st.Item'


def stackable(cls):
    return cls == 'st.Item'


def inventory(ss):
    pl = ss.player()
    inv = ss.obj(pl['inventory']) if pl else None
    if inv is None:
        raise Refuse(tr('this save has no party inventory (saved during a battle?)'))
    return inv


def entries(ss):
    return inventory(ss)['content'] or []


def _content(ss):
    inv = inventory(ss)
    lst = inv['content']
    if lst is None:
        lst = []
        ss.set(inv, 'content', lst)
    ss.touch(inv, 'content')
    return lst


def _entry(ss, index):
    lst = _content(ss)
    if not 0 <= index < len(lst) or lst[index] is None:
        raise Refuse(tr('item not found'))
    return lst, lst[index], ss.obj(lst[index]['k'])


DEFAULTS = {'quality': 0, 'level': 1, 'colorIndex': -1, 'pattern': None, 'oils': [], 'damages': 0, 'slots': [],
            'color': 0, 'colorBottom': -1, 'sealSrc': None, 'usage': 0, 'inventory': None, 'selectedUnits': None,
            'specialCounter': 0, 'flags': 0, 'persist': 'None'}


def new_item(ss, gd, kind, quality=0, level=1):
    cls = item_class(gd, kind)
    sc = ss.g.h.schemas.get(cls)
    if sc is None:
        raise Refuse(tr('this save has never had an item of this class (%s): pick one up in the game first', cls))
    f = {}
    for n, t in sc['fields']:
        if n == 'kind':
            f[n] = kind
        elif n in DEFAULTS:
            f[n] = DEFAULTS[n]
        else:
            k = t[0]
            f[n] = 0 if k in ('Int', 'Flags') else 0.0 if k in ('Float', 'Double') else False if k == 'Bool' else None
    if 'quality' in f:
        f['quality'] = max(0, min(3, quality))
    if 'level' in f:
        f['level'] = max(1, min(16, level))
    return ss.new(cls, f)


def _covered(ss, gd, lst, width):
    """Cells of the chest grid in use. The content list IS the grid, row by row (inventory width, 6): an item sits at
    its index and also covers the cells to its right / below it when it is 2 wide / 2 tall (gd.item_size); those
    cells stay null in the list (seen in every game save). A null cell is not always free."""
    used = set()
    for i, e in enumerate(lst):
        if e is None:
            continue
        w, h = gd.item_size(ss.obj(e['k'])['kind'])
        for dy in range(h):
            for dx in range(w):
                used.add(i + dy * width + dx)
    return used


def _put(ss, gd, lst, entry):
    """First place where the whole item fits (all its cells free, not past the right edge), else after the end.
    Putting an item in a null cell that another item covers hides it in the game until the chest is sorted."""
    width = inventory(ss).get('width') or 6
    w, h = gd.item_size(ss.obj(entry['k'])['kind'])
    used = _covered(ss, gd, lst, width)
    p = 0
    while True:
        cells = [p + dy * width + dx for dy in range(h) for dx in range(w)]
        if p % width + w <= width and not any(c in used for c in cells):
            break
        p += 1
    while len(lst) <= p:
        lst.append(None)
    lst[p] = entry


MONEY = ('Gold', 'Influence')
MAX_MONEY = 9999999


def global_inventory(ss):
    """Gold and Influence are plain stacks in GameState.systems -> st.player.GlobalInventory.globalInventory
    (an st.Inventory, not the chest). The game counts them there (Inventory.count(\"Influence\") in the code).
    Same chk rule as the chest (ui.comp.Slot: chk 0 or 0x5B62DB6D xor 31*count, else the game resets the count)."""
    for s in ss.g.root['systems'] or []:
        s = ss.obj(s)
        if s is not None and s.cls == 'st.player.GlobalInventory':
            inv = ss.obj(s['globalInventory'])
            if inv is not None:
                return inv
    raise Refuse(tr('this save has no global inventory (Krowns / Influence)'))


def money(ss):
    out = {k: 0 for k in MONEY}
    for e in global_inventory(ss)['content'] or []:
        if e is not None:
            k = ss.obj(e['k'])['kind']
            if k in out:
                out[k] += e['count']
    return out


def set_money(ss, gd, kind, n):
    if kind not in MONEY:
        raise Refuse(tr('only Krowns or Influence'))
    if not 0 <= n <= MAX_MONEY:
        raise Refuse(tr('%s must be 0-%d', kind, MAX_MONEY))
    _set_global(ss, gd, kind, n)
    ss.note('%s %d' % (kind, n))


# Happiness and Valour are stacks of the global inventory too (hidden items Happiness and ActionPoint).
# - Happiness: the number the game shows = the stack + HappyMin of the campfire's tier (-5, -7, -10), up to HappyMax
#   (st.player.Simulation.getHappiness / addHappy). Simulation.happyLevel (saved) = 0, 1 from HappyBonus, 2 at HappyMax
#   (syncHappyLevel); the game works it out again only when Happiness changes, so it is set here too.
# - Valour: the stack itself. The game cuts what is above its maximum at the next Rest (checkActionPoints), so the
#   editor stops there too (max_valour).


def _constant(gd, cid):
    r = next((r for r in gd.lines('constant') if r['id'] == cid), {})
    return [v['value'] for v in r['values']] if 'values' in r else r.get('value')


def _global_count(ss, kind):
    return sum(e['count'] for e in global_inventory(ss)['content'] or [] if e is not None and ss.obj(e['k'])['kind'] == kind)


def happy_limits(ss, gd):
    """(lowest, highest) Happiness the game can show with this camp."""
    lows = _constant(gd, 'HappyMin')
    tier = _camp_tier(ss, gd)
    return int(lows[min(tier, len(lows)) - 1]), int(_constant(gd, 'HappyMax'))


def max_valour(ss, gd):
    """The highest Valour of this troop now (st.player.GlobalInventory.getMaxActionPoints): ActionPointBaseMax, the bonuses
    ActionPoint of st.player.Progress.iterGlobalBonus that the game data has (Happiness level, food and other bonuses
    of the last Rest, Tent of the camp, entries learnt in the Compendium: Progress.learntMeta) and the trait LeaderSoul of each companion.
    Not counted: the war effort of the Military Academy (-1)."""
    bonuses, items = {b['id']: b for b in gd.lines('bonus')}, []

    def of(props):
        return [b for b in (props or {}).get('bonuses') or [] if isinstance(b, dict) and not b.get('quality')]

    def item(o):
        items.extend(of((gd.items.get(o['kind']) or {}).get('props')) if o is not None else ())
    systems = {o.cls: o for o in map(ss.obj, ss.g.root['systems'] or []) if o is not None}
    simu, camp = systems.get('st.player.Simulation'), systems.get('st.player.Camp')
    if simu is not None:
        tier = _camp_tier(ss, gd)
        items += of((bonuses.get('HappyBonusesT%d' % tier) or {}).get('props'))[:simu.get('happyLevel') or 0]
        for b in (simu.get('foodBonuses') or []) + (simu.get('dailyBonuses') or []):
            items += [{'bonus': b['kind'], 'value': b['value']}] + of((bonuses.get(b['kind']) or {}).get('props'))
    prog = systems.get('st.player.Progress')
    for k in (prog.get('learntMeta') or []) if prog is not None else ():
        items += of((gd.items.get(k) or {}).get('props'))
    for e in (camp.get('entries') or []) if camp is not None else ():
        if e['content'] and e['content'][0] == 'Tool':
            item(ss.obj(e['content'][1][0]))
    leader = ((gd.traits.get('LeaderSoul') or {}).get('props') or {}).get('value') or 0
    leaders = sum(any(t['kind'] == 'LeaderSoul' for t in map(ss.obj, u.get('traits') or []) if t is not None)
                  for p in ss.players() for u in map(ss.obj, p.get('allUnits') or []) if u is not None)
    return max(0, int(_constant(gd, 'ActionPointBaseMax') + leader * leaders
                      + sum(b.get('value') or 0 for b in items if b.get('bonus') == 'ActionPoint')))


def _camp_tier(ss, gd):
    return max([((gd.items.get(o['kind']) or {}).get('tool') or {}).get('tier') or 1 for o in ss.objs.values()
                if o.cls == 'st.item.Tool' and str(o['kind']).startswith('Firecamp')] or [1])


def morale(ss, gd):
    lo, hi = happy_limits(ss, gd)
    return {'Happiness': {'value': _global_count(ss, 'Happiness') + lo, 'min': lo, 'max': hi},
            'ActionPoint': {'value': _global_count(ss, 'ActionPoint'), 'min': 0, 'max': max_valour(ss, gd)}}


def set_morale(ss, gd, kind, n):
    if kind not in ('Happiness', 'ActionPoint'):
        raise Refuse(tr('only Happiness or Valour'))
    m = morale(ss, gd)[kind]
    if not m['min'] <= n <= m['max']:
        raise Refuse(tr('%s must be from %d to %d', gd.name('item', kind), m['min'], m['max']))
    _set_global(ss, gd, kind, n - m['min'])
    if kind == 'Happiness':
        level = (n >= _constant(gd, 'HappyBonus')) + (n >= m['max'])
        for s in ss.g.root['systems'] or []:
            s = ss.obj(s)
            if s is not None and s.cls == 'st.player.Simulation' and s.get('happyLevel') not in (None, level):
                ss.set(s, 'happyLevel', level)
    ss.note('%s %d' % (kind, n))


def _set_global(ss, gd, kind, n):
    inv = global_inventory(ss)
    lst = inv['content']
    if lst is None:
        lst = []
        ss.set(inv, 'content', lst)
    ss.touch(inv, 'content')
    idx = [i for i, e in enumerate(lst) if e is not None and ss.obj(e['k'])['kind'] == kind]
    if idx:
        first = idx[0]
        for i in idx[1:]:  # one stack only
            ss.drop(ss.obj(lst[i]['k']).uid)
            lst[i] = None
        if n:
            lst[first] = dict(lst[first], count=n, chk=chk(n))
        else:
            ss.drop(ss.obj(lst[first]['k']).uid)
            lst[first] = None
        while lst and lst[-1] is None:
            lst.pop()
    elif n:
        e = {'chk': chk(n), 'count': n, 'k': new_item(ss, gd, kind)}
        free = next((i for i, x in enumerate(lst) if x is None), None)
        if free is None:
            lst.append(e)
        else:
            lst[free] = e


def set_quality(ss, index, q):
    if not 0 <= q <= 3:
        raise Refuse(tr('quality must be 0-3 stars'))
    lst, e, it = _entry(ss, index)
    if 'quality' not in it.f:
        raise Refuse(tr('this item has no quality'))
    ss.set(it, 'quality', q)
    ss.note(tr('%s: quality %d', it['kind'], q))


def set_item_level(ss, index, lv):
    if not 1 <= lv <= 16:
        raise Refuse(tr('item level must be 1-16'))
    lst, e, it = _entry(ss, index)
    if 'level' not in it.f:
        raise Refuse(tr('this item has no level'))
    ss.set(it, 'level', lv)
    ss.note(tr('%s: level %d', it['kind'], lv))


def set_count(ss, index, n):
    lst, e, it = _entry(ss, index)
    top = MAX_COUNT if stackable(it.cls) else MAX_GEAR_COUNT
    if not 1 <= n <= top:
        raise Refuse(tr('quantity must be 1-%d', top))
    lst[index] = dict(e, count=n, chk=chk(n))
    ss.note('%s: x%d' % (it['kind'], n))


# Stolen items: st.Item.flags bit 0 (st.Item.get_stolen / set_stolen). The game launders them with the Thief's camp job
# (world.camp.CampFire, after a rest: set_stolen(false) on stolen items of the party chest, plus Thief trait XP); the
# whole stack is one item, so it is laundered at once. A laundered stack stays apart from a clean one of the same kind.
STOLEN = 1


def is_stolen(it):
    return 'flags' in it.f and bool((it['flags'] or 0) & STOLEN)


def launder(ss, index):
    lst, e, it = _entry(ss, index)
    if not is_stolen(it):
        raise Refuse(tr('this item is not stolen'))
    ss.set(it, 'flags', it['flags'] & ~STOLEN)
    ss.note(tr('%s laundered', it['kind']))


# Damaged gear: st.item.Armor.damages (armours, helmets and shields) = armour points lost, taken off the item's Armour;
# 0 = as new. The game repairs it with Raw Material (st.item.Armor.apply); weapons do not wear out.
def damage(it):
    return max(0, it['damages'] or 0) if 'damages' in it.f else 0


def repair(ss, index):
    lst, e, it = _entry(ss, index)
    if not damage(it):
        raise Refuse(tr('this item is not damaged'))
    ss.set(it, 'damages', 0)
    ss.note(tr('%s repaired', it['kind']))


def remove(ss, index):
    lst, e, it = _entry(ss, index)
    lst[index] = None  # the chest keeps empty cells as null (grid positions)
    while lst and lst[-1] is None:
        lst.pop()
    ss.drop(it.uid)
    ss.note(tr('%s removed', it['kind']))


def _clone(ss, o, top):
    """Copy of an item with new uids; objects whose body is inside the item (layers, pattern) are copied too."""
    def val(v):
        # (b None: a layer put on by this editor, not in the file yet)
        if isinstance(v, hxs.Obj) and (v.b is None or top.b <= v.b and v.e <= top.e):
            return _clone(ss, v, top)
        if isinstance(v, list):
            return [val(x) for x in v]
        if isinstance(v, tuple):
            return tuple(val(x) for x in v)
        if isinstance(v, dict):
            return {k: val(x) for k, x in v.items()}
        if isinstance(v, hxs.Obj):
            return hxs.Ref(v.uid)
        return v
    return ss.new(o.cls, {k: val(x.v) for k, x in o.f.items()})


def duplicate(ss, gd, index):
    lst, e, it = _entry(ss, index)
    if it.b is None:
        raise Refuse(tr('save first, then duplicate this new item'))
    cp = _clone(ss, it, it)
    _put(ss, gd, lst, dict(e, k=cp))
    ss.note(tr('%s duplicated', it['kind']))



def not_for_chest(gd, kind):
    """Why an item is not offered for the chest, or None.
    Left out: resources and counters with no item type (Krowns, Influence, Valour...), items the game hides
    (props.hidden: keys, runes), boat and estate unlocks (UniqueItem: commands, resolutions), research entries,
    corpses (they point to a dead unit: a new one shows "[NAME]"), entries with a placeholder name or no icon."""
    it = gd.items.get(kind)
    if it is None:
        return 'not in the game data'
    nm = gd.text('item', kind)
    if not nm or '::' in nm or re.search(r'\?\s*\?|\[|\]|NAME|TODO', nm):
        return 'no real name in the game data'
    chain = gd.item_chain(kind)
    if not chain:
        return 'a resource or counter, not an item'
    if (it.get('props') or {}).get('hidden'):
        return 'hidden by the game'
    if 'UniqueItem' in chain or chain[0] in ('Corpse', 'A2Research'):
        return 'not a chest item (unlock, research or corpse)'
    if not it.get('icon'):
        return 'no icon in the game data'
    return None


def add(ss, gd, kind, quality=0, level=1, count=1):
    why = not_for_chest(gd, kind)
    if why:
        raise Refuse('%s: %s' % (gd.name('item', kind), why))
    cls = item_class(gd, kind)
    lst = _content(ss)
    if stackable(cls):
        count = max(1, min(MAX_COUNT, count))
        for i, e in enumerate(lst):
            if e is None:
                continue
            it = ss.obj(e['k'])
            if it.cls == 'st.Item' and it['kind'] == kind and it['flags'] == 0:
                n = min(MAX_COUNT, e['count'] + count)
                lst[i] = dict(e, count=n, chk=chk(n))
                ss.note('%s: x%d' % (kind, n))
                return
        _put(ss, gd, lst, {'chk': chk(count), 'count': count, 'k': new_item(ss, gd, kind)})
        ss.note(tr('%s x%d added', kind, count))
        return
    for _ in range(max(1, min(50, count))):
        _put(ss, gd, lst, {'chk': 0, 'count': 1, 'k': new_item(ss, gd, kind, quality, level)})
    ss.note(tr('%s added', kind))


def replace_kind(ss, gd, index, kind):
    """Same item class: only the kind changes (quality, level and layers stay). Other class: a new item in place."""
    why = not_for_chest(gd, kind)
    if why:
        raise Refuse('%s: %s' % (gd.name('item', kind), why))
    lst, e, it = _entry(ss, index)
    cls = item_class(gd, kind)
    old = it['kind']
    if cls == it.cls:
        ss.set(it, 'kind', kind)
        if 'slots' in it.f and it['slots']:
            for s in it['slots']:  # layers of the old armour do not go to another one
                ss.drop(ss.obj(s).uid)
            ss.set(it, 'slots', [])
    else:
        q = it.f['quality'].v if 'quality' in it.f else 0
        lv = it.f['level'].v if 'level' in it.f else 1
        # the whole stack is replaced (a stack of gear keeps its size too)
        n = e['count'] if stackable(cls) == stackable(it.cls) else 1
        new = new_item(ss, gd, kind, q, lv)
        lst[index] = {'chk': chk(n) if stackable(cls) or n > 1 else 0, 'count': n, 'k': new}
        ss.drop(it.uid)
    if gd.item_size(kind) != gd.item_size(old):  # another size: it may not fit where the old one was
        ent, lst[index] = lst[index], None
        _put(ss, gd, lst, ent)
    ss.note(tr('%s replaced by %s', old, kind))


# ---------- Oils and armour layers
# Layers: st.item.Armor.slots, a list of ArmorLayer items (st.Item). The game's own limits (Armor.hx 91-117): shields take
# none; one place per star, plus one with the flag ArmorBonusSlot (Champion Craftsmen), 3 at most; an armour carrying a
# pattern counts the pattern's stars, level and flags; the armour needs level 3 / 6 / 9 for a common / unusual / rare layer.
# The game puts layers only on the body armour, not on helmets.
# Oils: st.item.Weapon.oils, a list of {id: oil item, duration}. One oil, two with the SecondaryOil bonus (path Mysteries
# and Wisdom); never the same twice. Duration Battle = put on by a skill for one battle: not touched here.
ARMOR_BONUS_SLOT = 2    # st.ItemFlag: Stolen, ArmorBonusSlot, WeaponBonusStat, ArmorBonusStat, Locked
MAX_LAYERS = 3
MAX_OILS = 2


def layer_places(ss, gd, it):
    """How many layers this item can carry, or None when it is not an armour."""
    if it.cls != 'st.item.Armor' or 'slots' not in it.f or 'Shield' in gd.item_chain(it['kind']):
        return None
    q = ss.obj(it.get('pattern')) or it
    return min(MAX_LAYERS, (q['quality'] or 0) + (1 if (q['flags'] or 0) & ARMOR_BONUS_SLOT else 0))


def layer_level(gd, kind):
    """Armour level a layer needs."""
    r, need = gd.items[kind].get('rarity'), _constant(gd, 'ArmorLayerRequireLevel')
    return int(need[r]) if r is not None and r < len(need) else 0


def layers(gd):
    return [k for k in gd.items if gd.item_chain(k)[:1] == ['ArmorLayer'] and not not_for_chest(gd, k)]


def oils(gd):
    """The oils that do something on a weapon (Rat Bait has the type Oil but no effect there)."""
    return [k for k in gd.items if gd.item_chain(k)[:1] == ['Oil'] and not not_for_chest(gd, k)
            and ((gd.items[k].get('props') or {}).get('passiveSkill') or gd.items[k].get('baseBonus'))]


def _oils_of(it):
    return [o for o in (it['oils'] or []) if o['duration'] != 'Battle'] if 'oils' in it.f else []


def to_chest(ss, gd, it, count=1):
    """An item taken off another goes to the chest: `it` itself joins a stack of its kind or gets a cell of its own."""
    lst = _content(ss)
    for i, e in enumerate(lst):
        o = ss.obj(e['k']) if e is not None else None
        if o is not None and o.cls == it.cls == 'st.Item' and o['kind'] == it['kind'] and o['flags'] == it['flags'] \
                and e['count'] + count <= MAX_COUNT:
            n = e['count'] + count
            lst[i] = dict(e, count=n, chk=chk(n))
            ss.drop(it.uid)
            return
    _put(ss, gd, lst, {'chk': chk(count), 'count': count, 'k': it})


def add_layer(ss, gd, index, kind):
    lst, e, it = _entry(ss, index)
    top = layer_places(ss, gd, it)
    if top is None:
        raise Refuse(tr('only armours take layers'))
    if kind not in layers(gd):
        raise Refuse(tr('%s is not an armour layer', gd.name('item', kind)))
    if len(it['slots'] or []) >= top:
        raise Refuse(tr('no free place for a layer: this armour has %d (one for each star, 3 at most)', top))
    need = layer_level(gd, kind)
    if (ss.obj(it.get('pattern')) or it)['level'] < need:
        raise Refuse(tr('%s needs an armour of level %d', gd.name('item', kind), need))
    ss.set(it, 'slots', list(it['slots'] or []) + [new_item(ss, gd, kind)])
    ss.note(tr('%s: layer +%s', it['kind'], kind))


def remove_layer(ss, gd, index, n, keep):
    """The n-th layer comes off: to the party chest (one for each armour of the stack), or destroyed."""
    lst, e, it = _entry(ss, index)
    have = list(it['slots'] or []) if 'slots' in it.f else []
    if not 0 <= n < len(have):
        raise Refuse(tr('item not found'))
    layer = ss.obj(have.pop(n))
    ss.set(it, 'slots', have)
    if keep:
        to_chest(ss, gd, layer, e['count'])
    else:
        ss.drop(layer.uid)
    ss.note(tr('%s: layer -%s', it['kind'], layer['kind']))


def add_oil(ss, gd, index, kind):
    lst, e, it = _entry(ss, index)
    if it.cls != 'st.item.Weapon' or 'oils' not in it.f:
        raise Refuse(tr('only weapons take oils'))
    if kind not in oils(gd):
        raise Refuse(tr('%s is not a weapon oil', gd.name('item', kind)))
    have = _oils_of(it)
    if any(o['id'] == kind for o in have):
        raise Refuse(tr('this weapon already has %s', gd.name('item', kind)))
    if len(have) >= MAX_OILS:
        raise Refuse(tr('a weapon takes two oils at most'))
    ss.g.h.add_enum('st.item.OilDuration', ['Persistent', 'Battle'])   # a save that never had an oil has no such list
    ss.set(it, 'oils', list(it['oils'] or []) + [{'duration': 'Persistent', 'id': kind}])
    ss.note(tr('%s: oil +%s', it['kind'], kind))


def remove_oil(ss, gd, index, kind, keep):
    lst, e, it = _entry(ss, index)
    if not any(o['id'] == kind for o in _oils_of(it)):
        raise Refuse(tr('item not found'))
    ss.set(it, 'oils', [o for o in it['oils'] if o['id'] != kind or o['duration'] == 'Battle'])
    if keep:
        if kind not in gd.items:
            raise Refuse(tr('%s is not a weapon oil', gd.name('item', kind)))
        to_chest(ss, gd, new_item(ss, gd, kind), e['count'])
    ss.note(tr('%s: oil -%s', it['kind'], kind))


# Seal of a helmet: st.item.Helmet.sealSrc = the id of the helmet the seal came from. One at most; its skill or passive
# takes the place of the helmet's own (Helmet.getSkill), so the game refuses a seal that gives what the helmet already
# has (canAddSeal). A helmet carrying a pattern takes one like any other. Taken off, it is a Seal item again.
def seal_skill(gd, src):
    p = (gd.items.get(src) or {}).get('props') or {}
    return p.get('skill') or p.get('passiveSkill')


def add_seal(ss, gd, index, src):
    lst, e, it = _entry(ss, index)
    if it.cls != 'st.item.Helmet' or 'sealSrc' not in it.f:
        raise Refuse(tr('only helmets take a seal'))
    if src not in seal_sources(gd):
        raise Refuse(tr('%s has no skill or passive for a seal', gd.name('item', src)))
    if it['sealSrc']:
        raise Refuse(tr('this helmet already has a seal: remove it first'))
    if seal_skill(gd, src) == seal_skill(gd, it['kind']):
        raise Refuse(tr('this helmet already gives %s', gd.name('skill', seal_skill(gd, src))))
    ss.set(it, 'sealSrc', src)
    ss.note(tr('%s: seal +%s', it['kind'], src))


def remove_seal(ss, gd, index, keep):
    lst, e, it = _entry(ss, index)
    src = it.get('sealSrc')
    if not src:
        raise Refuse(tr('item not found'))
    ss.set(it, 'sealSrc', None)
    if keep:
        _ensure_class(ss, 'st.item.Seal')
        seal = new_item(ss, gd, 'Seal')
        seal.f['helmetSrc'] = hxs.Value(src, None, None)
        to_chest(ss, gd, seal, e['count'])
    ss.note(tr('%s: seal -%s', it['kind'], src))


def describe(ss, gd, e):
    """Plain data of one entry for the interface."""
    it = ss.obj(e['k'])
    kind = it['kind']
    d = gd.items.get(kind) or {}
    w, h = gd.item_size(kind) if d else (1, 1)
    out = {'uid': it.uid, 'cls': it.cls, 'kind': kind, 'name': gd.name('item', kind) if d else kind,
           'count': e['count'], 'stack': stackable(it.cls), 'w': w, 'h': h, 'rarity': d.get('rarity', 0),
           'category': gamedata.item_category(gd.item_chain(kind)) if d else 'Misc', 'known': bool(d),
           'group': gamedata.item_group(gd.item_chain(kind)) if d else 'Misc',
           'icon': (d.get('icon') or {}).get('file') and kind}
    out['stolen'] = is_stolen(it)
    out['damage'] = damage(it)
    for f in ('quality', 'level'):
        if f in it.f:
            out[f] = it.f[f].v
    src = it.get('itemSrc') if it.cls == 'st.item.Pattern' else it.get('helmetSrc') if it.cls == 'st.item.Seal' else None
    if src is not None:
        sd = gd.items.get(src) or {}
        out['src'] = src
        out['src_name'] = gd.name('item', src) if sd else src
        out['name'] = '%s: %s' % (tr('Pattern') if it.cls == 'st.item.Pattern' else tr('Seal'), out['src_name'])
        out['rarity'] = sd.get('rarity', out['rarity'])
    if it.get('sealSrc'):
        out['seal'] = gd.name('item', it['sealSrc'])
    pat = ss.obj(it.f['pattern'].v) if 'pattern' in it.f else None
    if pat is not None:
        out['pattern'] = {k: v.v for k, v in pat.f.items() if isinstance(v.v, (str, int, float))}
    if 'slots' in it.f and it.f['slots'].v:
        out['layers'] = [ss.obj(s)['kind'] for s in it.f['slots'].v]
    thing = lambda k: {'kind': k, 'name': gd.name('item', k) if k in gd.items else k}
    if d and layer_places(ss, gd, it) is not None:
        out['layer_list'] = [thing(k) for k in out.get('layers') or ()]
        out['layer_places'] = layer_places(ss, gd, it)
        out['layer_level'] = (ss.obj(it.get('pattern')) or it)['level']
    if it.cls == 'st.item.Helmet' and 'sealSrc' in it.f:
        out['seal_list'] = [thing(it['sealSrc'])] if it['sealSrc'] else []
        out['seal_places'] = 1
    if 'oils' in it.f:
        out['oil_list'] = [thing(o['id']) for o in _oils_of(it)]
        out['oil_places'] = MAX_OILS
    # made by a mod, itself or what it carries (source of a Pattern / Seal, its seal, pattern or layers)
    out['modded'] = bool({kind, src, it.get('sealSrc'), (out.get('pattern') or {}).get('itemSrc')} & gd.modded('item')
                         or set(out.get('layers') or ()) & gd.modded('item'))
    return out


# ---------- Colours
# Two systems in the game:
# - Tint (st.item.Armor.color / colorBottom): an RGB colour multiplied on the cloth parts of an armour whose item has
#   the HasColor flag (props.flags bit 0; ent.UnitView.getItemMatColor). colorBottom is used for the lower parts
#   ("Bottom" / "Btm" materials) when it is >= 0, else color. The game sets it at item creation and in the new game
#   Customize screen, which offers CLOTH_COLORS = the opaque pixels of row 0 of chars/unitColors.png.
# - Dye (st.item.Quality.colorIndex): index in the item's props.colorSwap (another texture and icon), -1 = the
#   item's own look (Quality.getIcon / getTexture). The Dye window offers the entries with craft = true, those of a
#   DLC (constants) only when it is owned, and costs a Dye.
CLOTH_PNG = 'chars/unitColors.png'
DYE_NAMES = {'ItemColorBlue': N('Blue'), 'ItemColorRedBlue': N('Red and Blue'), 'ItemColorGreen': N('Green'),
             'ItemColorBlackGold': N('Black and Gold'), 'ItemColorAldHertogg': N('Ald Hertogg (Horse)'),
             'ItemColorAubietta': N('Aubietta (Apple)'), 'ItemColorDuffbrega': N('Duffbrega (Lavender)'),
             'ItemColorVassig': N('Vassig (Wine)'), 'ItemColorAldGusem': N('Ald Gusem (Lily)'),
             'ItemColorKomicker': N('Komicker (Poppy)')}
# faction dyes: the game gives the colours no name (the Dye window shows only icons), so these take the name the game
# gives the faction (groupType), in the game's language (Companions = Brotherhood, texture ...SkinCompagnons...)
DYE_FACTIONS = {'ItemColorCompanions': 'Companions', 'ItemColorGuard': 'TheGuard', 'ItemColorInquisition': 'InquisitionArmy',
                'ItemColorBandit': 'Bandits', 'ItemColorAlazar': 'AlazarSoldiers'}


def dye_name(gd, cid, n):
    if cid in DYE_FACTIONS:
        t = gd.text('groupType', DYE_FACTIONS[cid])
        if t:
            return t
    if cid in DYE_NAMES:
        return tr(DYE_NAMES[cid])
    return cid or tr('Variant %s', n + 1)


def cloth_colors(gd):
    """The game's cloth colours (0xRRGGBB), in its order."""
    c = getattr(gd, '_cloth_colors', None)
    if c is None:
        import io
        from PIL import Image
        c = []
        try:
            im = Image.open(io.BytesIO(gd._asset(CLOTH_PNG))).convert('RGBA')
            for x in range(im.width):
                r, g, b, a = im.getpixel((x, 0))
                v = (r << 16) | (g << 8) | b
                if a and v not in c:
                    c.append(v)
        except Exception:
            pass
        gd._cloth_colors = c
    return c


def colours(ss, gd, index):
    """What colour edits fit this item: {'tint': {...}|None, 'dye': {...}|None}."""
    lst, e, it = _entry(ss, index)
    d = gd.items.get(it['kind']) or {}
    p = d.get('props') or {}
    tint = dye = None
    if 'color' in it.f and (p.get('flags') or 0) & 1:
        cb = it.get('colorBottom')
        tint = {'color': (it.get('color') or 0) & 0xFFFFFF, 'bottom': cb & 0xFFFFFF if cb is not None and cb >= 0 else None,
                'palette': cloth_colors(gd)}
    # variants that all look like the item itself are no dyes: the mod's gen_bugfixes gives them to the sources of Patterns
    if 'colorIndex' in it.f and any(c.get('icon') != d.get('icon') for c in p.get('colorSwap') or []):
        opts = []
        for n, c in enumerate(p['colorSwap']):
            if c.get('icon') == d.get('icon') and not c.get('craft'):
                continue
            cid = c.get('color')
            const = next((r for r in gd.lines('constant') if r['id'] == cid), {}) if cid else {}
            opts.append({'n': n, 'name': dye_name(gd, cid, n), 'craft': bool(c.get('craft')),
                         'dlc': bool((const.get('props') or {}).get('constants')), 'icon': c.get('icon')})
        dye = {'index': it.get('colorIndex', -1), 'options': opts, 'icon': d.get('icon')}
    return {'tint': tint, 'dye': dye}


def set_tint(ss, gd, index, part, rgb):
    """part 'top' or 'bottom'; rgb 0xRRGGBB, or -1 for the bottom = same as the top."""
    lst, e, it = _entry(ss, index)
    if 'color' not in it.f or not ((gd.items.get(it['kind']) or {}).get('props') or {}).get('flags', 0) & 1:
        raise Refuse(tr('this item has no cloth colour'))
    rgb = int(rgb)
    if part == 'top':
        if not 0 <= rgb <= 0xFFFFFF:
            raise Refuse(tr('colour out of range'))
        ss.set(it, 'color', rgb)
    elif part == 'bottom':
        if not -1 <= rgb <= 0xFFFFFF:
            raise Refuse(tr('colour out of range'))
        if 'colorBottom' not in it.f:
            raise Refuse(tr('this item has no lower colour'))
        ss.set(it, 'colorBottom', rgb)
    else:
        raise Refuse(tr('unknown part %s', part))
    ss.note(tr('%s: %s colour %s', it['kind'], part, tr('same as top') if rgb < 0 else '#%06X' % rgb))


def set_dye(ss, gd, index, n):
    lst, e, it = _entry(ss, index)
    cs = ((gd.items.get(it['kind']) or {}).get('props') or {}).get('colorSwap') or []
    if 'colorIndex' not in it.f or not cs:
        raise Refuse(tr('this item has no dye variants'))
    n = int(n)
    if not -1 <= n < len(cs):
        raise Refuse(tr('no such variant'))
    ss.set(it, 'colorIndex', n)
    ss.note(tr('%s: dye %s', it['kind'], tr('none') if n < 0 else tr(DYE_NAMES.get(cs[n].get('color'), str(n)))))


# ---------- Seals and Patterns
# The game makes them with st.item.Pattern.make(itemSrc, level, quality, flags) (Quality.hx 289-293) and
# st.item.Seal.make(helmetSrc) (Helmet.hx 71-72): item kind "Pattern" / "Seal", the source is the item id (String).
# Pattern schema = st.item.Quality fields + itemSrc; Seal schema = st.Item fields + helmetSrc (getSerializeSchema).
# A save that never held one has no schema for the class: it is added to the header (hxs.Header.add_class).
QUALITY_FIELDS = ['persist', 'kind', 'flags', 'quality', 'level', 'colorIndex', 'pattern']


def _ensure_class(ss, cls):
    h = ss.g.h
    if cls in h.schemas:
        return
    if cls == 'st.item.Pattern':
        base = next((h.schemas[c]['fields'] for c in GEAR_CLASSES if c in h.schemas), None)
        if base is None or [n for n, t in base[:7]] != QUALITY_FIELDS:
            raise Refuse(tr('this save has no weapon, armour or helmet to copy the item fields from'))
        fields = base[:7] + [('itemSrc', ('String',))]
    elif cls == 'st.item.Seal':
        base = h.schemas.get('st.Item')
        if base is None:
            raise Refuse(tr('this save has no item schema'))
        fields = list(base['fields']) + [('helmetSrc', ('String',))]
    else:
        raise Refuse(tr('unknown class %s', cls))
    h.add_class(cls, fields, final=False)


def pattern_sources(gd):
    """The items a pattern can come from: the game's test (Quality.hx 298, used by the Tinkerer's Dismantle) is
    "type is a kind of Armor or of Helmet" (a subtype, not the base type itself). Weapons never give one."""
    out = []
    for k in gd.items:
        chain = gd.item_chain(k)
        if chain and chain[0] not in ('Armor', 'Helmet') and ('Armor' in chain or 'Helmet' in chain) \
                and item_class(gd, k) in GEAR_CLASSES and not not_for_chest(gd, k):
            out.append(k)
    return out


def seal_sources(gd):
    """Helmets whose seal gives something: a skill or a passive (st.item.Seal.getSkill reads props.skill and
    props.passiveSkill of the source helmet)."""
    return [k for k in gd.items if item_class(gd, k) == 'st.item.Helmet' and not not_for_chest(gd, k)
            and ((gd.items[k].get('props') or {}).get('skill') or (gd.items[k].get('props') or {}).get('passiveSkill'))]


def create_pattern(ss, gd, src, quality=0, level=1):
    if src not in pattern_sources(gd):
        raise Refuse(tr('%s cannot give a pattern', gd.name('item', src)))
    _ensure_class(ss, 'st.item.Pattern')
    it = new_item(ss, gd, 'Pattern', quality, level)
    it.f['itemSrc'] = hxs.Value(src, None, None)
    _put(ss, gd, _content(ss), {'chk': chk(1), 'count': 1, 'k': it})
    ss.note(tr('Pattern of %s added', src))


def create_seal(ss, gd, src):
    if src not in seal_sources(gd):
        raise Refuse(tr('%s has no skill or passive for a seal', gd.name('item', src)))
    _ensure_class(ss, 'st.item.Seal')
    it = new_item(ss, gd, 'Seal')
    it.f['helmetSrc'] = hxs.Value(src, None, None)
    _put(ss, gd, _content(ss), {'chk': chk(1), 'count': 1, 'k': it})
    ss.note(tr('Seal of %s added', src))


# ---------- order of the chest
SORTS = ('type', 'prix', 'poids', 'raret')   # the game's four, by the ids of their texts (tips/inventory_sort)


def _width(ss):
    return inventory(ss).get('width') or 6


def _place(lst, p, entry):
    while len(lst) <= p:
        lst.append(None)
    lst[p] = entry


def _trim(lst):
    while lst and lst[-1] is None:
        lst.pop()


def move(ss, gd, index, to):
    """Put an item at another cell (its top left corner). What it lands on takes the place it left when that is one
    item and it fits there; else it goes to the first free place."""
    lst, e, it = _entry(ss, index)
    width, (w, h) = _width(ss), gd.item_size(it['kind'])
    if to < 0:
        raise Refuse(tr('item not found'))
    to -= max(0, to % width + w - width)    # not past the right edge
    if to == index:
        return
    cells = lambda p, size: {p + y * width + x for y in range(size[1]) for x in range(size[0])}
    size = lambda x: gd.item_size(ss.obj(x['k'])['kind'])
    goal = cells(to, (w, h))
    lst[index] = None
    hit = [i for i, x in enumerate(lst) if x is not None and cells(i, size(x)) & goal]
    out = [lst[i] for i in hit]
    for i in hit:
        lst[i] = None
    _place(lst, to, e)
    if len(out) == 1:
        back, s = cells(index, size(out[0])), size(out[0])
        if index % width + s[0] <= width and not back & _covered(ss, gd, lst, width):
            _place(lst, index, out.pop())
    for x in out:
        _put(ss, gd, lst, x)
    _trim(lst)
    ss.note(tr('Items put in a new order'))


def sell_price(ss, gd, it):
    """What a merchant pays, without what changes with the place and the troop (local market, camp and knowledge
    bonuses): st.Item.getSellPrice, st.item.Quality.getBasePrice. None = cannot be sold."""
    row, chain = gd.items.get(it['kind']) or {}, gd.item_chain(it['kind'])
    base = row.get('price')
    if base is None:
        return None
    c = {x['id']: x.get('value') for x in gd.lines('constant') if x['id'].startswith('Item')}

    def quality(o, price):
        price *= (1, c['ItemQualityPrice1'], c['ItemQualityPrice2'], c['ItemQualityPrice3'])[o.get('quality') or 0]
        if 'Food' in gd.item_chain(o['kind']):
            return math.floor(price + .5)
        lv, mid = o.get('level') or 1, c['ItemLevelPriceBaseLevel']
        f = 1 - (mid - lv) * c['ItemLevelPriceLowCoef'] if lv < mid else \
            1 + ((lv - mid) / 10) ** c['ItemLevelPriceHighCoef'] * c['ItemLevelPriceHighMul']
        n = math.floor(price * f / 10 + .5) * 10
        pat = ss.obj(o.get('pattern'))
        src = (gd.items.get(pat['itemSrc'] if 'itemSrc' in pat.f else pat['kind']) or {}).get('price') if pat is not None else None
        return n + (quality(pat, src) if src else 0)
    if 'quality' in it.f:
        base = quality(it, base)
    f = c['ItemPriceDefaultSellFactor']
    for t in reversed(chain):    # the nearest type that has a factor wins
        f = ((gd.item_types.get(t) or {}).get('props') or {}).get('sellPriceFactor', f)
    return min(math.floor(base * f + .5), max(1, int(base * c['ItemPriceMaximumSellFactor'])))


def sort(ss, gd, mode):
    """The game's sort (st.Inventory.sortBy): by id, then by the mode; the items are laid out again row by row, each
    one after the last (findPosInList), so a hole left by a big item is not filled."""
    if mode not in SORTS:
        raise Refuse(tr('unknown order: %s', mode))
    lst, width = _content(ss), _width(ss)
    kind = lambda e: ss.obj(e['k'])['kind']
    row = lambda e: gd.items.get(kind(e)) or {}
    items = sorted((e for e in lst if e is not None), key=kind)
    if mode == 'type':
        groups, rest = {}, []
        for e in items:
            chain = gd.item_chain(kind(e))
            groups.setdefault(chain[1] if len(chain) > 1 else chain[0], []).append(e) if chain else rest.append(e)
        items = [e for g in groups.values() for e in sorted(g, key=lambda e: row(e)['type'])] + rest
    else:
        value = {'prix': lambda e: -1 if (p := sell_price(ss, gd, ss.obj(e['k']))) is None else p,
                 'poids': lambda e: (row(e).get('weight') or 0) * e['count'],
                 'raret': lambda e: row(e).get('rarity') or 0}[mode]
        items.sort(key=lambda e: -value(e))
    new, used, p = [], set(), 0
    for e in items:
        w, h = gd.item_size(kind(e))
        while p % width + w > width or any(p + y * width + x in used for y in range(h) for x in range(w)):
            p += 1
        used |= {p + y * width + x for y in range(h) for x in range(w)}
        _place(new, p, e)
    if new != list(lst):
        lst[:] = new
    ss.note(tr('Items sorted by %s', gd.ui('tips/inventory_sort', mode, mode)))
