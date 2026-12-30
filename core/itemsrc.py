"""Where items come from: crafted only, or tied to the story. Used by the filters of the item picker.

Random goods and loot (game code f30098, ElementInventory.hx:544): the loot table asks for an item type and the game
picks among the items of that type (or a child type) without props.disableLoot and of rarity 0 to 2. So a Legendary
item, or one with disableLoot, only comes from a place that names it. For gear the roll starts at rarity 1 (Common gear
needs a reference level of 0, which no loot table reaches)."""
import re

import mapitems
from i18n import N

UNFINISHED = {
    'LayerLegendaryGuardMovementConst': N('Unfinished item: it is in the game data, but nothing in the game gives it. The developers never '
                                          'translated it, so it has a French name and no description. It belongs to the Knights of '
                                          'Fardensa DLC and has not been tested in the game.'),
}
EXACT = 1  # loot content flag exactType


def _ids(o, keys, out):
    """Item ids written under one of these keys, at any depth."""
    if isinstance(o, dict):
        for k, v in o.items():
            if k in keys and isinstance(v, str):
                out.add(v)
            else:
                _ids(v, keys, out)
    elif isinstance(o, list):
        for v in o:
            _ids(v, keys, out)


def _given(gd):
    """Items named by something other than a recipe: maps, loot tables, starts, rewards, estate, enemy gear."""
    out = set(mapitems.GIVES)
    # worn by a map npc: a defeated unit never drops gear with disableLoot (game code f6317, Debrief.hx:573), so an npc
    # only dressed in it (Padded Brigandine, the estate's executioner) does not hand it out
    out |= {k for k in mapitems.WORN if k in gd.items and not (gd.items[k].get('props') or {}).get('disableLoot')}
    for l in gd.sheets['loot'].get('lines', []):
        _ids(l.get('content'), ('item',), out)
    for l in gd.sheets['startChoice'].get('lines', []):
        _ids((l.get('props') or {}).get('items'), ('item',), out)
    for l in gd.sheets['bonus'].get('lines', []):
        _ids((l.get('props') or {}).get('items'), ('item',), out)
    for l in gd.sheets['battle'].get('lines', []):
        _ids((l.get('props') or {}).get('rewards'), ('item',), out)  # the Pit
    for l in gd.sheets['goal'].get('lines', []):
        _ids(l.get('reward'), ('item', 'kind'), out)
    for l in gd.sheets['fiefPlace'].get('lines', []):
        _ids(l.get('productions'), ('item',), out)
    for l in gd.sheets['unitClass'].get('lines', []):
        _ids(l.get('equipment'), ('weapon', 'leftHand', 'armor', 'helmet', 'item', 'accessory'), out)
    return out


def _types(gd, k):
    return set(gd.item_chain(k)) | {t.get('type') if isinstance(t, dict) else t
                                    for t in (gd.items[k].get('props') or {}).get('otherTypes') or []}


def build(gd):
    """{'crafted': made by a recipe, 'craft_only': made by a recipe and found nowhere else}"""
    crafted = {l['item'] for l in gd.sheets['craft'].get('lines', []) if l.get('item') in gd.items}
    anyt, exact = set(), set()
    for l in gd.sheets['loot'].get('lines', []):
        for c in l.get('content') or []:
            if c.get('type') and not c.get('item'):
                (exact if (c.get('flags') or 0) & EXACT else anyt).add(c['type'])
    given = _given(gd)

    def random(k):
        it = gd.items[k]
        low = 1 if 'Gear' in gd.item_chain(k) else 0
        return not (it.get('props') or {}).get('disableLoot') and low <= (it.get('rarity') or 0) < 3 \
            and (it.get('type') in exact or bool(_types(gd, k) & anyt))
    # BundleForge: blacksmith and alchemist sets, they teach plans and are not a product
    return {'crafted': crafted, 'craft_only': {k for k in crafted if k not in given and not random(k)
                                               and gd.items[k].get('type') != 'BundleForge'}}


def sources(gd):
    if getattr(gd, '_itemsrc', None) is None:
        gd._itemsrc = build(gd)
    return gd._itemsrc


def story(gd, k):
    """Hidden by Hide story and NPC items: rare goods kept out of random loot. Gear and crafted items are not story items."""
    it = gd.items[k]
    return bool((it.get('props') or {}).get('disableLoot')) and (it.get('rarity') or 0) >= 2 \
        and 'Gear' not in gd.item_chain(k) and k not in sources(gd)['crafted']


# Gear only npcs have (user 2026-12-26). What a defeated unit leaves (Debrief.genLoot): nothing when its class has the flag
# NoEquipDrop (bosses, champions), else one piece without disableLoot; its weapon always when the class has
# ForceDropWeapon, disableLoot or not (Maelstrom, Devotion).
CAN_RECRUIT, CANT_MAKE_PRISONER, NO_EQUIP_DROP, FORCE_DROP_WEAPON = 1 << 1, 1 << 2, 1 << 4, 1 << 7   # unitClass props.flags
SLOTS = ('weapon', 'leftHand', 'armor', 'helmet', 'item', 'accessory')
NOT_SOURCES = {'unitClass', 'item', 'itemType', 'skill', 'craft'}   # sheets that name an item without giving it


def _npc_only(gd):
    """Gear the player cannot get: no recipe, chest, shop, reward or start gives it, and no enemy leaves it."""
    named = set(mapitems.GIVES)
    for name, sheet in gd.sheets.items():
        if name not in NOT_SOURCES:
            for l in sheet.get('lines', []):
                _ids(l, ('item', 'kind', 'reward', 'weapon', 'armor'), named)
    for it in gd.items.values():            # what a fragment of a ruin, a manual... turns into
        _ids(it.get('props'), ('refItem',), named)
    worn, forced = {}, set()
    for c in gd.classes.values():
        f = (c.get('props') or {}).get('flags') or 0
        for e in c.get('equipment') or []:
            for slot in SLOTS:
                if isinstance(e.get(slot), str):
                    worn.setdefault(e[slot], []).append(f)
                    if slot == 'weapon' and f & FORCE_DROP_WEAPON:
                        forced.add(e[slot])
    out = set()
    for k, it in gd.items.items():
        chain = gd.item_chain(k)
        if not {'Weapon', 'Shield', 'Armor', 'Helmet', 'HorseArmor', 'WarHorseArmor'} & set(chain) or k in named or k in forced \
                or k in sources(gd)['crafted'] or k in gd.modded('item') or k.endswith('Start'):
            continue
        no_loot, flags = bool((it.get('props') or {}).get('disableLoot')), worn.get(k, [])
        if any(f & CAN_RECRUIT for f in flags):     # a companion of this class comes dressed in it (Angler's Rags)
            continue
        boss = bool(flags) and all(f & NO_EQUIP_DROP for f in flags)
        if not no_loot and not (boss and (it.get('rarity') or 0) >= 3):
            continue
        # a prisoner keeps its armour: war gear of somebody who can be captured stays in the list (not checked in the game)
        war = chain[0] not in ('Armor', 'Helmet') and not re.search('Pit|Arena', k)
        if war and ('Fugitive' in k or flags and not all(f & (NO_EQUIP_DROP | CANT_MAKE_PRISONER) for f in flags)):
            continue
        out.add(k)
    return out


def npc_only(gd, k):
    if getattr(gd, '_npc_only', None) is None:
        gd._npc_only = _npc_only(gd)
    return k in gd._npc_only


# The game names the faction (props.faction) on armours and helmets only; weapons and shields of the same sets carry
# it in their id (SwordCommonLegion). Legendary ones are unique pieces, not faction gear.
FACTION_IDS = {'Legion': 'Legion', 'Legionary': 'Legion', 'Deserters': 'Deserters', 'Deserter': 'Deserters',
               'Guard': 'TheGuard', 'Alazar': 'AlazarSoldiers', 'Skelmar': 'Skelmars', 'RoyalKnights': 'AlazarRoyalKnights',
               'Inquisition': 'InquisitionArmy', 'Companions': 'Companions', 'Companion': 'Companions',
               'Outlaws': 'Outlaws', 'Smugglers': 'Outlaws', 'Bandits': 'Outlaws', 'Bandit': 'Outlaws',
               'Trackers': 'TrackersGuild', 'Pirates': 'Pirates', 'Pirate': 'Pirates', 'Belerion': 'GuardBelerion'}


def faction(gd, k):
    """Name of the faction a piece of gear belongs to, in the game's language, or None."""
    f = (gd.items[k].get('props') or {}).get('faction')
    if not f and {'Weapon', 'Shield'} & set(gd.item_chain(k)):
        m = re.search(r'(?:Common|Unco|Rare)([A-Z][A-Za-z]+)$', k)
        f = FACTION_IDS.get(m.group(1)) if m else None
    return gd.name('groupType', f) if f and f != 'None' else None


def quest(gd, k):
    """A map script or a dialog looks for this piece of gear: shown, with the warning."""
    return k in mapitems.ASKS and 'Gear' in gd.item_chain(k)
