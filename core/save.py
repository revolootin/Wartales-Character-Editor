"""A Wartales save opened for the character editor: file container (wtsave) + object graph (hxs) + troop view.

Read only for now. Every value keeps its byte range, so later edits can patch the body in place and the result can
be walked again and compared before anything is written.
"""
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import wtsave  # noqa: E402
import hxs  # noqa: E402

# st.UnitFlag bits (from the game code; the enum itself is not in the save because flags are stored as an Int)
FLAGS = {0: 'Dead', 1: 'Prisoner', 4: 'FixedClass', 11: 'WasRenamed', 12: 'AllowInvertClass', 13: 'WasCaptured',
         16: 'PlayerUnit', 22: 'CampReserve', 24: 'FromGuardCulprit'}


class SaveFile:
    def __init__(self, path):
        self.path = path
        self._stamp, self._sha = self._on_disk()   # before reading: a write during the read counts as a change
        self.head, self.meta, self.sig, self.body = wtsave.load(path)
        self.sig_ok = wtsave.signature(self.body) == self.sig
        self.walk = hxs.Walk(self.body)
        self.root = self.walk.run()
        self.objs = self.walk.objs

    def _on_disk(self):
        st = os.stat(self.path)
        with open(self.path, 'rb') as f:
            return (st.st_mtime_ns, st.st_size), hashlib.sha1(f.read()).digest()

    def changed_on_disk(self):
        """True when the file is not the one that was read any more (the game saved again, or it was moved)."""
        try:
            st = os.stat(self.path)
            if (st.st_mtime_ns, st.st_size) == self._stamp:
                return False
            stamp, sha = self._on_disk()
        except OSError:
            return True
        if sha != self._sha:
            return True
        self._stamp = stamp
        return False

    def obj(self, x):
        """Obj for a value that may be an inline Obj, a Ref or None."""
        if isinstance(x, hxs.Ref):
            return self.objs[x.uid]
        return x

    @property
    def player(self):
        return self.obj(self.root['player'])

    def troop(self):
        return [Unit(self, self.obj(u)) for u in (self.player['allUnits'] or [])]

    def all_units(self):
        return [Unit(self, o) for o in self.objs.values() if o.cls == 'st.Unit']


class Unit:
    """Read view of one st.Unit, with the class data the 2026-12-09 update moved into systemData."""

    def __init__(self, save, o):
        self.save, self.o = save, o
        self.cdata = self.base = self.progress = self.horseman = None
        for sysref, data in (o.get('systemData') or []):
            d = save.obj(data)
            if d is not None and d.cls == 'st.unit.UnitClassesData':
                self.cdata = d
                self.base = save.obj(d.get('base'))
                self.progress = save.obj(self.base.get('_progress')) if self.base else None
                self.horseman = save.obj(d.get('horseman'))

    uid = property(lambda s: s.o.uid)
    name = property(lambda s: s.o['name'])
    woman = property(lambda s: s.o['woman'])
    flags = property(lambda s: s.o['flags'])

    @property
    def flag_names(self):
        return [n for b, n in FLAGS.items() if self.flags >> b & 1]

    @property
    def kind(self):
        """Class shown in game: the Horseman block wins when the unit has one."""
        if self.horseman is not None and self.horseman.get('kind'):
            return self.horseman['kind']
        if self.base is not None:
            return self.base['kind']
        return self.o.get('kind')  # saves before the 2026-12-09 update

    @property
    def base_kind(self):
        return self.base['kind'] if self.base is not None else self.o.get('kind')

    def _prog(self, field):
        if self.progress is not None:
            return self.progress[field]
        return self.o.get(field)

    level = property(lambda s: s._prog('level'))
    xp = property(lambda s: s._prog('xp'))
    used_upgrades = property(lambda s: s._prog('usedUpgrades'))
    apt = property(lambda s: s.o['aptitudePoints'])
    used_apt = property(lambda s: s.o['usedAptitudePoints'])
    skills = property(lambda s: s.o['learntSkills'])
    upgrades = property(lambda s: s.o['upgrades'] or [])

    @property
    def traits(self):
        out = []
        for t in self.o['traits'] or []:
            t = self.save.obj(t)
            tgt = self.save.obj(t.get('target'))
            out.append({'uid': t.uid, 'kind': t['kind'], 'target': tgt.uid if tgt is not None else None,
                        'target_name': tgt.get('name') if tgt is not None else None})
        return out

    @property
    def status(self):
        return [self.save.obj(x)['kind'] for x in (self.o['status'] or [])]

    @property
    def profession(self):
        job = self.save.obj(self.o.get('job'))
        if job is None:
            return None, None
        levels = dict(self.o.get('jobsLevel') or [])
        return job['kind'], levels.get(job['kind'], job.get('level'))

    @property
    def relations(self):
        out = []
        for r in self.o.get('relations') or []:
            u = self.save.obj(r['unit'])
            out.append({'uid': u.uid, 'name': u.get('name'), 'level': r['level'], 'xp': r['xp'],
                        'locked': r['locked']})
        return out

    def summary(self):
        job, jl = self.profession
        return {'uid': self.uid, 'name': self.name, 'kind': self.kind, 'base_kind': self.base_kind,
                'level': self.level, 'xp': self.xp, 'apt': self.apt, 'used_apt': self.used_apt,
                'used_upgrades': self.used_upgrades, 'skills': self.skills, 'status': self.status,
                'traits': [(t['kind'], t['target_name']) for t in self.traits], 'job': job, 'job_level': jl,
                'relations': [(r['name'], r['level'], r['xp']) for r in self.relations], 'flags': self.flag_names}


if __name__ == '__main__':
    import json
    sv = SaveFile(sys.argv[1])
    print('signature ok:', sv.sig_ok, '| objects:', len(sv.objs))
    for u in sv.troop():
        print(json.dumps(u.summary(), ensure_ascii=False))
