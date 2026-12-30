"""The Horseman class: becoming one, leaving it, and its skills, which the game gives for quests.

st.Unit.ensureHorseman (Unit.hx 4827, what the Horse-Riding Manual calls): a class block beside the base class, and the
first lance when the unit has none. st.Unit.removeHorseman (4842): the running quest ends, the mount is let go, the block
goes, the lance goes to the party's inventory. A prisoner, recruited or not, cannot be one (canBeHorseman, 4838).

Skills (st.unit.ClassProgressGoals): unlockedSkills; activeSkills, one per row (applySetActive); the upgrade is level 2 in
Unit.skillLevels (_levelUpSkill). A row opens when the row before has an unlocked skill (isRowOpen). selectedSkill and
currentGoal are the running quest; only one runs at a time. Tree = Horseman plus the classes marked as an upgrade that
use the same weapon, the lance (UnitClassData.isValidClassUpgrade): Hussar, Dragoon, Cuirassier, and two of a DLC.
"""
import re

from i18n import tr
import dismiss
import invops
import ops
import traitrules
from edit import Refuse

BOOK = 'HorseRidingBook'
UPGRADE_CLASS = 1 << 5   # unitClass props.flags
BLOCK, PROGRESS = 'st.unit.UnitClassDataHorseman', 'st.unit.ClassProgressGoals'
SCHEMAS = (
    (PROGRESS, [('unitClass', ('Serializable', 'st.unit.UnitClassData')), ('unlockedSkills', ('Array', ('String',))),
                ('activeSkills', ('Array', ('String',))), ('selectedSkill', ('String',)),
                ('currentGoal', ('Serializable', 'st.player.Goal'))]),
    (BLOCK, [('unit', ('Serializable', 'st.Unit')), ('kind', ('String',)), ('_progress', ('Serializable', PROGRESS)),
             ('mount', ('Serializable', 'st.Unit')), ('lastMount', ('Serializable', 'st.Unit'))]))


def block(ss, u):
    d, _, _ = ops.class_objs(ss, u)
    hm = ss.obj(d.get('horseman')) if d is not None and 'horseman' in d.f else None
    return hm if hm is not None and hm.get('kind') else None


def why_not(ss, gd, u):
    """Why the unit cannot become a Horseman, or None."""
    d, base, _ = ops.class_objs(ss, u)
    if traitrules.body(gd, base['kind'] if base is not None else u.get('kind')) != 'human':
        return tr('only a human can be a Horseman')
    if ops.is_prisoner(u) or u['flags'] & (ops.FLAG_WAS_CAPTURED | ops.FLAG_GUARD_CULPRIT):
        return tr('the game does not let a prisoner, recruited or not, become a Horseman')
    if d is None or 'horseman' not in d.f:
        return tr('this save is from an older version of the game: load and save it in the game once')
    return None


def lance_of(gd, u):
    """The lance of the first ride: the one of the unit's origin, else the one the manual names."""
    g = ((gd.group_types.get(u.get('wasType')) or {}).get('props') or {}).get('horse') or {}
    return g.get('lance') or ((gd.items.get(BOOK) or {}).get('props') or {}).get('refItem')


def make(ss, gd, uid):
    u = ops.unit(ss, uid)
    if block(ss, u) is not None:
        raise Refuse(tr('%s is already a Horseman', u['name'] or uid))
    why = why_not(ss, gd, u)
    if why:
        raise Refuse(why)
    d, base, prog = ops.class_objs(ss, u)
    for cls, fields in SCHEMAS:
        if cls not in ss.g.h.schemas:
            ss.g.h.add_class(cls, fields)
    p = ss.new(PROGRESS, {'unitClass': None, 'unlockedSkills': [], 'activeSkills': [], 'selectedSkill': None, 'currentGoal': None})
    hm = ss.new(BLOCK, {'unit': ss.ref(uid), 'kind': 'Horseman', '_progress': p, 'mount': None, 'lastMount': None})
    ss.set(p, 'unitClass', ss.ref(hm.uid))
    ss.set(d, 'horseman', hm)
    kind = lance_of(gd, u)
    if u.get('horseWeapon') is None and kind in gd.items:
        # st.Unit.makeItem: the unit's level; stars drawn from the rarity (common none, unusual 0 to 2, here the middle)
        lv = prog['level'] if prog is not None else u.get('level')
        ss.set(u, 'horseWeapon', invops.new_item(ss, gd, kind, 1 if gd.items[kind].get('rarity') else 0, lv or 1))
    ss.note(tr('%s became a Horseman', u['name'] or uid))


def _end_goal(ss, gd, u):
    """Close the running quest (Goal.fail, then remove): the quest, its trackers and what only they hold."""
    p = ss.obj(block(ss, u)['_progress'])
    goal = ss.obj(p.get('currentGoal'))
    if p.get('selectedSkill') is not None:
        ss.set(p, 'selectedSkill', None)
    if goal is None:
        return
    before = dismiss.reach(ss)
    ss.set(p, 'currentGoal', None)
    gone = {goal.uid}
    for f in ('validateTrackers', 'failTrackers', 'resetTrackers'):
        gone |= {ss.obj(x).uid for x in goal.get(f) or [] if x is not None}
    held = lambda x: ss.obj(x) is not None and ss.obj(x).uid in gone
    lists = [(o, 'goals') for o in list(ss.objs.values()) if o.cls == 'st.player.GoalManager'] + [(ss.g.root, 'persistStates')]
    for o, f in lists:
        if any(held(x) for x in o.get(f) or []):
            lst = ops._lst(ss, o, f)
            lst[:] = [x for x in lst if not held(x)]
    for x in before - dismiss.reach(ss):
        ss.drop(x)


def remove(ss, gd, uid):
    u = ops.unit(ss, uid)
    hm = block(ss, u)
    if hm is None:
        raise Refuse(tr('%s is not a Horseman', u['name'] or uid))
    _end_goal(ss, gd, u)
    d, _, _ = ops.class_objs(ss, u)
    ss.set(d, 'horseman', None)
    ss.drop(ss.obj(hm['_progress']).uid)
    ss.drop(hm.uid)
    it = ss.obj(u.get('horseWeapon'))
    if it is not None:
        ss.set(u, 'horseWeapon', None)
        ops._to_inventory(ss, gd, it)
    tool = ss.obj(u.get('assignedTool'))   # the camp tool only a Horseman works at (Tool.updateAssignment)
    if tool is not None:
        k = tool.get('kind')
        if 'G3HorsemanTool' in (k, ((gd.items.get(k) or {}).get('props') or {}).get('refItem')):
            ss.set(u, 'assignedTool', None)
    if ops.horseman_only(ops.ranks(gd).get(u.get('rank')) or {}):   # the Knight is always a Horseman
        ss.set(u, 'rank', 'None')
    ss.note(tr('%s is no longer a Horseman', u['name'] or uid))


# ---------- the tree
def tree(gd):
    """[{skill, row, class, goals: [quest, quest of the upgrade], dlc}] in the game's order, by row."""
    out = []
    for cid, c in gd.classes.items():
        p = c.get('props') or {}
        if (c.get('weaponTypes') or [{}])[0].get('wp') != 'Lance' or \
                cid != 'Horseman' and not (isinstance(p.get('flags'), int) and p['flags'] & UPGRADE_CLASS):
            continue
        for b in c.get('baseSkills') or []:
            if b.get('skill') in gd.skills and b.get('minLevel') is not None and b.get('goals'):
                out.append({'skill': b['skill'], 'row': b['minLevel'], 'class': cid, 'dlc': bool(p.get('feature')),
                            'goals': [g['goal'] for g in b['goals']]})
    order = {c: n for n, c in enumerate(('Hussard', 'Dragoon', 'Cuirassier'))}
    # the skills of one class stand under each other: the last digit of their quests (HorsemanSkilltree21, 22...)
    return sorted(out, key=lambda t: (t['row'], re.sub(r'\D', '', t['goals'][0]), order.get(t['class'], 9)))


def goal_text(gd, gid):
    """The quest as the game writes it, with its numbers: 'Inflict 12 critical hits.'"""
    row = next((r for r in gd.lines('goal') if r['id'] == gid), None)
    t = gd.text('goal', gid, 'desc')
    if row is None or not t:
        return ''

    def var(m):
        v = row
        for k in re.findall(r'\w+', m.group(1)):
            try:
                v = v[int(k)] if k.isdigit() else v[k]
            except (KeyError, IndexError, TypeError):
                return '?'
        return '%g%%' % (v * 100) if m.group(2) else '%g' % v
    t = re.sub(r'::([\w.\[\]]+?)(\(%\))?::', var, t)
    t = re.sub(r'\[(\w+)\]', lambda m: gd.text('status', m.group(1)) or gd.text('attribute', m.group(1))
               or gd.text('icon', m.group(1), 'text') or m.group(1), t)
    return re.sub(r'<[^>]+>', '', t).strip()


def goal_count(gd, gid):
    row = next((r for r in gd.lines('goal') if r['id'] == gid), None) or {}
    return (row.get('props') or {}).get('count') or 1


def _levels(u):
    return dict(u.get('skillLevels') or [])


def state_of(ss, gd, u, skill):
    """0 Locked, 1 Unlocked, 2 Upgraded."""
    p = ss.obj(block(ss, u)['_progress'])
    if skill not in (p.get('unlockedSkills') or []):
        return 0
    return 2 if (_levels(u).get(skill) or 1) > 1 else 1


def _at(ss, gd, uid, skill):
    u = ops.unit(ss, uid)
    hm = block(ss, u)
    if hm is None:
        raise Refuse(tr('%s is not a Horseman', u['name'] or uid))
    t = tree(gd)
    s = next((x for x in t if x['skill'] == skill), None)
    if s is None:
        raise Refuse(tr('%s is not a Horseman skill', skill))
    return u, ss.obj(hm['_progress']), t, s


def _set_level(ss, u, skill, level):
    if (_levels(u).get(skill) or 1) == level:
        return
    lst = ops._lst(ss, u, 'skillLevels')
    at = next((i for i, (k, _) in enumerate(lst) if k == skill), len(lst))
    lst[at:at + 1] = [(skill, level)] if level > 1 else []


def set_skill(ss, gd, uid, skill, to):
    """Locked / Unlocked / Upgraded, as finishing the quests (or never having done them) leaves the skill."""
    u, p, t, s = _at(ss, gd, uid, skill)
    now = state_of(ss, gd, u, skill)
    if to not in (0, 1, 2) or to == 2 and len(s['goals']) < 2:
        raise Refuse(tr('%s has no upgrade', gd.name('skill', skill)))
    if to == now:
        return
    unl = p.get('unlockedSkills') or []
    rows = sorted({x['row'] for x in t})
    has = lambda row, but=None: any(x['skill'] in unl for x in t if x['row'] == row and x['skill'] != but)
    n = rows.index(s['row'])
    if to and not now and n and not has(rows[n - 1]):
        raise Refuse(tr('unlock a skill of the row before first'))
    if not to and not has(s['row'], skill) and n + 1 < len(rows) and has(rows[n + 1]):
        raise Refuse(tr('it is the only skill unlocked in its row: lock the rows after it first'))
    if p.get('selectedSkill') == skill:
        _end_goal(ss, gd, u)
    row = [x['skill'] for x in t if x['row'] == s['row']]
    if to and not now:
        ops._lst(ss, p, 'unlockedSkills').append(skill)
        if not any(x in row for x in p.get('activeSkills') or []):
            ops._lst(ss, p, 'activeSkills').append(skill)
    elif not to:
        ops._lst(ss, p, 'unlockedSkills').remove(skill)
        if skill in (p.get('activeSkills') or []):
            act = ops._lst(ss, p, 'activeSkills')
            act.remove(skill)
            act += [x for x in row if x in p['unlockedSkills']][:1]
    _set_level(ss, u, skill, 2 if to == 2 else 1)
    names = [tr('Locked'), tr('Unlocked'), tr('Upgraded')]
    ss.note('%s: %s: %s → %s' % (u['name'] or uid, gd.name('skill', skill), names[now], names[to]))


def set_active(ss, gd, uid, skill):
    """The skill the row uses (st.unit.ClassProgressGoals.applySetActive)."""
    u, p, t, s = _at(ss, gd, uid, skill)
    if skill not in (p.get('unlockedSkills') or []):
        raise Refuse(tr('unlock %s first', gd.name('skill', skill)))
    if skill in (p.get('activeSkills') or []):
        return
    row = {x['skill'] for x in t if x['row'] == s['row']}
    act = ops._lst(ss, p, 'activeSkills')
    act[:] = [x for x in act if x not in row] + [skill]
    ss.note(tr('%s: %s is now the skill of its row', u['name'] or uid, gd.name('skill', skill)))


def describe(ss, gd, u):
    """The rows for the Horseman tab."""
    p = ss.obj(block(ss, u)['_progress'])
    act, sel, t = p.get('activeSkills') or [], p.get('selectedSkill'), tree(gd)
    unl = p.get('unlockedSkills') or []
    rows, prev = [], True
    for n in sorted({x['row'] for x in t}):
        sk = []
        for x in (x for x in t if x['row'] == n):
            st = state_of(ss, gd, u, x['skill'])
            sk.append({'id': x['skill'], 'state': st, 'levels': len(x['goals']), 'active': x['skill'] in act,
                       'running': x['skill'] == sel, 'dlc': x['dlc'],
                       'class_name': gd.name('unitClass', x['class']) if x['class'] != 'Horseman' else None,
                       'quests': [{'text': goal_text(gd, g), 'count': goal_count(gd, g)} for g in x['goals']]})
        rows.append({'row': n, 'open': prev, 'skills': sk})
        prev = any(x['state'] for x in sk)
    return rows
