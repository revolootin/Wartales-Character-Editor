"""Character edits on a Session (graph changes; edit.Session writes and verifies the result).

Layouts follow what the game itself writes (checked on the user's saves):
  st.UnitTrait  persist=Owner(unit), kind, level, xp, hidden=false, target   (the job is also in unit.traits)
  st.Status     unit, kind, count=1, tempCount=0, sources=[], cancelCount=1
  relations     {level, locked, unit, xp} on BOTH units (the game changes them together)
"""
from i18n import tr
from edit import Refuse

FLAG_DEAD = 1 << 0
FLAG_PRISONER = 1 << 1
FLAG_WAS_RENAMED = 1 << 11
FLAG_WAS_CAPTURED = 1 << 13
FLAG_PLAYER = 1 << 16
FLAG_RECRUITABLE = 1 << 19
FLAG_CAMP_RESERVE = 1 << 22
FLAG_GUARD_CULPRIT = 1 << 24
REL_MIN, REL_MAX = -3, 3


def unit(ss, uid):
    o = ss.objs.get(uid)
    if o is None or o.cls != 'st.Unit':
        raise Refuse(tr('unit #%d not found', uid))
    return o


def class_objs(ss, u):
    """(UnitClassesData, base, progress) of a unit, or Nones (saves before the 2026-12-09 update)."""
    for _, data in (u.get('systemData') or []):
        d = ss.obj(data)
        if d is not None and d.cls == 'st.unit.UnitClassesData':
            base = ss.obj(d.get('base'))
            prog = ss.obj(base.get('_progress')) if base else None
            return d, base, prog
    return None, None, None


def _lst(ss, o, field):
    """The list in a field, created when null; the field is declared changed."""
    v = o.get(field)
    if v is None:
        v = []
        ss.set(o, field, v)
    ss.touch(o, field)
    return v


# ---------- Main tab
def set_level(ss, uid, level):
    if not 1 <= level <= 30:
        raise Refuse(tr('level must be 1-30'))
    u = unit(ss, uid)
    _, base, prog = class_objs(ss, u)
    ss.set(prog if prog is not None else u, 'level', level)
    ss.note(tr('%s: level %d', u['name'], level))


def set_apt(ss, uid, n):
    if not 0 <= n <= 99:
        raise Refuse(tr('attribute points must be 0-99'))
    u = unit(ss, uid)
    ss.set(u, 'aptitudePoints', n)
    ss.note(tr('%s: attribute points %d', u['name'], n))


def set_attribute_ups(ss, uid, attr, value):
    """Points added to one attribute (non-base entry of unit.upgrades; the game adds 2 per point spent)."""
    if not 0 <= value <= 200:
        raise Refuse(tr('value must be 0-200'))
    u = unit(ss, uid)
    ups = [dict(x) for x in (u.get('upgrades') or [])]
    found = False
    for x in ups:
        if x['a'] == attr and not x['base']:
            x['v'], found = value, True
    if not found and value:
        ups.append({'a': attr, 'base': False, 'v': value})
    ups = [x for x in ups if x['base'] or x['v']]
    ss.set(u, 'upgrades', ups)
    ss.note('%s: %s +%d' % (u['name'], attr, value))


def will_max(gd):
    """The most Willpower the game rolls up or down for a unit offered for hire (constant MoraleRandomization)."""
    return int(next((x.get('value') for x in gd.lines('constant') if x.get('id') == 'MoraleRandomization'), None) or 5)


def check_will(gd, n):
    """ent.p.Npc.getUnit: + or - 1 to the maximum, never 0."""
    top = will_max(gd)
    if type(n) is not int or not 1 <= abs(n) <= top:
        raise Refuse(tr('the Willpower roll must be 1 to %s, up or down', top))
    return n


def set_will_roll(ss, gd, uid, n):
    """The base Willpower entry of unit.upgrades. Units that were never offered for hire (the starting troop, captured or
    story units) have none and get one. The number is drawn by the caller, so that an edit played again stays the same."""
    check_will(gd, n)
    u = unit(ss, uid)
    ups = [dict(x) for x in (u.get('upgrades') or [])]
    old = next((x for x in ups if x['a'] == 'Willpower' and x['base']), None)
    if old:
        old['v'] = n
    else:
        ups.append({'a': 'Willpower', 'base': True, 'v': n})
    ss.set(u, 'upgrades', ups)
    ss.note(tr('%s: Willpower roll %s', u['name'], '%+d' % n))


def rename(ss, uid, name):
    name = (name or '').strip()
    if not name or len(name) > 40:
        raise Refuse(tr('the name must be 1–40 characters long'))
    u = unit(ss, uid)
    old = u['name']
    ss.set(u, 'name', name)
    ss.set(u, 'flags', u['flags'] | FLAG_WAS_RENAMED)
    ss.note(tr('%s renamed %s', old, name))


def set_base_salary(ss, uid, n):
    """st.Unit.baseSalary: rolled once at recruit, round(DailySalaryMin + rand*rand*(Max-Min)) = 14-19 in vanilla
    (st.Unit.setClassLevel). st.Unit.getSalary: ceil((baseSalary + Pickpocket + UnitSalaryNeg) x GlobalSalaryDifficulty),
    and only if that is above 0 it adds round(level^2 / SalaryCoefPerLevel) + rank bonus; then the % traits.
    So 0 makes the unit cost nothing, unless Pickpocket or the campaign's starting flaw adds to it (wages.daily)."""
    if not 0 <= n <= 999:
        raise Refuse(tr('base salary must be 0-999'))
    u = unit(ss, uid)
    ss.set(u, 'baseSalary', n)
    ss.note(tr('%s: base salary %d', u['name'], n))


def unit_titles(gd):
    """Titles a unit can carry: counters with path UnitPath and a props.title (st.Unit.counter only counts those per
    unit; st.Unit.getTitleText shows props.titleWoman for women that are not animals, else props.title)."""
    out = {}
    for x in gd.lines('counter'):
        p = x.get('props') or {}
        if x.get('path') == 'UnitPath' and p.get('title'):
            out[x['id']] = x
    return out


def title_text(gd, kind, woman, animal):
    if not kind:
        return None
    t = gd.text('counter', kind, 'props.titleWoman') if woman and not animal else None
    return t or gd.text('counter', kind, 'props.title')


def titles_taken(ss, except_uid=None):
    """{title: unit name} held by the player's other units. Same set as the game's check (st.Unit.counter uses
    GameState.getUnitsWithComptoir: the troop plus the units assigned to trading posts), so one title per company."""
    live = lambda r: ss.objs.get(r.uid) if r is not None else None  # the edited objects, not the loaded ones
    units = [live(r) for p in ss.players() for r in p['allUnits'] or []]
    for o in ss.objs.values():
        if 'assignedUnits' in o.f:
            units += [live(r) for r in (o.f['assignedUnits'].v or [])]
    out = {}
    for u in units:
        if u is not None and u.uid != except_uid and u.f.get('title') is not None and u['title']:
            out.setdefault(u['title'], u['name'])
    return out


def set_title(ss, gd, uid, kind):
    """kind = a counter id from unit_titles to give a title to a unit that has none, or None to remove the title.
    The game (st.Unit.counter) gives a title only to a unit without one, so there is no change, only add or remove.
    Removing zeroes the unit's counter of that title: with the count still at or above props.titleRequired, the game
    would give the title back (and +1 attribute point) the next time the counter goes up."""
    u = unit(ss, uid)
    if 'title' not in u.f:
        raise Refuse(tr('this save has no title field on units'))
    old = u['title']
    if kind:
        if old:
            raise Refuse(tr('%s already has a title: remove it first', u['name']))
        row = unit_titles(gd).get(kind)
        if row is None:
            raise Refuse(tr('%s is not a unit title', kind))
        holder = titles_taken(ss, uid).get(kind)
        if holder:
            raise Refuse(tr('%s already has this title: the game gives each title to one unit only', holder))
        import traitrules
        _, base, _ = class_objs(ss, u)
        ukind = base['kind'] if base is not None else u.get('kind')
        if (row.get('props') or {}).get('notAnimal') and traitrules.body(gd, ukind) != 'human':
            raise Refuse(tr('animals cannot have this title'))
        ss.set(u, 'title', kind)
        ss.note(tr('%s: title %s', u['name'], kind))
        return
    if not old:
        raise Refuse(tr('%s has no title', u['name']))
    ss.set(u, 'title', None)
    zeroed = 0
    for k, entries in (u.get('counterMap') or []):
        if k == old:
            for e in entries:
                if e['count']:
                    e['count'] = 0
                    zeroed += 1
    if zeroed:
        ss.touch(u, 'counterMap')
    ss.note(tr('%s: title %s removed%s', u['name'], old, tr(', counter set to 0') if zeroed else ''))


def ranks(gd):
    """{id: row} of the ranks a unit can hold (sheet rank, without None)."""
    return {x['id']: x for x in gd.lines('rank') if x.get('id') and x['id'] != 'None'}


KNIGHT_CUP = 'G3OrderKnightTool'   # the Cup of the Valiant, the camp tool that names the Knight


def horseman_only(row):
    """Ranks the game never appoints (flag SpecialApply: the Knight). The Cup of the Valiant gives it, and its window
    (ui.win.OrderKnightTool) only takes a Horseman who has no rank and is no prisoner; animals are not listed."""
    return bool((row.get('flags') or 0) & 1)


def rank_holders(ss, except_uid=None):
    """{rank: [unit names]} in the troop: every player's units, as st.player.Simulation.countRanked counts them."""
    out = {}
    for p in ss.players():
        for r in p.get('allUnits') or []:
            u = ss.obj(r)
            if u is not None and u.uid != except_uid and u.get('rank') not in (None, 'None'):
                out.setdefault(u['rank'], []).append(u['name'])
    return out


def set_rank(ss, gd, uid, kind):
    """kind = a rank id, or None to take the rank away. The same as st.Unit.setRank: the rank, and for a Captain the
    flag "had a Captain" (bit 0 of Simulation.flags), the count of days without one back to 0 and the Strategy Table
    learnt; an appointment the game was offering for this rank is used up. rank.max per troop, as in the game.
    What a Captain unlocked stays when the rank goes, also as in the game."""
    u = unit(ss, uid)
    if 'rank' not in u.f:
        raise Refuse(tr('this save has no rank field on units'))
    old = u['rank'] if u['rank'] not in (None, 'None') else None
    if not kind:
        if not old:
            raise Refuse(tr('%s has no rank', u['name']))
        ss.set(u, 'rank', 'None')
        ss.note(tr('%s: rank %s removed', u['name'], gd.name('rank', old)))
        return
    if old:
        raise Refuse(tr('%s already has a rank: remove it first', u['name']))
    row = ranks(gd).get(kind)
    if row is None:
        raise Refuse(tr('%s is not a rank', kind))
    if horseman_only(row):
        import horseman
        if horseman.block(ss, u) is None:
            raise Refuse(tr('only a Horseman can be a %s', gd.name('rank', kind)))
    held, most = rank_holders(ss, uid).get(kind, []), row.get('max', -1)
    if 0 <= most <= len(held):
        raise Refuse(tr('the troop already has its %s: %s', gd.name('rank', kind), ', '.join(held)))
    ss.set(u, 'rank', kind)
    for o in list(ss.objs.values()):
        if o.cls == 'st.player.Simulation':
            if kind == 'Captain' and not o['flags'] & 1:
                ss.set(o, 'flags', o['flags'] | 1)
            if o.get('allowChooseRank') == kind:
                ss.set(o, 'allowChooseRank', None)
        elif o.cls == 'st.player.Progress' and kind == 'Captain':
            for k, c in o.get('counters') or []:
                if k == 'DaysWithoutCaptain' and c['total']:
                    c['total'] = 0
                    ss.touch(o, 'counters')
            learnt = o.get('learntBonuses') or []
            if 'StrategyTableUnlocked' not in learnt:
                ss.set(o, 'learntBonuses', list(learnt) + ['StrategyTableUnlocked'])
    ss.note(tr('%s: rank %s', u['name'], gd.name('rank', kind)))


def _new_trait(ss, u, kind, level=0, xp=0, target=None):
    return ss.new('st.UnitTrait', {'persist': ('Owner', [ss.ref(u.uid)]), 'kind': kind, 'level': level, 'xp': xp,
                                   'hidden': False, 'target': ss.ref(target) if target else None})


def traits(ss, u):
    return [ss.obj(t) for t in (u.get('traits') or [])]


def set_profession(ss, uid, kind, level):
    """One profession at a time, as in game. kind None: no profession."""
    u = unit(ss, uid)
    if not 0 <= level <= 5:
        raise Refuse(tr('profession level must be 0-5'))
    job = ss.obj(u.get('job'))
    if kind is None:
        if job is not None:
            ss.set(u, 'job', None)
            lst = _lst(ss, u, 'traits')
            lst[:] = [t for t in lst if ss.obj(t).uid != job.uid]
            ss.drop(job.uid)
        ss.note(tr('%s: no profession', u['name']))
        return
    jl = list(u.get('jobsLevel') or [])
    if any(k == kind for k, _ in jl):
        jl = [(k, level if k == kind else v) for k, v in jl]
    else:
        jl.append((kind, level))
    ss.set(u, 'jobsLevel', jl)
    if job is not None:
        if job['kind'] != kind:
            ss.set(job, 'kind', kind)
            ss.set(job, 'xp', 0)
        ss.set(job, 'level', level)
    else:
        t = _new_trait(ss, u, kind, level, 0)
        _lst(ss, u, 'traits').append(t)
        ss.set(u, 'job', ss.ref(t.uid))
    ss.note(tr('%s: profession %s %d', u['name'], kind, level))


def add_status(ss, uid, kind, count=1, cancel=1):
    """cancel: how many times its end condition (a Rest) must happen, props.cancelCount as st.Status.makeInf sets it."""
    u = unit(ss, uid)
    if any(ss.obj(x)['kind'] == kind for x in (u.get('status') or [])):
        raise Refuse(tr('%s already has this status', u['name']))
    s = ss.new('st.Status', {'unit': ss.ref(uid), 'kind': kind, 'count': count, 'tempCount': 0, 'sources': [],
                             'cancelCount': cancel})
    _lst(ss, u, 'status').append(s)
    ss.note(tr('%s: status +%s', u['name'], kind))


def remove_status(ss, uid, kind):
    u = unit(ss, uid)
    lst = _lst(ss, u, 'status')
    hit = [x for x in lst if ss.obj(x)['kind'] == kind]
    if not hit:
        raise Refuse(tr('%s has no such status', u['name']))
    lst.remove(hit[0])
    ss.drop(hit[0].uid)
    ss.note(tr('%s: status -%s', u['name'], kind))


def add_trait(ss, uid, kind, target=None):
    u = unit(ss, uid)
    if any(t['kind'] == kind for t in traits(ss, u)):
        raise Refuse(tr('%s already has this trait', u['name']))
    _lst(ss, u, 'traits').append(_new_trait(ss, u, kind, target=target))
    ss.note(tr('%s: trait +%s', u['name'], kind))


def set_trait_target(ss, uid, kind, target):
    """Points trait `kind` of unit uid at unit `target` (Admirer, Bully)."""
    u = unit(ss, uid)
    hit = [t for t in traits(ss, u) if t['kind'] == kind]
    if not hit:
        raise Refuse(tr('%s has no such trait', u['name']))
    ss.set(hit[0], 'target', ss.ref(target))
    ss.note(tr('%s: trait %s now points at %s', u['name'], kind, unit(ss, target)['name']))


def remove_trait(ss, uid, kind):
    u = unit(ss, uid)
    job = ss.obj(u.get('job'))
    if job is not None and job['kind'] == kind:
        raise Refuse(tr('this is the current profession; change it in the Main tab'))
    lst = _lst(ss, u, 'traits')
    hit = [t for t in lst if ss.obj(t)['kind'] == kind]
    if not hit:
        raise Refuse(tr('%s has no such trait', u['name']))
    lst.remove(hit[0])
    ss.drop(hit[0].uid)
    ss.note(tr('%s: trait -%s', u['name'], kind))


def set_trait_level(ss, uid, kind, level):
    """level 0-based, as the game stores it (st.UnitTrait.level); the caller checks the range."""
    u = unit(ss, uid)
    hit = [t for t in traits(ss, u) if t['kind'] == kind]
    if not hit:
        raise Refuse(tr('%s has no such trait', u['name']))
    ss.set(hit[0], 'level', level)
    ss.note(tr('%s: trait %s level %d', u['name'], kind, level + 1))


LINKS = {'pet': ('AnimalOwner', 'Pet'), 'couple': ('Relationship', 'Relationship'), 'twin': ('Twin', 'Twin')}


def link_of(ss, uid, kind):
    """(trait kind on this unit, other unit uid) of an Owner/Pet, Couple or Fated Twin link, else None."""
    for t in traits(ss, unit(ss, uid)):
        if t['kind'] in LINKS[kind]:
            tg = ss.obj(t.get('target'))
            return t['kind'], (tg.uid if tg is not None else None)
    return None


def unlink(ss, uid, kind):
    cur = link_of(ss, uid, kind)
    if not cur:
        raise Refuse(tr('there is no link to remove'))
    tkind, other = cur
    remove_trait(ss, uid, tkind)
    if other in ss.objs:
        back = link_of(ss, other, kind)
        if back and back[1] == uid:
            remove_trait(ss, other, back[0])


def link(ss, a_uid, b_uid, kind):
    """kind 'pet': a = owner, b = pet. kind 'couple': both get Relationship. kind 'twin': both get Twin."""
    if a_uid == b_uid:
        raise Refuse(tr('pick two different units'))
    for x in (a_uid, b_uid):
        if link_of(ss, x, kind):
            unlink(ss, x, kind)
    ta, tb = LINKS[kind]
    add_trait(ss, a_uid, ta, target=b_uid)
    add_trait(ss, b_uid, tb, target=a_uid)


# ---------- relationships
def relation(ss, uid, other):
    for r in unit(ss, uid).get('relations') or []:
        if ss.obj(r['unit']).uid == other:
            return r
    return None


def _set_rel_one(ss, uid, other, level):
    u = unit(ss, uid)
    r = relation(ss, uid, other)
    if r is not None and r['locked']:
        raise Refuse(tr('the game locked this relationship (story)'))
    lst = _lst(ss, u, 'relations')
    if r is None:
        lst.append({'level': level, 'locked': False, 'unit': ss.ref(other), 'xp': 0.0})
    else:
        i = lst.index(r)
        lst[i] = dict(r, level=level, xp=0.0)


def set_relation(ss, a_uid, b_uid, level):
    if not REL_MIN <= level <= REL_MAX:
        raise Refuse(tr('relationship level must be %d..%d', REL_MIN, REL_MAX))
    if a_uid == b_uid:
        raise Refuse(tr('pick two different units'))
    _set_rel_one(ss, a_uid, b_uid, level)
    _set_rel_one(ss, b_uid, a_uid, level)
    ss.note(tr('relationship %s / %s: %d', unit(ss, a_uid)['name'], unit(ss, b_uid)['name'], level))


# ---------- Class and skills
def set_skills(ss, uid, skills):
    u = unit(ss, uid)
    ss.set(u, 'learntSkills', list(skills))
    ss.note(tr('%s: skills %s', u['name'], ', '.join(skills)))


def set_class(ss, uid, kind):
    u = unit(ss, uid)
    _, base, prog = class_objs(ss, u)
    ss.set(base if base is not None else u, 'kind', kind)
    ss.note(tr('%s: class %s', u['name'], kind))


APPEARANCE_KEYS = ('woman', 'set', 'face', 'hair', 'beard', 'skinColor', 'hairColor', 'tattoo', 'tattooColor',
                   'warpaint', 'warpaintColor')
HORSE_KEYS = ('coatColor', 'coatPattern', 'patternColor', 'faceMark', 'legMark')
SPECIAL_COATS = (13,)   # chars/config.json horse.excludeFromGen.colors: never rolled (coat 13 has its own shine)
PINTO_BASE = ((2, (7, 8)), (1, (1, 2, 3, 4, 5, 6)))   # horse.pintoBaseColor: a pinto's base coat


def pinto_base(pattern):
    return next((b for b, ps in PINTO_BASE if pattern in ps), 1)


def horse_options(counts, cur):
    """What a war horse can have, by the game's rules (ent.HorseView.generateSkin, st.player.HorseManager foals):
    coats 1..n without the special coat 13 (kept if the horse has it); a pinto pattern forces its base coat
    (pintoBaseColor) and needs a second coat (patternColor) other than the base; marks 1..n, 0 = none. Values are the
    save's (1-based, 0 = none)."""
    coats = [c for c in range(1, counts['coats'] + 1) if c not in SPECIAL_COATS or c == cur.get('coatColor')]
    pattern = cur.get('coatPattern') or 0
    return {'coats': coats, 'patterns': list(range(0, counts['patterns'] + 1)),
            'pattern_colors': [c for c in coats if c != pinto_base(pattern)] if pattern else [],
            'face_marks': list(range(0, counts['face_marks'] + 1)),
            'leg_marks': list(range(0, counts['leg_marks'] + 1)), 'pinto_base': pinto_base(pattern) if pattern else None}


def horse_look(sd, changes, counts):
    """The skinData of a war horse after `changes` (keys HORSE_KEYS), by the game's rules (horse_options)."""
    if not isinstance(sd, dict):
        sd = {}   # no skin yet (class changed into a horse): the game would roll one, the editor sets it instead
    if not sd.get('coatColor'):
        sd = dict(sd, coatColor=1)   # a plain coat to start from; other keys (an old human look) are left as they are
    bad = [k for k in changes if k not in HORSE_KEYS]
    if bad:
        raise Refuse(tr('unknown coat field %s', ', '.join(bad)))
    new = dict(sd)
    for k, v in changes.items():
        new[k] = int(v)
    pattern = new.get('coatPattern') or 0
    opts = horse_options(counts, sd)
    if pattern not in opts['patterns']:
        raise Refuse(tr('pattern %s does not exist', pattern))
    if pattern:
        if 'coatColor' in changes and 'coatPattern' not in changes and int(changes['coatColor']) != pinto_base(pattern):
            raise Refuse(tr('a pinto keeps its base coat %d: change the pattern colour instead', pinto_base(pattern)))
        new['coatColor'] = pinto_base(pattern)   # the game paints a pinto on its fixed base coat
        cols = horse_options(counts, new)['pattern_colors']
        if new.get('patternColor') not in cols:
            if 'patternColor' in changes:
                raise Refuse(tr('pattern colour %s cannot go on this pattern', new['patternColor']))
            old = sd.get('coatColor')   # turning a plain horse into a pinto: its coat becomes the pattern colour
            new['patternColor'] = old if old in cols else cols[0]
    else:
        new.pop('coatPattern', None)
        new.pop('patternColor', None)
        if 'coatPattern' in changes and sd.get('coatPattern') and 'coatColor' not in changes:
            new['coatColor'] = sd.get('patternColor') or new['coatColor']   # back to plain: the pattern's colour
        if new['coatColor'] not in opts['coats']:
            raise Refuse(tr('coat %s is not one the game gives', new['coatColor']))
    for k, o in (('faceMark', 'face_marks'), ('legMark', 'leg_marks')):
        if new.get(k) not in opts[o] and k in new:
            raise Refuse(tr('%s %s does not exist', k, new[k]))
        if not new.get(k):
            new.pop(k, None)
    return new


def set_horse_look(ss, uid, changes, counts):
    """Coat, pinto pattern and its colour, face and leg marks of a war horse (skinData), game rules as horse_options."""
    u = unit(ss, uid)
    new = horse_look(u.get('skinData'), changes, counts)
    ss.set(u, 'skinData', new)
    ss.note(tr('%s: coat %s', u['name'], ', '.join('%s %s' % (k, new.get(k, 0)) for k in HORSE_KEYS)))


def set_pony_look(ss, uid, tex, counts):
    """Coat of a pony: the unit's skinTextureIndex (0-based, chars/Horse/Horse<n+1>_Albedo)."""
    u = unit(ss, uid)
    if 'skinTextureIndex' not in u.f:
        raise Refuse(tr('this save has no skinTextureIndex on units'))
    tex = int(tex)
    if not 0 <= tex < counts['pony_coats']:
        raise Refuse(tr('pony coat %s does not exist', tex + 1))
    ss.set(u, 'skinTextureIndex', tex)
    ss.note(tr('%s: pony coat %d', u['name'], tex + 1))


def human_look(gd, sd, was_woman, changes):
    """(woman, skinData) after `changes`.

    Sex, face set, face, hair, beard, skin and hair colour, tattoo and war paint (0 = none) with their colours.

    Barber rules (ui.win.UnitCustomize): a sex change sets beard -2 (woman) / -1 (man, no beard) and moves a face the
    new sex lacks to the first face of its set; hairs and colours come from the skin palette.
    Face set and palette follow the game's new-game customizer (ui.win.CustomizeScreen): 'set' (a face set index,
    e.g. Belerion) picks the first face of that set; whenever the face belongs to another palette the palette becomes
    the face's (as every generated unit has), skin and hair colours keep their place in the palette (clamped) and a
    hair the new palette lacks becomes its first hair."""
    bad = [k for k in changes if k not in APPEARANCE_KEYS]
    if bad:
        raise Refuse(tr('unknown appearance field %s', ', '.join(bad)))
    a = gd.appearance()
    new = dict(sd)
    woman = bool(changes.get('woman', was_woman))
    cur_set = gd.face_set(sd['face'])
    want_set = int(changes['set']) if changes.get('set') is not None else cur_set
    faces = gd.set_faces(woman, want_set)
    if not faces:
        raise Refuse(tr('no woman face in that face set') if woman else tr('no man face in that face set'))
    if woman != bool(was_woman):
        new['beard'] = -2 if woman else -1
    if 'face' in changes:
        new['face'] = int(changes['face'])
        if new['face'] not in faces:
            raise Refuse(tr('face %s is not in this unit\'s face set', new['face']))
    elif want_set != cur_set or new['face'] not in faces:
        new['face'] = faces[0]
    old_pal = sd.get('skinPalette') or 0
    pal = a['face_palette'].get(new['face'], old_pal)
    if pal != old_pal:
        new['skinPalette'] = pal
        for k, row in (('skinColor', 'skin'), ('hairColor', 'hair')):
            olds, news = a['palettes'][old_pal][row], a['palettes'][pal][row]
            if news:
                i = olds.index(sd[k]) if sd.get(k) in olds else 0
                new[k] = news[min(i, len(news) - 1)]
    opts = gd.appearance_options(woman, new['face'], pal)
    if 'hair' not in changes and new.get('hair') not in opts['hairs']:
        new['hair'] = next((h for h in opts['hairs'] if h >= 0), -1)
    for k, o in (('hair', 'hairs'), ('beard', 'beards'), ('skinColor', 'skin_colors'), ('hairColor', 'hair_colors')):
        if k in changes:
            new[k] = int(changes[k])
            if new[k] not in opts[o]:
                raise Refuse(tr('%s %s is not offered by the game for this unit', k, new[k]))
    for k, n in (('tattoo', a['tattoo_count']), ('warpaint', a['warpaint_count'])):
        if k in changes:
            new[k] = int(changes[k])
            if not 0 <= new[k] <= n:
                raise Refuse(tr('%s %s is not offered by the game for this unit', k, new[k]))
        ck = k + 'Color'
        if ck in changes:
            new[ck] = int(changes[ck])
            if new[ck] not in a['tattoo_colors']:
                raise Refuse(tr('%s %s is not offered by the game for this unit', ck, new[ck]))
        elif changes.get(k) and new.get(ck) not in a['tattoo_colors'] and a['tattoo_colors']:
            # older saves have no colour of their own (a war paint then takes the tattoo's: ent.UnitView.applySkin)
            new[ck] = new['tattooColor'] if new.get('tattooColor') in a['tattoo_colors'] else a['tattoo_colors'][0]
    return woman, new


def set_appearance(ss, gd, uid, changes):
    """The look of a human unit after `changes`, by the rules of human_look."""
    u = unit(ss, uid)
    sd = u.get('skinData')
    if not isinstance(sd, dict) or 'face' not in sd:
        raise Refuse(tr('this unit has no human appearance data'))
    woman, new = human_look(gd, sd, u.get('woman'), changes)
    if woman != bool(u.get('woman')):
        ss.set(u, 'woman', woman)
    ss.set(u, 'skinData', new)
    what = []
    for k in changes:
        if k == 'set':
            what.append(tr('face set %s', gd.appearance()['sets'][int(changes['set'])]['name']))
        else:
            what.append('%s %s' % (k, changes[k]))
    if new.get('skinPalette') != sd.get('skinPalette'):
        what.append('palette %s' % new.get('skinPalette'))
    ss.note(tr('%s: appearance %s', u['name'], ', '.join(what)))


def set_prisoner_tree(ss, uid, group_type):
    """group_type None: back to the class tree (clears WasCaptured / FromGuardCulprit)."""
    u = unit(ss, uid)
    if group_type:
        # the game's Unit.canBeHorseman / CompatibilityPatcher: a recruited prisoner (WasCaptured or FromGuardCulprit)
        # can never be a Horseman; at load the game removes the Horseman class and the Horse-Riding Manual is refused
        d, _, _ = class_objs(ss, u)
        hm = ss.obj(d.get('horseman')) if d is not None and 'horseman' in d.f else None
        if hm is not None and hm.get('kind'):
            raise Refuse(tr('a recruited prisoner cannot be a Horseman: the game would remove the Horseman class '
                         'and its progress when it loads the save'))
        ss.set(u, 'flags', u['flags'] | FLAG_WAS_CAPTURED)
        ss.set(u, 'wasType', group_type)
        ss.note(tr('%s: prisoner tree %s', u['name'], group_type))
    else:
        ss.set(u, 'flags', u['flags'] & ~FLAG_WAS_CAPTURED & ~FLAG_GUARD_CULPRIT)
        ss.note(tr('%s: class tree', u['name']))


# ---------- prisoners in the troop (flag Prisoner)
TRUST_COUNTER = 'PrisonerTrust'
TRUST_ASKS = 1000   # st.Unit.tryRecruitPrisoner: the counter at 1000 = the prisoner asked to join (recruit dialog)
PRISONER_SLOTS = ('secondaryWeapon', 'horseWeapon', 'left', 'armor', 'helmet', 'trinket0', 'trinket1', 'trinket2',
                  'trinket3')
ITEM_PRISONERS_ONLY = 1 << 9   # item props.flags bit PrisonersOnly (the prisoners' belt accessories)


def is_prisoner(u):
    return bool(u['flags'] & FLAG_PRISONER)


def refuse(why):
    """Raise a refusal from inside an expression (the OPS table)."""
    raise Refuse(why)


def no_prisoner(ss, uid, what):
    """Refuse an edit the game keeps from prisoners (title, links, class and skills)."""
    u = unit(ss, uid)
    if is_prisoner(u):
        raise Refuse(tr('%s is a prisoner: %s', u['name'] or uid, what))
    return u


def trust_limits(gd):
    """(MinPrisonerTrust, MaxPrisonerTrust, MinPrisonerTrustToRecruit) of the game's constant sheet."""
    c = {x.get('id'): x.get('value') for x in gd.lines('constant')}
    return int(c.get('MinPrisonerTrust', -50)), int(c.get('MaxPrisonerTrust', 50)), int(c.get('MinPrisonerTrustToRecruit', 40))


def prisoner_trust(u):
    """The unit's counter PrisonerTrust (what the game shows as Trust), 0 when it has none."""
    for k, entries in (u.get('counterMap') or []):
        if k == TRUST_COUNTER:
            return sum(e['count'] for e in entries)
    return 0


def set_prisoner_trust(ss, gd, uid, n):
    """PrisonerUnitData.setTrust: the unit's counter PrisonerTrust, within MinPrisonerTrust..MaxPrisonerTrust (the
    game's own limits in _increaseTrust). The list `trusts` is the history the game shows; it is left as it is."""
    u = unit(ss, uid)
    if not is_prisoner(u):
        raise Refuse(tr('%s is not a prisoner', u['name'] or uid))
    lo, hi, _ = trust_limits(gd)
    if not lo <= n <= hi:
        raise Refuse(tr('trust must be %d to %d', lo, hi))
    cm = u.get('counterMap')
    if cm is None:
        cm = []
        ss.set(u, 'counterMap', cm)
    for k, entries in cm:
        if k == TRUST_COUNTER and entries:
            entries[0]['count'] = n
            for e in entries[1:]:
                e['count'] = 0
            break
    else:
        cm.append((TRUST_COUNTER, [{'count': n, 'id': TRUST_COUNTER, 'lastConfession': 0, 'unit': None}]))
    ss.touch(u, 'counterMap')
    ss.note(tr('%s: trust %d', u['name'], n))


def _to_inventory(ss, gd, it):
    """An item the unit gave up goes to the party chest; a plain stackable one joins its stack."""
    import invops
    lst = invops._content(ss)
    if it.cls == 'st.Item' and not it.get('flags'):
        for i, e in enumerate(lst):
            if e is None:
                continue
            o = ss.obj(e['k'])
            if o.cls == 'st.Item' and o['kind'] == it['kind'] and not o.get('flags'):
                n = min(invops.MAX_COUNT, e['count'] + 1)
                lst[i] = dict(e, count=n, chk=invops.chk(n))
                ss.drop(it.uid)
                return
        invops._put(ss, gd, lst, {'chk': invops.chk(1), 'count': 1, 'k': it})
        return
    invops._put(ss, gd, lst, {'chk': 0, 'count': 1, 'k': it})


def recruit_prisoner(ss, gd, uid):
    """What the game does when a prisoner of the troop is recruited (Dialog recruit choice, Dialog.hx 1917-1923, then
    st.Unit.makePrisoner(false)): the Prisoner flag goes, a captured unit (WasCaptured) gets the trait Freed, status
    E3Wanted goes, the counter PrisonerTrust goes back to 0 and the trust history is cleared, the weapon (the Chains)
    and every PrisonersOnly item worn go to the party chest. The unit keeps its class and its prisoner tree. The
    editor charges no Influence (the game's dialog does) and leaves the achievement counters alone."""
    u = unit(ss, uid)
    if not is_prisoner(u):
        raise Refuse(tr('%s is not a prisoner', u['name'] or uid))
    fl = u['flags'] & ~FLAG_PRISONER
    ss.set(u, 'flags', fl)
    if any(ss.obj(x)['kind'] == 'E3Wanted' for x in (u.get('status') or [])):
        remove_status(ss, uid, 'E3Wanted')
    for k, entries in (u.get('counterMap') or []):
        if k == TRUST_COUNTER and any(e['count'] for e in entries):
            for e in entries:
                e['count'] = 0
            ss.touch(u, 'counterMap')
    if u.get('trusts'):
        ss.set(u, 'trusts', [])
    w = ss.obj(u.get('weapon'))
    if w is not None:
        ss.set(u, 'weapon', None)
        _to_inventory(ss, gd, w)
    for f in PRISONER_SLOTS:
        it = ss.obj(u.get(f)) if f in u.f else None
        if it is not None and ((gd.items.get(it['kind']) or {}).get('props') or {}).get('flags', 0) & ITEM_PRISONERS_ONLY:
            ss.set(u, f, None)
            _to_inventory(ss, gd, it)
    if fl & FLAG_WAS_CAPTURED and not any(t['kind'] == 'Freed' for t in traits(ss, u)):
        _lst(ss, u, 'traits').append(_new_trait(ss, u, 'Freed'))
    ss.note(tr('%s recruited: no longer a prisoner', u['name']))
