"""Specialisations: which ones a unit can take, and changing them, by the game's rules read from hlboot.dat.

  - which: UnitClassData.isValidClassUpgrade. A class flagged IsSpecialized with the unit's first weapon type, or, for a
    war horse, any one whose parentCategory chain reaches WarHorse (Light, Striker and Heavy Steed);
  - locked: a class flagged IsLocked counts only once its id is in Progress.unlockedClasses (the whole troop's);
  - DLC: a class with props.feature needs that DLC on every player (GameState.hasFeature). The game writes the DLCs of
    each player in the save (ent.Player.pwtdc) and brings the list up to date every time the save is played;
  - the change (ClassProgressXP.applyClassChange): the base class becomes the specialisation and one level-up choice is
    spent. The first skill of a specialisation comes with the class, it is never in learntSkills;
  - worn armour the new class cannot wear goes to the chest (st.Unit.recoverInvalidEquips, as the game does on a respec).
"""
import invops
import ops
import recruit
from edit import Refuse
from i18n import tr

CLASS_SPECIALISATION = 'ClassSpecialization'   # st.Unit.canLearnSpecialization
EARLY_WEAPONS = ('Axe', 'Mace', 'Sword')   # UnitClassData.hasEarlyClassChange: with the unit flag AllowInvertClass


def props(gd, kind):
    return (gd.classes.get(kind) or {}).get('props') or {}


def chain(gd, kind):
    """The class and its parents (props.parentCategory)."""
    out = []
    while kind and kind not in out:
        out.append(kind)
        kind = props(gd, kind).get('parentCategory')
    return out


def weapon(gd, kind):
    return ((((gd.classes.get(kind) or {}).get('weaponTypes')) or [{}])[0] or {}).get('wp')


def is_spec(gd, kind):
    return gd.class_flag(kind, 'IsSpecialized')


def choices(gd, kind):
    """Every specialisation of the unit's tree but its own, in the game data's order, locked and DLC ones included."""
    wp, horse = weapon(gd, kind), 'WarHorse' in chain(gd, kind)
    return [c for c in gd.classes if c != kind and is_spec(gd, c)
            and ('WarHorse' in chain(gd, c) if horse else bool(wp) and weapon(gd, c) == wp)]


def owned(ss):
    """The DLCs every player of the save has."""
    lists = [set(p.get('pwtdc') or []) for p in ss.players()]
    return set.intersection(*lists) if lists else set()


def needs_dlc(ss, gd, kind):
    f = props(gd, kind).get('feature')
    return bool(f) and f not in owned(ss)


def dlc_skills(ss, gd):
    """{skill: class} of the war horse specialisations closed by a missing DLC."""
    return {b['skill']: c for c in gd.classes if is_spec(gd, c) and 'WarHorse' in chain(gd, c) and needs_dlc(ss, gd, c)
            for b in gd.classes[c].get('baseSkills') or [] if b['skill'] not in innate(gd, 'WarHorse')}


def own_skill(gd, kind):
    """The skill a specialisation comes with: its first one, which the game's tree puts in the class change row
    (UnitClassData.iterClassSpecializations). None for a class that is no specialisation."""
    s = innate(gd, kind)
    return s[0] if s and is_spec(gd, kind) else None


def single_skills(gd, kind):
    """{skill: class}: what each specialisation of the unit's tree comes with. A unit has one of them at a time, the one
    of its class (user 2026-12-24 for war horses, 2026-12-25 for every class): the game gives it by the class and never
    takes it out of learntSkills, so one learnt here would be there twice once the game gives that class."""
    horse, wp = 'WarHorse' in chain(gd, kind), weapon(gd, kind)
    return {own_skill(gd, c): c for c in gd.classes if own_skill(gd, c)
            and ('WarHorse' in chain(gd, c) if horse else bool(wp) and weapon(gd, c) == wp)}


def skill_props(gd, s):
    return (gd.skills.get(s) or {}).get('props') or {}


def unlocks(gd, s):
    """The class a Master Class skill unlocks, or None. st.Unit.learnSkill starts the unlock when the skill is learnt in
    the game; a skill written in the save starts nothing, and its level-up choice would be spent."""
    return skill_props(gd, s).get('unlockClass')


def game_only(gd, s):
    """A tree skill the editor only shows: a Master Class (unlocks), or Class Specialisation, whose whole effect is the
    skill the player picks afterwards in the game (user, 2026-12-26). One already learnt can still be removed."""
    return s == CLASS_SPECIALISATION or bool(unlocks(gd, s))


def _swaps(skills):
    """A Second Weapon skill (WeaponSwapSword...) among them: st.Unit.getEquipSecondaryWeaponSkill."""
    return any(s.startswith('WeaponSwap') for s in skills)


def settle(ss, gd, u, before, new_class=False):
    """What the game does along with learntSkills (st.Unit.learnSkill, forgetSkill and resetSpecialization), after an
    edit that changed the list from `before`."""
    learnt = u.get('learntSkills') or []
    if new_class:   # the skills the class itself gives are not learnt too
        own = innate(gd, (ops.class_objs(ss, u)[1] or u)['kind'])
        if any(s in own for s in learnt):
            learnt = [s for s in learnt if s not in own]
            ss.set(u, 'learntSkills', learnt)
    # a skill that brings a trait (Beast Mastery: Beastmaster) gives and takes it
    has = {t['kind'] for t in ops.traits(ss, u)}
    for s in before:
        t = skill_props(gd, s).get('learnTrait')
        if t in has and s not in learnt:
            ops.remove_trait(ss, u.uid, t)
            has.discard(t)
    for s in learnt:
        t = skill_props(gd, s).get('learnTrait')
        if t and t not in has and s not in before:
            ops.add_trait(ss, u.uid, t)
            has.add(t)
    # the skill picked with Class Specialisation is gone: the game may offer the pick again
    if u.get('specializedSkill') is not None and u['specializedSkill'] not in learnt:
        ss.set(u, 'specializedSkill', None)
    # no Second Weapon skill any more: the weapon goes to the party chest (st.Unit.recoverInvalidEquips)
    it = ss.obj(u.get('secondaryWeapon')) if 'secondaryWeapon' in u.f else None
    if it is not None and not _swaps(learnt) and (new_class or _swaps(before)):
        ss.set(u, 'secondaryWeapon', None)
        _first_weapon(ss, u)
        ops._to_inventory(ss, gd, it)
        ss.note(tr('%s goes to the party chest', gd.name('item', it['kind'])))


def _first_weapon(ss, u):
    """The unit fights with its first weapon again (st.Unit.swapWeapon sets the flag)."""
    if u['flags'] & recruit.bit('UseSecondaryWeapon'):
        ss.set(u, 'flags', u['flags'] & ~recruit.bit('UseSecondaryWeapon'))


def innate(gd, kind):
    return [b['skill'] for b in (gd.classes.get(kind) or {}).get('baseSkills') or [] if b.get('minLevel') is None]


def refuse_dlc(gd, kind):
    raise Refuse(tr('%s belongs to the Knights of Fardensa DLC, and this save was last played without it', gd.name('unitClass', kind)))


def _fits(gd, own, item):
    """f182 (Const.hx 256): the class wears its own kind of armour and every lighter one."""
    t, seen = (gd.items.get(item) or {}).get('type'), []
    while own and own not in seen:
        seen.append(own)
        own = (gd.item_types.get(own) or {}).get('parentType')
    return t in seen


def wears(gd, kind, slot):
    """UnitClassData.getArmorKind / getHelmetKind: the kind the class names, else the type of the first piece it starts
    with (a base class: plain Armor, no helmet at all)."""
    own = props(gd, kind).get(slot + 'Kind')
    for e in [] if own else (gd.classes.get(kind) or {}).get('equipment') or []:
        if e.get(slot):
            return (gd.items.get(e[slot]) or {}).get('type')
    return own


def gear_off(ss, gd, u, kind):
    """[(slot, item)] worn by the unit that the class cannot wear."""
    out = []
    for slot in ('armor', 'helmet'):
        own = wears(gd, kind, slot)
        it = ss.obj(u.get(slot)) if slot in u.f else None
        if it is not None and it['kind'] in gd.items and not _fits(gd, own, it['kind']):
            out.append((slot, it))
    return out


def early_change(gd, flags, kind):
    """UnitClassData.hasEarlyClassChange: an Axe, Mace or Sword class picks its specialisation at level 2. Its skills of
    row 2 come after it, at level 3 (ClassProgressXP.getAllowedUpgrade). A prisoner tree has no specialisation."""
    return bool(flags & recruit.bit('AllowInvertClass')) and weapon(gd, kind) in EARLY_WEAPONS \
        and not _captured(flags)


def shown_row(row, early):
    """The level the game writes beside a row of the tree (UnitInfo.hx 749 and 797), from the row of the game data."""
    return {2: 3, 3: 2}.get(row, row) if early else row


def _turn(gd, u, kind, tree):
    """Place of the specialisation among the level-up choices: the rows before it (ClassProgressXP.getUpgradeLevels)."""
    return len({r for r in tree.values() if 0 < r < (2 if early_change(gd, u['flags'], kind) else 3)})


def spend(ss, gd, u, prog, old, new, tree):
    """The level-up choice a specialisation takes, or gives back when the unit has none any more. A unit that has not
    reached that choice, or is past it, keeps its count: the game reads it as a place in the list of choices."""
    if is_spec(gd, old) == is_spec(gd, new):
        return
    o = prog if prog is not None else u
    n, at = o.get('usedUpgrades'), _turn(gd, u, old, tree)
    if n == (at if is_spec(gd, new) else at + 1):
        n += 1 if is_spec(gd, new) else -1
        if is_spec(gd, new):   # and the choices of the skills learnt here while the specialisation was pending
            rows, filled = _choices(gd, u, old, tree), _filled(_chosen(u, u.get('learntSkills') or []), tree)
            for r in rows[at + 1:]:
                if r in filled and not _too_soon(gd, u, old, o.get('level') or 0, rows, filled, n + 1):
                    n += 1
        ss.set(o, 'usedUpgrades', n)


def early(gd, u, prog, old, tree):
    """The unit has not reached the choice of a specialisation: the game will still ask for one."""
    n = (prog if prog is not None else u).get('usedUpgrades')
    return not is_spec(gd, old) and n is not None and n < _turn(gd, u, old, tree)


def _captured(flags):
    return bool(flags & (recruit.bit('WasCaptured') | recruit.bit('FromGuardCulprit')))


def _choices(gd, u, kind, tree):
    """The level-up choices in the game's order (ClassProgressXP.getUpgradeLevels): the rows of the tree, with None for
    the specialisation, which has no row of its own (its place in the tree, row 3, holds what each one starts with)."""
    has = not _captured(u['flags']) and (weapon(gd, kind) or 'WarHorse' in chain(gd, kind))
    out = sorted({r for r in tree.values() if r > 0 and not (has and r == 3)})
    if has and out:
        out.insert(_turn(gd, u, kind, tree), None)
    return out


def _chosen(u, skills):
    """Without the skill picked with Class Specialisation: it cost no level-up choice and fills no row."""
    return [s for s in skills if s != u.get('specializedSkill')]


def _filled(skills, tree):
    """The rows with a learnt skill."""
    return {tree[s] for s in skills if s in tree}


def _too_soon(gd, u, kind, level, rows, filled, n):
    """With n choices spent the game would pass an empty row for good, or ask for one the unit has no level for, where
    nothing can be picked. ClassProgressXP.getAllowedUpgrade offers the first empty row under the current choice,
    whatever the level, but never the row at the level of the specialisation (Valour skills of Axe, Mace and Sword
    classes), nor any row but the current one to a captured unit."""
    if n >= len(rows):
        return False
    early = early_change(gd, u['flags'], kind)
    gaps = [r for r in rows[:n] if r is not None and r not in filled]
    if gaps and (_captured(u['flags']) or early and 2 in gaps):
        return True
    return bool(gaps) and shown_row(gaps[0], early) > level


def points(ss, gd, u, prog, kind, tree, before, after):
    """Learning a skill of the tree spends its level-up choice, and forgetting the last one of a row gives it back; a
    second skill of a row is free (user, 2026-12-24). The game keeps only the number of choices made (usedUpgrades) and
    works out the pending row from the rows still empty, so only that number changes. Left alone:
      - a choice the specialisation comes before: the game must still ask for the specialisation (`change` settles it);
      - a skill that would make the game lose an empty row, or ask for one above the unit's level (_too_soon)."""
    o = prog if prog is not None else u
    n = o.get('usedUpgrades')
    if n is None:
        return
    start, rows, level = n, _choices(gd, u, kind, tree), o.get('level') or 0
    own = is_spec(gd, kind)
    turn = rows.index(None) if None in rows else -1
    if not own and n <= turn:   # the specialisation is still to be chosen: only the rows before it count
        rows = rows[:turn]
    old, new = _filled(_chosen(u, before), tree) & set(rows), _filled(_chosen(u, after), tree) & set(rows)
    for r in sorted(old - new, reverse=True):
        old.discard(r)
        # its choice was spent if the ones made before it do not use up the count. n - 1 on the specialisation of a
        # unit that has one is left alone: the game would ask for it again, and it offers the empty row anyway
        before_it = sum(1 for x in rows[:rows.index(r)] if x in old or x is None and own)
        if n > before_it and not (own and n - 1 == turn):
            n -= 1
    for r in sorted(new - old):
        old.add(r)
        if n < len(old) + (own and turn >= 0) and not _too_soon(gd, u, kind, level, rows, old, n + 1):
            n += 1
    if n != start:
        ss.set(o, 'usedUpgrades', n)


def change(ss, gd, uid, kind, drops, tree):
    """drops: learnt skills the class cannot have; tree: {skill: row} of the unit before the change."""
    u = ops.unit(ss, uid)
    _, base, prog = ops.class_objs(ss, u)
    old = (base if base is not None else u)['kind']
    if _captured(u['flags']):
        raise Refuse(tr('a unit with a prisoner tree has no specialisation'))
    if kind not in choices(gd, old):
        raise Refuse(tr('%s is not a specialisation of this unit', gd.name('unitClass', kind)))
    if needs_dlc(ss, gd, kind):
        refuse_dlc(gd, kind)
    ops.set_class(ss, uid, kind)
    spend(ss, gd, u, prog, old, kind, tree)
    own = innate(gd, kind)
    learnt = u.get('learntSkills') or []
    if any(s in own or s in drops for s in learnt):
        ss.set(u, 'learntSkills', [s for s in learnt if s not in own and s not in drops])
    if u.get('specializedSkill') in own:   # the extra specialisation skill of Class Specialisation: free again
        ss.set(u, 'specializedSkill', None)
    if drops:
        ss.note(tr('%s: removed skills %s', u['name'], ', '.join(gd.name('skill', s) for s in drops)))
    for slot, it in gear_off(ss, gd, u, kind):
        ss.set(u, slot, None)
        ops._to_inventory(ss, gd, it)
        ss.note(tr('%s goes to the party chest', gd.name('item', it['kind'])))


# ---------- respec (user, 2026-12-26): st.Unit.resetSpecialization, free and without going to the game's trainer
def base_class(gd, kind):
    """The class a specialisation goes back to: the recruitable one with its weapon, or for a horse the class its chain
    starts from. Any other class stays."""
    if not is_spec(gd, kind):
        return kind
    if weapon(gd, kind) is None:
        return chain(gd, kind)[-1]
    return next((c for c in gd.classes if gd.class_flag(c, 'CanRecruit') and weapon(gd, c) == weapon(gd, kind)), kind)


def respec_plan(ss, gd, u, tree):
    """What a respec would do, or None when the unit has nothing to take back. tree: {skill: row}."""
    _, base, prog = ops.class_objs(ss, u)
    old = (base if base is not None else u)['kind']
    new = old if _captured(u['flags']) else base_class(gd, old)
    lost = [s for s in u.get('learntSkills') or [] if tree.get(s, 0) > 0]
    used = (prog if prog is not None else u).get('usedUpgrades') or 0
    left = 1 if is_spec(gd, new) else 0   # as the game counts it
    if new == old and not lost and used <= left:
        return None
    gear = [(slot, it) for slot, it in gear_off(ss, gd, u, new)] if new != old else []
    gear += [(slot, ss.obj(u[slot])) for slot in ('trinket2', 'trinket3') if slot in u.f and u.get(slot) is not None]
    return {'kind': new, 'old': old, 'lost': lost, 'used': left, 'gear': gear}


def respec(ss, gd, u, tree):
    """Every skill of the tree is forgotten and its level-up choice comes back, the class goes back to its base one and
    the choice of a specialisation with it. Skills from outside the tree, attributes and level stay. `settle` does the
    rest (trait of Beast Mastery, second weapon, pick of Class Specialisation)."""
    p = respec_plan(ss, gd, u, tree)
    if p is None:
        raise Refuse(tr('there is nothing to respec'))
    _, base, prog = ops.class_objs(ss, u)
    have = list(u.get('learntSkills') or [])
    if p['kind'] != p['old']:
        ss.set(base if base is not None else u, 'kind', p['kind'])
    if p['lost']:
        ss.set(u, 'learntSkills', [s for s in have if s not in p['lost']])
    ss.set(prog if prog is not None else u, 'usedUpgrades', p['used'])
    ss.note(tr('%s: respec', u['name']))
    for slot, it in p['gear']:
        ss.set(u, slot, None)
        ops._to_inventory(ss, gd, it)
        ss.note(tr('%s goes to the party chest', gd.name('item', it['kind'])))
    settle(ss, gd, u, have, p['kind'] != p['old'])
    _first_weapon(ss, u)
