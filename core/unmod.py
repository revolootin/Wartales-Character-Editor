"""Takes everything a mod added out of a save, so that it opens in the game without the mod (user, 2026-12-21).

"Added by a mod" = an id of gamedata.modded(): in the data the game loads now, but not in the game's own res.pak. So
the mod has to be installed (or known through an add-on) when this runs; found() says whether one is.
What goes:
- items made by the mod, wherever they are (worn, in the party chest, in the world), with Patterns and Seals made from
  them. The game's own parts an item of the troop carries (its Seal, Pattern, armour layers) go to the party chest;
- mod seals, patterns, layers and oils on the game's own items;
- statuses, traits, professions, skills and titles of every unit;
- a banner icon of a mod or of the editor's pak of custom icons (back to no icon);
- the ids left in the game's own lists (items ever owned, skill bars, counters, recipes...).
What stays: everything the game itself has, also when the editor gave it. A class made by a mod is only reported: there
is no telling which class the unit should have instead."""
import os

import banner
import hxs
import invops
import ops
from i18n import tr

NULLABLE = {'title', 'sealSrc', 'assignedTool', 'specializedSkill'}
NOT_IDS = {'name', 'rank'}       # free text: a unit may be called like a skill; the rank is handled with the unit
FIELD_SHEET = {'learntSkills': 'skill', 'skillBars': 'skill', 'title': 'counter', 'sealSrc': 'item'}
SHEETS = ('item', 'skill', 'status', 'trait', 'unitClass', 'counter', 'rank')


def _editor_icons(game_dir):
    info, _, icons = banner.custom_icons(game_dir)
    return info['name'] if info['ours'] else None, {i['n'] for i in icons}


def found(gd, addon_list, banner_dir):
    """Whether the editor sees a mod: another data.cdb, a new id, a banner icon, or an add-on (languages and the
    editor's own pak of custom icons do not count)."""
    if any(not a.get('language') and not a.get('error') for a in addon_list):
        return True
    if gd.paks.files['data.cdb'][0] != os.path.join(gd.game_dir, 'res.pak'):
        return True
    ours = _editor_icons(banner_dir)[0]
    return any(p != ours for p in banner.mod_numbers(gd).values())


def run(ss, gd, banner_dir, dry=False):
    """{'rows': [text], 'other': ids cleaned in internal lists, 'left': [text]}; dry: only looks, changes nothing."""
    new = {s: gd.modded(s) for s in SHEETS}
    # in a list that does not say of what sheet its ids are, only an id the game has in none of them
    ids = set().union(*new.values()) - set().union(*({x['id'] for x in gd.lines(s)} - new[s] for s in SHEETS))
    rows, left = [], []
    other = 0
    foreign = lambda v, sheet=None: isinstance(v, str) and v in (new[sheet] if sheet else ids)
    name = lambda sheet, k: gd.name(sheet, k)

    def bad_item(o):
        return o.cls.lower().startswith('st.item') and any(foreign(o.get(f), 'item') for f in ('kind', 'itemSrc', 'helmetSrc'))
    bad = {u for u, o in ss.objs.items()
           if bad_item(o) or (o.cls == 'st.Status' and foreign(o.get('kind'), 'status'))
           or (o.cls == 'st.UnitTrait' and foreign(o.get('kind'), 'trait'))}
    is_bad = lambda v: isinstance(v, (hxs.Obj, hxs.Ref)) and v.uid in bad

    seal = lambda it: it.get('sealSrc') and it['sealSrc'] in invops.seal_sources(gd) and not foreign(it['sealSrc'], 'item')
    troop = [ss.obj(u) for p in ss.players() for u in p['allUnits'] or []]
    mine = {u.uid for u in troop}
    chests = {ss.obj(p['inventory']).uid for p in ss.players() if p['inventory'] is not None}
    back = []       # the game's own parts of the troop's items that go

    def item_name(o):
        if o.cls == 'st.item.Pattern':
            return '%s: %s' % (tr('Pattern'), name('item', o['itemSrc']))
        if o.cls == 'st.item.Seal':
            return '%s: %s' % (tr('Seal'), name('item', o['helmetSrc']))
        return name('item', o['kind'])

    def who(u):
        return (u.get('name') or name('unitClass', ops.class_objs(ss, u)[1]['kind'])) if u.uid in mine else tr('Outside the troop')

    def drop_item(v, place, keep):
        o = ss.obj(v)
        rows.append('%s: %s' % (place, item_name(o)))
        if keep:
            back.append(o)

    def clean(v, null=False, sheet=None):
        """Takes the mod's ids and objects out of a list or map, in place. Returns how many."""
        n = 0
        if isinstance(v, list):
            out = []
            for e in v:
                hit = is_bad(e) or foreign(e, sheet) or (isinstance(e, tuple) and e and foreign(e[0])) \
                    or (isinstance(e, dict) and foreign(e.get('id')))
                if hit:
                    n += 1
                    if null:
                        out.append(None)
                    continue
                if isinstance(e, dict) and is_bad(e.get('k')):    # a cell of an inventory
                    n += 1
                    out.append(None)
                    continue
                n += clean(e, null, sheet)
                out.append(e)
            if n and not dry:
                v[:] = out
        elif isinstance(v, (tuple, dict)):
            for e in (v.values() if isinstance(v, dict) else v):
                n += clean(e, null, sheet)
        return n

    # 1. what the player sees: units first (the troop, then the rest), then the chest
    units = troop + [o for o in ss.objs.values() if o.cls == 'st.Unit' and o.uid not in mine]
    for u in units:
        for sheet, field in (('status', 'status'), ('trait', 'traits')):
            for x in u.get(field) or []:
                if is_bad(x):
                    rows.append('%s: %s' % (who(u), name(sheet, ss.obj(x)['kind'])))
        for s in u.get('learntSkills') or []:
            if foreign(s, 'skill'):
                rows.append('%s: %s' % (who(u), name('skill', s)))
        if foreign(u.get('rank'), 'rank'):
            rows.append('%s: %s' % (who(u), name('rank', u['rank'])))
            if not dry:
                ss.set(u, 'rank', 'None')     # the game writes no rank as the text None
        if foreign(u.get('title'), 'counter'):
            rows.append('%s: %s' % (who(u), ops.title_text(gd, u['title'], u.get('woman'), False)))
        for v in u.f.values():
            if is_bad(v.v) and ss.obj(v.v).cls.lower().startswith('st.item'):
                drop_item(v.v, who(u), u.uid in mine)
        if u.uid in mine:
            _, base, _ = ops.class_objs(ss, u)
            if base is not None and foreign(base['kind'], 'unitClass'):
                left.append(tr('%s: class %s (change it in Class and skills)', who(u), name('unitClass', base['kind'])))
    for o in ss.objs.values():
        if o.cls == 'st.Inventory':
            for e in o['content'] or []:
                if isinstance(e, dict) and is_bad(e.get('k')):
                    at_home = o.uid in chests
                    drop_item(e['k'], tr('Party chest') if at_home else tr('Outside the troop'), at_home)

    # 2. every field of the save
    for o in list(ss.objs.values()):
        if o.uid in bad:
            continue
        gear = o.cls.lower().startswith('st.item')
        for f, value in o.f.items():
            v = value.v
            if f in NOT_IDS or v is None:
                continue
            text = foreign(v, FIELD_SHEET.get(f))
            if is_bad(v) or text:
                if text and f not in NULLABLE:
                    if not o.cls.startswith('st.unit.UnitClassData'):     # the troop's classes: reported above
                        left.append('%s.%s: %s' % (o.cls, f, v))
                    continue
                if gear:
                    rows.append('%s: %s' % (item_name(o), name('item', v) if text else item_name(ss.obj(v))))
                if not dry:
                    ss.set(o, f, None)
                continue
            n = clean(v, f == 'skillBars', FIELD_SHEET.get(f))
            if n:
                if gear:
                    rows.append(tr('%s: layers or oils', item_name(o)))
                elif not (f == 'content' or o.cls == 'st.Unit' and f in ('status', 'traits', 'learntSkills')):
                    other += n
                if not dry:
                    ss.touch(o, f)

    # 3. the banner icon
    cur = banner.current(ss)
    if cur and (cur in _editor_icons(banner_dir)[1] or cur in banner.mod_numbers(gd)):
        rows.append(tr('Banner icon: back to no icon'))
        if not dry:
            banner.set_logo(ss, 0, ())

    if not dry:
        for u in bad:
            ss.drop(u)
        for it in back:
            for x in list(it.get('slots') or []) + [it.get('pattern')]:
                if x is not None and not is_bad(x):
                    p = ss.obj(x)
                    if not foreign(p.get('itemSrc'), 'item'):
                        ops._to_inventory(ss, gd, p)
            if seal(it):
                invops.create_seal(ss, gd, it['sealSrc'])
        for chest in (ss.objs[c] for c in chests):
            while chest['content'] and chest['content'][-1] is None:
                chest['content'].pop()
                ss.touch(chest, 'content')
    return {'rows': rows, 'other': other, 'left': left}


def apply(ss, gd, banner_dir):
    n = len(ss.log)
    r = run(ss, gd, banner_dir)
    if not r['rows'] and not r['other']:
        raise ops.Refuse(tr('This save has nothing from a mod.'))
    del ss.log[n:]
    ss.note(tr('Modded content removed (%d)', len(r['rows'])))
