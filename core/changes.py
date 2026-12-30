"""What really changes in the save: the list the Save window shows (2026-12-22, user: it listed every click).

The editor keeps every edit as a step, for Undo. Here the steps are put together by what they change (the level of a
unit, its look, one status, the party chest...), and each of those is read in the save as it was opened and as it is
now. The same value on both sides: nothing to list. Otherwise one line, however many clicks it took.
Edits that touch many things at once (recruit, dismiss, Remove modded content...) have no slot: always listed.
"""
from i18n import tr
import edit
import gear
import invops
import ops
import order
import origin
import horseman
import skillsrc
import banner
import wanted

CHEST_OPS = ('inv_seal_add', 'inv_seal_remove', 'inv_layer_add', 'inv_layer_remove', 'inv_oil_add', 'inv_oil_remove', 'inv_count', 'inv_remove', 'inv_duplicate', 'inv_add', 'inv_replace', 'inv_pattern', 'inv_seal')
ITEM_FIELDS = {'inv_quality': 'quality', 'inv_level': 'level', 'inv_launder': 'flags', 'inv_repair': 'damages',
               'inv_dye': 'colorIndex'}
UNIT_OPS = {'set_level': 'level', 'set_apt': 'apt', 'set_salary': 'salary', 'set_appearance': 'look',
            'set_horse_look': 'coat', 'set_pony_look': 'pony', 'rename': 'name', 'set_will_roll': 'will', 'set_title': 'title', 'set_rank': 'rank',
            'set_profession': 'job', 'set_ww_form': 'form', 'set_trust': 'trust', 'set_out': 'out', 'set_origin': 'origin'}
SKILL_OPS = ('set_skills', 'set_ww_skills', 'set_class')
LYCAN_TRAITS = ('Vegetarian', 'Carnivorous', 'WerewolfEasyTransform')    # what turning and the cure can change
SKILL_TRAITS = ('Tamer',)    # what a skill brings along (spec.settle)
TRAIT_OPS = ('add_trait', 'remove_trait', 'target_trait', 'trait_level')


def slots(op, x, ss):
    """What an edit changes, asked just before it runs (a chest item is found by its cell, and cells move): a list of
    keys, or None for an edit that is always listed."""
    if op in UNIT_OPS:
        return [(UNIT_OPS[op], x[0])]
    if op == 'set_attr':
        return [('attr', x[0], x[1])]
    if op == 'set_spec':
        return [('skills', x[0]), ('chest',)] + [('trait', x[0], k) for k in SKILL_TRAITS]
    if op in SKILL_OPS:
        return [('skills', x[0]), ('chest',)] + [('trait', x[0], k) for k in SKILL_TRAITS]
    if op == 'gear_to_chest':
        return [('gear', x[0], x[1]), ('chest',)]
    if op == 'set_tree':
        return [('tree', x[0]), ('origin', x[0]), ('skills', x[0])]
    if op in ('add_status', 'remove_status'):
        return [('status', x[0], x[1])]
    if op in TRAIT_OPS:
        return [('trait', x[0], x[1])]
    if op in ('make_werewolf', 'cure_werewolf'):
        return [('lycan', x[0]), ('form', x[0]), ('status', x[0], 'WerewolfInfected'), ('skills', x[0])] + \
               [('trait', x[0], k) for k in LYCAN_TRAITS]
    if op in ('link', 'unlink'):
        return [('links',)]
    if op == 'set_relation':
        return [('relation', min(x[0], x[1]), max(x[0], x[1]))]
    if op in ('make_horseman', 'remove_horseman'):
        return [('horseman', x[0]), ('horse', x[0]), ('chest',), ('rank', x[0])]
    if op in ('horse_skill', 'horse_active'):
        return [('horse', x[0])]
    if op in ('inv_move', 'inv_sort'):
        return [('cells',)]
    if op == 'move_unit':
        return [('order',)]
    if op == 'set_morale':
        return [('morale', x[0])]
    if op == 'set_money':
        return [('money', x[0])]
    if op in ('wanted_clear', 'wanted_reset'):
        return [('wanted',)]
    if op == 'set_banner_logo':
        return [('banner',)]
    if op in CHEST_OPS:
        return [('chest',)]
    if op in ITEM_FIELDS or op == 'inv_tint':
        f = ITEM_FIELDS.get(op) or ('color' if x[1] == 'top' else 'colorBottom')
        return [('item', invops._entry(ss, x[0])[2].uid, f)]
    return None


# ---------- one value, read in a session
def _look(u):
    sd = u.get('skinData')
    return dict(sd if isinstance(sd, dict) else {}, woman=bool(u.get('woman')))


def _counters(u):
    return edit.norm(u.get('counterMap') or [])


def _links(ss):
    kinds = {k for p in ops.LINKS.values() for k in p}
    out = {}
    for u in ss.objs.values():
        if u.cls == 'st.Unit':
            for t in ops.traits(ss, u):
                if t['kind'] in kinds:
                    tg = ss.obj(t.get('target'))
                    out.setdefault(u.uid, set()).add((t['kind'], tg.uid if tg is not None else None))
    return out


def _chest(ss):
    """{item uid: (kind, count, layers, oils, seal)} of the party chest."""
    out = {}
    for e in invops.inventory(ss)['content'] or []:
        if e is not None:
            it = ss.obj(e['k'])
            out[it.uid] = (it['kind'], e['count'], [ss.obj(s)['kind'] for s in it.get('slots') or []],
                           [o['id'] for o in it.get('oils') or []], [it['sealSrc']] if it.get('sealSrc') else [])
    return out


def _horse(ss, u):
    """(unlocked skills with their level, skills in use) of a Horseman, or None."""
    hm = horseman.block(ss, u)
    if hm is None:
        return None
    p, lv = ss.obj(hm['_progress']), dict(u.get('skillLevels') or [])
    return {s: lv.get(s) or 1 for s in p.get('unlockedSkills') or []}, sorted(p.get('activeSkills') or [])


def _horse_lines(old, new, gd, uid):
    b = _horse(new, new.objs[uid])
    if b is None:
        return []
    a, n = _horse(old, old.objs[uid]) or ({}, []), _name(gd, new, uid)
    word = lambda v: (tr('Locked'), tr('Unlocked'), tr('Upgraded'))[min(v, 2)]
    out = ['%s: %s: %s → %s' % (n, gd.name('skill', s), word(a[0].get(s, 0)), word(b[0].get(s, 0)))
           for s in sorted(set(a[0]) | set(b[0])) if a[0].get(s, 0) != b[0].get(s, 0)]
    # the skill in use is told when its row had a choice
    row = {t['skill']: t['row'] for t in horseman.tree(gd)}
    return out + [tr('%s: %s is now the skill of its row', n, gd.name('skill', s)) for s in b[1]
                  if s not in a[1] and any(x != s and row.get(x) == row.get(s) for x in b[0])]


def _unit_value(ss, what, u, rest):
    _, base, prog = ops.class_objs(ss, u)
    if what == 'level':
        return (prog if prog is not None else u)['level']
    if what == 'apt':
        return u['aptitudePoints']
    if what == 'salary':
        return u['baseSalary']
    if what == 'attr':
        return sum(x['v'] for x in u.get('upgrades') or [] if x['a'] == rest[0] and not x['base'])
    if what == 'will':
        return sum(x['v'] for x in u.get('upgrades') or [] if x['a'] == 'Willpower' and x['base'])
    if what == 'name':
        return u['name']
    if what == 'title':
        return u['title'], _counters(u)
    if what == 'rank':
        return u.get('rank')
    if what == 'job':
        j = ss.obj(u.get('job'))
        return (j['kind'], j['level'], j['xp']) if j is not None else None, edit.norm(u.get('jobsLevel') or [])
    if what == 'look':
        return edit.norm(sorted(_look(u).items()))
    if what == 'coat':
        return sorted((k, v) for k, v in _look(u).items() if k in ops.HORSE_KEYS and v)
    if what == 'pony':
        return u.get('skinTextureIndex')
    if what == 'trust':
        return ops.prisoner_trust(u)
    if what == 'out':
        import recruit
        return bool(u['flags'] & recruit.bit('IsReserve'))
    if what == 'tree':
        f = u['flags'] & (ops.FLAG_WAS_CAPTURED | ops.FLAG_GUARD_CULPRIT)
        return f, u.get('wasType') if f else None
    if what == 'origin':
        return u.get('wasType')
    if what == 'skills':
        return (base if base is not None else u)['kind'], sorted(u.get('learntSkills') or [])
    if what == 'gear':
        it = gear.item_of(ss, u, rest[0])
        return it.uid if it is not None else None
    if what == 'horseman':
        return horseman.block(ss, u) is not None
    if what == 'horse':
        return _horse(ss, u)
    if what == 'lycan':
        return any(t['kind'] == 'Werewolf' for t in ops.traits(ss, u))
    if what == 'form':
        d, _, _ = ops.class_objs(ss, u)
        w = ss.obj(d.get('werewolf')) if d is not None and 'werewolf' in d.f else None
        genes = [ss.obj(s)['kind'] for s in u.get('status') or []]
        return [g for g in genes if g in skillsrc.WEREWOLF_GENES], w.get('kind') if w is not None else None
    if what == 'status':
        return [edit.norm([(f, v.v) for f, v in ss.obj(s).f.items() if f != 'unit'])
                for s in u.get('status') or [] if ss.obj(s)['kind'] == rest[0]]
    if what == 'trait':
        return [edit.norm([(f, v.v) for f, v in t.f.items() if f != 'persist'])
                for t in ops.traits(ss, u) if t['kind'] == rest[0]]
    raise KeyError(what)


def value(ss, key):
    """The value of a slot; None when the unit or item is not in this save."""
    what, rest = key[0], key[1:]
    if what == 'links':
        return _links(ss)
    if what == 'chest':
        return _chest(ss)
    if what == 'cells':
        return [ss.obj(e['k']).uid if e is not None else None for e in invops.entries(ss)]
    if what == 'money':
        return invops.money(ss)[rest[0]]
    if what == 'morale':
        return invops._global_count(ss, rest[0])
    if what == 'wanted':
        return wanted.value(ss)
    if what == 'banner':
        return banner.current(ss)
    if what == 'relation':
        out = []
        for a, b in (rest, rest[::-1]):
            r = ops.relation(ss, a, b) if a in ss.objs else None
            out.append((r['level'], r['xp']) if r is not None else (0, 0))
        return out
    o = ss.objs.get(rest[0])
    if o is None:
        return None
    if what == 'item':
        return edit.norm(o.get(rest[1]))
    return _unit_value(ss, what, o, rest[1:])


# ---------- lines written from the two values (the others use the text of their last edit)
def _name(gd, ss, uid):
    u = ss.objs[uid]
    _, base, _ = ops.class_objs(ss, u)
    return u['name'] or gd.name('unitClass', base['kind'] if base is not None else u.get('kind'))


def _look_lines(old, new, gd, uid):
    a, b = _look(old.objs[uid]), _look(new.objs[uid])
    colour = lambda v: '#%06X' % ((v or 0) & 0xFFFFFF)
    show = (('woman', lambda v: tr('Woman') if v else tr('Man')),
            ('face', lambda v: tr('Face %s', (v or 0) + 1)),
            ('skinColor', lambda v: '%s %s' % (tr('Skin Tone'), colour(v))),
            ('hair', lambda v: tr('No hair') if v is None or v < 0 else tr('Hair %s', v + 1)),
            ('hairColor', lambda v: '%s %s' % (tr('Hair colour'), colour(v))),
            ('beard', lambda v: tr('No beard') if v is None or v < 0 else tr('Beard %s', v + 1)),
            ('tattoo', lambda v: tr('Tattoo %s', v) if v else tr('No tattoo')),
            ('tattooColor', lambda v: '%s %s' % (tr('Tattoo colour'), colour(v))),
            ('warpaint', lambda v: tr('War paint %s', v) if v else tr('No war paint')),
            ('warpaintColor', lambda v: '%s %s' % (tr('War paint colour'), colour(v))))
    parts = [(f(a.get(k)), f(b.get(k))) for k, f in show]
    parts = ['%s → %s' % p for p in parts if p[0] != p[1]]
    return ['%s: %s' % (_name(gd, new, uid), ', '.join(parts))] if parts else []


def _skill_lines(old, new, gd, uid):
    a, b = value(old, ('skills', uid)), value(new, ('skills', uid))
    n, out = _name(gd, new, uid), []
    if a[0] != b[0]:
        out.append(tr('%s: class %s', n, gd.name('unitClass', b[0])))
    d = ['+' + gd.name('skill', s) for s in b[1] if s not in a[1]] + \
        ['−' + gd.name('skill', s) for s in a[1] if s not in b[1]]
    if d:
        out.append(tr('%s: skills %s', n, ', '.join(d)))
    return out


def _link_lines(old, new, gd):
    a, b, out = _links(old), _links(new), []
    for uid in sorted(set(a) | set(b)):
        if uid not in new.objs:
            continue
        x, y, n = a.get(uid, set()), b.get(uid, set()), _name(gd, new, uid)
        to = lambda t, ss: gd.name('trait', t[0]) + (' (%s)' % _name(gd, ss, t[1]) if t[1] in ss.objs else '')
        key = lambda t: (t[0], t[1] or 0)
        out += [tr('%s: trait -%s', n, to(t, old)) for t in sorted(x - y, key=key)]
        out += [tr('%s: trait +%s', n, to(t, new)) for t in sorted(y - x, key=key)]
    return out


def _less(a, b):
    """a without what b has, one for one."""
    b, out = list(b), []
    for x in a:
        b.remove(x) if x in b else out.append(x)
    return out


def _chest_lines(old, new, gd, worn=()):
    """worn: uids of items taken off units, which have a line of their own."""
    a, b, out = _chest(old), _chest(new), []
    nm = lambda k: gd.name('item', k)
    added, removed = {}, {}
    for uid, (k, n, layers, oils, seal) in a.items():
        if uid not in b:
            removed[k] = removed.get(k, 0) + n
            continue
        k2, n2, layers2, oils2, seal2 = b[uid]
        if k2 != k:
            out.append(tr('%s replaced by %s', nm(k), nm(k2)))
        for old_, new_ in ((layers, layers2), (oils, oils2)):
            d = ['+' + nm(x) for x in _less(new_, old_)] + ['−' + nm(x) for x in _less(old_, new_)]
            if d:
                out.append('%s: %s' % (nm(k2), ', '.join(d)))
        d = [s + tr('Seal of %s', nm(x)) for s, l in (('+', _less(seal2, seal)), ('−', _less(seal, seal2))) for x in l]
        if d:
            out.append('%s: %s' % (nm(k2), ', '.join(d)))
        if n2 != n:
            out.append('%s: x%d → x%d' % (nm(k2), n, n2))
    for uid, (k, n, *_) in b.items():
        if uid not in a and uid not in worn:
            added[k] = added.get(k, 0) + n
    out += [tr('%s removed', nm(k)) + (' (x%d)' % n if n > 1 else '') for k, n in removed.items()]
    out += [tr('%s x%d added', nm(k), n) if n > 1 else tr('%s added', nm(k)) for k, n in added.items()]
    return out


def _lines(key, old, new, gd, label, worn=()):
    what = key[0]
    if what == 'horse' and key[1] in old.objs and key[1] in new.objs:
        return _horse_lines(old, new, gd, key[1])
    if what == 'chest':
        return _chest_lines(old, new, gd, worn)
    if what == 'links':
        return _link_lines(old, new, gd)
    if what == 'item' and key[1] not in _chest(new):
        return []    # it left the chest: the chest's own line tells it
    if len(key) > 1 and key[1] in old.objs and key[1] in new.objs:
        if what == 'gear':       # sent to the chest, and maybe removed from there (an st.Item can have joined a stack)
            it = old.objs[value(old, key)]
            return [label if it.cls == 'st.Item' or it.uid in _chest(new) else tr('%s removed', gd.name('item', it['kind']))]
        if what == 'look':
            return _look_lines(old, new, gd, key[1])
        if what == 'skills':
            return _skill_lines(old, new, gd, key[1])
        if what == 'form' and not (value(old, ('lycan', key[1])) and value(new, ('lycan', key[1]))):
            return []            # the line of the change into a werewolf, or of the cure, tells it
        if what == 'trait' and key[2] in LYCAN_TRAITS + SKILL_TRAITS or what == 'status' and key[2] == 'WerewolfInfected':
            sheet, n = ('trait' if what == 'trait' else 'status'), _name(gd, new, key[1])
            text = {('trait', 1): tr('%s: trait +%s', n, gd.name(sheet, key[2])), ('trait', 0): tr('%s: trait -%s', n, gd.name(sheet, key[2])),
                    ('status', 1): tr('%s: status +%s', n, gd.name(sheet, key[2])), ('status', 0): tr('%s: status -%s', n, gd.name(sheet, key[2]))}
            had, has = bool(value(old, key)), bool(value(new, key))
            if had != has:
                return [text[what, int(has)]]
        if what == 'origin':     # with a prisoner tree, the line of the tree tells it
            u = new.objs[key[1]]
            return [] if value(new, ('tree', key[1]))[0] else [origin.label(gd, _name(gd, new, key[1]), u.get('wasType'))]
        if what == 'rank':       # leaving the Horseman class can take the rank along
            a, b, n = value(old, key), value(new, key), _name(gd, new, key[1])
            return [] if a == b else [tr('%s: rank %s', n, gd.name('rank', b)) if b not in (None, 'None')
                                      else tr('%s: rank %s removed', n, gd.name('rank', a))]
        if what == 'name':
            return [tr('%s renamed %s', _name(gd, old, key[1]), new.objs[key[1]]['name'])]
    return [label]


def summary(done, old, new, gd):
    """The lines of the Save window. done: the steps (op, args, label, slots); old / new: the save as opened / now."""
    last = {}
    for i, step in enumerate(done):
        _, _, label, keys = step
        for k in [('step', i)] if keys is None else keys:
            last[getattr(step, 'me', None), k] = label      # the first edit gives the place in the list, the last one the text
    worn = {value(old, k) for _, k in last if k[0] == 'gear'}
    me, out = new.me, []
    for (player, k), label in last.items():
        old.me = new.me = player     # co-op saves: the inventory and the order of that player
        if k[0] == 'step':
            out.append(label)
        elif k[0] == 'order':    # units that joined or left have a line of their own
            a, b = order.units(old, gd), order.units(new, gd)
            if [x for x in a if x in b] != [x for x in b if x in a]:
                out.append(label)
        elif k[0] == 'cells':    # items that came or went have a line of their own
            a, b = value(old, k), value(new, k)
            same = {x for x in a if x} == {x for x in b if x}
            if a != b if same else [x for x in a if x and x in b] != [x for x in b if x and x in a]:
                out.append(label)
        elif value(old, k) != value(new, k):
            out += [x for x in _lines(k, old, new, gd, label, worn) if x not in out]
    new.me = me
    return out
