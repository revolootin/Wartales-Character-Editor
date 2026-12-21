"""Real values of an item's stats for its level and quality, as the game computes them.

Read from hlboot.dat (2026-12-15):
- st.Item._iterBonuses (Item.hx 999-1014): the item's baseBonus, then the baseBonus of its type's default item
  (itemType props.baseBonusDefault, e.g. ArmorMedium -> MediumArmorBase). Each list is read from the END; an entry
  is skipped when checkBonus fails, and only the first entry per attribute counts (defaults fill the rest).
- st.item.Quality.checkBonus (Quality.hx 127): entry.quality (if set) <= item quality, entry.level (if set) <= item
  level. Quality is 0-3 stars, or 10 for an upgraded item (Equipment Upgrade), so `quality: 10` entries only count
  once the item is upgraded.
- st.item.Quality.computeBonus (Quality.hx 131-137): v = value; with upValue, L0 = entry.level or 1,
  v = round(v * (upValue / v) ^ ((level - L0) / (UpValueLevelRef - L0))); then scaleValue.
- st.item.Quality.scaleValue (Quality.hx 202-229): n = floor(v); Guard: + quality (not when 10), + 1 Unusual,
  + 2 Rare; attributes with noScaling stop there. Rarity: Unusual max(round(v*1.1), n+1), Rare max(round(v*1.3), n+2),
  Legendary max(round(v*1.5), n+2). Quality k (1-3): max(round(r * (ItemQualityBonusk + 0.2 if helmet)), r + k).
- With a pattern, the stats are those of the pattern's source item at the pattern's level and quality
  (getOverriddenInf / Level / Quality).
- st.item.Armor.iterBonuses adds each layer's own bonuses (floor of value, no scaling).
Not counted: st.item.Armor.computeBonus raises crafted armours by the global bonus CraftedArmorsStatsBonus (a research
of the save), and bonuses from the unit (traits, skills) are not item stats.
"""
import math


def hround(x):
    """Haxe Math.round: floor(x + 0.5)."""
    return int(math.floor(x + 0.5))


def _const(gd, cid, default):
    for r in gd.lines('constant'):
        if r['id'] == cid:
            return r.get('value', default)
    return default


def _attr_row(gd, a):
    return next((r for r in gd.sheets['attribute']['lines'] if r.get('id') == a), {}) or {}


def _default_list(gd, inf):
    t = next((r for r in gd.sheets['itemType']['lines'] if r.get('id') == inf.get('type')), None)
    d = ((t or {}).get('props') or {}).get('baseBonusDefault')
    return (gd.items.get(d) or {}).get('baseBonus') or [] if d else []


def _check(b, level, quality):
    if b.get('quality') is not None and quality < b['quality']:
        return False
    if b.get('level') is not None and level < b['level']:
        return False
    return True


def _compute(gd, b, level):
    v = b.get('value') or 0
    if b.get('upValue') is not None and v:
        l0 = b.get('level') or 1
        ref = _const(gd, 'UpValueLevelRef', 15)
        t = (level - l0) / float(ref - l0)
        v = hround(v * math.pow(b['upValue'] / float(v), t))
    return v


def _scale(gd, inf, helmet, attr, v, quality):
    n = int(math.floor(v))
    rar = inf.get('rarity')
    if attr == 'Guard':
        if quality != 10:
            n += quality
        if rar == 1:
            n += 1
        elif rar == 2:
            n += 2
    if _attr_row(gd, attr).get('noScaling'):
        return n
    r = n
    mult = {1: ('ItemRarityBonusU', 1.1, 1), 2: ('ItemRarityBonusR', 1.3, 2), 3: ('ItemRarityBonusL', 1.5, 2)}.get(rar)
    if mult:
        r = max(hround(v * _const(gd, mult[0], mult[1])), n + mult[2])
    if quality in (1, 2, 3):
        hb = _const(gd, 'ItemQualityBonusHelmet', 0.2) if helmet else 0.0
        f = _const(gd, 'ItemQualityBonus%d' % quality, 1 + quality / 10.0) + hb
        r = max(hround(r * f), r + quality)
    return r


def stats(gd, kind, level, quality, src=None, layers=()):
    """[{attr, value, pct}] of an item of kind `kind` at `level` / `quality` (stats of `src` when it carries a pattern).
    """
    own = gd.items.get(kind) or {}
    inf = gd.items.get(src) or own if src else own
    helmet = 'Helmet' in gd.item_chain(kind)
    level = int(level or 1)
    quality = int(quality or 0)
    out, seen = [], set()
    for lst in (inf.get('baseBonus') or [], _default_list(gd, inf)):
        for b in reversed(lst):
            a = b.get('attribute')
            if not a or a in seen or not _check(b, level, quality):
                continue
            seen.add(a)
            out.append({'attr': a, 'value': _scale(gd, inf, helmet, a, _compute(gd, b, level), quality),
                        'pct': gd.pct(b)})
    for lk in layers or ():
        for b in (gd.items.get(lk) or {}).get('baseBonus') or []:
            a = b.get('attribute')
            if not a or not _check(b, level, quality):
                continue
            v = int(math.floor(b.get('value') or 0))
            hit = next((x for x in out if x['attr'] == a), None)
            if hit:
                hit['value'] += v
            else:
                out.append({'attr': a, 'value': v, 'pct': gd.pct(b)})
    return out
