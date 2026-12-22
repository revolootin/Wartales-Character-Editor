"""The daily wage of a companion, as the game computes it.

Read from hlboot.dat (2026-12-22):
- st.Unit.getSalary (Unit.hx 3139-3163): n = ceil((baseSalary + trait Pickpocket + global bonus UnitSalaryNeg)
  x GlobalSalaryDifficulty). Only when n > 0: + round(level^2 / SalaryCoefPerLevel) + the rank's salaryBonus. Then
  ceil(n x p / 100), p = 100 + Risk Premium - Freed Prisoner - Volunteer + bonus Unit_Salary_Percent (skill Craftsman)
  + Horseman_SalaryFactor for a Horseman. No clamp.
- UnitSalaryNeg comes only from a flaw picked at the start of the campaign (GameState.options.bonuses, startChoice
  Malus6): with it, or with Pickpocket, a unit of base salary 0 is still paid.
- Game.getConstByDifficulty (239-264): options.difficultySim -1..2 is the difficulty 0..3 of the data.
Not counted: UnitSalaryReduction (two banner Resolutions, a trading post offer), which the game applies when it adds
up the wages of the troop, not on the unit's own sheet.
"""
import math

import ops
from itemstats import hround


def _const(gd, cid, sim, default):
    r = next((x for x in gd.lines('constant') if x.get('id') == cid), {})
    for v in r.get('valueDifficulty') or []:
        if v['difficulty'] == sim + 1:
            return v['value']
    return r.get('value', default)


def _bonus(props, kind):
    return sum(b.get('value') or 0 for b in (props or {}).get('bonuses') or []
               if isinstance(b, dict) and b.get('bonus') == kind)


def _trait_values(ss, gd, u):
    rows = {x.get('id'): x.get('props') or {} for x in gd.lines('trait')}
    out = {}
    for t in ops.traits(ss, u):
        p = rows.get(t['kind']) or {}
        if t['kind'] not in out and p.get('value') is not None:
            out[t['kind']] = p['value'] * ((t.get('level') or 0) if p.get('hasLevel') else 1)
    return out


def daily(ss, gd, u, level, horseman):
    """{'daily': n, 'extras': [{'n', 'name', 'start'}]}: extras = what the game adds to the base salary."""
    opt = ss.g.root.get('options') or {}
    sim = opt.get('difficultySim')
    sim = 0 if sim is None else sim
    tv = _trait_values(ss, gd, u)
    extras = []
    if tv.get('Pickpocket'):
        extras.append({'n': tv['Pickpocket'], 'name': gd.name('trait', 'Pickpocket'), 'start': False})
    picked = set(opt.get('bonuses') or [])
    for c in gd.lines('startChoice'):
        n = _bonus(c.get('props'), 'UnitSalaryNeg') if c.get('id') in picked else 0
        if n:
            extras.append({'n': n, 'name': (gd.text('startChoice', c['id'], 'desc') or '').strip(' .…'), 'start': True})
    n = math.ceil((u['baseSalary'] + sum(x['n'] for x in extras)) * _const(gd, 'GlobalSalaryDifficulty', sim, 1))
    if n > 0:
        rank = next((x for x in gd.lines('rank') if x.get('id') == u.get('rank')), {})
        n += hround(level * level / _const(gd, 'SalaryCoefPerLevel', sim, 4)) + (rank.get('salaryBonus') or 0)
    p = 100 + tv.get('RiskPremium', 0) - tv.get('Freed', 0) - tv.get('Volunteer', 0)
    p += sum(_bonus((gd.skills.get(s) or {}).get('props'), 'Unit_Salary_Percent') for s in u.get('learntSkills') or [])
    if horseman:
        p += _const(gd, 'Horseman_SalaryFactor', sim, 0)
    return {'daily': math.ceil(n * p / 100), 'extras': extras}
