"""What really changes in the save: the list the Save window shows (2026-12-22, user: it listed every click).

The editor keeps every edit as a step, for Undo. Here the steps are put together by what they change (the level of a
unit, its look, one status, the party chest...), and each of those is read in the save as it was opened and as it is
now. The same value on both sides: nothing to list. Otherwise one line, however many clicks it took.
Edits that touch many things at once (recruit, dismiss, Remove modded content...) have no slot: always listed.
"""
from i18n import tr
import edit
import invops
import ops
import skillsrc
import banner

CHEST_OPS = ('inv_count', 'inv_remove', 'inv_duplicate', 'inv_add', 'inv_replace', 'inv_pattern', 'inv_seal')
ITEM_FIELDS = {'inv_quality': 'quality', 'inv_level': 'level', 'inv_launder': 'flags', 'inv_repair': 'damages',
               'inv_dye': 'colorIndex'}
UNIT_OPS = {'set_level': 'level', 'set_apt': 'apt', 'set_salary': 'salary', 'set_appearance': 'look',
            'set_horse_look': 'coat', 'set_pony_look': 'pony', 'rename': 'name', 'set_title': 'title',
            'set_profession': 'job', 'set_ww_form': 'form', 'set_trust': 'trust', 'set_out': 'out'}
SKILL_OPS = ('set_skills', 'set_ww_skills', 'set_class')
TRAIT_OPS = ('add_trait', 'remove_trait', 'target_trait', 'trait_level')


def slots(op, x, ss):
    """What an edit changes, asked just before it runs (a chest item is found by its cell, and cells move): a list of
    keys, or None for an edit that is always listed."""
    if op in UNIT_OPS:
        return [(UNIT_OPS[op], x[0])]
    if op == 'set_attr':
        return [('attr', x[0], x[1])]
    if op in SKILL_OPS:
        return [('skills', x[0])]
    if op == 'set_tree':
        return [('tree', x[0]), ('skills', x[0])]
    if op in ('add_status', 'remove_status'):
        return [('status', x[0], x[1])]
    if op in TRAIT_OPS:
        return [('trait', x[0], x[1])]
    if op in ('link', 'unlink'):
        return [('links',)]
    if op == 'set_relation':
        return [('relation', min(x[0], x[1]), max(x[0], x[1]))]
    if op == 'set_money':
        return [('money', x[0])]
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
    """{item uid: (kind, count, layers)} of the party chest."""
    out = {}
    for e in invops.inventory(ss)['content'] or []:
        if e is not None:
            it = ss.obj(e['k'])
            out[it.uid] = (it['kind'], e['count'], edit.norm(it.get('slots') or []))
    return out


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
    if what == 'name':
        return u['name']
    if what == 'title':
        return u['title'], _counters(u)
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
    if what == 'skills':
        return (base if base is not None else u)['kind'], sorted(u.get('learntSkills') or [])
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
    if what == 'money':
        return invops.money(ss)[rest[0]]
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
            ('beard', lambda v: tr('No beard') if v is None or v < 0 else tr('Beard %s', v + 1)))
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


def _chest_lines(old, new, gd):
    a, b, out = _chest(old), _chest(new), []
    nm = lambda k: gd.name('item', k)
    added, removed = {}, {}
    for uid, (k, n, layers) in a.items():
        if uid not in b:
            removed[k] = removed.get(k, 0) + n
            continue
        k2, n2, layers2 = b[uid]
        if k2 != k:
            out.append(tr('%s replaced by %s', nm(k), nm(k2)))
        elif layers2 != layers:
            out.append(tr('%s: armour layers removed', nm(k)))
        if n2 != n:
            out.append('%s: x%d → x%d' % (nm(k2), n, n2))
    for uid, (k, n, _) in b.items():
        if uid not in a:
            added[k] = added.get(k, 0) + n
    out += [tr('%s removed', nm(k)) + (' (x%d)' % n if n > 1 else '') for k, n in removed.items()]
    out += [tr('%s x%d added', nm(k), n) if n > 1 else tr('%s added', nm(k)) for k, n in added.items()]
    return out


def _lines(key, old, new, gd, label):
    what = key[0]
    if what == 'chest':
        return _chest_lines(old, new, gd)
    if what == 'links':
        return _link_lines(old, new, gd)
    if what == 'item' and key[1] not in _chest(new):
        return []    # it left the chest: the chest's own line tells it
    if len(key) > 1 and key[1] in old.objs and key[1] in new.objs:
        if what == 'look':
            return _look_lines(old, new, gd, key[1])
        if what == 'skills':
            return _skill_lines(old, new, gd, key[1])
        if what == 'name':
            return [tr('%s renamed %s', _name(gd, old, key[1]), new.objs[key[1]]['name'])]
    return [label]


def summary(done, old, new, gd):
    """The lines of the Save window. done: the steps (op, args, label, slots); old / new: the save as opened / now."""
    last = {}
    for i, (_, _, label, keys) in enumerate(done):
        for k in [('step', i)] if keys is None else keys:
            last[k] = label      # the first edit gives the place in the list, the last one the text
    out = []
    for k, label in last.items():
        if k[0] == 'step':
            out.append(label)
        elif value(old, k) != value(new, k):
            out += [x for x in _lines(k, old, new, gd, label) if x not in out]
    return out
