"""Game data for the character editor, read at run time from the player's own install (nothing is shipped).

Sources, in override order: res.pak, then res1.pak, res2.pak... (mods installed as resN.pak replace whole files).
  data.cdb                 every class, trait, skill, status, item... (base texts in French)
  lang/export_<lang>.xml   translations of the data.cdb texts
  lang/texts_<lang>.xml    interface texts (relationship states, profession levels, item rarity...)
  assets.pak ui/Icons/*.png  icon atlases (only the needed cells are read)
"""
import glob
import io
import json
import os
import re
import struct
import xml.etree.ElementTree as ET

DEFAULT_GAME = r'C:\Program Files (x86)\Steam\steamapps\common\Wartales'

# Items left unfinished by the developers: no translation and no place that gives them, but a real icon and stats.
# Offered with the French name of data.cdb and a warning (itemsrc.UNFINISHED) (user, 2026-12-19).
UNTRANSLATED_ITEMS = {'LayerLegendaryGuardMovementConst'}


def pak_index(path):
    """{file name: (offset, size)} of a Wartales .pak (Heaps hxd.fmt.pak; header only, the big paks are 10+ GB).
    Layout: "PAK\0", int32 header size, int32 data size, root entry, "DATA". Entry: name (byte length + bytes),
    flags (1 folder, 2 = 64-bit position as a double); folder: int32 count + entries; file: position, int32 size,
    int32 checksum."""
    with open(path, 'rb') as f:
        b = f.read(12)
        if b[:4] != bytes((80, 65, 75, 0)):
            raise ValueError('not a pak: %s' % path)
        hsize, = struct.unpack_from('<i', b, 4)
        b += f.read(hsize - 12)
    out = {}

    def entry(p, folder):
        n = b[p]
        name = b[p + 1:p + 1 + n].decode('utf-8')
        p += 1 + n
        flags = b[p]
        p += 1
        full = folder + '/' + name if folder else name
        if flags & 1:
            count, = struct.unpack_from('<i', b, p)
            p += 4
            for _ in range(count):
                p = entry(p, full)
            return p
        if flags & 2:
            pos, = struct.unpack_from('<d', b, p)
            p += 8
        else:
            pos, = struct.unpack_from('<i', b, p)
            p += 4
        size, = struct.unpack_from('<i', b, p)
        out[full] = (hsize + int(pos), size)
        return p + 8
    entry(12, '')
    return out


class Unreadable(Exception):
    """A .pak of the game folder that cannot be read: its file name and why. The editor reads what the game's own
    files hold and does not adapt to damaged ones (user 2026-12-22): the interface explains it (app.js notReadable)."""

    def __init__(self, pak, why):
        super().__init__('%s: %s' % (os.path.basename(pak), why))
        self.pak, self.why = os.path.basename(pak), '%s: %s' % (type(why).__name__, why)


class Paks:
    """res.pak + resN.pak overlay: the last pak that has a file wins."""

    def __init__(self, game_dir, extra=()):
        self.files = {}
        names = [os.path.join(game_dir, 'res.pak')]
        names += sorted(glob.glob(os.path.join(game_dir, 'res[0-9]*.pak')),
                        key=lambda p: int(re.search(r'res(\d+)\.pak$', p).group(1)))
        names += list(extra)
        self.used = []
        for p in names:
            if not os.path.exists(p):
                continue
            try:
                index = pak_index(p)
            except Exception as ex:
                raise Unreadable(p, ex) from ex
            for k, v in index.items():
                self.files[k] = (p, v[0], v[1])
            self.used.append(p)

    def read(self, name):
        p, off, size = self.files[name]
        with open(p, 'rb') as f:
            f.seek(off)
            return f.read(size)

    def has(self, name):
        return name in self.files


def _xml_text(f):
    """Text of an XML text element; <br/> children become newlines."""
    if f is None:
        return None
    t = (f.text or '') + ''.join(('\n' if c.tag == 'br' else ''.join(c.itertext())) + (c.tail or '') for c in f)
    t = t.strip()
    return t or None


# item categories for the Inventory filters, from the itemType parent chain
def item_category(chain):
    if 'Weapon' in chain or 'LeftHand' in chain:
        return 'Weapons'
    if 'Helmet' in chain:
        return 'Helmets'
    if 'Armor' in chain:
        return 'Armour'
    if 'Accessory' in chain:
        return 'Accessories'
    if set(chain) & {'Consumable', 'Food', 'Remedy', 'Injection'}:
        return 'Consumables'
    if set(chain) & {'Component', 'TradeGoods', 'Luxuries'}:
        return 'Resources'
    return 'Misc'


# finer groups for the two menus of the item window (user, 2026-12-28), from the same chain: the first match wins
ITEM_GROUPS = (
    ('Animal Gear', ('AnimalArmor', 'AnimalAccessory')), ('Weapons', ('Weapon', 'LeftHand')), ('Helmets', ('Helmet',)),
    ('Armour', ('Armor', 'ArmorLayer')), ('Accessories', ('Accessory',)), ('Food and Drink', ('Food',)),
    ('Consumables', ('Consumable', 'Remedy', 'Injection')), ('Resources', ('Component', 'TradeGoods', 'Luxuries')),
    ('Tavern', ('TavernTool', 'TavernGround', 'TavernWall', 'TavernWallDecoration')), ('Camp', ('Tool',)),
    ('Ship', ('Hull', 'Rig', 'FigureHead', 'Ballista', 'Ammunition')), ('Maps and Books', ('Map', 'TrackMap', 'Codex', 'BundleForge')))


def item_group(chain):
    return next((g for g, types in ITEM_GROUPS if set(types) & set(chain)), 'Misc')


# Tables of data.cdb that the editor can do without. An older game, or a mod made for one, may not have them: they
# count as empty and the interface says so (GameData.missing). Reported on Nexus, 2026-12-29: "Unexpected error: 'rank'".
# Without any other table the data is not usable: Unreadable.
SPARE_SHEETS = ('rank', 'counter', 'bonus', 'startChoice', 'goal', 'battle', 'fiefPlace', 'loot', 'craft', 'icon', 'region')


class GameData:
    def __init__(self, game_dir=DEFAULT_GAME, lang='en', extra_paks=()):
        self.game_dir = game_dir
        self.paks = Paks(game_dir, extra_paks)
        data_pak = self.paks.files.get('data.cdb', (os.path.join(game_dir, 'res.pak'),))[0]
        try:
            self._load(lang)
        except Exception as ex:
            raise Unreadable(data_pak, ex) from ex

    def _load(self, lang):
        cdb = json.loads(self.paks.read('data.cdb').decode('utf-8'))
        self.sheets = {s['name']: s for s in cdb['sheets']}
        self.missing = [n for n in SPARE_SHEETS if n not in self.sheets]
        for n in self.missing:
            self.sheets[n] = {'name': n, 'columns': [], 'lines': []}
        self.data_pak = os.path.basename(self.paks.files['data.cdb'][0])
        self.langs = sorted(re.match(r'lang/export_(.+)\.xml$', k).group(1)
                            for k in self.paks.files if re.match(r'lang/export_(.+)\.xml$', k))
        self.set_lang(lang)
        self._assets = None
        self._modded = None
        self._atlas = {}
        self._build()

    MODDED_SHEETS = {'item': 'items', 'skill': 'skills', 'status': 'statuses', 'trait': 'traits', 'unitClass': 'classes',
                     'groupType': 'group_types', 'counter': None, 'rank': None}  # counter: unit titles

    def modded(self, sheet):
        """Ids of a sheet that a mod added: in the data the game loads, but not in its own res.pak. A save that holds
        one needs the mod."""
        if self._modded is None:
            own, mine = {}, os.path.join(self.game_dir, 'res.pak')
            if self.paks.files['data.cdb'][0] != mine and os.path.exists(mine):
                off, size = pak_index(mine)['data.cdb'][:2]
                with open(mine, 'rb') as f:
                    f.seek(off)
                    cdb = json.loads(f.read(size).decode('utf-8'))
                own = {s['name']: {x.get('id') for x in s.get('lines') or []} for s in cdb['sheets']
                       if s['name'] in self.MODDED_SHEETS}
            self._modded = {k: (set(getattr(self, v)) if v else {x.get('id') for x in self.lines(k)}) - own[k] if own.get(k) else set()
                            for k, v in self.MODDED_SHEETS.items()}
        return self._modded[sheet]

    def pct(self, bonus):
        """Whether the value of an item bonus is a percentage: the attribute's own flag, as the game shows it."""
        a = bonus.get('attribute') or ''
        return bool(bonus.get('isPercentage') or (self.attributes.get(a) or {}).get('isPercent') or a.endswith('Percent'))

    # ---------- texts
    def set_lang(self, lang):
        if lang not in self.langs:
            lang = 'en'
        self.lang = lang
        self._appearance = None   # names of the face sets
        root = ET.fromstring(self.paks.read('lang/export_%s.xml' % lang))
        self._export = {sh.get('name'): sh for sh in root}
        self._ui = {}
        try:
            self._read_ui(self.paks.read('lang/texts_%s.xml' % lang).decode('utf-8', 'replace'))
        except KeyError:
            pass

    def _read_ui(self, src):
        # texts_<lang>.xml is not strict XML (bare '&', '<::var::>' markers): read groups and texts with a scanner
        path = []
        for m in re.finditer(r'<g\s+id="([^"]*)"\s*>|</g>|<t\s+_?id="([^"]*)"[^>]*>(.*?)</t>', src, re.S):
            if m.group(0).startswith('</g'):
                if path:
                    path.pop()
            elif m.group(0).startswith('<g'):
                path.append(m.group(1))
            else:
                t = re.sub(r'<br\s*/?>', '\n', m.group(3))
                t = re.sub(r'<[^>]+>', '', t).replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&')
                self._ui[('/'.join(path), m.group(2))] = t.strip()

    def ui(self, group, key, default=None):
        return self._ui.get((group, key), default)

    def ui_group(self, group):
        """Texts of a group, in file order; 'relationship/states' also matches 'ui/relationship/states'."""
        return [(k, v) for (g, k), v in self._ui.items() if g == group or g.endswith('/' + group)]

    def text(self, sheet, i, field='name'):
        sh = self._export.get(sheet)
        if sh is None or not isinstance(i, str) or not re.fullmatch(r'[A-Za-z_][\w.-]*', i):
            return None
        e = sh.find(i)
        t = _xml_text(e.find(field)) if e is not None else None
        if t is None and sheet == 'item':
            # props.refItemLoca: the item shows the texts of another one (Countess outfit ClothesCountessNoble ->
            # NobleClothes "Noble's Attire", Haersir's armour variants, Pit enemy weapons...: 64 items)
            ref = ((getattr(self, 'items', None) or {}).get(i, {}).get('props') or {}).get('refItemLoca')
            if ref and ref != i:
                t = self.text(sheet, ref, field)
            elif i in UNTRANSLATED_ITEMS:
                t = ((getattr(self, 'items', None) or {}).get(i) or {}).get(field)
        return t

    name_override = {}  # (sheet, id) -> text, from add-ons
    notes = {}
    hidden = {}
    item_class_override = {}

    def name(self, sheet, i):
        o = self.name_override.get((sheet, i))
        if o:
            return o
        t = self.text(sheet, i, 'name')
        if t and '<' in t:
            t = re.sub(r'<(skill|iskill|item)>(.*?)</\1?>',
                       lambda m: self.text('item' if m.group(1) == 'item' else 'skill', m.group(2)) or m.group(2), t)
            t = re.sub(r'<[^>]+>', '', t).strip()
        return t or i

    # ---------- tables
    def lines(self, sheet):
        return [x for x in self.sheets[sheet].get('lines', []) if isinstance(x.get('id'), str)]

    def enum_values(self, sheet, col):
        c = [c for c in self.sheets[sheet]['columns'] if c['name'] == col][0]
        return c['typeStr'].split(':', 1)[1].split(',')

    def _build(self):
        self.lines('constant')      # no wages, levels or prices without it: Unreadable now, not an error on every page
        self.classes = {x['id']: x for x in self.lines('unitClass')}
        self.traits = {x['id']: x for x in self.lines('trait')}
        self.skills = {x['id']: x for x in self.lines('skill')}
        self.statuses = {x['id']: x for x in self.lines('status')}
        self.items = {x['id']: x for x in self.lines('item')}
        self.item_types = {x['id']: x for x in self.lines('itemType')}
        self.attributes = {x['id']: x for x in self.lines('attribute')}
        self.patterns = {x['id']: x for x in self.lines('unitPattern')}
        self.group_types = {x['id']: x for x in self.lines('groupType')}
        self.class_flags = self.enum_values('unitClass@props', 'flags')
        self.professions = [k for k, v in self.traits.items() if (v.get('props') or {}).get('hasLevel')]

    def class_flag(self, cid, flag):
        fl = ((self.classes.get(cid) or {}).get('props') or {}).get('flags', 0) or 0
        return bool(fl >> self.class_flags.index(flag) & 1)

    def item_chain(self, iid):
        t = (self.items.get(iid) or {}).get('type')
        out = []
        while t and t not in out:
            out.append(t)
            t = (self.item_types.get(t) or {}).get('parentType')
        return out

    def has_food_type(self, iid, ftype, _seen=None):
        """Item.hasFoodType from the game: the item is of that type (its type chain or props.otherTypes), or it is
        crafted and one of its recipe items has it (checked again down the recipe chain). Recipe slots that take
        any item of a type (itemType) are skipped, as the game does."""
        seen = _seen or set()
        if iid in seen:
            return False
        seen.add(iid)
        it = self.items.get(iid) or {}
        types = list(self.item_chain(iid))
        for o in (it.get('props') or {}).get('otherTypes') or []:
            t = o.get('type')
            while t and t not in types:
                types.append(t)
                t = (self.item_types.get(t) or {}).get('parentType')
        if ftype in types:
            return True
        if not hasattr(self, '_recipes'):
            self._recipes = {}
            for c in (self.sheets.get('craft') or {}).get('lines') or []:
                self._recipes.setdefault(c.get('item'), c.get('recipe') or [])
        return any(r.get('item') and self.has_food_type(r['item'], ftype, seen) for r in self._recipes.get(iid, []))

    def food_type_count(self, iid, ftype, _depth=0):
        """Inventory.getItemTypeCount from the game, for one item: an item of that type counts 1; otherwise a
        crafted item counts what its recipe items count, times their quantity (all the way down the recipe).
        Recipe slots that take any item of a type are skipped. This is the Meat / Vegetables amount the rest
        screen shows for Carnivorous and Vegetarian."""
        if ftype in self.item_chain(iid):
            return 1
        if _depth > 8:
            return 0
        self.has_food_type(iid, ftype)  # builds self._recipes
        return sum((r.get('qty') or 1) * self.food_type_count(r['item'], ftype, _depth + 1)
                   for r in self._recipes.get(iid, []) if r.get('item'))

    def item_size(self, iid):
        """Cells in the chest (st.Item getSize: the icon's width/height, 2 = two cells, anything else one)."""
        ic = (self.items.get(iid) or {}).get('icon') or {}
        return (2 if ic.get('width') == 2 else 1), (2 if ic.get('height') == 2 else 1)

    # ---------- descriptions
    def describe(self, sheet, i, extra_vars=None, upgrade=True):
        """Description with ::vars:: and [Names] filled in, as plain text. A skill starts with the line the game's
        tooltip shows under its name (Melee, Zone of 2 m, Shot of 12 m...). For a skill with an upgrade (skill
        levels, the second level), the upgraded skill follows, under 'Upgraded skill:'."""
        base = self._describe(sheet, i, extra_vars)
        if sheet != 'skill':
            return base
        join = lambda a, b: '\n\n'.join(x for x in (a, b) if x)
        line = self.mode_line(i)
        out = join(line, base)
        if not upgrade or not out:
            return out
        lp = self._level_props(i)
        up = self.describe_upgrade(i, extra_vars) if lp is not None else None
        up_line = self.mode_line(i, lp) if lp is not None else line
        if up_line != line:  # the upgrade changes the range or area the game shows (Low Blow: Zone of 4 m -> 6 m)
            if up and up.startswith("\x00"):
                up = None
            up = join(up_line, up if up and up != base else None)
        elif up and up.startswith("\x00"):
            up = up[1:]
        if not up or up == base:
            return out
        from i18n import tr
        return out + '\n\n' + tr('Upgraded skill:') + '\n' + up

    # tooltip line under the skill's name (ui.comp.SkillTip, SkillIcon.hx 166-212): skill.mode, the range and
    # props.dmgAttribute, with the texts of lang/texts_<lang>.xml skills/mode
    _MODES = ['TargetUnit', 'Precision', 'Passive', 'Move', 'Immediate', 'Zone', 'WorldPassive', 'Object',
              'BattleModifier', 'Switch']
    _ATTRIB = ['str_attrib', 'dex_attrib', None, 'str_const_attrib', 'str_dex_const_attrib']

    def _level_props(self, i):
        lv = (self.skills.get(i) or {}).get('levels') or []
        return (lv[0].get('props') or {}) if lv and isinstance(lv[0], dict) else None

    def mode_line(self, i, level_props=None):
        """The line the game shows under a skill's name, from the data (a unit's bonuses to range are not counted).
        level_props: the upgrade's props (rangeDistance, rangeRadius replace the range's)."""
        row = self.skills.get(i) or {}
        m = row.get('mode')
        mode = self._MODES[m] if isinstance(m, int) and 0 <= m < len(self._MODES) else None
        r = dict(row.get('range') or {})
        for k, f in (('rangeDistance', 'baseDistance'), ('rangeRadius', 'radius'), ('rangeAngle', 'angle')):
            if (level_props or {}).get(k) is not None:
                r[f] = level_props[k]
        props = row.get('props') or {}
        t = lambda k, **v: self._fill_ui(self.ui('skills/mode', k) or '', v)
        num = lambda x: ('%g' % round(float(x), 2))
        dist = r.get('baseDistance')
        if mode == 'TargetUnit':
            if (r.get('flags') or 0) & 1:
                line = t('immediate')
            elif dist is not None and dist >= 10000:
                line = ''
            elif dist is not None and dist > 0:
                line = t('meleeWithRange', range=num(dist))
            else:
                line = t('melee')
        elif mode == 'Precision':
            line = t('shot', range=num(dist or 0))
        elif mode == 'Move':  # the game shows the unit's movement (or the skill's distance if more): not known here
            line = t('move', distance=num(dist)) if dist else ''
        elif mode == 'Immediate':
            line = t('immediate')
        elif mode == 'Zone':
            z = (dist if dist is not None and dist < 10000 else 0) + (0 if r.get('type') == 2 else (r.get('radius') or 0))
            line = t('zone', radius=num(z)) if z > 0 else ''
        elif mode in ('Passive', 'WorldPassive'):
            line = t('injury' if props.get('isInjury') else 'passive')
        else:
            line = ''
        a = props.get('dmgAttribute')
        if mode != 'Passive' and isinstance(a, int) and 0 <= a < len(self._ATTRIB) and self._ATTRIB[a]:
            line = (line + ' ' + t(self._ATTRIB[a])).strip()
        return line

    @staticmethod
    def _fill_ui(text, v):
        return re.sub(r'::(\w+)::', lambda m: str(v.get(m.group(1), m.group(0))), text)

    def describe_upgrade(self, i, extra_vars=None):
        """The skill's second level as the game defines it (skill.levels[0]): its own text (levels/line0/desc in
        lang/export_<lang>.xml) or, without one, the base text; its props on top of the base props (only what
        changes is listed there: Shackling lists just tooltipStatus, Brutal Frenzy just vars.value1), vars merged
        key by key. None when the skill has no upgrade."""
        row = self.skills.get(i) or {}
        lv = row.get('levels') or []
        if not lv or not isinstance(lv[0], dict):
            return None
        t = None
        e = self._export.get('skill')
        e = e.find(i) if e is not None else None
        if e is not None:
            d = e.find('levels/line0/desc')
            t = _xml_text(d) if d is not None else None
        props = dict(row.get('props') or {})
        lp = lv[0].get('props') or {}
        for k, v in lp.items():
            if v is None:  # an empty cell (Pathogenic Concoction's vars): the base value stays
                continue
            if k == 'vars' and isinstance(v, dict):
                props['vars'] = dict(props.get('vars') or {}, **v)
            elif k == 'bonuses' and isinstance(v, list):  # for the text, the base bonuses still name their values
                have = {x.get('bonus') for x in v if isinstance(x, dict)}  # (Craftsman: wages, then Profession XP)
                props['bonuses'] = v + [x for x in props.get('bonuses') or [] if isinstance(x, dict) and x.get('bonus') not in have]
            else:
                props[k] = v
        out = self._describe('skill', i, extra_vars, text=t, props=props)
        if out == self._describe('skill', i, extra_vars) and t is None:
            # the upgrade changes values the text does not show (Low Blow, Blower: the area; Fervent Support: damage)
            from i18n import tr
            # only the columns of skill@levels@props count (type, radius... in a few rows are not read by the game)
            # (a leading \x00 marks it: describe() drops it when the tooltip line shows the new range)
            if {'rangeRadius', 'rangeDistance', 'rangeAngle'} & set(lp):
                return "\x00" + tr("Changes the skill's range or area (the game text stays the same).")
            if {'minDmg', 'maxDmg'} & set(lp):
                return tr("Changes the skill's damage (the game text stays the same).")
        return out

    def _describe(self, sheet, i, extra_vars=None, text=None, props=None):
        row = getattr(self, {'trait': 'traits', 'skill': 'skills', 'status': 'statuses', 'item': 'items',
                             'unitClass': 'classes'}.get(sheet, ''), {}).get(i) or {}
        t = text or self.text(sheet, i, 'desc')
        props = row.get('props') or {} if props is None else props
        if not t and props.get('copyDesc'):  # Shielding II-V: the text of Shielding I with their own values
            t = self.text(sheet, props['copyDesc'], 'desc')
        if not t and sheet == 'status' and props.get('descSkill') in self.skills:  # Punished: the text of a skill
            return self._describe('skill', props['descSkill'], extra_vars)
        if not t:
            return ''
        vars_ = dict(props)
        if sheet == 'trait':
            vars_.update(self._trait_vars(props, (extra_vars or {}).get('trait_level')))
        vars_.update(extra_vars or {})
        for b in props.get('bonuses') or []:  # ::LayerGuard:: = the value of the bonus LayerGuard the skill gives
            if isinstance(b, dict) and b.get('bonus') and isinstance(b.get('value'), (int, float)):
                vars_.setdefault(b['bonus'], b['value'])
        attrs = row.get('attributes') or props.get('attributes') or []
        for n, a in enumerate(attrs if isinstance(attrs, list) else []):
            if isinstance(a, dict) and 'value' in a:
                vars_.setdefault('ATTR_%d' % n, a['value'])
                if sheet == 'status' and n == 0:
                    vars_.setdefault('ATTR', a['value'])

        if sheet == 'status':
            if props.get('maxStacks') and isinstance(props.get('value'), (int, float)):
                vars_.setdefault('value_stack_max', props['value'] * props['maxStacks'])
            vars_.setdefault('stack', props.get('value') if i == 'NoHorses' else 1)
        if isinstance(props.get('vars'), dict):
            for k, v in props['vars'].items():
                vars_.setdefault(k, v)
        first_attr = next((a.get('value') for a in (attrs if isinstance(attrs, list) else [])
                           if isinstance(a, dict) and isinstance(a.get('value'), (int, float))), None)

        def num(v):
            return ('%g' % v) if isinstance(v, float) else str(v)

        alist = [a for a in (attrs if isinstance(attrs, list) else []) if isinstance(a, dict)]
        pct = any(a.get('isPercentage') for a in alist)

        def var(m):
            k = m.group(1)
            is_pct = k.startswith('percent')
            base = re.sub(r'^percent_?', '', k) or 'value'
            for key in (k, k.replace('_stack', ''), base, base.replace('_stack', '')):
                if key in vars_ and isinstance(vars_[key], (int, float, str)) and not isinstance(vars_[key], bool):
                    return num(vars_[key]) + ('%' if is_pct else '')
            if base.replace('_stack', '') in ('value', 'value1') and first_attr is not None:
                return num(first_attr) + ('%' if is_pct or pct else '')
            if k == 'target':
                return '…'
            return '?'

        def lvl_attr(m):
            vals = [a.get('value') for a in alist if a.get('kind') == m.group(1) and a.get('value') is not None
                    and (sheet != 'trait' or None in (a.get('level'), vars_['trait_level']) or a['level'] == vars_['trait_level'])]
            if 'us' in m.group(2):  # unsigned: the text says 'decreased by'
                vals = [abs(v) for v in vals]
            vals = vals[:1] if len(set(vals)) == 1 else vals
            plus = '+' if re.search(r',\s*s\b', m.group(2)) and vals and vals[0] > 0 else ''
            return plus + '/'.join(num(v) for v in vals) + ('%' if '%' in m.group(2) else '') if vals else '?'
        if sheet == 'status':
            # the texts say "reduced by", so the game shows the size without the sign; the kind of werewolf is not known yet
            for k, v in vars_.items():
                if k.startswith('ATTR') and isinstance(v, (int, float)):
                    vars_[k] = abs(v)
            t = t.replace(' (::werewolfKind::)', '')
        t = re.sub(r'::levelAttribute\((\w+)((?:\s*,\s*(?:us|s|%))*)\s*\)::', lvl_attr, t)
        t = re.sub(r'::percent\(us\)::', lambda m: var(re.match(r'::(\w+)::', '::percent_value::')).replace('-', ''), t)
        t = re.sub(r'::(\w+)::', var, t)

        def br(m):
            k = m.group(1)
            if k in vars_ and not isinstance(vars_[k], (dict, list)):
                return str(vars_[k])
            return (self.text('status', k) or self.text('attribute', k) or self.text('icon', k, 'text')
                    or self.text('skill', k) or self.text('counter', k) or self.text('place', k, 'world.name')
                    or self.text('unitClass', k) or self.text('item', k) or k)
        t = re.sub(r'\[(\w+)\]', br, t)
        t = re.sub(r'<(skill|iskill|item)>(.*?)</\1?>',
                   lambda m: self.text('skill', m.group(2)) or self.text('item', m.group(2)) or m.group(2), t)
        t = self._icons_to_names(t)
        t = re.sub(r'<[^>]+>', '', t).replace('&lt;', '<').replace('&gt;', '>').replace('%%', '%')
        return re.sub(r'[ \t]*\n[ \t]*', '\n', t).strip()

    # the tags the game draws as an icon beside a number (Tools.hx), and the icon each one shows
    _ICON_TAGS = {'ap': 'ActionPoint', 'apt': 'ActionPointBonus', 'happy': 'Happiness', 'gold': 'Gold', 'food': 'Food',
                  'inf': 'Influence', 'influence': 'Influence', 'TavernPrestige': 'TavernPrestige'}
    # as the game writes them inside a sentence (its icon names are titles): (one, several)
    _ICON_WORDS = {
        'en': {'ActionPoint': ('Valour Point', 'Valour Points'), 'Food': ('food', 'food'),
               'ActionPointBonus': ('Temporary Valour Point', 'Temporary Valour Points')},
        'pt-BR': {'ActionPoint': ('Ponto de Valor', 'Pontos de Valor'), 'Food': ('comida', 'comida'),
                  'ActionPointBonus': ('Ponto de Valor temporário', 'Pontos de Valor temporários')}}

    def _icons_to_names(self, t):
        """The editor shows plain text, so an icon's name takes its place: 'gain <apt>1</apt>' -> 'gain 1 Temporary
        Valour Point'. Not when the sentence already names it ('<happy>5</happy> additional Happiness')."""
        def words(icon, kind='icon'):
            w = self._ICON_WORDS.get(self.lang, {}).get(icon) if kind == 'icon' else None
            n = self.text('icon', icon, 'text') if kind == 'icon' else self.text('item', icon)
            return w or ((n, n) if n else None)

        def put(m, icon, inner, kind='icon'):
            w = words(icon, kind)
            plain = re.sub(r'<[^>]+>', '', inner).strip()
            if not w or (plain and not re.search(r'[\d?]', plain)):  # '<ap>Valour Points</ap>'
                return inner
            if not plain:
                return w[0]
            start = max(t.rfind('\n', 0, m.start()), t.rfind('. ', 0, m.start())) + 1
            ends = [e for e in (t.find('\n', m.end()), t.find('. ', m.end())) if e >= 0]
            sentence = re.sub(r'<[^>]+>', '', t[start:m.start()] + ' ' + t[m.end():min(ends + [len(t)])]).lower()
            base = words('ActionPoint') if icon == 'ActionPointBonus' else w
            if any(x.lower() in sentence for x in base):
                return inner
            return plain + ' ' + w[0 if re.fullmatch(r'[+-]?1', plain) else 1]

        t = re.sub(r'<(%s)>(.*?)</\1>' % '|'.join(self._ICON_TAGS),
                   lambda m: put(m, self._ICON_TAGS[m.group(1)], m.group(2)), t)
        return re.sub(r'<img src="(icon|item)/(\w+)"\s*/>\s*([+-]?\d[\d.]*(?<!\.)|\?)',
                      lambda m: put(m, m.group(2), m.group(3), m.group(1)), t)

    def _trait_vars(self, props, level):
        """The numbers of a trait's text as st.UnitTrait.getDesc picks them (UnitTrait.hx 100-144): ::value:: is the
        trait's happiness, else its value, else its first attribute, else the value of its level (horse traits; level counts
        from 0, None = the values of all levels, 10/15/20/25); the other names are in vars, the trait's or its level's. A
        tavern trait's number is its first bonus, without the sign: the text says 'Lowers' or 'Increases'."""
        levels = [x for x in props.get('levels') or [] if isinstance(x, dict)]
        rows = levels if level is None else levels[min(level, len(levels) - 1):][:1]

        def each(vals):
            vals = [v for v in vals if v is not None]
            return None if not vals else vals[0] if len(set(vals)) == 1 else '/'.join('%g' % v for v in vals)
        out = {'trait_level': level}
        if not isinstance(props.get('vars'), dict):
            for k in {k for x in rows for k in x.get('vars') or {}}:
                out[k] = each([(x.get('vars') or {}).get(k) for x in rows])
        if props.get('happiness') is not None:
            out['value'] = props['happiness']
        elif props.get('value') is None and not props.get('attributes'):
            bonus = next((b['value'] for b in props.get('contentBonuses') or [] if isinstance(b, dict) and b.get('value') is not None), None)
            v = each([x.get('value') for x in rows])
            v = abs(bonus) if v is None and bonus is not None else v
            if v is not None:
                out['value'] = v
        names = [self.name('unitClass', c) for c in ('Werewolf', 'WerewolfBear') if c in self.classes]
        out['werewolfKind'] = ' / '.join(names) or '?'
        return out

    def refs(self, sheet, i, depth=2, limit=10):
        """Statuses and skills a description names ([Brutality], tooltipStatus, <skill>X</skill>), with their own
        descriptions, so a skill that "gives Leader's Brutality" also says what Leader's Brutality does.
        Follows the names inside those descriptions too (depth). [{kind, id, name, desc}]"""
        out, seen = [], {(sheet, i)}

        def walk(sh, k, d):
            row = getattr(self, {'skill': 'skills', 'status': 'statuses', 'trait': 'traits',
                                 'item': 'items'}.get(sh, ''), {}).get(k) or {}
            t = self.text(sh, k, 'desc') or ''
            props = row.get('props') or {}
            names = [('status' if m in self.statuses else 'icon', m) for m in re.findall(r'\[(\w+)\]', t)]
            names += [('status', x.get('st')) for x in props.get('tooltipStatus') or [] if isinstance(x, dict)]
            names += [('icon', x.get('icon')) for x in props.get('tooltipText') or [] if isinstance(x, dict)]
            names += [('skill', m) for m in re.findall(r'<(?:skill|iskill)>(\w+)</', t)]
            for kind, n in names:
                if len(out) >= limit or not n or (kind, n) in seen:
                    continue
                seen.add((kind, n))
                if (kind == 'status' and n not in self.statuses) or (kind == 'skill' and n not in self.skills):
                    continue
                st = self.statuses.get(n) if kind == 'status' else None
                sp = (st or {}).get('props') or {}
                mx = sp.get('maxStacks', '?')
                # "maximum ::value_stack_max::%" is the total at max stacks (Rage: 5% x 10 = 50%), not the count
                vmx = sp['value'] * mx if isinstance(sp.get('value'), (int, float)) and isinstance(mx, int) else '?'
                extra = {'stack_max': mx, 'value_stack_max': vmx, 'stack': '?', 'value_stack': '?'}
                # keywords ([DeadlyBlow] = Fatal Blow...) live in the icon sheet: text + desc
                desc = self.describe(kind, n, extra)
                # values that only exist in a fight ("currently: ?", "Damage: ?") are dropped
                desc = re.sub(r',[^,()\n]*\?%?\s*\)', ')', desc)  # "(maximum: 5, currently: ?)" -> "(maximum: 5)"
                desc = re.sub(r'\s*\([^()\n]*\?%?\s*\)', '', desc)  # "(currently: ?%)" / "(maximum: ?)" -> ""
                desc = '\n'.join(x for x in desc.split('\n') if not re.search(r':\s*\?|\?%?\s*$', x)).strip()
                name = self.text(kind, n, 'text') if kind == 'icon' else self.text(kind, n)
                if not name and kind == 'status':  # a belt's status has no name of its own: its skill's (Leather Straps)
                    name = self.text('skill', n)
                name = re.sub(r'<[^>]+>', '', name or '').strip()  # "Exasperation: <b>Weapon</b>" -> plain text
                if not desc or not name:
                    continue
                out.append({'kind': kind, 'id': n, 'name': name, 'desc': desc})
                if d > 1:
                    walk(kind, n, d - 1)
        walk(sheet, i, depth)
        return out

    # ---------- appearance (the game's barber, ui.win.UnitCustomize; options built like prefab.Npc's skin config)
    def _asset(self, name):
        """Bytes of a file of res*.pak or assets.pak, or None."""
        if name in self.paks.files:
            return self.paks.read(name)
        if self._assets is None:
            ap = os.path.join(self.game_dir, 'assets.pak')
            self._assets = (ap, pak_index(ap))
        ap, idx = self._assets
        if name not in idx:
            return None
        off, sz = idx[name]
        with open(ap, 'rb') as fh:
            fh.seek(off)
            return fh.read(sz)

    def _asset_names(self):
        self._asset('chars/config.json')  # loads the assets.pak index
        return set(self.paks.files) | set(self._assets[1])

    def appearance(self):
        """Face / hair / beard counts and colour palettes, read the way the game reads them:
        counts = consecutive chars/Hair/Hair<n>.fbx, Beard<n>.fbx, Basemesh/ModelFace<n>[W].fbx (save values are n-1);
        palette p = chars/unitSkinColors_<p>.png (row 0 skin colours, row 1 hair colours, transparent cells unused);
        chars/config.json: paletteFaces (faces of each palette), paletteFacesGroup (palettes whose faces the barber
        lets you swap between), paletteHairs (hairs allowed with each palette)."""
        if getattr(self, '_appearance', None) is not None:
            return self._appearance
        from PIL import Image
        names = self._asset_names()

        def count(prefix, suffix=''):
            n = 0
            while '%s%d%s.fbx' % (prefix, n + 1, suffix) in names:
                n += 1
            return n

        cfg = json.loads(self._asset('chars/config.json').decode('utf-8'))
        palettes = []
        p = 0
        while 'chars/unitSkinColors_%d.png' % p in names:
            im = Image.open(io.BytesIO(self._asset('chars/unitSkinColors_%d.png' % p))).convert('RGBA')

            def row(y):
                out = []
                for x in range(im.width):
                    r, g, b, a = im.getpixel((x, y))
                    if a:
                        v = (a << 24) | (r << 16) | (g << 8) | b
                        out.append(v - (1 << 32) if v >= 1 << 31 else v)
                return out
            palettes.append({'skin': row(0), 'hair': row(1) if im.height > 1 else []})
            p += 1
        # tattoos and war paints: masks painted on the head, one per sex; save value 1..n, 0 = none (prefab.Npc config)
        def marks(path):
            n = 0
            while all(path % (n + 1, s) in names for s in 'MW'):
                n += 1
            return n
        mark_colors = []
        if 'chars/unitTattooColors.png' in names:
            im = Image.open(io.BytesIO(self._asset('chars/unitTattooColors.png'))).convert('RGBA')
            for y in range(im.height):
                r, g, b, _ = im.getpixel((0, y))
                mark_colors.append(((0xFF << 24) | (r << 16) | (g << 8) | b) - (1 << 32))
        face_palette, face_group = {}, {}
        for pal, faces in enumerate(cfg.get('paletteFaces') or []):
            grp = next((g for g, ps in enumerate(cfg.get('paletteFacesGroup') or []) if pal in ps), None)
            for x in faces:
                k = x - 1 if x >= 0 else x
                face_palette[k] = pal
                face_group[k] = grp
        # face sets (paletteFacesGroup): named after the region whose population uses only that set's faces
        # (region.props.population.faceRepartition: Ihraa_1 = the Belerion Archipelago uses faces 9-15)
        sets = []
        for g, ps in enumerate(cfg.get('paletteFacesGroup') or []):
            faces = {f for f, gg in face_group.items() if gg == g and f >= 0}
            label = None
            for r in self.lines('region'):
                fr = ((r.get('props') or {}).get('population') or {}).get('faceRepartition') or []
                rf = {x - 1 for e in fr for x in range(e.get('min', 0), e.get('max', -1) + 1)}
                if rf and rf == faces:
                    label = self.name('region', r['id'])
                    break
            sets.append({'palettes': list(ps), 'name': label or 'Standard',
                         'prefab': self._face_prefabs(cfg, faces)})
        self._appearance = {
            'sets': sets,
            'face_count': {'M': count('chars/Basemesh/ModelFace'), 'F': count('chars/Basemesh/ModelFace', 'W')},
            'hair_count': count('chars/Hair/Hair'), 'beard_count': count('chars/Hair/Beard'),
            'palettes': palettes, 'face_palette': face_palette, 'face_group': face_group,
            'palette_hairs': cfg.get('paletteHairs') or [],
            'tattoo_count': marks('chars/Face/Tattoo/Tattoo%d_%s.png'),
            'warpaint_count': marks('chars/Face/Warpaint/%d_%s.png'), 'tattoo_colors': mark_colors}
        return self._appearance

    @staticmethod
    def _face_prefabs(cfg, faces):
        """Name of the character prefab (chars/Prefabs/Prefab_[W]<name>.prefab) of these faces: config
        defaultPrefabFaces, as prefab.Npc builds facePrefab; the game falls back to SS."""
        for name, lst in (cfg.get('defaultPrefabFaces') or {}).items():
            if faces and all(f + 1 in lst for f in faces):
                return name
        return 'SS'

    def face_prefab(self, face):
        cfg = json.loads(self._asset('chars/config.json').decode('utf-8'))
        for name, lst in (cfg.get('defaultPrefabFaces') or {}).items():
            if face + 1 in lst:
                return name
        return 'SS'

    def face_set(self, face):
        """Index of the face set (paletteFacesGroup) a face belongs to, or None."""
        return self.appearance()['face_group'].get(face)

    def set_faces(self, woman, group):
        """Faces of a face set that exist for that sex (save values), sorted."""
        a = self.appearance()
        n = a['face_count']['F' if woman else 'M']
        return sorted(f for f, g in a['face_group'].items() if g == group and 0 <= f < n)

    def appearance_options(self, woman, face, palette):
        """What the game's barber offers a unit: faces of the same face group (for that sex), hairs of the palette
        (-1 = none), beards (-1 = none, -2 = woman), skin and hair colours of the palette."""
        a = self.appearance()
        n = a['face_count']['F' if woman else 'M']
        grp = a['face_group'].get(face)
        faces = sorted(f for f, g in a['face_group'].items() if g == grp and 0 <= f < n)
        ph = a['palette_hairs'][palette] if 0 <= palette < len(a['palette_hairs']) else []
        hairs = [-1] + [h - 1 for h in ph if 0 < h <= a['hair_count']]
        pal = a['palettes'][palette] if 0 <= palette < len(a['palettes']) else {'skin': [], 'hair': []}
        return {'faces': faces, 'hairs': hairs, 'beards': [-2] if woman else list(range(-1, a['beard_count'])),
                'skin_colors': pal['skin'], 'hair_colors': pal['hair'],
                'tattoos': list(range(a['tattoo_count'] + 1)), 'warpaints': list(range(a['warpaint_count'] + 1)),
                'mark_colors': a['tattoo_colors']}

    # ---------- icons
    def icon_png(self, icon, size=48):
        """PNG bytes of one icon cell ({file, size, x, y, width?, height?}), or None."""
        if not isinstance(icon, dict) or not icon.get('file') or not icon.get('size'):
            return None
        from PIL import Image
        f = icon['file']
        if f not in self._atlas:
            img = None
            try:
                if self._assets is None:
                    ap = os.path.join(self.game_dir, 'assets.pak')
                    self._assets = (ap, pak_index(ap))
                ap, idx = self._assets
                if f in self.paks.files:
                    data = self.paks.read(f)
                elif f in idx:
                    off, sz = idx[f]
                    with open(ap, 'rb') as fh:
                        fh.seek(off)
                        data = fh.read(sz)
                else:
                    data = None
                img = Image.open(io.BytesIO(data)).convert('RGBA') if data else None
            except Exception:
                img = None
            self._atlas[f] = img
        a = self._atlas[f]
        if a is None:
            return None
        sz = icon['size']
        box = (icon.get('x', 0) * sz, icon.get('y', 0) * sz,
               (icon.get('x', 0) + icon.get('width', 1)) * sz, (icon.get('y', 0) + icon.get('height', 1)) * sz)
        if box[2] > a.width or box[3] > a.height:
            return None
        c = a.crop(box)
        w, h = c.size
        scale = (size / max(w, h)) if size else 48 / sz
        c = c.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
        out = io.BytesIO()
        c.save(out, 'PNG')
        return out.getvalue()
