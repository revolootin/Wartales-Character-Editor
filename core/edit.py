"""Edit engine: changes are made on the object graph, the whole body is written again by hxs.Writer, then the new
body is walked and compared with the original, object by object and field by field.

Why the whole graph: in an hxbit stream an object's body sits where it is mentioned first. A new reference (a trait
pointing to another unit, a relationship...) can change which mention is first, and that can cascade. Writing the
graph again puts every body at its new first mention, so no change can leave a dangling or forward reference.
An unchanged graph gives back the original bytes exactly (tested on every save available).

Verification refuses the result when: it does not read back, an object changed class, a field changed that the edit
did not declare, an object appeared that was not declared, or one disappeared that was not declared.
"""
from i18n import tr
import datetime
import os
import shutil
import time

import hxs
import wtsave


class Refuse(Exception):
    pass


def norm(v):
    """Comparable form of a value; an inline body and a bare reference to the same object compare equal."""
    if isinstance(v, (hxs.Obj, hxs.Ref)):
        return ('#', v.uid)
    if isinstance(v, hxs.Dyn):
        return ('D', v.tag, norm(v.v))
    if isinstance(v, list):
        return ('[', tuple(norm(x) for x in v))
    if isinstance(v, tuple):
        return ('(', tuple(norm(x) for x in v))
    if isinstance(v, dict):
        return ('{', tuple((k, norm(x)) for k, x in v.items()))
    if isinstance(v, float) and v != v:
        return 'nan'
    return v


class Session:
    """Changes on one save. `g` is a private, mutable walk of the save body."""

    def __init__(self, save):
        self.save = save
        self.g = hxs.Walk(save.body)
        self.g.run()
        self.objs = self.g.objs
        self.expect = set()     # (uid, field) or (uid, '*')
        self.new_uids = set()
        self.gone = set()
        self.log = []
        self.me = None          # uid of the player whose company is edited (co-op saves); None = the save's own
        self._next = max(save.objs) + 1

    # ---------- graph helpers
    def obj(self, x):
        if x is None:
            return None
        return self.objs[x.uid] if isinstance(x, hxs.Ref) else x

    def players(self):
        """Every player of the save: one, or up to four in a co-op save (GameState.players)."""
        out = [self.obj(p) for p in self.g.root.get('players') or []]
        main = self.obj(self.g.root['player'])
        return out if main is None or any(p is main for p in out) else [main] + out

    def player(self):
        """The ent.Player whose units and inventory are edited."""
        return self.objs[self.me] if self.me in self.objs else self.obj(self.g.root['player'])

    def get(self, o, field):
        return o.f[field].v

    def set(self, o, field, value):
        if field not in o.f:
            raise Refuse(tr('%s has no field %s', o.cls, field))
        o.f[field] = hxs.Value(value, None, None)
        self.expect.add((o.uid, field))

    def touch(self, o, field):
        """Declare a field changed in place (a list mutated)."""
        self.expect.add((o.uid, field))

    def new(self, cls, fields):
        sc = self.g.h.schemas.get(cls)
        if sc is None:
            raise Refuse(tr('class %s is not used by this save, cannot create one', cls))
        missing = [n for n, t in sc['fields'] if n not in fields]
        if missing:
            raise Refuse(tr('new %s: missing %s', cls, missing))
        o = hxs.Obj(cls, self._next, None)
        self._next += 1
        for n, t in sc['fields']:
            o.f[n] = hxs.Value(fields[n], None, None)
        self.objs[o.uid] = o
        self.new_uids.add(o.uid)
        return o

    def ref(self, uid):
        return hxs.Ref(uid)

    def drop(self, uid):
        """Declare that an object leaves the save (it is no longer referenced)."""
        self.gone.add(uid)

    def note(self, label):
        self.log.append(label)

    # ---------- result
    def body(self):
        return hxs.write_body(self.g)

    def verify(self, new):
        try:
            w = hxs.Walk(new)
            w.run()
        except Exception as ex:
            raise Refuse(tr('the changed save does not read back: %s', ex))
        old = self.save.objs
        # the original never changes (edits go to the private walk self.g): its compared form is kept between steps
        cache = self.save.__dict__.setdefault('_norm', {})
        spans = [(old[u].b, old[u].e) for u in self.gone if u in old]
        for uid, o in old.items():
            n = w.objs.get(uid)
            if n is None:
                # a dropped object takes with it the objects whose bodies were inside it (and nowhere else)
                if uid not in self.gone and not any(b <= o.b and o.e <= e for b, e in spans):
                    raise Refuse(tr('object #%d (%s) would disappear', uid, o.cls))
                continue
            if n.cls != o.cls:
                raise Refuse(tr('object #%d changed class %s -> %s', uid, o.cls, n.cls))
            if (uid, '*') in self.expect:
                continue
            for f, v in o.f.items():
                if (uid, f) in self.expect:
                    continue
                a = cache.get((uid, f), cache)  # the dict itself marks "not computed yet" (None is a value)
                if a is cache:
                    a = cache[(uid, f)] = norm(v.v)
                if a != norm(n.f[f].v):
                    raise Refuse(tr('unexpected change: %s #%d field %s', o.cls, uid, f))
        for uid in w.objs:
            if uid not in old and uid not in self.new_uids:
                raise Refuse(tr('unexpected new object #%d (%s)', uid, w.objs[uid].cls))
        return w

    def result(self):
        new = self.body()
        self.verify(new)
        return new

    @property
    def changed(self):
        return bool(self.log)


def make_backup(path, backup_dir=None):
    """Copy a save (and meta.sav) to a time-stamped backup; returns its path."""
    folder = os.path.dirname(os.path.abspath(path))
    backup_dir = backup_dir or os.path.join(folder, 'chareditor_backups')
    while True:
        stamp = datetime.datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
        dst = os.path.join(backup_dir, '%s_%s' % (stamp, os.path.basename(path)))
        if not os.path.exists(dst):
            break
        time.sleep(0.2)    # two in the same second: never write over a backup
    try:
        os.makedirs(backup_dir, exist_ok=True)
        shutil.copy2(path, dst)
        meta = os.path.join(folder, 'meta.sav')
        if os.path.exists(meta):
            shutil.copy2(meta, dst + '.meta.sav')
    except OSError as ex:
        raise Refuse(tr('cannot make the backup (%s); the save was not changed', ex.strerror or ex))
    return dst


def restore_backup(src, path):
    """Put a backup back as the save `path`. The backup is read whole first, and the save that is there now gets a
    backup of its own, so this can be undone too. Only the save: meta.sav is shared by every campaign (tutorials seen,
    regions unlocked), and an old copy would take back what was unlocked since. Returns the new backup's path or None."""
    try:
        head, meta, sig, body = wtsave.load(src)
        hxs.Walk(body).run()
    except Exception as ex:
        raise Refuse(tr('this backup cannot be read (%s); nothing was changed', getattr(ex, 'strerror', None) or tr('the file is damaged')))
    bak = make_backup(path) if os.path.exists(path) else None
    tmp = path + '.chareditor.tmp'
    try:
        shutil.copyfile(src, tmp)    # not copy2: a save restored now is the newest one in the game's list
        os.replace(tmp, path)
    except OSError as ex:
        raise Refuse(tr('cannot write the save (%s); the save was not changed', ex.strerror or ex))
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return bak


def backup_and_write(save, new_body, backup_dir=None):
    """Copy the save (and meta.sav) to a time-stamped backup, write the new body to a temporary file next to the
    save, read it back, and only then put it in place of the save (os.replace, all at once): a crash or power cut
    while writing leaves the original save whole. Returns the backup path."""
    dst = make_backup(save.path, backup_dir)
    tmp = save.path + '.chareditor.tmp'
    try:
        wtsave.save(tmp, save.head, save.meta, new_body)
        try:
            ok = wtsave.load(tmp)[3] == new_body
        except Exception:
            ok = False
        if not ok:
            raise Refuse(tr('the written file did not read back the same; the save was not changed'))
        os.replace(tmp, save.path)
    except OSError as ex:
        raise Refuse(tr('cannot write the save (%s); the save was not changed', ex.strerror or ex))
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return dst
