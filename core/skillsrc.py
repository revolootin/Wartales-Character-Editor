"""Where each skill comes from in the game data, and which skills Add skill does not offer.

Sources are read from the data at runtime (so a game update or the mod is followed), the way
docs/Fontes_das_skills.md lists them. Rules chosen by the user on 2026-12-11:
- innate skills of a class (baseSkills without minLevel) that are attacks (props.isAttack): out;
- weapon skills (item.props.skill of a Weapon) that are attacks: out; weapon passives and the other weapon skills
  (Censer Inhalation/Purge, Crossbow Mechanisms, Reload!): out too (user, after review);
- Censer (Thaumaturge) and Crossbow (Arbalist) mechanics: skills whose text or tooltip uses Inhalation, Purge,
  Reload, Loaded or Aim (see mechanic()): offered only to a unit whose tree has them. (Going by class was tried and
  dropped: Thaumaturge / Arbalist trees and their enemy classes also hold generic skills.);
- off-hand items: the active ones out, the passive ones kept;
- accessories / trinkets, animal accessories and horse armour, food, injections, Strategic Plan: out;
- the rest (status, rank, trait, global bonus, part of another skill, battle rules, traps, constant lists,
  enemy AI only, no source at all): out.
A skill that also has a kept source (a class tree, a non-attack innate, a helmet, a shield...) stays.
"""
import re

KEEP = {'Human class tree', 'Specialisation tree', 'Recruited-prisoner tree', 'Recruited-prisoner tree passive',
        'Animal tree', 'War Horse tree', 'Innate (not an attack)',  # Mount skill out: Cart, Battering Ram, Dismount
        'Shield skill', 'Shield passive',
        'Off-hand passive', 'Helmet skill/passive', 'Skill manual'}
PASSIVE_MODES = ('Passive', 'WorldPassive')


def _chain(gd, k):
    out = []
    while k and k not in out:
        out.append(k)
        k = ((gd.classes.get(k) or {}).get('props') or {}).get('parentCategory')
    return out


def is_attack(gd, sk):
    return bool(((gd.skills.get(sk) or {}).get('props') or {}).get('isAttack'))


def is_passive(gd, sk):
    s = gd.skills.get(sk) or {}
    modes = gd.enum_values('skill', 'mode')
    m = s.get('mode')
    return isinstance(m, int) and m < len(modes) and modes[m] in PASSIVE_MODES


def sources(gd):
    """{skill id: {source: [owners]}} for every skill the data names somewhere."""
    if getattr(gd, '_skill_sources', None) is not None:
        return gd._skill_sources
    src = {}

    def add(sk, kind, owner):
        if sk:
            src.setdefault(sk, {}).setdefault(kind, []).append(owner)

    for cid, c in gd.classes.items():
        p = c.get('props') or {}
        horse = 'WarHorse' in _chain(gd, cid)
        for b in c.get('baseSkills') or []:
            sk = b.get('skill')
            if not sk:
                continue
            if b.get('minLevel') is None:
                add(sk, 'Innate attack' if is_attack(gd, sk) else 'Innate (not an attack)', cid)
            elif cid == 'Horseman':
                add(sk, 'Horseman tree', cid)
            elif horse:
                add(sk, 'War Horse tree', cid)
            elif cid == 'Captured':
                add(sk, 'Recruited-prisoner tree', cid)
            elif p.get('isAnimal'):
                add(sk, 'Animal tree', cid)
            elif gd.class_flag(cid, 'IsSpecialized'):
                add(sk, 'Specialisation tree', cid)
            elif gd.class_flag(cid, 'CanRecruit'):
                add(sk, 'Human class tree', cid)
            else:
                add(sk, 'Other class row', cid)
        md = p.get('mountData')
        for x in (md.get('skills') or []) if isinstance(md, dict) else []:
            add(x.get('skill'), 'Mount skill', cid)
    for iid, it in gd.items.items():
        p = it.get('props') or {}
        ch = gd.item_chain(iid)
        for key in ('skill', 'passiveSkill'):
            sk = p.get(key)
            if not sk:
                continue
            if 'Weapon' in ch:
                kind = 'Weapon passive' if key == 'passiveSkill' else (
                    'Weapon attack' if is_attack(gd, sk) else 'Weapon skill (not an attack)')
            elif 'Shield' in ch:
                kind = 'Shield skill' if key == 'skill' else 'Shield passive'
            elif 'LeftHand' in ch or 'Torch' in ch:
                kind = 'Off-hand passive' if key == 'passiveSkill' or is_passive(gd, sk) else 'Off-hand active'
            elif 'Helmet' in ch:
                kind = 'Helmet skill/passive'
            elif 'SkillManual' in ch:
                kind = 'Skill manual'
            elif 'AnimalAccessory' in ch or 'AnimalArmor' in ch:
                kind = 'Animal accessory/armour'
            elif 'Accessory' in ch:
                kind = 'Accessory / trinket'
            elif 'Food' in ch:
                kind = 'Food'
            else:
                kind = 'Other item (%s)' % (ch[0] if ch else '?')
            add(sk, kind, iid)
    for pid, pt in gd.patterns.items():
        for x in pt.get('passiveSkills') or []:
            add(x.get('skill'), 'Recruited-prisoner tree passive', pid)
    for b in gd.lines('battle'):
        for x in (b.get('props') or {}).get('globalSkills') or []:
            add(x.get('skill'), 'Battle rule', b.get('id'))
        for x in b.get('traps') or []:
            add(x.get('kind'), 'Battle trap/object', b.get('id'))
    for sid, s in gd.statuses.items():
        for x in (s.get('props') or {}).get('skills') or []:
            add(x.get('skill'), 'Given by a status', sid)
    for r in gd.lines('rank'):
        for x in r.get('skills') or []:
            add(x.get('skill'), 'Rank', r.get('id'))
    for tid, t in gd.traits.items():
        add((t.get('props') or {}).get('skill'), 'Trait', tid)
    for b in gd.lines('bonus'):
        add((b.get('props') or {}).get('giveSkill'), 'Global bonus', b.get('id'))
    for c in gd.lines('constant'):
        for x in (c.get('props') or {}).get('skills') or []:
            add(x.get('skill'), 'Constant list', c.get('id'))
    for sid, s in gd.skills.items():
        p = s.get('props') or {}
        subs = ((p.get('switchData') or {}).get('switchSkills') or []) + (p.get('replaceSkills') or []) + (
            p.get('fireSkills') or [])
        for x in subs:
            add(x.get('skill'), 'Part of another skill', sid)
    gd._skill_sources = src
    return src


MECH_TOKENS = re.compile(r'\[(Reload|Loaded|Aim|Inhalation\w*)\]|purg|inhal', re.I)  # cdb text is French


def mechanic(gd, sk):
    """Tied to the Censer (Inhalation / Purge) or Crossbow (Reload / Loaded / Aim) mechanics."""
    m = getattr(gd, '_skill_mech', None)
    if m is None:
        m = set()
        for k, s in gd.skills.items():
            tips = ' '.join('[%s]' % (t.get('st') or '') for t in (s.get('props') or {}).get('tooltipStatus') or [])
            if MECH_TOKENS.search((s.get('desc') or '') + ' ' + tips):
                m.add(k)
        m -= CROSSBOW_ONLY  # gated by class instead (only_for)
        gd._skill_mech = m
    return sk in m


# boss / story skills that break outside their fight (user's review of docs/Riscos_das_skills.md, 2026-12-11)
RISKY = {
    # critical: defeat, script error, class change, loss of control
    'FenrisFlee', 'Cart_Move', 'BossPitE1_ReducPassif', 'Transformation', 'FenrisCourageTrigger', 'Famished',
    # high
    'IllSinkYou', 'PiperMarking_Cast', 'PitS1_5_PiperBattle', 'CrawlerSurvival', 'IR2_BeastSpawn_Renfort',
    'Solidarity', 'GluckRenfort', 'Training', 'Pit03Battle03Passive01', 'StasisSleep', 'ThickBoarSkin',
    'DisdainForWeak', 'PitH1_BossLightning', 'FarmedBoar', 'Parthenogenesis', 'SpeciesSurvival',
    # Judgement is a target for NPCs
    'FenrisSeek',
    # medium
    'CallOfTheSwarm', 'IrrationalScreaming', 'SwampGuardian', 'SoilTaint', 'Pit05Battle02Passive02',
    'BossPitE1_Barricades', 'RememberThisAsTheDay', 'ThroatyHowl', 'Immortal', 'Uncontrollable', 'PackSurvival',
    # low: inert outside their boss
    'BeastDisparition', 'WeakPoint', 'MonstrousSkin', 'BrotherUnion', 'UnbreakableBond1', 'UnbreakableBond2',
    'IR2ChampSymbiosis', 'ProtectiveLeaders', 'Pit05Battle04Passive02', 'TerrorAdvantage', 'BloodCollection',
    # tied to one boss
    'ThrillOfTheTrack', 'KogoTargetPassive', 'ToroTargetPassive', 'RatMaster', 'DisturbedMind',
    'GlimmersOfMortality', 'PackLeader', 'BossPitG2_Passif',
    # its Area of Power checks the class: only Kogo and Toro gain from it (user, 2026-12-26)
    'ForGlory',
    # Horseman: the Horseman tree is left out (KEEP) and the rider's Dismount too; the Horseman tab is read only
    'Horse_Dismount',
    # tied to one fight's scenery (Lisbeth's gases, a Pit status, Adelbarth, Pit light/dark)
    'EuphoricAddiction', 'Pit01Battle04Passive02', 'MasterProximity', 'Pit05Battle04Passive01',
    # Momentum only works with the Horseman class (user)
    'MaliciousMomentum', 'MegaloMomentum', 'MomentumPassive',
    # Gwenna's horse skills (Momentum/Stability), out by user 2026-12-11
    'CruelChaos', 'IncreasingPsychosis',
    # Faction Tactics: gives the prisoner's origin passive, Resilience otherwise (user 2026-12-11)
    'S_Captured_12_0',
    # Forest Horror: costs the player's troop Sanity (user 2026-12-11)
    'ForestsHorror',
    # Wild Rage (Erymanthe): Retaliation stacks never leave, near immunity after 5 hits (user 2026-12-11)
    'WildRage',
}


HORSE_ONLY = {'CruelChaos', 'IncreasingPsychosis'}  # Stability (mount) mechanics: war horses only (user)
# Attia's innate Self-Defence Technique / Nimble Shooter (basic shot + Reload): offered to every Crossbow class
# (Crossbowman, its specialisations, Mastering) instead of the tree-only mechanic rule (user 2026-12-12)
CROSSBOW_ONLY = {'SelfDefence', 'ShooterVivacity'}
HUMAN_SRC = {'Human class tree', 'Specialisation tree', 'Recruited-prisoner tree', 'Recruited-prisoner tree passive',
             'Horseman tree', 'Skill manual', 'Helmet skill/passive', 'Shield skill', 'Shield passive', 'Off-hand passive'}
ANIMAL_SRC = {'Animal tree', 'War Horse tree'}


ANIMAL_ONLY_EXTRA = {'WarHorse', 'FerociousBeast', 'DefenseBeast'}  # engine-made (no script): "War Pony" lets the pony fight and wear plating


# Mutation injections whose research the game never offers (user 2026-12-15): not hidden from the catalog.
# Since 2026-12-17 every werewolf skill (all mutations) is given in the Werewolf tab only, never by Add skill: the
# game drops them from any unit that is not in werewolf form (keepsLearntSkill), see is_werewolf_skill.
OFFER_EXTRA = {'ValorVoracity': 'werewolf', 'WerewolfGlowingIris': 'werewolf', 'ChillingHowl': 'werewolf',
               'VitalizedCharge': 'werewolf'}


# Skills of the mod that sit in no tree and that only the editor gives, each to one class (user 2026-12-18).
# Without the mod the id is not in the data, so nothing is offered.
CLASS_ONLY = {'Ragnarok': 'WolfFierce'}

# Prisoner tree skills the game ties to the captured flags (st.Unit.get_isCaptured: WasCaptured / FromGuardCulprit):
# Craftsman (isInArmy) and Faction Tactics (getPrisonerSkill) do not work on any other unit (user 2026-12-19).
CAPTURED_ONLY = {'S_Captured_5_1', 'S_Captured_12_0'}
PRISONER_FALLBACK = 'S_Captured_12_Fallback'   # Resilience


def prisoner_passives(gd, was_type):
    """[(skill, row)]: the faction skills in the tree of a recruited prisoner, as the game adds them
    (st.Unit.getPrisonerBaseSkills, UnitClassData.iterUpgradeSkills): the passives of the pattern of the unit's
    wasType that are marked availableForPrisoner (the noble guards have two that are not), Resilience when the
    pattern has none, at the levels of the constant PrisonerBaseSkillLevels (5 and 10)."""
    levels = next((c.get('values') or [] for c in gd.lines('constant') if c.get('id') == 'PrisonerBaseSkillLevels'), [])
    levels = [int(v.get('value') or 0) for v in levels] or [5, 10]
    pat = ((gd.group_types.get(was_type) or {}).get('props') or {}).get('pattern')
    ps = (gd.patterns.get(pat) or {}).get('passiveSkills')
    if ps is None:
        sk = [PRISONER_FALLBACK] if PRISONER_FALLBACK in gd.skills else []
    else:
        sk = [p['skill'] for p in ps if p.get('skill') and p.get('availableForPrisoner')]
    return list(zip(sk, levels))


STANCE = re.compile(r'AttackStance|DefenseStance|canUse(?:Attack|Defense)Stance|isStanceAttack|newStance')


def stance(gd, sk):
    """Uses the Brawling Weapon Attack / Defence Stance (text, tooltip or script)."""
    m = getattr(gd, '_skill_stance', None)
    if m is None:
        m = set()
        for k, s in gd.skills.items():
            p = s.get('props') or {}
            if STANCE.search((gd.text('skill', k, 'desc') or '') + str(p.get('tooltipStatus') or '') + (s.get('script') or '')):
                m.add(k)
        gd._skill_stance = m
    return sk in m


def only_for(gd, sk):
    """'horse' / 'animal' when Add skill offers the skill only to such units, else None ('animal' = animals that
    are not war horses, user 2026-12-11). Animal only: skills that
    only animals have AND that work outside combat (WorldPassive: equipment slots, food, rests, carrying...) or
    that the engine makes (ANIMAL_ONLY_EXTRA): they could break on a human. Combat passives stay for everyone."""
    if sk in CLASS_ONLY:
        return 'class:' + CLASS_ONLY[sk]
    if sk in CAPTURED_ONLY:
        return 'captured'
    if sk in HORSE_ONLY:
        return 'horse'
    if sk in OFFER_EXTRA:
        return OFFER_EXTRA[sk]
    if sk in CROSSBOW_ONLY:
        return 'Crossbow'
    s0 = sources(gd).get(sk) or {}
    if s0 and set(s0) == {'War Horse tree'}:
        return 'horse'  # War Horse tree (Equine Cunning casts Hoof Strike...): war horses only (user 2026-12-11)
    if stance(gd, sk):
        return 'FistWeapon'  # Attack / Defence Stance: only classes of the Brawling Weapon (user 2026-12-11)
    import traitrules
    s = sources(gd).get(sk) or {}
    human = animal = False
    for k, cls in s.items():
        if k in HUMAN_SRC:
            human = True
        elif k in ANIMAL_SRC:
            animal = True
        elif k == 'Innate (not an attack)':
            for c in cls:
                if traitrules.body(gd, c) == 'human':
                    human = True
                else:
                    animal = True
    if not animal or human:
        return None
    m = gd.skills[sk].get('mode')
    world = isinstance(m, int) and gd.enum_values('skill', 'mode')[m] == 'WorldPassive'
    return 'animal' if world or sk in ANIMAL_ONLY_EXTRA else None


def _horseman_only(gd, s):
    """Every class that has the skill is a Horseman class (weapon Lance: Horseman, Hussar, Dragoon, Cuirassier,
    Black Knight, Mad Noble, the arena riders), and nothing else gives it: tree and specialisations of the
    Horseman master class, unlocked by Horseman quests (user 2026-12-11: Horseman skills out of the app)."""
    classes = [c for k, cs in s.items() if k in ('Horseman tree', 'Specialisation tree', 'Human class tree',
                                                 'Innate (not an attack)') for c in cs]
    if not classes or len(classes) != sum(len(cs) for cs in s.values()):
        return False
    return all(((gd.classes.get(c, {}).get('weaponTypes') or [{}])[0] or {}).get('wp') == 'Lance' for c in classes)


def hidden_reason(gd, sk):
    """Why Add skill leaves this skill out, or None."""
    if sk in RISKY:
        return 'breaks outside its boss fight'
    if sk in OFFER_EXTRA or sk in CLASS_ONLY:
        return None
    s = sources(gd).get(sk)
    if s and _horseman_only(gd, s):
        return 'Horseman (Lance) class skill: only the Horseman class uses it'
    if not s:
        return 'no source in the game data'
    if any(k.startswith('Weapon') for k in s):
        return 'weapon skill (a boss or shield may also have it, as it is that weapon\'s skill)'
    if any(k in KEEP for k in s):
        return None
    return ', '.join(sorted(s))


# ---------- werewolf skills (2026-12-17)
WEREWOLF_FORMS = ('Werewolf', 'WerewolfBear')  # the classes the game reads (Skill.hx 2218-2220)
# the werewolf gene (a hidden status the game draws when the unit becomes a werewolf, st.Unit.initWerewolf) -> form.
# st.Unit.ensureWerewolfClass sets the werewolf class from the gene's props.refUnitClass at every transformation.
WEREWOLF_GENES = {'WerewolfGeneGamma': 'Werewolf', 'WerewolfGeneBeta': 'WerewolfBear'}


def mutations(gd):
    """{skill: mutation item} of the werewolf mutations: Injection items with a skill (the game's
    _werewolfMutationsCache, Skill.hx 2215: Healing Mutation -> Licking Wounds, Synapse Mutation -> Predatory Charge...)."""
    m = getattr(gd, '_ww_mutations', None)
    if m is None:
        m = {}
        for iid, it in gd.items.items():
            sk = (it.get('props') or {}).get('skill')
            if sk and 'Injection' in gd.item_chain(iid):
                m.setdefault(sk, iid)
        gd._ww_mutations = m
    return m


def form_skills(gd):
    """Skills of the werewolf forms' classes (Lycanthrope, Hypertrophied Lycanthrope)."""
    return {b.get('skill') for c in WEREWOLF_FORMS for b in (gd.classes.get(c) or {}).get('baseSkills') or []
            if b.get('skill')}


def is_werewolf_skill(gd, sk, werewolf_unit):
    """The game's test (Skill.hx 2210-2222, used by UnitClassData.keepsLearntSkill): a werewolf skill is a mutation
    skill or a skill of the Werewolf / WerewolfBear classes; Licking Wounds counts only on a werewolf (wolves have it
    too). The werewolf form keeps only these from the unit's learnt skills, every other class drops them."""
    if not werewolf_unit and sk == 'LockingHisWounds':
        return False
    return sk in mutations(gd) or sk in form_skills(gd)
