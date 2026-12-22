"""Which traits a unit can be given, and what the editor says about them.

Body of a unit (from its base class in the game data):
  human   - not props.isAnimal
  horse   - war horses: props.mountData (the classes a rider mounts)
  pack    - the Pony: an animal with armorKind HorseArmor (carries loads, stays in the reserve; fights only with War Pony)
  animal  - every other animal

Trait column `gen` (flags the game uses when it rolls traits): Animal=1, NotAnimal=2, TwoHand=4, OneHand=8, Shield=16,
Bow=32, FistWeapon=64, HorseOnly=128. HorseOnly traits go to horses and horses get only those.

Left out of the Add list (refused by add_trait as well):
  - traits with `done: false` in the game data: unfinished, their texts and effects do not match;
  - traits with no effect at all in the game data;
  - professions (Main tab), ship crew posts and tavern posts and specialities (they belong to the boat and the tavern);
  - personalities (the game rolls one per unit and reads it for dialogs);
  - traits that need a target: Owner / Pet, Couple and Fated Twin are set in Links;
  - Werewolf (the curse runs on more than the trait) and traits with a placeholder text.
Kept with a warning: story rewards, traits the game sets and clears itself, confession rewards.
"""

from i18n import N, tr

GEN = {'Animal': 1, 'NotAnimal': 2, 'TwoHand': 4, 'OneHand': 8, 'Shield': 16, 'Bow': 32, 'FistWeapon': 64,
       'HorseOnly': 128}
WEAPON_TEXT = {4: N('a two-handed weapon'), 8: N('a one-handed weapon'), 16: N('a shield'), 32: N('a bow'),
               64: N('brawling weapons')}

PERSONALITY = {'PersCompassionate', 'PersAggressive', 'PersPragmatic', 'PersOptimist', 'PersAnimal', 'PersDefault',
               'PersLycan'}
CREW = {'Pilot', 'Gunner', 'Watchman', 'OarsmenChief', 'CrewFisherman'}
TAVERN_POST = {'Inkeeper', 'TavernGuard', 'TavernUnassigned'}
LINKS = {'AnimalOwner', 'Pet', 'Relationship', 'Twin'}
NEEDS_TARGET = set()              # traits that need a unit the game picks (none left: Fated Twin is a link)
# traits pointed at one companion (st.UnitTrait.target; their text names it as ::target::): given with the companion
# picked under Relationship and link traits, not from the Add trait list (user 2026-12-20)
TARGETED = {'Admirer', 'Bully'}
RESERVE = 1 << 6                  # unitClass flag IsReserve: the unit stays in the reserve (Pony, Pig)
NO_EFFECT = {'EnemyBurned', 'Nyctophobic', 'FreeFromHeleth', 'FreeFromGunbald'}
SPECIAL = {'Werewolf': N('The werewolf curse runs on more than this trait (class, transformation, personality).'),
           'Horseman': N('Placeholder trait of the game (its text is "TODO").')}
ONLY_WITH = {'WerewolfEasyTransform': 'Werewolf'}
# Opened to more bodies than the game gives the trait to (user's choice). The effect is plain data (no script), so it
# works the same on these bodies.
EXTRA_BODIES = {'GreatVitality': ['human']}
EXTRA_TEXT = {'GreatVitality': N('The game gives it only to animals (bears and random animal traits). On a human it '
                                 'works the same: +100% Health from Constitution.')}

WARN = {
    'story': ('HelethEnemy', 'GunbaldEnemy', 'HelethSoulmate', 'GunbaldSoulmate', 'RogueApothecary', 'BardBorn',
              'WarBard', 'PeopleProtector', 'SonOfTrader', 'FormerIncompetent', 'Orthodoxe', 'Apostat', 'LuckyBandit',
              'ReformedCharacter', 'PeopleHero', 'MasterExterminator', 'DisciplinedTracker', 'Trustworthy',
              'SisbertBereaved', 'WolfKiller', 'BaneOfSeas', 'DeadDrunk', 'DeathDefying', 'Protector', 'EsmaSecond',
              'EsmaDamnedSoul', 'Invisible', 'Lucky', 'PopularSinger', 'ActivistSinger', 'Bitter', 'CareerChange',
              'OrderKnight', 'HotTempered'),
    'state': ('Enduring', 'Allergic', 'Addict', 'Betrayed', 'Depressed', 'Desperate', 'Cold', 'Infected', 'Fat'),
    'system': ('Vegetarian', 'Tamer', 'Bellicose', 'Trader', 'Incongruous', 'Educated', 'Freed', 'Follower',
               'Sociopathe', 'Carnivorous', 'GreatVitality'),
    'confession': ('Watching', 'Protected', 'Valiant'),
    'targeted': ('Admirer', 'Bully'),
}
WARN_TEXT = {
    'story': N('A story or quest reward. Adding it by hand skips the event that gives it.'),
    'state': N('The game sets and clears this trait itself (needs, plague, mood). It may change again on its own.'),
    'system': N('Given by a game system (diet, taming, trading, freeing). The game may add or remove it on its own.'),
    'confession': N('Comes from a confession event.'),
    'targeted': N('In the game it comes from a confession event between two companions.'),
}
WARN_OF = {t: k for k, ts in WARN.items() for t in ts}


def body(gd, kind):
    p = (gd.classes.get(kind) or {}).get('props') or {}
    if not p.get('isAnimal'):
        return 'human'
    if p.get('mountData') or p.get('parentCategory') == 'WarHorse':
        return 'horse'
    if p.get('armorKind') == 'HorseArmor':
        return 'pack'
    return 'animal'


def hidden_reason(gd, tid):
    """Why a trait is left out of the Add list, or None."""
    t = gd.traits.get(tid)
    if t is None:
        return N('not in the game data')
    p = t.get('props') or {}
    if t.get('done') is False:
        return N('unfinished in the game data (its text and effect do not match)')
    if tid in gd.professions:
        return N('a profession: set it in the Main tab')
    if tid in CREW:
        return N('a ship crew post')
    if tid in TAVERN_POST or p.get('tavern') or tid.startswith('Tavern'):
        return N('a tavern post or speciality')
    if tid in PERSONALITY:
        return N('a personality')
    if tid in LINKS:
        return N('set it in Links')
    if tid in NEEDS_TARGET:
        return N('needs a unit the game pairs with it')
    if tid in TARGETED:
        return N('pick the companion under Relationship and link traits')
    if tid in NO_EFFECT:
        return N('has no effect in the game data')
    if tid in SPECIAL:
        return SPECIAL[tid]
    return None


def bodies(gd, tid):
    """Bodies the trait fits."""
    g = (gd.traits.get(tid) or {}).get('gen') or 0
    if g & GEN['HorseOnly']:
        return ['horse']
    out = ['human', 'animal', 'pack']
    if g & GEN['NotAnimal'] or g & (4 | 8 | 16 | 32 | 64):
        out = ['human']
    if g & GEN['Animal']:
        out = ['animal', 'pack']
    return out + [b for b in EXTRA_BODIES.get(tid, []) if b not in out]


def info(gd, tid):
    """Fields the interface shows for a trait: fits, warning, weapon note."""
    g = (gd.traits.get(tid) or {}).get('gen') or 0
    weapon = [tr(v) for k, v in WEAPON_TEXT.items() if g & k]
    w = WARN_OF.get(tid)
    warn = EXTRA_TEXT.get(tid) or (WARN_TEXT[w] if w else None)
    return {'bodies': bodies(gd, tid), 'warn': tr(warn) if warn else None,
            'weapon': tr('The game gives it only to units that use %s.', tr(' or ').join(weapon)) if weapon else None,
            'only_with': ONLY_WITH.get(tid)}


def check_add(gd, tid, kind, have):
    """Reason to refuse giving trait tid to a unit of class kind that has the traits `have`, or None."""
    r = hidden_reason(gd, tid)
    if r:
        return tr(r)
    b, fits = body(gd, kind), bodies(gd, tid)
    if b not in fits:
        if b == 'horse':
            return tr('horses only get horse traits')
        return {'horse': tr('a horse trait (horses only)'), 'human': tr('a trait for humans only')}.get(
            fits[0], tr('a trait for animals only'))
    need = ONLY_WITH.get(tid)
    if need and need not in have:
        return tr('only for units with %s', gd.name('trait', need))
    return None


def twin_group(gd, kind):
    """'horse' for the units that can be Fated Twins (war horses), else None. Horses only, without the
    Pony, since 2026-12-19 (user); from 2026-12-17 the Pony, humans and other animals could be twins too.
    The game itself gives the trait (gen HorseOnly) only to twin foals (ent.p.HorseGarnisonManager.nextBreedingStep,
    FoalTwinPercent); its script (skill TraitTwin, onBeginAction: twin adjacent -> both get TwinAdjacent) has no
    body check. A twin link already in a save between other units is still shown and can be removed."""
    return 'horse' if body(gd, kind) == 'horse' else None


def link_ok(gd, kind_a, kind_b, link):
    """Reason to refuse a link, or None. pet: a = owner (human), b = pet (an animal; not a war horse).
    The game's pet event (confession ConfessionAnimalFriendship) takes any companion that is not humanoid and not of
    the WarHorse family (condition Unit_IsClass = st.Unit.isCategory, parentCategory chain), so the Pony can be a pet;
    it fights only with War Pony (st.Unit.isInArmy) and a pet is controlled while its owner is alive in the battle
    (battle.Unit.isAnimalControlled). Read 2026-12-17."""
    a, b = body(gd, kind_a), body(gd, kind_b)
    if link == 'pet':
        if a != 'human':
            return tr('the owner must be a human')
        if b not in ('animal', 'pack'):
            return {'human': tr('the pet must be an animal'),
                    'horse': tr('horses cannot be pets (the game leaves war horses out of the pet event)')}[b]
        return None
    if link == 'twin':
        if not (twin_group(gd, kind_a) and twin_group(gd, kind_b)):
            return tr('twins are two war horses')
        return None
    if a != 'human' or b != 'human':
        return tr('a couple is two humans')
    return None


# ---------- statuses offered in Main > Status
# Everything that works outside battle (user, 2026-12-21; until then only the rank statuses); battle-only ones stay out.
# The game keeps battle statuses in the same list and, when a battle ends (battle/Battle.hx 4512-4519), cancels every
# one except: props.persistent, injuries (props.injury) and those that end with a Rest (props.cancelOn = DailyRest).
# Offered: those, plus the ones the game itself gives outside battle (camp events, goals, camp tools, meals), which
# last until the next battle ends.
DAILY_REST = 7                   # status@props.cancelOn
DUEL, ARENA = 8, 32              # status@props.flags: captain duels, G3 arena tournament
CAMP_GIVEN = {'Fury', 'Vivacity', 'AnimalMarkedBonus', 'Roughen'}  # by the code: CampFire.hx 1237, Simulation.hx 812-820
STATUS_OUT = {
    'PitS1_4_Purifier',          # acts only when its unit (an enemy of the pit fights) dies in battle
    'WerewolfTransformed', 'WerewolfGeneGamma', 'WerewolfGeneBeta',  # the Werewolf tab and the game handle these
    'Plagued_Madness',           # the game sets it with a second class (st.Unit.madness), from Infection - Starving
}
# Kept (user 2026-12-21): a unit at 0 Health stays on the field only with Dying (or WillpowerDying), and taking
# either away saves it from death, which on Extreme cannot be undone. The editor never removes them.
KEEP_STATUS = {'Dying', 'WillpowerDying'}
PRISONER_STATUS = {'PrisonerWatched', 'CaptureWanted', 'E3Wanted', 'Whipped', 'Whiplash'}
ANIMAL_STATUS = {'Fierce', 'Juvenile', 'BeastInfluence'}   # their texts and the game's use are for animals
HUMAN_STATUS = {'HairGrowing', 'Plagued', 'Plagued_Starved', 'Plagued_Injured', 'WerewolfInfected', 'NoHorses',
                'NextHorseRelationMalus', 'CaptainOffended'}
HORSE_STATUS = {'StabilityWound'}
PLAGUE_STATUS = {'Plagued', 'Plagued_Starved', 'Plagued_Injured', 'Plagued_Madness'}
STATUS_NOTE = {'Champion': N('Elite is the status of enemy elites: several skills in one round, damage over time reduced.'),
               'WerewolfInfected': N('At the next Rest the game picks the kind (Lycanthrope or Hypertrophied Lycanthrope).')}


def _given_outside(gd):
    """Statuses the data gives outside battle: camp events (confessions), goals, activities, camp tools."""
    got = getattr(gd, '_status_given', None)
    if got is None:
        got = set(CAMP_GIVEN)

        def walk(v):
            if isinstance(v, dict):
                for k, x in v.items():
                    if k == 'status' and isinstance(x, list):
                        got.update(y.get('inf') or y.get('status') for y in x if isinstance(y, dict))
                    walk(x)
            elif isinstance(v, list):
                for x in v:
                    walk(x)
        for sh in ('confessions', 'goal', 'activity'):
            for row in gd.lines(sh):
                walk(row)
        for it in gd.items.values():
            t = it.get('tool') or {}
            got.update((t.get('statusOnRest'), t.get('statusRestAdjacent')))
        gd._status_given = got
    return got


def status_lasts(gd, sid):
    """How long a status given in the editor stays: 'mark' (what the unit is: Leader, Elite, Noble...), 'kept', 'injury', 'rest', 'battle' (until the next battle ends),
    or None for one that exists only in battle."""
    p = (gd.statuses.get(sid) or {}).get('props') or {}
    if (p.get('flags') or 0) & (DUEL | ARENA):
        return None
    if p.get('cancelOn') == DAILY_REST or sid == 'NoHorses':  # Cannot Ride: 5 Rests, its own counter and text
        return 'rest'
    if p.get('injury') is not None:
        return 'injury'
    if p.get('persistent'):
        # not called "ranks" in the editor: the game's ranks are Captain, Knight... (user, 2026-12-21)
        return 'mark' if set(p) == {'persistent', 'important'} and sid not in PRISONER_STATUS | {'Tired'} else 'kept'
    return 'battle' if sid in _given_outside(gd) else None


def status_offer(gd, sid):
    """Bodies a status can be given to, or None when it is not offered."""
    if sid not in gd.statuses or sid in STATUS_OUT or not gd.text('status', sid) or not status_lasts(gd, sid):
        return None
    if sid in ANIMAL_STATUS:
        # ponies too: the game only asks st.Unit.isAnimal (beast roar, CampFire.hx 1599 and 1655, UnitView.hx 590)
        return ['animal', 'pack']
    if sid in HORSE_STATUS:
        return ['horse']
    if sid in HUMAN_STATUS or sid in PRISONER_STATUS:
        return ['human']
    return ['human', 'animal', 'pack', 'horse']


def status_count(gd, sid):
    """Applications to start with: Cannot Ride counts the Rests left (the game gives 5)."""
    return int((gd.statuses[sid].get('props') or {}).get('value') or 1) if sid == 'NoHorses' else 1


def status_refusal(gd, sid, body, prisoner, werewolf, have):
    """Why this unit cannot get a status, or None."""
    fits = status_offer(gd, sid)
    name = gd.name('status', sid)
    if not fits:
        return tr('%s exists only in battle, or the game sets it by itself', name)
    if body not in fits:
        return tr({'human': N('%s is for humans only'), 'horse': N('%s is for horses only')}.get(
            fits[0], N('%s is for animals only')), name)
    if sid in PRISONER_STATUS and not prisoner:
        return tr('%s is for prisoners only', name)
    # st.Unit.canBeWerewolf / canBePlagued: the Plague and lycanthropy exclude each other
    if sid == 'WerewolfInfected' and (werewolf or PLAGUE_STATUS & set(have)):
        return tr('%s: not for a werewolf or a unit with the Plague', name)
    if sid in PLAGUE_STATUS and (werewolf or 'WerewolfInfected' in have):
        return tr('%s: not for a werewolf or a unit infected with lycanthropy', name)
    return None


def status_note(gd, sid):
    out = [tr(STATUS_NOTE[sid])] if sid in STATUS_NOTE else []
    last = status_lasts(gd, sid)
    if last == 'rest' and sid != 'NoHorses':
        n = ((gd.statuses[sid].get('props') or {}).get('cancelCount')) or 1
        out.append(tr('It ends with the next Rest.') if n == 1 else tr('It ends after %s Rests.', n))
    elif last == 'injury' and gd.statuses[sid]['props']['injury'] in (1, 5):  # wounds; the others say their own end
        out.append(tr('It stays until it is healed.'))
    elif last == 'battle':
        out.append(tr('It lasts until the end of the next battle this unit fights, as when the game gives it at camp.'))
    return ' '.join(out) or None


def trait_levels(gd, tid):
    """Number of levels of a trait that has them (horse traits: 4), else 0. Professions are leveled in Main."""
    if tid in gd.professions:
        return 0
    n = len(((gd.traits.get(tid) or {}).get('props') or {}).get('levels') or [])
    return n if n > 1 else 0
