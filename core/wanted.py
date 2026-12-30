"""The Wanted panel of the Resources tab (user 2026-12-27): how wanted the troop is, and the two ways to undo it.

Read in the game code (st.player.Wanted, saved in GameState.systems):
- current = Suspicion, 0 to WantedMaxValue (600). Wanted Level (getWantedLevel) = 0 under WantedActiveStart (100), then one
  more every 100, up to WantedMaxLevel (5). active = the Guard is after the troop: on from 100, off again only under
  WantedActiveStop (50), so it can be on with level 0.
- reasons (theft, place, fine) and usedStolenItems = the fine; delay = a pause before the hunt starts.
- currentHeretic is another gauge, the Inquisition's: not touched here.
- Paying the Guard calls reset(): reasons, usedStolenItems, delay, current and active. clear() does the same.
- The question "You will be wanted by the Guard for this theft. Are you sure...?" (ItemSlot.hx:558) is asked only while
  the counter WantedDuration ("Hours spent being Wanted", st.player.Progress.counters) is 0 and the troop is not
  wanted: after the first hour as wanted it never comes back. reset() takes the counter back to 0.
- maxReached (the gauge was full once) gives an achievement when Suspicion gets to 0: switched off here, so that the
  editor does not hand it out.
"""
from i18n import tr
from edit import Refuse
import invops

HOURS = 'WantedDuration'


def _system(ss, name):
    return next((s for s in map(ss.obj, ss.g.root['systems'] or []) if s is not None and s.cls == 'st.player.' + name), None)


def _hours(ss):
    """The counter's own dict in the save, or None when nothing was counted yet."""
    p = _system(ss, 'Progress')
    return next((c for k, c in (p.get('counters') or []) if k == HOURS), None) if p is not None else None


def state(ss, gd):
    """None when the save has no such gauge."""
    w = _system(ss, 'Wanted')
    if w is None:
        return None
    start, top, levels = (int(invops._constant(gd, c)) for c in ('WantedActiveStart', 'WantedMaxValue', 'WantedMaxLevel'))
    cur, c = w['current'], _hours(ss)
    return {'suspicion': int(cur), 'max': top, 'level': min(levels, 1 + int((cur - start) // start)) if cur >= start else 0,
            'levels': levels, 'active': bool(w['active']), 'hours': c['total'] if c is not None else 0,
            'clean': not _dirty(w)}


def _dirty(w):
    return bool(w['current'] or w['active'] or w['reasons'] or w['usedStolenItems'] or w['delay'])


def _clear(ss):
    w = _system(ss, 'Wanted')
    if w is None:
        raise Refuse(tr('this save has no Suspicion gauge'))
    dirty = _dirty(w)
    if dirty:
        for f, v in (('reasons', []), ('usedStolenItems', 0.0), ('delay', 0.0), ('current', 0.0), ('active', False),
                     ('maxReached', False)):
            if w.get(f) != v:
                ss.set(w, f, v)
    return dirty


def clear(ss):
    if not _clear(ss):
        raise Refuse(tr('the troop is not wanted and has no Suspicion'))
    ss.note(tr('Suspicion and fines set to 0'))


def reset(ss):
    dirty, c = _clear(ss), _hours(ss)
    if c is not None and (c['total'] or c['current']):
        c['total'] = c['current'] = 0
        ss.touch(_system(ss, 'Progress'), 'counters')
    elif not dirty:
        raise Refuse(tr('the troop was never wanted in this save'))
    ss.note(tr('Suspicion, fines and wanted hours set to 0, the theft warning comes back'))


def value(ss):
    """For the list of the Save window (core/changes.py)."""
    w, c = _system(ss, 'Wanted'), _hours(ss)
    return (w['current'], w['active'], len(w['reasons'] or []), w['usedStolenItems'], w['delay']) if w is not None else None, \
        c['total'] if c is not None else 0
