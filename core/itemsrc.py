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
    """Hidden by Hide story items: rare goods kept out of random loot. Gear and crafted items are not story items."""
    it = gd.items[k]
    return bool((it.get('props') or {}).get('disableLoot')) and (it.get('rarity') or 0) >= 2 \
        and 'Gear' not in gd.item_chain(k) and k not in sources(gd)['crafted']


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
