"""The editor's API for the interface (pywebview js_api). Every method returns plain JSON data.

Edits are recorded as (operation, args, text, what it changes: changes.slots). Undo replays the list without the last one on a fresh session from the
loaded file, so every state the user sees is one the verifier accepted. Saving verifies the whole result against the
file, makes a backup, writes, and reads it back.
"""
from i18n import N, tr
import i18n
import base64
import ctypes
import glob
import os
import re
import threading
import traceback
from ctypes import wintypes

import addons
import backups
import banner
import bench
import changes
import classrules
import dismiss
import edit
import gamedata
import gear
import horseman
import invops
import itemsrc
import itemstats
import ops
import order
import origin
import preview
import traitrules
import recruit
import save as savemod
import skillsrc
import spec
import support
import unmod
import wages
import wanted

ATTRS_UP = ['Strength', 'Dexterity', 'Constitution', 'Willpower', 'CritHitPercent', 'Movement']

OPS = {
    'set_level': lambda a, ss, gd, x: ops.set_level(ss, *x),
    'set_apt': lambda a, ss, gd, x: ops.set_apt(ss, *x),
    'set_salary': lambda a, ss, gd, x: ops.set_base_salary(ss, *x),
    'set_appearance': lambda a, ss, gd, x: (a._need_body(x[0], 'human'), ops.set_appearance(ss, gd, *x)),
    'set_horse_look': lambda a, ss, gd, x: (a._need_body(x[0], 'horse'),
                                            ops.set_horse_look(ss, x[0], x[1], a._previewer().animal_counts())),
    'set_pony_look': lambda a, ss, gd, x: (a._need_body(x[0], 'pony'),
                                           ops.set_pony_look(ss, x[0], x[1], a._previewer().animal_counts())),
    'set_money': lambda a, ss, gd, x: invops.set_money(ss, gd, *x),
    'wanted_clear': lambda a, ss, gd, x: wanted.clear(ss),
    'wanted_reset': lambda a, ss, gd, x: wanted.reset(ss),
    'set_banner_logo': lambda a, ss, gd, x: banner.set_logo(ss, x[0], a._banner_available()),
    'set_attr': lambda a, ss, gd, x: ops.set_attribute_ups(ss, *x),
    'set_will_roll': lambda a, ss, gd, x: ops.set_will_roll(ss, gd, *x),
    'rename': lambda a, ss, gd, x: ops.rename(ss, *x),
    'set_title': lambda a, ss, gd, x: ((x[1] and ops.no_prisoner(ss, x[0], tr('the game gives prisoners no title'))),
                                       ops.set_title(ss, gd, *x)),
    'set_rank': lambda a, ss, gd, x: ((x[1] and ops.no_prisoner(ss, x[0], tr('the game gives prisoners no rank'))),
                                      ops.set_rank(ss, gd, *x)),
    'move_unit': lambda a, ss, gd, x: order.move(ss, gd, *x),
    'set_origin': lambda a, ss, gd, x: (a._need_body(x[0], 'human'), origin.set_origin(ss, gd, *x)),
    'set_profession': lambda a, ss, gd, x: ops.set_profession(ss, *x),
    'add_status': lambda a, ss, gd, x: a._add_status(*x),
    'trait_level': lambda a, ss, gd, x: a._trait_level(*x),
    'remove_status': lambda a, ss, gd, x: ((x[1] in skillsrc.WEREWOLF_GENES and ops.refuse(
        tr('the werewolf gene sets the werewolf form: change it in the werewolf tab'))),
        (x[1] in traitrules.KEEP_STATUS and ops.refuse(tr('%s cannot be removed: the battle decides whether this unit lives or dies',
                                                          gd.name('status', x[1])))), ops.remove_status(ss, *x)),
    'add_trait': lambda a, ss, gd, x: a._add_trait(*x),
    'remove_trait': lambda a, ss, gd, x: ops.remove_trait(ss, *x),
    'target_trait': lambda a, ss, gd, x: a._target_trait(*x),
    'link': lambda a, ss, gd, x: a._link(*x),
    'unlink': lambda a, ss, gd, x: ops.unlink(ss, *x),
    'set_relation': lambda a, ss, gd, x: ops.set_relation(ss, *x),
    'set_skills': lambda a, ss, gd, x: (ops.no_prisoner(ss, x[0], tr('recruit it first to change its class and skills')),
                                        a._set_skills(*x)),
    'make_werewolf': lambda a, ss, gd, x: a._make_werewolf(*x),
    'cure_werewolf': lambda a, ss, gd, x: a._cure_werewolf(*x),
    'set_morale': lambda a, ss, gd, x: invops.set_morale(ss, gd, *x),
    'make_horseman': lambda a, ss, gd, x: horseman.make(ss, gd, *x),
    'remove_horseman': lambda a, ss, gd, x: horseman.remove(ss, gd, *x),
    'horse_skill': lambda a, ss, gd, x: horseman.set_skill(ss, gd, *x),
    'horse_active': lambda a, ss, gd, x: horseman.set_active(ss, gd, *x),
    'inv_move': lambda a, ss, gd, x: invops.move(ss, gd, *x),
    'inv_sort': lambda a, ss, gd, x: invops.sort(ss, gd, *x),
    'inv_layer_add': lambda a, ss, gd, x: invops.add_layer(ss, gd, *x),
    'inv_layer_remove': lambda a, ss, gd, x: invops.remove_layer(ss, gd, *x),
    'inv_oil_add': lambda a, ss, gd, x: invops.add_oil(ss, gd, *x),
    'inv_oil_remove': lambda a, ss, gd, x: invops.remove_oil(ss, gd, *x),
    'inv_seal_add': lambda a, ss, gd, x: invops.add_seal(ss, gd, *x),
    'inv_seal_remove': lambda a, ss, gd, x: invops.remove_seal(ss, gd, *x),
    'set_ww_form': lambda a, ss, gd, x: a._set_ww_form(*x),
    'set_ww_skills': lambda a, ss, gd, x: (ops.no_prisoner(ss, x[0], tr('recruit it first to change its class and skills')),
                                           a._set_ww_skills(*x)),
    'set_class': lambda a, ss, gd, x: a._set_class(*x),
    'set_spec': lambda a, ss, gd, x: a._set_spec(*x),
    'respec': lambda a, ss, gd, x: a._respec(*x),
    'set_tree': lambda a, ss, gd, x: (ops.no_prisoner(ss, x[0], tr('recruit it first to change its class and skills')),
                                      a._set_tree(*x)),
    'set_trust': lambda a, ss, gd, x: ops.set_prisoner_trust(ss, gd, *x),
    'recruit_prisoner': lambda a, ss, gd, x: ops.recruit_prisoner(ss, gd, *x),
    'inv_quality': lambda a, ss, gd, x: invops.set_quality(ss, *x),
    'inv_level': lambda a, ss, gd, x: invops.set_item_level(ss, *x),
    'inv_count': lambda a, ss, gd, x: invops.set_count(ss, *x),
    'inv_remove': lambda a, ss, gd, x: invops.remove(ss, *x),
    'inv_launder': lambda a, ss, gd, x: invops.launder(ss, *x),
    'inv_repair': lambda a, ss, gd, x: invops.repair(ss, *x),
    'inv_duplicate': lambda a, ss, gd, x: invops.duplicate(ss, gd, *x),
    'inv_add': lambda a, ss, gd, x: invops.add(ss, gd, *x),
    'inv_replace': lambda a, ss, gd, x: invops.replace_kind(ss, gd, *x),
    'inv_pattern': lambda a, ss, gd, x: invops.create_pattern(ss, gd, *x),
    'inv_seal': lambda a, ss, gd, x: invops.create_seal(ss, gd, *x),
    'inv_tint': lambda a, ss, gd, x: invops.set_tint(ss, gd, *x),
    'inv_dye': lambda a, ss, gd, x: invops.set_dye(ss, gd, *x),
    'recruit': lambda a, ss, gd, x: recruit.recruit(ss, gd, *x),
    'stable': lambda a, ss, gd, x: recruit.stable_unit(ss, gd, x[0], x[1], x[2], a._previewer().animal_counts()),
    'human': lambda a, ss, gd, x: recruit.human_unit(ss, gd, *x),
    'animal': lambda a, ss, gd, x: recruit.animal_unit(ss, gd, *x, a._previewer().animal_counts()),
    'revive': lambda a, ss, gd, x: recruit.revive(ss, gd, *x),
    'dismiss': lambda a, ss, gd, x: dismiss.dismiss(ss, gd, *x),
    'set_out': lambda a, ss, gd, x: bench.set_out(ss, gd, *x),
    'gear_to_chest': lambda a, ss, gd, x: gear.to_chest(ss, gd, *x),
    'unmod': lambda a, ss, gd, x: unmod.apply(ss, gd, a._banner_dir()),
}


class Step(tuple):
    """(op, args, text, what it changes) and the player it was made for (co-op saves; None = the save's own)."""
    me = None

    def __new__(cls, me, *step):
        s = tuple.__new__(cls, step)
        s.me = me
        return s


class _Proc(ctypes.Structure):
    _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD),
                ('th32DefaultHeapID', ctypes.c_size_t), ('th32ModuleID', wintypes.DWORD),
                ('cntThreads', wintypes.DWORD), ('th32ParentProcessID', wintypes.DWORD),
                ('pcPriClassBase', wintypes.LONG), ('dwFlags', wintypes.DWORD), ('szExeFile', wintypes.WCHAR * 260)]


def game_running():
    """Is Wartales.exe open? Asked every few seconds by the interface, so Windows is asked directly (a few ms)."""
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    for f in (k.Process32FirstW, k.Process32NextW):
        f.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Proc)]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = k.CreateToolhelp32Snapshot(2, 0)     # TH32CS_SNAPPROCESS
    if snap in (None, ctypes.c_void_p(-1).value):
        return False
    try:
        p = _Proc(dwSize=ctypes.sizeof(_Proc))
        more = k.Process32FirstW(snap, ctypes.byref(p))
        while more:
            if p.szExeFile.lower() == 'wartales.exe':
                return True
            more = k.Process32NextW(snap, ctypes.byref(p))
    finally:
        k.CloseHandle(snap)
    return False


def _is_game(folder):
    return bool(folder) and os.path.isfile(os.path.join(folder, 'res.pak'))


def _game_in(folder):
    """The Wartales folder for a folder the player picked: itself, one above it, or inside a Steam library."""
    for p in (folder, os.path.join(folder, 'Wartales'), os.path.join(folder, 'common', 'Wartales'),
              os.path.join(folder, 'steamapps', 'common', 'Wartales'), os.path.dirname(folder)):
        if _is_game(p):
            return os.path.normpath(p)
    return None


def _whole(x):
    """The numbers of an edit as whole numbers (2.0 -> 2); every number of a save the editor sets is one."""
    if isinstance(x, float):
        if not x.is_integer():
            raise edit.Refuse(tr('Type a whole number, without decimals.'))
        return int(x)
    if isinstance(x, (list, tuple)):
        return [_whole(v) for v in x]
    if isinstance(x, dict):
        return {k: _whole(v) for k, v in x.items()}
    return x


# when each switchSkill of a switch skill is used (from its getSwitchSkillIdx script)
SWITCH_WHEN = {'SvenSwitch': [N('While the unit has Armor'), N('No Armor, Health above 50%'), N('No Armor, Health at 50% or less')]}


class Api:
    def __init__(self, game_dir=gamedata.DEFAULT_GAME):
        self._game_dir = game_dir
        self._lock = threading.RLock()  # see _locked at the end of the file
        self._data = None
        self._sv = None
        self._ss = None
        self._done = []
        self._orig = None
        self._net = []
        self._icons = {}
        self._addons = []
        self._error = None      # the last one, for Support info

    # ---------- helpers
    def _ok(self, **kw):
        kw['ok'] = True
        return kw

    def _err(self, ex):
        if isinstance(ex, edit.Refuse):
            return {'ok': False, 'error': str(ex)}
        self._error = support.describe(ex)
        return {'ok': False, 'error': tr('Unexpected error: %s', ex), 'trace': traceback.format_exc()}

    def _gd(self):
        if self._data is None:
            self._data = gamedata.GameData(self._game_dir, extra_paks=addons.extra_paks(self._game_dir))
            self._addons = addons.load(self._data)
        return self._data

    # ---------- startup
    def init(self):
        try:
            langs = i18n.languages()
            pick = i18n.use(i18n.setting('language'), langs)
            if not _is_game(self._game_dir):    # the interface asks for the folder (choose_game)
                return self._ok(no_game=True, languages=i18n.public(langs), language=i18n.current(), texts=i18n.texts())
            if self._data is None:
                self._complete_icons()              # before the game's files are indexed
            try:
                gd = self._gd()
                gd.set_lang(pick['game_language'] if pick else 'en')
            except Exception as ex:     # the folder is right, its files are not: say so instead of asking for it again
                self._data = None
                self._error = support.describe(ex)
                return self._ok(unreadable=getattr(ex, 'pak', None) or 'res.pak', folder=self._game_dir,
                                why=getattr(ex, 'why', None) or '%s: %s' % (type(ex).__name__, ex),
                                languages=i18n.public(langs), language=i18n.current(), texts=i18n.texts())
            return self._ok(game_dir=self._game_dir, paks=gd.paks.used, missing=gd.missing, data_pak=gd.data_pak, mod=unmod.found(gd, self._addons, self._banner_dir()), languages=i18n.public(langs),
                            language=i18n.current(), texts=i18n.texts(),
                            addons=[a['name'] + (' (%s)' % a['error'] if a.get('error') else '') for a in self._addons
                                    if not a.get('language') or a.get('error')],
                            saves=self.list_saves()['saves'], save_folder=self._saves_dir(), cleaned=self._clean_backups(self._saves_dir()))
        except Exception as ex:
            return self._err(ex)

    def choose_game(self):
        """Folder dialog for the Wartales folder; a good one is kept for the next start. The interface then starts
        again from init()."""
        import webview
        r = webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER, directory=self._game_dir or '')
        return self._use_game(r[0]) if r else self._ok(path=None)

    def _use_game(self, folder):
        p = _game_in(os.path.normpath(folder))
        if p is None:
            return {'ok': False, 'error': tr('Wartales is not in this folder: %s. Pick the folder that has Wartales.exe '
                                             'and res.pak in it.', folder)}
        i18n.save_setting('game', p)
        with self._lock:
            self._game_dir = p
            self._data = self._sv = self._ss = self._preview = None
            self._done, self._icons, self._addons = [], {}, []
        return self._ok(path=p)

    def support_info(self):
        """The text of the Support info window (core/support.py). Works without a game folder and without a save, and
        does not wait for another call on the save."""
        try:
            sv, save = self._sv, None
            if sv is not None:
                m = re.search(rb'saveVersioni(\d+)', sv.meta)
                save = m.group(1).decode() if m else 'unknown', os.path.basename(os.path.dirname(sv.path)).lower() == 'beta'
            return self._ok(text=support.text(self._game_dir, self._data, [a['name'] for a in self._addons if not a.get('language')],
                                              save, i18n.current(), self._error))
        except Exception as ex:
            return self._err(ex)

    def status(self):
        """Asked every few seconds: is the game open, and did the open save change on the disk? Never waits: while
        another call works on the save (a Save being written, for one) `changed` is None: not known now."""
        changed = None
        if self._lock.acquire(blocking=False):
            try:
                changed = self._sv is not None and self._sv.changed_on_disk()
            finally:
                self._lock.release()
        return self._ok(game=game_running(), changed=changed)

    # ---------- backups (core/backups.py)
    def _saves_dir(self):
        return os.path.join(self._game_dir, 'save')

    def _backups_of(self):
        """The folder whose backups are shown: the open save's, else the game's."""
        return os.path.dirname(os.path.abspath(self._sv.path)) if self._sv is not None else self._saves_dir()

    def _days(self):
        d = i18n.setting('backup_days', backups.DEFAULT_DAYS)
        return d if d in backups.DAYS else backups.DEFAULT_DAYS

    def _clean_backups(self, folder):
        return backups.delete(folder, backups.old(folder, self._days()))

    def backup_list(self):
        d = self._backups_of()
        return self._ok(rows=backups.rows(d), days=self._days(), choices=list(backups.DAYS),
                        folder=os.path.join(d, backups.FOLDER))

    def backup_delete(self, names):
        d = self._backups_of()
        n = backups.delete(d, names)
        return dict(self.backup_list(), deleted=n)

    def backup_restore(self, name):
        """Puts a backup back in place of its save. The save there now gets a backup first. When it is the open save, or
        none is open, it is opened."""
        try:
            d = self._backups_of()
            t = backups.target(d, name)
            if t is None:
                raise edit.Refuse(tr('this backup is not there any more'))
            if game_running():
                raise edit.Refuse(tr('Wartales is running. Close the game before going back to a backup.'))
            src, path = t
            mine = self._sv is None or os.path.normcase(os.path.abspath(self._sv.path)) == os.path.normcase(os.path.abspath(path))
            bak = edit.restore_backup(src, path)
            return self._ok(path=path, save=os.path.basename(path), mine=mine, backup=os.path.basename(bak) if bak else None)
        except Exception as ex:
            return self._err(ex)

    def backup_old(self, days):
        """How many backups a new limit would delete at once (asked before backup_days)."""
        return self._ok(count=len(backups.old(self._backups_of(), days)))

    def backup_days(self, days):
        if days not in backups.DAYS:
            return {'ok': False, 'error': tr('Unexpected error: %s', days)}
        i18n.save_setting('backup_days', days)
        n = self._clean_backups(self._backups_of())
        return dict(self.backup_list(), deleted=n)

    def set_lang(self, code):
        """Language of the editor and of the game texts, from a language add-on (core/i18n.py)."""
        try:
            langs = i18n.languages()
            pick = i18n.use(code, langs)
            if pick:
                i18n.save_setting('language', pick['code'])
            if _is_game(self._game_dir):
                self._gd().set_lang(pick['game_language'] if pick else 'en')
            return self._ok(languages=i18n.public(langs), language=i18n.current(), texts=i18n.texts())
        except Exception as ex:
            return self._err(ex)

    def list_saves(self):
        """The saves of the game, newest first. The beta version of the game keeps its own in save\\beta
        (GameState.hx:770): they are listed too, with `beta`."""
        out, d = [], self._saves_dir()
        for folder, beta in ((d, False), (os.path.join(d, 'beta'), True)):
            for p in glob.glob(os.path.join(glob.escape(folder), '*.dat')):
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                if st.st_size > 10000:
                    out.append({'path': p, 'name': os.path.basename(p), 'mtime': st.st_mtime, 'beta': beta})
        out.sort(key=lambda x: -x['mtime'])
        return self._ok(saves=out, folder=d)

    def pick_file(self):
        import webview
        w = webview.windows[0]
        r = w.create_file_dialog(webview.OPEN_DIALOG, directory=os.path.join(self._game_dir, 'save'),
                                 file_types=(tr('Wartales save') + ' (*.dat)', tr('All files') + ' (*.*)'))
        return self._ok(path=r[0] if r else None)

    def open(self, path):
        before = self._sv, self._ss, self._done
        try:
            self._gd()
            sv = savemod.SaveFile(path)
            self._sv, self._ss, self._done = sv, edit.Session(sv), []
            return self._ok(**self.state(), **self._fill_icon())    # write() ends here too
        except Exception as ex:
            # the save that was open stays open, with its changes
            self._sv, self._ss, self._done = before
            self._error = support.describe(ex)
            why = ex.strerror if isinstance(ex, OSError) and ex.strerror else str(ex) if isinstance(ex, edit.Refuse) else ''
            return {'ok': False, 'unreadable': os.path.basename(path), 'why': why, 'kept': self._sv is not None,
                    'error': tr('%s could not be opened.', os.path.basename(path)), 'trace': traceback.format_exc()}

    # ---------- state for the interface
    def state(self):
        ss, gd = self._ss, self._data
        troop = [self._card(ss.objs[x]) for x in order.units(ss, gd)]   # as the player arranged it in the game
        log = self._net = self._changes()
        players = ss.players()
        return {'player': ss.player().uid,
                'players': [{'uid': p.uid, 'name': p.get('name') or tr('Player %s', n + 1), 'units': len(p['allUnits'] or [])}
                            for n, p in enumerate(players)] if len(players) > 1 else [],
                'file': self._sv.path, 'troop_name': ss.g.root.get('troopName'), 'troop': troop, 'can_order': order.can_move(ss),
                'werewolf_name': gd.name('trait', 'Werewolf'),
                'log': log, 'changed': bool(log), 'steps': len(self._done), 'sig_ok': self._sv.sig_ok}

    def _changes(self):
        """What Save would really change (changes.summary): clicks that ended where they began are not listed."""
        if not self._done:
            return []
        if self._orig is None or self._orig.save is not self._sv:
            self._orig = edit.Session(self._sv)      # the save as opened, never edited
        return changes.summary(self._done, self._orig, self._ss, self._data)

    def _kind_level(self, u):
        """(class, base class, level, xp): the base class is the one shown; the Horseman block has its own tab."""
        _, base, prog = ops.class_objs(self._ss, u)
        kind = base['kind'] if base is not None else u.get('kind')
        level = prog['level'] if prog is not None else u.get('level')
        xp = prog['xp'] if prog is not None else u.get('xp')
        return kind, kind, level, xp

    def _body(self, u):
        """What the unit's current class draws: 'human', 'horse' (war horses), 'pony' or 'animal'. A unit whose class
        was changed keeps the skin data of its old body (a human turned into a wolf still has a face and hair)."""
        kind = self._kind_level(u)[0]
        if kind == 'Pony':   # the game checks the class name (ent.UnitView.applyAnimalSkin)
            return 'pony'
        b = traitrules.body(self._data, kind)
        return 'animal' if b == 'pack' else b

    def _need_body(self, uid, body):
        if self._body(ops.unit(self._ss, uid)) != body:
            raise edit.Refuse(tr('this appearance does not fit the unit\'s current class'))

    def _previewer(self):
        if getattr(self, '_preview', None) is None or self._preview.gd is not self._gd():
            self._preview = preview.Preview(self._gd())
        return self._preview

    def _appearance(self, u):
        """Current look and what the game's barber offers (gamedata.appearance_options); for war horses and ponies
        their coat and the game's choices (kind 'horse' / 'pony'); None for other units."""
        sd = u.get('skinData')
        body = self._body(u)
        if body in ('horse', 'pony'):
            # a unit whose class was changed into a horse may have no coat yet: the game rolls one the first time it
            # shows the horse (st.Unit.getSkinData -> HorseView.generateSkin; a pony's coat comes from its uid)
            try:
                counts = self._previewer().animal_counts()
            except Exception:
                return None
            if body == 'pony':
                if 'skinTextureIndex' not in u.f:
                    return None
                tex = u.get('skinTextureIndex')
                return {'kind': 'pony', 'pony': 1, 'tex': tex, 'unset': tex is None,
                        'options': {'coats': list(range(counts['pony_coats']))}}
            sdd = sd if isinstance(sd, dict) else {}
            cur = {k: sdd.get(k) or 0 for k in ops.HORSE_KEYS}
            return dict(cur, kind='horse', horse=1, unset=not sdd.get('coatColor'),
                        options=ops.horse_options(counts, cur))
        if self._body(u) != 'human' or not isinstance(sd, dict) or 'face' not in sd:
            return None
        return self._human_look(sd, bool(u.get('woman')))

    def _human_look(self, sd, woman):
        """The look of a human and the choices left, as the Appearance section shows them."""
        try:
            pal = sd.get('skinPalette') or 0
            cur = {k: sd.get(k) for k in ('face', 'hair', 'beard', 'skinColor', 'hairColor')}
            for k in ('tattoo', 'warpaint'):
                cur[k] = sd.get(k) or 0
                cur[k + 'Color'] = sd.get(k + 'Color') if sd.get(k + 'Color') is not None else sd.get('tattooColor')
            other = self._data.appearance_options(not woman, sd['face'], pal)
            gd = self._data
            sets = [{'id': i, 'name': st['name'], 'available': bool(gd.set_faces(woman, i))}
                    for i, st in enumerate(gd.appearance()['sets'])]
            return dict(cur, woman=woman, palette=pal, options=gd.appearance_options(woman, sd['face'], pal),
                        other_sex_faces=other['faces'], set=gd.face_set(sd['face']), sets=sets)
        except Exception:
            return None

    def _horseman(self, u):
        """The Horseman class block of a rider (st.unit.UnitClassDataHorseman), or None."""
        ss, gd = self._ss, self._data
        d, _, _ = ops.class_objs(ss, u)
        hm = ss.obj(d.get('horseman')) if d is not None and 'horseman' in d.f else None
        if hm is None or not hm.get('kind'):
            return None
        if ss.obj(hm.get('_progress')) is None:
            return None
        mount = ss.obj(hm.get('mount'))
        sk = lambda s: {'id': s, 'name': gd.name('skill', s), 'desc': gd.describe('skill', s), 'icon': 'skill:' + s,
                        'modded': s in gd.modded('skill')}
        rows = horseman.describe(ss, gd, u)
        for r in rows:
            for s in r['skills']:
                s.update(sk(s['id']))
        lance = ss.obj(u.get('horseWeapon'))
        return {'kind': hm['kind'], 'class_name': gd.name('unitClass', hm['kind']), 'icon': 'class:' + hm['kind'],
                'mount': mount['name'] or gd.name('unitClass', self._kind_level(mount)[0]) if mount is not None else None,
                'lance': gd.name('item', lance['kind']) if lance is not None else None,
                'texts': {k: gd.ui('unit_info', 'skill_goal_' + k) for k in ('unlock', 'upgrade')},
                'rows': rows}

    def _horseman_can(self, u):
        """The button that makes a Horseman: None for animals and for units that are one already."""
        ss, gd = self._ss, self._data
        if horseman.block(ss, u) is not None or self._body(u) != 'human':
            return None
        lance = None if u.get('horseWeapon') is not None else horseman.lance_of(gd, u)
        return {'why': horseman.why_not(ss, gd, u), 'name': gd.name('unitClass', 'Horseman'), 'icon': 'class:Horseman',
                'book': gd.name('item', horseman.BOOK), 'lance': gd.name('item', lance) if lance else None}

    def _ww_form(self, u):
        """The unit's werewolf form class (st.unit.UnitClassesData.werewolf): Werewolf, WerewolfBear, or None when the
        save has none yet (the game makes it at the first transformation, st.Unit.ensureWerewolfClass)."""
        d, _, _ = ops.class_objs(self._ss, u)
        w = self._ss.obj(d.get('werewolf')) if d is not None and 'werewolf' in d.f else None
        return w.get('kind') if w is not None and w.get('kind') else None

    def _ww_gene(self, u):
        """The unit's werewolf gene status object (Lycanthrope / Hypertrophied Lycanthrope), or None."""
        for x in u.get('status') or []:
            o = self._ss.obj(x)
            if o is not None and o.get('kind') in skillsrc.WEREWOLF_GENES:
                return o
        return None

    def _ww_form_of(self, u):
        """The form the game uses: the gene's class (ensureWerewolfClass), else the saved form, else Werewolf."""
        g = self._ww_gene(u)
        return skillsrc.WEREWOLF_GENES[g.get('kind')] if g is not None else (self._ww_form(u) or 'Werewolf')

    def _set_ww_form(self, uid, form):
        """Werewolf tab: the form, as the game draws it: the gene status changes; a saved form follows it."""
        u = ops.unit(self._ss, uid)
        if not self._werewolf(u):
            raise edit.Refuse(tr('only a werewolf (trait %s) has a werewolf form', self._data.name('trait', 'Werewolf')))
        gene = {v: k for k, v in skillsrc.WEREWOLF_GENES.items()}.get(form)
        if gene is None:
            raise edit.Refuse(tr('%s is not a werewolf form', form))
        g = self._ww_gene(u)
        if g is None:
            ops.add_status(self._ss, uid, gene)
        elif g.get('kind') != gene:
            self._ss.set(g, 'kind', gene)
        d, _, _ = ops.class_objs(self._ss, u)
        w = self._ss.obj(d.get('werewolf')) if d is not None and 'werewolf' in d.f else None
        if w is not None and w.get('kind') != form:
            self._ss.set(w, 'kind', form)
        self._ss.note(tr('%s: werewolf form %s', u['name'], self._data.name('unitClass', form)))

    def _no_werewolf(self, u):
        """Why this unit cannot be turned into a werewolf (st.Unit.canBeWerewolf), or None."""
        gd, ss = self._data, self._ss
        if self._werewolf(u):
            return tr('it is one already')
        if self._body(u) != 'human':
            return tr('only humans can be')
        have = {ss.obj(x)['kind'] for x in u.get('status') or []}
        for k in have:
            if k in traitrules.PLAGUE_STATUS or k == 'BeastInfluence':
                return tr('not with the status %s', gd.name('status', k))
        return None

    def _make_werewolf(self, uid, form):
        """What the game does at the Rest after a contamination (st.Unit.initWerewolf): the gene status, the trait
        Werewolf, Carnivorous in place of Vegetarian, and the werewolf class of the gene. The game draws the gene."""
        ss, gd = self._ss, self._data
        u = ops.unit(ss, uid)
        why = self._no_werewolf(u)
        if why:
            raise edit.Refuse('%s: %s' % (gd.name('trait', 'Werewolf'), why))
        gene = {v: k for k, v in skillsrc.WEREWOLF_GENES.items()}.get(form)
        if gene is None:
            raise edit.Refuse(tr('%s is not a werewolf form', form))
        if any(ss.obj(x)['kind'] == 'WerewolfInfected' for x in u.get('status') or []):
            ops.remove_status(ss, uid, 'WerewolfInfected')
        ops.add_status(ss, uid, gene)
        ops.add_trait(ss, uid, 'Werewolf')
        have = {t['kind'] for t in ops.traits(ss, u)}
        if 'Vegetarian' in have:
            ops.remove_trait(ss, uid, 'Vegetarian')
        if 'Carnivorous' not in have:
            ops.add_trait(ss, uid, 'Carnivorous')
        d, _, _ = ops.class_objs(ss, u)
        if d is not None and 'werewolf' in d.f:
            w = ss.obj(d.get('werewolf'))
            if w is None:
                ss.g.h.add_class('st.unit.UnitClassDataWerewolf', [('unit', ('Serializable', 'st.Unit')), ('kind', ('String',))])
                ss.set(d, 'werewolf', ss.new('st.unit.UnitClassDataWerewolf', {'unit': ss.ref(uid), 'kind': form}))
            elif w.get('kind') != form:
                ss.set(w, 'kind', form)
        del ss.log[self._log_at:]
        ss.note(tr('%s became a %s', u['name'], gd.name('unitClass', form)))

    def _cure_werewolf(self, uid):
        """The game's cure (st.Unit.werewolfCure): back to the human form, the gene and the injection go, the traits
        Werewolf and Lupine Enthusiast, the werewolf skills and the werewolf skill bars too. Carnivorous stays, as in
        the game. The werewolf class stays in the save, unused, also as in the game."""
        ss, gd = self._ss, self._data
        u = ops.unit(ss, uid)
        if not self._werewolf(u):
            raise edit.Refuse(tr('this unit is not a werewolf'))
        kinds = [ss.obj(x)['kind'] for x in u.get('status') or []]
        form = self._ww_form_of(u)
        drop = [k for k in kinds if (gd.statuses.get(k) or {}).get('type') in (2, 3)]    # Gene, WerewolfInjection
        if 'WerewolfTransformed' in kinds:    # what the form itself put on (Unwavering, for one)
            own = [x['kind'] for x in ((gd.classes.get(form) or {}).get('props') or {}).get('status') or []]
            drop += [k for k in kinds if k in own or k == 'WerewolfTransformed']
        for k in dict.fromkeys(drop):
            ops.remove_status(ss, uid, k)
        have = {t['kind'] for t in ops.traits(ss, u)}
        for k in ('Werewolf', 'WerewolfEasyTransform'):
            if k in have:
                ops.remove_trait(ss, uid, k)
        ww = lambda s: skillsrc.is_werewolf_skill(gd, s, True)
        if any(ww(s) for s in u.get('learntSkills') or []):
            ss.set(u, 'learntSkills', [s for s in u['learntSkills'] if not ww(s)])
        if any(ww(k) for k, _ in u.get('skillLevels') or []):
            ss.set(u, 'skillLevels', [(k, v) for k, v in u['skillLevels'] if not ww(k)])
        bars = u.get('skillsLayouts') or []
        gone = [x for x in bars if ss.obj(x)['mode'] in [('OverrideClass', [c]) for c in skillsrc.WEREWOLF_FORMS]]
        if gone:
            for x in gone:
                ss.drop(ss.obj(x).uid)
            ss.set(u, 'skillsLayouts', [x for x in bars if x not in gone])
        del ss.log[self._log_at:]
        ss.note(tr('%s was cured of lycanthropy', u['name']))

    def _set_skills(self, uid, skills):
        """Class and skills tab. Werewolf skills are not given here (the Werewolf tab gives them): a werewolf keeps the
        ones it has; a unit that is not a werewolf may only lose them (the game ignores them on it)."""
        u = ops.unit(self._ss, uid)
        ww = self._werewolf(u)
        have = list(u.get('learntSkills') or [])
        new = [x for x in skills if x not in have and skillsrc.is_werewolf_skill(self._data, x, ww)]
        if new:
            raise edit.Refuse(tr('%s is a werewolf skill: give it in the werewolf tab of a werewolf',
                                 self._data.name('skill', new[0])))
        kind = self._kind_level(u)[0]
        closed = spec.dlc_skills(self._ss, self._data)
        single = self._single(u, kind)
        for x in skills:
            if x in closed and x not in have:
                spec.refuse_dlc(self._data, closed[x])
            if x in single and x not in have:
                raise edit.Refuse(tr('this unit has one class skill at a time: change its specialisation to %s to get %s',
                                     self._data.name('unitClass', single[x]), self._data.name('skill', x)))
            if x not in have and spec.unlocks(self._data, x):
                raise edit.Refuse(tr('%s must be learnt in the game: that is what starts the unlock of %s',
                                     self._data.name('skill', x), self._data.name('unitClass', spec.unlocks(self._data, x))))
            if x not in have and spec.game_only(self._data, x):
                raise edit.Refuse(tr('%s must be learnt in the game: the skill it gives is picked there', self._data.name('skill', x)))
            c = skillsrc.CLASS_ONLY.get(x)
            if c and c != kind and x not in have:
                raise edit.Refuse(tr('only the class %s can have the skill %s', self._data.name('unitClass', c),
                                     self._data.name('skill', x)))
            if x in skillsrc.CAPTURED_ONLY and x not in have and not bench.is_captured(u):
                raise edit.Refuse(tr('only a recruited prisoner can have the skill %s: give the unit a prisoner tree first',
                                     self._data.name('skill', x)))
        keep = [x for x in have if skillsrc.is_werewolf_skill(self._data, x, True)] if ww else []
        ops.set_skills(self._ss, uid, [x for x in skills if x not in keep] + keep)
        spec.points(self._ss, self._data, u, ops.class_objs(self._ss, u)[2], kind,
                    self._tree(kind, u['flags'], u.get('wasType')), have, u['learntSkills'])
        spec.settle(self._ss, self._data, u, have)

    def _single(self, u, kind):
        """spec.single_skills; a unit with a prisoner tree has no specialisation to change to."""
        return {} if bench.is_captured(u) else spec.single_skills(self._data, kind)

    def _set_ww_skills(self, uid, skills):
        """Werewolf tab: the unit's werewolf skills (mutations) become this list; its other skills stay."""
        u = ops.unit(self._ss, uid)
        if not self._werewolf(u):
            raise edit.Refuse(tr('only a werewolf (trait %s) can have werewolf skills', self._data.name('trait', 'Werewolf')))
        muts = skillsrc.mutations(self._data)
        have = list(u.get('learntSkills') or [])
        bad = [x for x in skills if x not in muts and x not in have]
        if bad:
            raise edit.Refuse(tr('%s is not a mutation', self._data.name('skill', bad[0])))
        if len(set(skills)) != len(skills):
            raise edit.Refuse(tr('a skill can be learnt only once'))
        human = [x for x in have if not skillsrc.is_werewolf_skill(self._data, x, True)]
        ops.set_skills(self._ss, uid, human + list(skills))

    def _werewolf_tab(self, u, level, flags):
        """What the Werewolf tab shows: the form class, its own skills, and the learnt werewolf skills."""
        gd = self._data
        form = self._ww_form_of(u)
        muts = skillsrc.mutations(gd)
        info = lambda s: dict(self._skill_info(s, form, level, flags), item=gd.name('item', muts[s]) if s in muts else None)
        learnt = [x for x in (u.get('learntSkills') or []) if skillsrc.is_werewolf_skill(gd, x, True)]
        return {'kind': form, 'class_name': gd.name('unitClass', form), 'icon': 'class:' + form,
                'made': self._ww_form(u) is not None,
                'forms': [{'id': f, 'name': gd.name('unitClass', f)} for f in skillsrc.WEREWOLF_FORMS],
                'innate': [info(b['skill']) for b in (gd.classes.get(form) or {}).get('baseSkills') or [] if b.get('skill')],
                'skills': [info(x) for x in learnt],
                'offer': [info(x) for x in muts if x not in learnt]}

    def _add_trait(self, uid, kind, target=None):
        u = ops.unit(self._ss, uid)
        have = {t['kind'] for t in ops.traits(self._ss, u)}
        why = traitrules.check_add(self._data, kind, self._kind_level(u)[0], have)
        if why:
            raise edit.Refuse('%s: %s' % (self._data.name('trait', kind), why))  # why: translated by traitrules
        ops.add_trait(self._ss, uid, kind)

    def _target_ok(self, uid, kind, target):
        """Admirer / Bully: a human of the troop (not a prisoner) other than the unit itself."""
        ss, gd = self._ss, self._data
        if kind not in traitrules.TARGETED:
            raise edit.Refuse(tr('%s does not point at a companion', gd.name('trait', kind)))
        troop = {ss.obj(x).uid for x in (ss.player()['allUnits'] or [])}
        t = ops.unit(ss, target)
        if target == uid or target not in troop or t['flags'] & recruit.bit('Prisoner') \
                or traitrules.body(gd, self._kind_level(t)[0]) != 'human':
            raise edit.Refuse(tr('pick another human companion of the troop'))

    def _target_trait(self, uid, kind, target):
        """Gives Admirer / Bully pointed at `target`, or points the one the unit has at `target`."""
        self._target_ok(uid, kind, target)
        u = ops.unit(self._ss, uid)
        if any(t['kind'] == kind for t in ops.traits(self._ss, u)):
            return ops.set_trait_target(self._ss, uid, kind, target)
        gd = self._data
        if traitrules.body(gd, self._kind_level(u)[0]) != 'human':
            raise edit.Refuse(tr('a trait for humans only'))
        ops.add_trait(self._ss, uid, kind, target)

    def _set_tree(self, uid, group_type):
        """Back to the class tree, the skills that only work on a recruited prisoner go too."""
        ops.set_prisoner_tree(self._ss, uid, group_type)
        u = ops.unit(self._ss, uid)
        drop = [] if group_type else [x for x in u.get('learntSkills') or [] if x in skillsrc.CAPTURED_ONLY]
        if drop:
            self._ss.set(u, 'learntSkills', [x for x in u['learntSkills'] if x not in drop])
            self._ss.note(tr('%s: removed skills %s', u['name'], ', '.join(drop)))

    def _set_class(self, uid, kind):
        ops.no_prisoner(self._ss, uid, tr('recruit it first to change its class and skills'))
        if kind not in {k for k, _, _ in classrules.class_choices(self._data)}:
            raise edit.Refuse(tr('%s is not offered as a class (boss, specialisation, Pit or arena class, or a unit '
                              'that breaks the troop)', self._data.name('unitClass', kind)))
        u = ops.unit(self._ss, uid)
        drop, old, have = self._class_drops(u, kind), self._kind_level(u)[0], list(u.get('learntSkills') or [])
        tree, home = self._tree(old, u['flags'], u.get('wasType')), self._home_tree(u, kind)
        ops.set_class(self._ss, uid, kind)
        if home:  # as a unit of that faction the troop recruited: its prisoner tree and Freed Prisoner (user 2026-12-29)
            if not (bench.is_captured(u) and u.get('wasType') == home):
                ops.set_prisoner_tree(self._ss, uid, home)
            if 'Freed' in self._data.traits and not any(t['kind'] == 'Freed' for t in ops.traits(self._ss, u)):
                ops.add_trait(self._ss, uid, 'Freed')
        spec.spend(self._ss, self._data, u, ops.class_objs(self._ss, u)[2], old, kind, tree)
        if drop:
            self._ss.set(u, 'learntSkills', [x for x in u.get('learntSkills') or [] if x not in drop])
            self._ss.note(tr('%s: removed skills %s', u['name'], ', '.join(drop)))
        spec.settle(self._ss, self._data, u, have, True)

    def _set_spec(self, uid, kind):
        """Change the specialisation (core/spec.py). A locked one is allowed: the interface asks first (user 2026-12-24)."""
        ops.no_prisoner(self._ss, uid, tr('recruit it first to change its class and skills'))
        u = ops.unit(self._ss, uid)
        if kind not in self._data.classes:
            raise edit.Refuse(tr('%s is not a specialisation of this unit', kind))
        have = list(u.get('learntSkills') or [])
        spec.change(self._ss, self._data, uid, kind, self._class_drops(u, kind),
                    self._tree(self._kind_level(u)[0], u['flags'], u.get('wasType')))
        spec.settle(self._ss, self._data, u, have, True)

    def _respec(self, uid):
        """Respec, as the game does it (core/spec.py)."""
        ops.no_prisoner(self._ss, uid, tr('recruit it first to change its class and skills'))
        u = ops.unit(self._ss, uid)
        spec.respec(self._ss, self._data, u, self._respec_tree(u))

    def _respec_tree(self, u):
        """{skill: row} of the whole tree the editor shows, the locked specialisations' rows included."""
        kind, _, level, _ = self._kind_level(u)
        own = {} if bench.is_captured(u) else spec.single_skills(self._data, kind)
        return {**{r['id']: r['row'] for r in self._tree_rows(kind, u['flags'], level, set(), u.get('wasType'))},
                **{s: 3 for s in own}}

    def _respec_info(self, u):
        """What the Respec window lists; None when there is nothing to take back."""
        gd = self._data
        p = None if ops.is_prisoner(u) else spec.respec_plan(self._ss, gd, u, self._respec_tree(u))
        name = lambda s: gd.name('skill', s)
        return p and {'class': gd.name('unitClass', p['kind']) if p['kind'] != p['old'] else None,
                      'lost': [name(s) for s in p['lost']],
                      'stay': [name(s) for s in u.get('learntSkills') or [] if s not in p['lost']],
                      'gear': [gd.name('item', it['kind']) for _, it in p['gear']]}

    def _specs(self, u, kind):
        """{class: what the card of its skills needs}: the specialisations this unit can change to."""
        ss, gd = self._ss, self._data
        if bench.is_captured(u) or ops.is_prisoner(u):
            return {}
        unlocked, prog = self._unlocked_classes(), ops.class_objs(ss, u)[2]
        early = spec.early(gd, u, prog, kind, self._tree(kind, u['flags'], u.get('wasType')))
        return {c: {'name': gd.name('unitClass', c), 'locked': gd.class_flag(c, 'IsLocked') and c not in unlocked,
                    'dlc': spec.needs_dlc(ss, gd, c), 'early': early,
                    'drops': [gd.name('skill', s) for s in self._class_drops(u, c)],
                    'gear': [gd.name('item', it['kind']) for _, it in spec.gear_off(ss, gd, u, c)]}
                for c in spec.choices(gd, kind)}

    def _home_tree(self, u, kind):
        """The prisoner tree a unit gets with this faction class; None for the other classes and for a Horseman, who
        cannot be a recruited prisoner (ops.set_prisoner_tree): that one keeps the tree and the traits it has."""
        d = ops.class_objs(self._ss, u)[0]
        hm = self._ss.obj(d.get('horseman')) if d is not None and 'horseman' in d.f else None
        if hm is not None and hm.get('kind') or kind not in classrules.faction_classes(self._data):
            return None
        return classrules.home_tree(self._data, kind)

    def _class_drops(self, u, kind):
        """Learnt skills that cannot stay when the unit becomes this class: the ones Add skill would refuse it
        (app.js `fits`: weapon mechanics, horse / animal / one-class skills, werewolf skills on a unit that is not a
        werewolf). A skill in the new class's tree always stays; so do generic skills of the old class. The plain
        class tree counts too for a recruited prisoner, whose own tree is the class Captured (user 2026-12-18)."""
        gd = self._data
        ww = self._werewolf(u)
        body = traitrules.body(gd, kind)
        weapon = ((gd.classes.get(kind, {}).get('weaponTypes') or [{}])[0] or {}).get('wp')
        home = self._home_tree(u, kind)
        flags, was = (u['flags'] | ops.FLAG_WAS_CAPTURED, home) if home else (u['flags'], u.get('wasType'))
        tree = set(self._tree(kind, flags, was)) | set(self._tree(kind, 0, None))

        single, own = spec.single_skills(gd, kind), spec.innate(gd, kind)

        def stays(s):
            if s not in gd.skills:
                return True  # from a removed mod: the sheet warns about it
            if s in single:
                return s in own  # one class skill at a time, and the class brings its own
            if ww and skillsrc.is_werewolf_skill(gd, s, True):
                return True  # used in the werewolf form, whatever the human class
            if s in tree:
                return True
            if skillsrc.is_werewolf_skill(gd, s, False) or skillsrc.mechanic(gd, s):
                return False
            only = skillsrc.only_for(gd, s)
            if not only:
                return True
            if only.startswith('class:'):
                return only[6:] == kind
            if only == 'captured':
                return bool(home) or bench.is_captured(u)
            if only == 'horse':
                return body == 'horse'
            if only == 'animal':
                return body not in ('human', 'horse')
            return only == weapon
        return [s for s in u.get('learntSkills') or [] if not stays(s)]

    def class_drops(self, uid):
        """{class: [names of the skills the unit would lose]} for the Change class window."""
        try:
            gd, u = self._data, ops.unit(self._ss, uid)
            out = {k: self._class_drops(u, k) for k, _, _ in classrules.class_choices(gd)}
            trees = {k: self._home_tree(u, k) for k in out}
            return self._ok(drops={k: [gd.name('skill', s) for s in v] for k, v in out.items() if v},
                            trees={k: classrules.tree_name(gd, t) for k, t in trees.items() if t},
                            freed=gd.name('trait', 'Freed'))
        except Exception as ex:
            return self._err(ex)

    def _add_status(self, uid, kind):
        u = ops.unit(self._ss, uid)
        why = self._status_refusal(u, kind)
        if why:
            raise edit.Refuse(why)
        ops.add_status(self._ss, uid, kind, traitrules.status_count(self._data, kind),
                       ((self._data.statuses[kind].get('props') or {}).get('cancelCount')) or 1)

    def _status_refusal(self, u, kind):
        return traitrules.status_refusal(self._data, kind, traitrules.body(self._data, self._kind_level(u)[0]), ops.is_prisoner(u), self._werewolf(u),
                                         [self._ss.obj(s)['kind'] for s in u.get('status') or []])

    def _trait_level(self, uid, kind, level):
        n = traitrules.trait_levels(self._data, kind)
        if not n:
            raise edit.Refuse(tr('%s has no levels', self._data.name('trait', kind)))
        if not 1 <= level <= n:
            raise edit.Refuse(tr('level must be 1-%d', n))
        ops.set_trait_level(self._ss, uid, kind, level - 1)

    def _link(self, a_uid, b_uid, kind):
        for x in (a_uid, b_uid):
            ops.no_prisoner(self._ss, x, tr('the game gives prisoners no Owner / Pet, Couple or Fated Twin link'))
        ka = self._kind_level(ops.unit(self._ss, a_uid))[0]
        kb = self._kind_level(ops.unit(self._ss, b_uid))[0]
        why = traitrules.link_ok(self._data, ka, kb, kind)
        if why:
            raise edit.Refuse(why)
        ops.link(self._ss, a_uid, b_uid, kind)

    def _card(self, u):
        gd = self._data
        kind, base_kind, level, xp = self._kind_level(u)
        fl = u['flags']
        return {'uid': u.uid, 'name': u['name'] or gd.name('unitClass', kind), 'kind': kind,
                'class_name': gd.name('unitClass', kind), 'level': level,
                'animal': traitrules.body(gd, kind) != 'human', 'body': traitrules.body(gd, kind),
                'prisoner': bool(fl & recruit.bit('Prisoner')), 'reserve': bool(fl & recruit.bit('CampReserve')),
                'out': bool(fl & recruit.bit('IsReserve')) and not fl & recruit.bit('Prisoner'),
                'werewolf': self._werewolf(u), 'twin_group': traitrules.twin_group(gd, kind),
                'icon': 'class:' + kind, 'look': self._look(u)}

    def _werewolf(self, u):
        """A werewolf of the troop: a human with the trait Werewolf; the game keeps its human class and switches to
        the Werewolf class only while it has the status WerewolfTransformed (st.unit.UnitClassesData.getActiveClass)."""
        # the trait alone, as st.Unit.initData reads it: a unit the game cured keeps its werewolf class, unused
        return any(t['kind'] == 'Werewolf' for t in ops.traits(self._ss, u))

    def _look(self, u):
        """What the troop list portrait needs (ui/preview3d.js portrait), or None (animals, no skin data)."""
        sd = u.get('skinData')
        body = self._body(u)
        if body == 'horse' and isinstance(sd, dict) and 'coatColor' in sd:   # war horse: its coat (core/preview.py animal)
            try:
                return {'horse': 1, **{k: int(sd.get(k) or 0) for k in ops.HORSE_KEYS}}
            except (TypeError, ValueError):
                return None
        if body == 'pony' and u.get('skinTextureIndex') is not None:
            try:   # pony: its coat texture (the game rolls one from the uid while unset; then no portrait)
                return {'pony': 1, 'tex': int(u['skinTextureIndex'])}
            except (TypeError, ValueError):
                return None
        if body != 'human' or not isinstance(sd, dict) or 'face' not in sd:
            return None
        try:
            return {'woman': bool(u.get('woman')), 'face': int(sd['face']), 'hair': int(sd.get('hair', -1)),
                    'beard': int(sd.get('beard', -1)), 'skinColor': int(sd.get('skinColor') or 0),
                    'hairColor': int(sd.get('hairColor') or 0),
                    **{k: int(sd.get(k) or 0) for k in ('tattoo', 'warpaint')},
                    'tattooColor': int(sd.get('tattooColor') or 0),
                    'warpaintColor': int(sd.get('warpaintColor') if sd.get('warpaintColor') is not None
                                         else sd.get('tattooColor') or 0)}
        except (TypeError, ValueError):
            return None

    # ---------- camp banner icon (core/banner.py)
    def _banner_dir(self):
        """Game folder that gets the editor's pak of custom icons (CHAREDITOR_BANNER_DIR for tests)."""
        return os.environ.get('CHAREDITOR_BANNER_DIR') or self._game_dir

    def _complete_icons(self):
        """Custom icons of an older editor get the pictures of the fief and the sails (banner.complete), without which
        the Throne Room never opens. Only with the game closed; a file that cannot be written is tried again later."""
        try:
            if not game_running():
                return banner.complete(self._banner_dir())
        except Exception:
            pass
        return []

    def _fill_icon(self):
        """The icon of the save just opened or saved gets the pictures that the game lacks (banner.fill)."""
        n = banner.current(self._ss)
        try:
            if n and not game_running():
                pak = banner.fill(self._banner_dir(), self._data, n)
                if pak:
                    return {'icon_filled': [n, pak]}
        except Exception as ex:
            return {'icon_lacks': [n, ex.strerror if isinstance(ex, OSError) and ex.strerror else str(ex)]}
        return {}

    def _banner_available(self):
        info, files, icons = banner.custom_icons(self._banner_dir())
        out = set(banner.vanilla_numbers(self._gd()))
        if info['loaded']:
            out |= {i['n'] for i in icons}
        return out

    def _banner_thumb(self, n, tex):
        d = os.path.join(os.path.dirname(addons.folder()), 'cache', 'banner')
        f = os.path.join(d, 'v%d.png' % n) if tex is None else None
        if f and os.path.exists(f):
            with open(f, 'rb') as fh:
                return 'data:image/png;base64,' + base64.b64encode(fh.read()).decode()
        b = tex if tex is not None else self._gd()._asset(banner.LOGO % n)
        im = banner.thumb(b)
        if f:
            try:
                os.makedirs(d, exist_ok=True)
                im.save(f, 'PNG')
            except OSError:
                pass
        return banner._data_url(im)

    def banner(self):
        """The camp's icon and every icon the game can show: its own (those past the Banner window's cells are
        hidden there) and the custom ones of the editor's pak."""
        try:
            gd = self._gd()
            cells = banner.ui_cells(gd)
            info, files, icons = banner.custom_icons(self._banner_dir())
            mods = banner.mod_numbers(gd)
            ours = {i['n'] for i in icons if info['loaded'] and mods.get(i['n']) == info['name']}  # listed below
            rows = [{'n': n, 'name': tr('Icon %s', n), 'hidden': n > cells, 'custom': False, 'modded': mods.get(n),
                     'thumb': self._banner_thumb(n, gd._asset(banner.LOGO % n) if n in mods else None)}
                    for n in banner.vanilla_numbers(gd) if n not in ours]
            for i in icons:
                rows.append({'n': i['n'], 'name': i.get('name') or tr('Custom icon %s', i['n']), 'hidden': True,
                             'custom': True, 'thumb': self._banner_thumb(i['n'], files.get(banner.LOGO % i['n'])),
                             'usable': info['loaded']})
            cur = banner.current(self._ss) if self._ss is not None else None
            return self._ok(current=cur, cells=cells, icons=rows, pak=info['name'], pak_ours=info['ours'],
                            lacking=[n for n in banner.lacking(self._banner_dir(), gd) if n not in mods],
                            pak_loaded=info['loaded'])
        except Exception as ex:
            return self._err(ex)

    def modded_content(self):
        """What the Remove modded content button would take out of the save (core/unmod.py); changes nothing."""
        if self._ss is None:
            return {'ok': False, 'error': tr('Open a save first.')}
        try:
            return self._ok(**unmod.run(self._ss, self._data, self._banner_dir(), dry=True))
        except Exception as ex:
            return self._err(ex)

    def pick_image(self):
        import webview
        w = webview.windows[0]
        r = w.create_file_dialog(webview.OPEN_DIALOG, file_types=(tr('Pictures') + ' (*.png;*.jpg;*.jpeg;*.webp)',
                                                                  tr('All files') + ' (*.*)'))
        return self._ok(path=r[0] if r else None)

    def banner_icon_preview(self, path, mode):
        """How a picture would look as an icon, before it is added."""
        try:
            with open(path, 'rb') as f:
                tex = banner.texture(banner.mask_from(f.read(), trim=mode != 'face'), mode)
            return self._ok(preview=banner._data_url(banner.face_preview(self._gd(), tex)),
                            thumb=banner._data_url(banner.thumb(tex)))
        except Exception as ex:
            return self._err(ex)

    def add_banner_icon(self, path, mode, name):
        """Adds a custom icon to the editor's pak (written at once) and puts it on the camp's banner (an edit,
        written with the save)."""
        if self._ss is None:
            return {'ok': False, 'error': tr('Open a save first.')}
        try:
            with open(path, 'rb') as f:
                n, pak = banner.add_custom(self._banner_dir(), self._gd(), f.read(), mode, name)
        except Exception as ex:
            return self._err(ex)
        r = self.do('set_banner_logo', [n])
        if r.get('ok'):
            r['icon'], r['pak'] = n, pak
        return r

    # ---------- troop list portraits, drawn by the UI once and kept on disk (cache/portraits next to the editor)
    PORTRAIT_MAX = 400   # files kept; the oldest are removed past this

    @staticmethod
    def _portrait_dir():
        return os.path.join(os.path.dirname(addons.folder()), 'cache', 'portraits')

    @staticmethod
    def _portrait_file(key):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,120}', key or ''):
            return None
        return os.path.join(Api._portrait_dir(), key + '.webp')

    def portrait_get(self, keys):
        """{key: data URL} of the cached portraits among keys."""
        out = {}
        for k in keys or []:
            f = self._portrait_file(k)
            if f and os.path.isfile(f):
                try:
                    with open(f, 'rb') as fh:
                        out[k] = 'data:image/webp;base64,' + base64.b64encode(fh.read()).decode()
                    os.utime(f)   # recently used: kept by the cleanup
                except OSError:
                    pass
        return out

    def portrait_put(self, key, url):
        """Keep a portrait drawn by the UI (data:image/webp;base64,...)."""
        f = self._portrait_file(key)
        if not f or not isinstance(url, str) or not url.startswith('data:image/webp;base64,'):
            return False
        try:
            os.makedirs(os.path.dirname(f), exist_ok=True)
            with open(f, 'wb') as fh:
                fh.write(base64.b64decode(url.split(',', 1)[1]))
            files = sorted((os.path.join(os.path.dirname(f), n) for n in os.listdir(os.path.dirname(f))),
                           key=os.path.getmtime)
            for old in files[:-self.PORTRAIT_MAX]:
                os.remove(old)
            return True
        except (OSError, ValueError):
            return False

    def unit(self, uid):
        try:
            return self._ok(**self._sheet(uid))
        except Exception as ex:
            return self._err(ex)

    def _sheet(self, uid):
        ss, gd = self._ss, self._data
        u = ops.unit(ss, uid)
        kind, base_kind, level, xp = self._kind_level(u)
        cls = gd.classes.get(kind) or {}
        stats = {s['attribute']: s for s in (cls.get('stats') or (gd.classes.get(base_kind) or {}).get('stats') or [])}
        ups = {x['a']: x['v'] for x in (u.get('upgrades') or []) if not x['base']}
        # base entries: what the game rolled when it made the unit (Willpower +/- 1 to MoraleRandomization, ent.p.Npc.getUnit)
        rolled = {x['a']: x['v'] for x in (u.get('upgrades') or []) if x['base']}
        attrs = [{'id': a, 'name': gd.name('attribute', a), 'base': (stats.get(a) or {}).get('value'),
                  'rolled': rolled.get(a, 0), 'added': ups.get(a, 0)} for a in ATTRS_UP]
        job = ss.obj(u.get('job'))
        jl = dict(u.get('jobsLevel') or [])
        level_names = [v for k, v in gd.ui_group('trait_levels')]
        status = [{'id': ss.obj(s)['kind'], 'name': gd.name('status', ss.obj(s)['kind']),
                   'desc': gd.describe('status', ss.obj(s)['kind'], {'stack': ss.obj(s).get('count') or 1}), 'icon': 'status:' + ss.obj(s)['kind'],
                   'modded': ss.obj(s)['kind'] in gd.modded('status'), 'kept': ss.obj(s)['kind'] in traitrules.KEEP_STATUS}
                  for s in (u.get('status') or [])
                  if ss.obj(s)['kind'] not in skillsrc.WEREWOLF_GENES]  # the werewolf gene: the Werewolf tab's form
        # the Lycanthrope this unit turns into, for the texts of its traits
        gene = next((ss.obj(s)['kind'] for s in u.get('status') or [] if ss.obj(s)['kind'] in skillsrc.WEREWOLF_GENES), None)
        ref = ((gd.statuses.get(gene) or {}).get('props') or {}).get('refUnitClass')
        form = {'werewolfKind': gd.name('unitClass', ref)} if ref else {}
        traits = []
        for t in ops.traits(ss, u):
            if job is not None and t.uid == job.uid or t['kind'] in gd.professions:
                continue
            tg = ss.obj(t.get('target'))
            traits.append(dict(self._trait_info(t['kind'], tg['name'] if tg is not None else None,
                                                dict(form, trait_level=t.get('level') or 0)),
                               target_uid=tg.uid if tg is not None else None,
                               cur_level=(t.get('level') or 0) + 1))
        rels = {}
        for r in u.get('relations') or []:
            rels[ss.obj(r['unit']).uid] = {'level': r['level'], 'locked': r['locked']}
        pl = ss.player()
        others = []
        for o in order.units(ss, gd):
            o = ss.objs[o]
            if o.uid == uid:
                continue
            c = self._card(o)
            c['rel'] = rels.get(o.uid, {'level': 0, 'locked': False})
            c['couple_ok'] = c['rel']['level'] >= 3
            others.append(c)
        links = {}
        for k in ('pet', 'couple', 'twin'):
            lk = ops.link_of(ss, uid, k)
            if lk:
                links[k] = {'trait': lk[0], 'other': lk[1],
                            'other_name': ss.objs[lk[1]]['name'] if lk[1] in ss.objs else None,
                            'level': rels.get(lk[1], {}).get('level', 0)}
        fl = u['flags']
        werewolf = 'Werewolf' in kind or 'Lycan' in str(u.get('_personality'))
        ww_unit = self._werewolf(u)
        skills = []
        for s in u.get('learntSkills') or []:
            if ww_unit and skillsrc.is_werewolf_skill(gd, s, True):
                continue  # in the Werewolf tab
            i = self._skill_info(s, kind, level, fl, u.get('wasType'))
            if skillsrc.is_werewolf_skill(gd, s, False):
                i['warn'] = tr('A werewolf skill: the game uses it only in werewolf form, and this unit is not a '
                               'werewolf. It does nothing here.')
            if s not in gd.skills:
                i['warn'] = tr('This skill is not in the game files: it probably came from a mod that was removed. Remove '
                               'it before playing, as the game may fail on it.')
            only = skillsrc.CLASS_ONLY.get(s)
            if only and only != kind:
                i['warn'] = tr('This skill is made for the class %s only.', gd.name('unitClass', only))
            if s in skillsrc.CAPTURED_ONLY and not bench.is_captured(u):
                i['warn'] = tr('This skill works only on a recruited prisoner (a unit with a prisoner tree).')
            skills.append(i)
        rel_names = [v for k, v in gd.ui_group('relationship/states_werewolf' if werewolf else 'relationship/states')]
        return {
            'uid': uid, 'name': u['name'] or gd.name('unitClass', kind), 'kind': kind, 'base_kind': base_kind,
            'origin': origin.state(gd, u) if self._body(u) == 'human' else None,
            'no_dismiss': dismiss.why_not(ss, gd, uid), 'out': bench.state(ss, gd, uid),
            'class_name': gd.name('unitClass', kind), 'class_modded': kind in gd.modded('unitClass'), 'level': level, 'xp': xp,
            'will_max': ops.will_max(gd), 'apt': u['aptitudePoints'], 'used_apt': u['usedAptitudePoints'], 'attrs': attrs,
            'base_salary': u.get('baseSalary'),
            'wage': wages.daily(ss, gd, u, level, bool(self._horseman(u))) if u.get('baseSalary') is not None else None,
            'prisoner': ops.is_prisoner(u), 'trust': ops.prisoner_trust(u), 'trust_limits': ops.trust_limits(gd),
            'trust_label': gd.text('icon', ops.TRUST_COUNTER, 'text'), 'trust_desc': gd.text('icon', ops.TRUST_COUNTER, 'desc'),
            'freed_name': gd.name('trait', 'Freed'), 'chains_name': gd.name('item', 'Chains'),
            'profession': job['kind'] if job is not None else None,
            'profession_level': jl.get(job['kind'], job['level']) if job is not None else None,
            'job_levels': jl, 'level_names': level_names, 'status': status,
            'status_ok': [k for k in gd.statuses if not self._status_refusal(u, k)], 'traits': traits,
            'links': links, 'others': others, 'rel_names': rel_names,
            'captured': bench.is_captured(u),
            'was_type': u.get('wasType'), 'skills': skills, 'flags': fl,
            'animal': traitrules.body(gd, kind) != 'human', 'body': traitrules.body(gd, kind),
            'twin_group': traitrules.twin_group(gd, kind), 'twin_name': gd.name('trait', 'Twin'),
            'werewolf_name': gd.name('trait', 'Werewolf'),
            'weapon': ((gd.classes.get(kind, {}).get('weaponTypes') or [{}])[0] or {}).get('wp'),
            'horseman': self._horseman(u),
            'horseman_can': self._horseman_can(u),
            'werewolf': werewolf or ww_unit,
            'werewolf_tab': self._werewolf_tab(u, level, fl) if ww_unit else None,
            'lycan_traits': {k: gd.name('trait', k) for k in ('Werewolf', 'Carnivorous', 'Vegetarian', 'WerewolfEasyTransform')},
            # turning into one: the forms to choose from, and why not (animals are not asked)
            'werewolf_can': None if ww_unit or self._body(u) != 'human' else {'why': self._no_werewolf(u),
                'forms': [{'id': f, 'name': gd.name('unitClass', f), 'icon': 'class:' + f} for f in skillsrc.WEREWOLF_FORMS]},
            'title': u.get('title'), 'woman': bool(u.get('woman')),
            'appearance': self._appearance(u),
            'titles_taken': ops.titles_taken(ss, uid),
            'title_modded': bool(u.get('title')) and u['title'] in gd.modded('counter'),
            'title_count': next((sum(e['count'] for e in v) for k, v in (u.get('counterMap') or []) if k == u.get('title')), 0),
            'title_name': ops.title_text(gd, u.get('title'), u.get('woman'), traitrules.body(gd, kind) != 'human'),
            'rank': u.get('rank') if u.get('rank') not in (None, 'None') else None,
            'rank_name': gd.name('rank', u['rank']) if u.get('rank') not in (None, 'None') else None,
            'rank_modded': u.get('rank') in gd.modded('rank'),
            'rank_horseman': ops.horseman_only(ops.ranks(gd).get(u.get('rank')) or {}),
            'rank_holders': ops.rank_holders(ss, uid),
            'tree': self._shown_tree(kind, fl, u.get('wasType')),
            'specs': self._specs(u, kind), 'single_skills': list(self._single(u, kind)),
            'respec': self._respec_info(u),
            'dlc_skills': sorted(spec.dlc_skills(ss, gd)),
            'tree_rows': self._tree_rows(kind, fl, level, {s['id'] for s in skills}, u.get('wasType')),
            'tree_passives': [gd.name('skill', s) for s, _ in skillsrc.prisoner_passives(gd, u.get('wasType'))]
            if bench.is_captured(u) else [],
            'targeted': [self._trait_info(k) for k in sorted(traitrules.TARGETED)],
            'innate': self._innate(kind),
            'gear': gear.state(ss, gd, u),
        }

    def _innate(self, kind):
        """Skills the class gives by itself: baseSkills with no row (minLevel) in the unit's class and in the
        classes above it (parentCategory, e.g. Light Steed -> Horse). Human tree rows start at 0, so they are
        not innate."""
        gd = self._data
        out, seen, k = [], set(), kind
        while k and k not in seen:
            seen.add(k)
            c = gd.classes.get(k) or {}
            out += [b['skill'] for b in c.get('baseSkills') or [] if b.get('skill') and b.get('minLevel') is None]
            k = (c.get('props') or {}).get('parentCategory')
        return sorted(set(out))

    def _trait_info(self, kind, target=None, desc_vars=None):
        gd = self._data
        t = gd.traits.get(kind) or {}
        p = t.get('props') or {}
        return {'id': kind, 'name': gd.name('trait', kind), 'desc': gd.describe('trait', kind, desc_vars),
                'target': target, 'shared_with_mount': bool(p.get('sharedWithMount')),
                'cant_be_with': [gd.name('trait', (c.get('kind') or c.get('trait')) if isinstance(c, dict) else c)
                                 for c in (p.get('cantBeWith') or [])],
                'level': bool(p.get('hasLevel')), 'known': bool(t), 'icon': 'trait:' + kind,
                'note': gd.notes.get(('trait', kind)), 'modded': kind in gd.modded('trait'), 'levels': traitrules.trait_levels(gd, kind),
                **traitrules.info(gd, kind)}

    def _chain(self, kind):
        """The class and its parents (props.parentCategory), like st.unit.UnitClassData.isCategory."""
        out, k = [], kind
        while k and k not in out:
            out.append(k)
            k = ((self._data.classes.get(k) or {}).get('props') or {}).get('parentCategory')
        return out

    def _unlocked_classes(self):
        """Class ids in st.player.Progress.unlockedClasses of the open save (locked specialisations the player has
        unlocked, e.g. with the Master-at-Arms or a Master Class). Read once per session: the editor never changes it."""
        ss = self._ss
        if ss is None:
            return frozenset()
        got = getattr(ss, '_unlocked_classes', None)
        if got is None:
            got = set()
            for o in ss.objs.values():
                if getattr(o, 'cls', None) == 'st.player.Progress':
                    got |= {x for x in (o.get('unlockedClasses') or []) if isinstance(x, str)}
            got = ss._unlocked_classes = frozenset(got)
        return got

    def _tree(self, kind, flags, was_type):
        """Skills of the unit's tree with their row (minLevel), the way st.Unit.getSkillTreePattern builds it:
        captured units use the class Captured plus the faction passives; others every playable class that shares
        the first weapon type of the unit's class."""
        gd = self._data
        out = {}
        cls = gd.classes.get(kind) or {}
        if flags & (recruit.bit('WasCaptured') | recruit.bit('FromGuardCulprit')):
            # the faction skills come first in their rows, as in the game
            src = [{'baseSkills': [{'skill': s, 'minLevel': r} for s, r in skillsrc.prisoner_passives(gd, was_type)]},
                   gd.classes.get('Captured') or {}]
        else:
            wp = (cls.get('weaponTypes') or [{}])[0].get('wp') if cls.get('weaponTypes') else None
            # UnitClassData.isValidClassUpgrade / iterUpgradeSkills: every class whose first weapon type is the unit's
            # (not only the recruitable ones), so the specialisations add their rows too (Assassin: Ordeal 5,
            # Withdrawal 8; Demon / MasteringDagger: Wound Infection 5...). Classes flagged IsLocked (Assassin,
            # Barbarian, Machinist, Marksman, the Mastering* classes...) count only once their id is in the save's
            # st.player.Progress.unlockedClasses (UnitClassData.hx 713), which is shared by the whole troop.
            unlocked = self._unlocked_classes()
            src = [c for cid, c in gd.classes.items() if cid == kind or (
                wp and (not gd.class_flag(cid, 'IsLocked') or cid in unlocked)
                and (c.get('weaponTypes') or [{}])[0].get('wp') == wp)]
            if 'WarHorse' in self._chain(kind):
                # UnitClassData.isValidClassUpgrade: a unit of the WarHorse category also takes every class whose
                # parentCategory chain reaches WarHorse (WarHorse itself: Equine Cunning, Synchronized Ferocity,
                # Mythic Celerity). The game skips classes of a DLC (props.feature) the player lacks (Medium / Heavy
                # Steed: Gosenberg3); the editor shows their skills anyway and closes them when no player of the save
                # has the DLC (user, 2026-12-24; spec.dlc_skills).
                # only their rows (minLevel): getSkillTreePattern skips skills without one (innate skills of
                # another class, e.g. Inspiring Blitz of the Light Steed, are not in a Heavy Steed's tree)
                src += [{'baseSkills': [b for b in c.get('baseSkills') or [] if b.get('minLevel') is not None]}
                        for cid, c in gd.classes.items() if cid != kind and 'WarHorse' in self._chain(cid)]
                # and, as in every tree, the first skill of each specialisation in the class change row
                src += [{'baseSkills': [{'skill': gd.classes[c]['baseSkills'][0]['skill'], 'minLevel': 3}]}
                        for c in spec.choices(gd, kind)]
        for c in src:
            own = c is cls
            bs = c.get('baseSkills') or []
            for b in bs:
                s = b.get('skill')
                # another class gives only its skills with a row (iterUpgradeSkills skips the rest: enemy classes'
                # innate skills, a specialisation's own skill)
                if s and (own or b.get('minLevel') is not None) and (s not in out or (b.get('minLevel') or 0) < out[s]):
                    out[s] = b.get('minLevel', 0) or 0
            # iterClassSpecializations: a specialisation's first skill sits in the class change row (3)
            if not own and bs and bs[0].get('skill') and ((c.get('props') or {}).get('flags', 0) & 32) \
                    and bs[0]['skill'] not in out:
                out[bs[0]['skill']] = 3
        return out

    def _shown_tree(self, kind, flags, was_type):
        """_tree with the levels the game shows: Axe, Mace and Sword classes have the specialisation at 2 and the
        Valour skills at 3 (spec.early_change; user 2026-12-24)."""
        early = spec.early_change(self._data, flags, kind)
        return {s: spec.shown_row(r, early) for s, r in self._tree(kind, flags, was_type).items()}

    def _tree_rows(self, kind, flags, level, learnt, was_type=None):
        """The tree as the game draws it (user 2026-12-20: levels going down, up to 5 skills a row): every skill of
        _tree with its row and the class it comes from, plus the skills of the specialisations still locked in this
        save (IsLocked, not in Progress.unlockedClasses), marked locked: they show where the game puts them.
        Rows 3, 5 and 8 take the specialisations' skills; row 3 holds each specialisation's first skill (rows 2 and 3
        trade places for the classes of spec.early_change)."""
        gd = self._data
        have = self._tree(kind, flags, was_type)
        full, origin = dict(have), {}
        closed = spec.dlc_skills(self._ss, gd)
        if 'WarHorse' in self._chain(kind):
            origin = {b['skill']: c for c in spec.choices(gd, kind) for b in gd.classes[c].get('baseSkills') or []}
        cls = gd.classes.get(kind) or {}
        if not flags & (recruit.bit('WasCaptured') | recruit.bit('FromGuardCulprit')) and 'WarHorse' not in self._chain(kind):
            wp = (cls.get('weaponTypes') or [{}])[0].get('wp') if cls.get('weaponTypes') else None
            for cid, c in gd.classes.items():
                if not wp or (c.get('weaponTypes') or [{}])[0].get('wp') != wp:
                    continue
                own, bs = cid == kind, c.get('baseSkills') or []
                for b in bs:
                    s = b.get('skill')
                    if s and (own or b.get('minLevel') is not None):
                        origin.setdefault(s, cid)
                        if s not in full:
                            full[s] = b.get('minLevel', 0) or 0
                if not own and bs and bs[0].get('skill') and ((c.get('props') or {}).get('flags', 0) & 32):
                    origin.setdefault(bs[0]['skill'], cid)
                    full.setdefault(bs[0]['skill'], 3)
        out = []
        # the class's own innate skills (Bolt of the Crossbowman) are not part of the tree (user 2026-12-21): the
        # game gives every baseSkill without minLevel by itself (st.unit.UnitClassData.iterSkills), they are never
        # in learntSkills and getSkillTreePattern only takes rows with minLevel; Add skill does not offer them either
        # but a specialisation's first skill is: the game shows it in the class change row, learnt (user 2026-12-24)
        innate, early = set(self._innate(kind)), spec.early_change(gd, flags, kind)
        own = None if flags & (recruit.bit('WasCaptured') | recruit.bit('FromGuardCulprit')) else spec.own_skill(gd, kind)
        if own:
            full[own] = 3
        for s, row in full.items():
            if s in innate and s != own:
                continue
            row = spec.shown_row(row, early)
            o = origin.get(s, kind)
            # a specialisation (props.flags bit 5, as in _tree); other base classes sharing the weapon are not tagged
            special = o != kind and bool(((gd.classes.get(o) or {}).get('props') or {}).get('flags', 0) & 32)
            out.append({'id': s, 'row': row, 'name': gd.name('skill', s), 'icon': 'skill:' + s,
                        'desc': gd.describe('skill', s), 'refs': gd.refs('skill', s), 'note': gd.notes.get(('skill', s)),
                        'modded': s in gd.modded('skill'),
                        'unlocks': gd.name('unitClass', spec.unlocks(gd, s)) if spec.unlocks(gd, s) else None,
                        'game_only': spec.game_only(gd, s),
                        'spec': gd.name('unitClass', kind if s == own else o) if special or s == own else None, 'own': s == own, 'class': o if special else None,
                        'locked': s != own and (s not in have or s in closed), 'dlc': s != own and s in closed,
                        'learnt': s == own or s in learnt, 'above': s != own and row > (level or 0)})
        # own class first, then the specialisations, each in the game data's order
        order = {s: i for i, s in enumerate(full)}
        out.sort(key=lambda r: (r['row'], not r['own'], r['locked'], r['spec'] is not None, order[r['id']]))
        return out

    def _skill_info(self, s, kind, level, flags, was_type=None):
        gd = self._data
        row = self._shown_tree(kind, flags, was_type).get(s)
        warn = None
        if row is not None and row > level:
            warn = tr('This skill sits in row %s of the tree. Learnt before that level, it can lock the level up '
                      'when the unit reaches row %s.', row, row)
        return {'id': s, 'name': gd.name('skill', s), 'desc': gd.describe('skill', s), 'refs': gd.refs('skill', s), 'row': row,
                'note': gd.notes.get(('skill', s)), 'modded': s in gd.modded('skill'),
                'in_tree': row is not None, 'warn': warn, 'known': s in gd.skills, 'icon': 'skill:' + s}

    # ---------- catalogs
    def catalog(self, what):
        try:
            gd = self._gd()
            if what == 'classes':
                rows = [{'id': k, 'name': gd.name('unitClass', k), 'group': g, 'factions': f,
                         'playable': g == 'base', 'modded': k in gd.modded('unitClass'), 'animal': traitrules.body(gd, k) != 'human',
                         'body': traitrules.body(gd, k)} for k, g, f in classrules.class_choices(gd)]
            elif what == 'traits':
                rows = [self._trait_info(k) for k in gd.traits
                        if not traitrules.hidden_reason(gd, k) and gd.text('trait', k)
                        and k not in gd.hidden.get('traits', ())]
            elif what == 'titles':
                rows = [{'id': k, 'name': gd.text('counter', k, 'props.title') or k,
                         'name_woman': gd.text('counter', k, 'props.titleWoman'),
                         'desc': gd.text('counter', k, 'name') or '',
                         'required': (x.get('props') or {}).get('titleRequired'),
                         'not_animal': bool((x.get('props') or {}).get('notAnimal')),
                         'modded': k in gd.modded('counter')}
                        for k, x in ops.unit_titles(gd).items()]
            elif what == 'ranks':
                rows = [{'id': k, 'name': gd.name('rank', k), 'max': x.get('max', -1), 'salary': x.get('salaryBonus') or 0,
                         'horseman': ops.horseman_only(x), 'cup': gd.name('item', ops.KNIGHT_CUP), 'modded': k in gd.modded('rank'),
                         'skills': [{'name': gd.name('skill', s['skill']), 'desc': gd.describe('skill', s['skill']),
                                     'icon': 'skill:' + s['skill']} for s in x.get('skills') or []]}
                        for k, x in sorted(ops.ranks(gd).items(), key=lambda r: -(r[1].get('priority') or 0))]
            elif what == 'professions':
                rows = [{'id': k, 'name': gd.name('trait', k), 'icon': 'trait:' + k} for k in gd.professions]
            elif what == 'statuses':
                rows = [{'id': k, 'name': gd.name('status', k), 'desc': gd.describe('status', k),
                         'icon': 'status:' + k, 'modded': k in gd.modded('status'), 'refs': gd.refs('status', k),
                         'note': traitrules.status_note(gd, k), 'lasts': traitrules.status_lasts(gd, k)} for k in gd.statuses
                        if traitrules.status_offer(gd, k)
                        and k not in gd.hidden.get('statuses', ())]
            elif what == 'skills':
                rows = [{'id': k, 'name': gd.name('skill', k), 'desc': gd.describe('skill', k), 'icon': 'skill:' + k,
                         'refs': gd.refs('skill', k), 'modded': k in gd.modded('skill'),
                         'note': gd.notes.get(('skill', k)), 'mech': skillsrc.mechanic(gd, k), 'only': skillsrc.only_for(gd, k),
                         'ww': skillsrc.is_werewolf_skill(gd, k, True), 'ww_any': skillsrc.is_werewolf_skill(gd, k, False)} for k in gd.skills
                        if gd.text('skill', k) and '??' not in gd.name('skill', k) and not k.startswith('AA_') and k not in gd.hidden.get('skills', ())
                        and not skillsrc.hidden_reason(gd, k) and not spec.game_only(gd, k)]  # basic attacks, item and battle skills: see skillsrc
            elif what == 'trees':
                seen, rows = set(), []
                for k, v in gd.group_types.items():
                    pat = (v.get('props') or {}).get('pattern')
                    ps = (gd.patterns.get(pat) or {}).get('passiveSkills') or []
                    nm = gd.name('groupType', k)
                    ps = [s for s, _ in skillsrc.prisoner_passives(gd, k)] if ps else []
                    if ps and nm and (nm, tuple(ps)) not in seen:
                        seen.add((nm, tuple(ps)))
                        rows.append({'id': k, 'name': classrules.tree_name(gd, k),
                                     'passives': [gd.name('skill', s) for s in ps]})
            elif what == 'items':
                rows = []
                pat_ok, seal_ok = set(invops.pattern_sources(gd)), set(invops.seal_sources(gd))
                for k, it in gd.items.items():
                    if invops.not_for_chest(gd, k) or k in gd.hidden.get('items', ()):
                        continue
                    nm = gd.name('item', k)
                    chain = gd.item_chain(k)
                    w, h = gd.item_size(k)
                    p = it.get('props') or {}
                    # names of what a seal of this helmet gives (Seal.getSkill: props.skill, props.passiveSkill),
                    # so Create Seal can search by skill
                    seal_sk = [gd.name('skill', s) for s in (p.get('skill'), p.get('passiveSkill')) if s] \
                        if k in seal_ok else []
                    rows.append({'id': k, 'name': nm, 'category': gamedata.item_category(chain), 'group': gamedata.item_group(chain),
                                 'type': chain[0] if chain else None,
                                 'type_name': gd.name('itemType', chain[0]) if chain else '',
                                 'rarity': it.get('rarity', 0), 'story': itemsrc.story(gd, k), 'npc': itemsrc.npc_only(gd, k),
                                 'modded': k in gd.modded('item'),
                                 'quest': itemsrc.quest(gd, k), 'craft': k in itemsrc.sources(gd)['craft_only'],
                                 'cls': invops.item_class(gd, k), 'w': w, 'h': h, 'icon': 'item:' + k,
                                 'pattern_ok': k in pat_ok, 'seal_ok': k in seal_ok, 'seal_skills': seal_sk})
                self._tell_apart(rows)
            elif what == 'texts':
                rows = {'rel': [v for k, v in gd.ui_group('relationship/states')],
                        'rel_werewolf': [v for k, v in gd.ui_group('relationship/states_werewolf')],
                        'levels': [v for k, v in gd.ui_group('trait_levels')],
                        'rarity': [v for k, v in gd.ui_group('item_rarity')]}
            else:
                raise edit.Refuse(tr('unknown catalog %s', what))
            if isinstance(rows, list):
                rows.sort(key=lambda r: (r.get('name') or '').lower())
            return self._ok(rows=rows)
        except Exception as ex:
            return self._err(ex)

    def _tell_apart(self, rows):
        """Gear with the same name, type and rarity (the three Haersir's Hjálmr): `twin_skills` when their skills
        differ, and `look` 1, 2... when they differ only in how they look (model, texture, icon).
        For Create Pattern, `pat` is the same number on those that give the same Pattern: it hands over the stats and
        the faction, which the game then shows on the other item (Item.getFaction reads getOverriddenInf); not the
        skill, not the look. `twin_faction` names the faction where that is the difference."""
        gd, same = self._data, {}
        for r in rows:
            if r['cls'] in ('st.item.Weapon', 'st.item.Armor', 'st.item.Helmet'):
                same.setdefault((r['name'], r['type'], r['rarity']), []).append(r)
        for group in same.values():
            if len(group) < 2:
                continue
            pats = []
            for r in group:
                pat = str(gd.items[r['id']].get('baseBonus')), itemsrc.faction(gd, r['id'])
                if pat not in pats:
                    pats.append(pat)
                r['pat'] = pats.index(pat)
            if len({f for _, f in pats}) > 1:
                for r in group:
                    r['twin_faction'] = pats[r['pat']][1]
            by_skill = {}
            for r in group:
                p = gd.items[r['id']].get('props') or {}
                by_skill.setdefault(tuple(s for s in (p.get('skill'), p.get('passiveSkill')) if s), []).append(r)
            for skills, twins in by_skill.items():
                looks = []
                for r in twins:
                    if len(by_skill) > 1:
                        r['twin_skills'] = [gd.name('skill', s) for s in skills]
                    it = gd.items[r['id']]
                    p = it.get('props') or {}
                    look = p.get('model'), p.get('skinTexture'), str(it.get('icon'))
                    if look not in looks:
                        looks.append(look)
                    r['look'] = looks.index(look) + 1
                if len(looks) < 2:
                    for r in twins:
                        del r['look']

    def item_info(self, kind, level=None, quality=None, src=None, layers=None):
        """What the item does: lore text, its stats, the skill it gives (weapons) and the passive skill it carries.
        Gear (weapons, armours, helmets, shields) gets the game's real values at `level` / `quality` (core/itemstats.py;
        `src` = the pattern source item, `layers` = armour layers); other items their listed values."""
        try:
            gd = self._gd()
            it = gd.items.get(kind)
            if it is None:
                return self._err(edit.Refuse(tr('unknown item')))
            p = it.get('props') or {}
            bon = []
            gear = invops.item_class(gd, kind) in ('st.item.Weapon', 'st.item.Armor', 'st.item.Helmet')
            lv, q = int(level or 1), int(quality or 0)
            if gear:
                for b in itemstats.stats(gd, kind, lv, q, src, layers or ()):
                    bon.append({'name': gd.name('attribute', b['attr']), 'value': b['value'], 'pct': b['pct']})
            else:
                for b in it.get('baseBonus') or []:
                    a = b.get('attribute')
                    bon.append({'name': gd.name('attribute', a), 'value': b.get('value'), 'pct': gd.pct(b)})
            def sk(s):
                """A switch skill (Yrsa, Macabre, Despair) has no text: the game uses one of its switchSkills
                (getSwitchSkillIdx). When the choice is player / enemy, the player's one (index 0) is shown;
                otherwise all of them, with when each is used."""
                if not s:
                    return None
                row = gd.skills.get(s) or {}
                subs = [x.get('skill') for x in ((row.get('props') or {}).get('switchData') or {}).get('switchSkills') or []]
                if subs and not gd.describe('skill', s):
                    script = row.get('script') or ''
                    if re.search(r'isPlayer\(unit\)\s*\?\s*0', script):
                        return sk(subs[0])
                    when = SWITCH_WHEN.get(s, [])
                    out = sk(subs[0])
                    out['switch'] = [dict(sk(x), when=tr(when[n]) if n < len(when) else None) for n, x in enumerate(subs)]
                    out['name'] = ' / '.join(gd.name('skill', x) for x in subs)
                    out['desc'] = tr('The game uses one of these skills, depending on the state of the unit:')
                    out['refs'] = []
                    return out
                return {'id': s, 'name': gd.name('skill', s), 'desc': gd.describe('skill', s),
                        'refs': gd.refs('skill', s), 'icon': 'skill:' + s}
            food = None
            if 'Food' in gd.item_chain(kind) and p.get('foodQuantity') != 0:
                # Item.getFoodQuantity: foodQuantity, or 1 for any Food without one (Cured Meat, Dried Fish)
                food = {'qty': p.get('foodQuantity') or 1, 'meat': gd.food_type_count(kind, 'Meat'),
                        'veg': gd.food_type_count(kind, 'Vegetables')}
            # props.bonuses (backpack / belt accessories, tools, meals, commands...): the text of each `bonus` row,
            # its ::value:: from the item's entry or else the bonus's fixedValue; hidden ones are not shown in game
            brow = {b['id']: b for b in gd.lines('bonus')}
            effects = []
            tool = it.get('tool') or {}
            # camp tools: tool.personalBonuses (always) and tool.bonusesIfAssigned (with a unit assigned)
            for pre, lst in (('', p.get('bonuses')), ('', tool.get('personalBonuses')),
                             (tr('When a unit is assigned: '), tool.get('bonusesIfAssigned'))):
                for e in lst or []:
                    if not isinstance(e, dict) or e.get('hidden') or not e.get('bonus'):
                        continue
                    v = e.get('value', ((brow.get(e['bonus']) or {}).get('props') or {}).get('fixedValue'))
                    t = gd.describe('bonus', e['bonus'], {'value': v} if v is not None else None)
                    if t and pre + t not in effects:
                        effects.append(pre + t)
            return self._ok(lore=gd.describe('item', kind), faction=itemsrc.faction(gd, kind), bonuses=bon, skill=sk(p.get('skill')), food=food, effects=effects,
                            real={'level': lv, 'quality': q, 'pattern': gd.name('item', src) if src else None} if gear else None,
                            passive=sk(p.get('passiveSkill')), weight=it.get('weight'), price=it.get('price'),
                            note=gd.notes.get(('item', kind)) or tr(itemsrc.UNFINISHED.get(kind, '')) or None)
        except Exception as ex:
            return self._err(ex)

    def preview_piece(self, kind, woman, n, face=None):
        """One piece (face / hair / beard) of the 3D head preview (core/preview.py); hair and beard need the face (its prefab
        places the hair, its joints the beard)."""
        try:
            if getattr(self, '_preview', None) is None or self._preview.gd is not self._gd():
                self._preview = preview.Preview(self._gd())
            return self._ok(**self._preview.piece(kind, bool(woman), int(n), None if face is None else int(face)))
        except Exception as ex:
            return self._err(ex)

    def preview_animal(self, look, body=False):
        """War horse or pony with its coat: the head (troop list portrait) or the whole animal (Appearance preview),
        see core/preview.py animal."""
        try:
            return self._ok(**self._previewer().animal(look if isinstance(look, dict) else {}, bool(body)))
        except Exception as ex:
            return self._err(ex)

    def preview_texture(self, path, png=False):
        """Data URL of a model texture for the 3D preview, or None: as the game ships it, or as a PNG when asked for."""
        try:
            if getattr(self, '_preview', None) is None or self._preview.gd is not self._gd():
                self._preview = preview.Preview(self._gd())
            raw = None if png else self._preview.dds(path)
            if raw:
                return 'data:image/vnd-ms.dds;base64,' + base64.b64encode(raw).decode()
            png = self._preview.texture(path)
            return 'data:image/png;base64,' + base64.b64encode(png).decode() if png else None
        except Exception:
            return None

    def icon(self, key):
        """Data URL of an icon: 'skill:Dash', 'trait:Robust', 'status:Skilled', 'item:Apple', 'class:Spearman'."""
        if key in self._icons:
            return self._icons[key]
        gd = self._gd()
        sheet, _, k = key.partition(':')
        sheet = {'class': 'unitClass'}.get(sheet, sheet)
        tab = {'skill': gd.skills, 'trait': gd.traits, 'status': gd.statuses, 'item': gd.items,
               'unitClass': gd.classes}.get(sheet, {})
        ic = (tab.get(k) or {}).get('icon')
        if not ic and sheet == 'unitClass':
            ic = self._mount_icon(gd, k)
        url = None
        if ic:
            try:
                png = gd.icon_png(ic, size=None if sheet == 'item' else 64)
                if png:
                    url = 'data:image/png;base64,' + base64.b64encode(png).decode()
            except Exception:
                url = None
        self._icons[key] = url
        return url

    @staticmethod
    def _mount_icon(gd, kind):
        """Pony and horse classes have no icon of their own: use the game's pony / horse head (the troop counters of
        the world map, 'icon' sheet PonyCount / HorseCount)."""
        c = gd.classes.get(kind) or {}
        props = c.get('props') or {}
        if not props.get('isAnimal'):
            return None
        want = 'PonyCount' if 'Pony' in kind else (
            'HorseCount' if 'Horse' in kind or props.get('mountData') or 'Horse' in str(props.get('armorKind')) else None)
        if not want:
            return None
        return next((l.get('icon') for l in gd.lines('icon') if l.get('id') == want), None)

    def icons(self, keys):
        """Many icons in one call: every pywebview call is a round trip, so a list of 400 rows asked one by one
        took seconds. {key: data URL or None}."""
        return {k: self.icon(k) for k in keys[:500]}

    # ---------- inventory and recruit views
    def inventory(self):
        try:
            return self._ok(items=[dict(invops.describe(self._ss, self._data, e), index=i)
                                   for i, e in enumerate(invops.entries(self._ss)) if e is not None],
                            sorts=[{'id': k, 'name': self._data.ui('tips/inventory_sort', k, k)} for k in invops.SORTS],
                            money=invops.money(self._ss), morale=invops.morale(self._ss, self._data),
                            wanted=wanted.state(self._ss, self._data),
                            width=invops.inventory(self._ss).get('width') or 6,
                            # the game's names of the two currencies (item Gold = Krowns)
                            money_names={k: self._data.name('item', k) for k in invops.MONEY + ('Happiness', 'ActionPoint')})
        except Exception as ex:
            return self._err(ex)

    def add_ons(self, what):
        """Oils, armour layers or seals for the chest's item card: id, name, icon, what it does and, for a layer, the
        level it needs. A seal's id is its source helmet; `dup` = an earlier row has the same name and skill."""
        try:
            gd, out, seen = self._gd(), [], set()
            for k in {'oil': invops.oils, 'layer': invops.layers, 'seal': invops.seal_sources}[what](gd):
                it = gd.items[k]
                p = invops.seal_skill(gd, k) if what == 'seal' else (it.get('props') or {}).get('passiveSkill')
                if what == 'seal':    # the skill only: the stats stay on the source helmet
                    key = (gd.name('item', k), p, k in gd.modded('item'))
                    out.append({'id': k, 'name': gd.name('item', k), 'icon': 'item:' + k, 'rarity': it.get('rarity') or 0, 'level': 0,
                                'skill': p, 'desc': gd.name('skill', p) + '\n' + (gd.describe('skill', p) or ''), 'refs': gd.refs('skill', p),
                                'modded': k in gd.modded('item'), 'dup': key in seen})
                    seen.add(key)
                    continue
                bon = ['%s %s%s%s' % (gd.name('attribute', b['attribute']), '+' if b['value'] >= 0 else '−', abs(b['value']),
                                      '%' if gd.pct(b) else '') for b in it.get('baseBonus') or []]
                out.append({'id': k, 'name': gd.name('item', k), 'icon': 'item:' + k, 'rarity': it.get('rarity') or 0,
                            'desc': '\n'.join(bon + ([gd.describe('skill', p)] if p else [])), 'refs': gd.refs('skill', p) if p else [],
                            'level': invops.layer_level(gd, k) if what == 'layer' else 0, 'modded': k in gd.modded('item')})
            return self._ok(rows=sorted(out, key=lambda r: (r['rarity'], r['name'])))
        except Exception as ex:
            return self._err(ex)

    def item_colours(self, index):
        """Colour edits of one chest item, with the dye variants' icons as pictures."""
        try:
            gd = self._data
            r = invops.colours(self._ss, gd, int(index))
            if r['dye']:
                pic = lambda ic: (lambda b: 'data:image/png;base64,' + base64.b64encode(b).decode() if b else None)(gd.icon_png(ic, 48))
                r['dye']['icon'] = pic(r['dye']['icon'])
                for o in r['dye']['options']:
                    o['icon'] = pic(o['icon'])
            return self._ok(**r)
        except Exception as ex:
            return self._err(ex)

    def candidates(self):
        try:
            return self._ok(rows=recruit.candidates(self._ss, self._data))
        except Exception as ex:
            return self._err(ex)

    def stable(self, kind, look, change, seed):
        """The new Pony or War Horse being made in Recruit > Stables: its coat after `change` with the choices left (same
        shape as unit().appearance), and what the game's rules rolled for it with this seed. Changes nothing."""
        try:
            gd, counts = self._data, self._previewer().animal_counts()
            roll = recruit.stable_roll(self._ss, gd, kind, seed)
            look, change = _whole(look or {}), _whole(change or {})
            if kind == 'Pony':
                ap = {'kind': 'pony', 'pony': 1, 'tex': change.get('tex', look.get('tex') or 0), 'unset': False,
                      'options': {'coats': list(range(counts['pony_coats']))}}
            else:
                sd = ops.horse_look({k: v for k, v in look.items() if v}, change, counts)
                cur = {k: sd.get(k) or 0 for k in ops.HORSE_KEYS}
                ap = dict(cur, kind='horse', horse=1, unset=False, options=ops.horse_options(counts, cur))
            return self._ok(kind=kind, names={k: gd.name('unitClass', k) for k in recruit.STABLE_KINDS}, level=roll['level'],
                            appearance=ap, traits=[{'icon': 'trait:' + t if gd.traits[t].get('icon') else None, 'name': gd.name('trait', t),
                                                    'desc': gd.describe('trait', t)} for t in roll['traits']])
        except Exception as ex:
            return self._err(ex)

    def human(self, kind, seed, state, change):
        """The companion being made in Recruit > Generate new companion: `state` {'woman', 'look'} after `change` (the keys of
        set_appearance), and what the game's rules rolled for it with this seed. Changes nothing."""
        try:
            gd = self._data
            kinds = recruit.human_classes(self._ss, gd)
            kind = kind if kind in kinds else kinds[0]
            roll = recruit.human_roll(self._ss, gd, kind, seed)
            state, change = state or {}, _whole(change or {})
            woman = bool(state.get('woman', roll['woman']))
            sd = dict(roll['looks'][woman], **_whole(state.get('look') or {}))
            if change:
                woman, sd = ops.human_look(gd, sd, woman, change)
            job = roll['job']
            return self._ok(kind=kind, kinds=self._made_kinds(kinds), freed=gd.name('trait', 'Freed'), woman=woman, look=sd,
                            appearance=self._human_look(sd, woman), level=roll['level'], top=roll['top'],
                            names=roll['names'], salary=roll['salary'], will=self._made_will(kind, roll),
                            job={'name': gd.name('trait', job[0]), 'icon': 'trait:' + job[0], 'level': job[1]} if job else None,
                            traits=self._made_traits(roll))
        except Exception as ex:
            return self._err(ex)

    def animal(self, kind, seed):
        """The animal being made in Recruit > Generate animal companion, as the game's rules rolled it. Changes nothing."""
        try:
            gd = self._data
            kinds = recruit.animal_classes(self._ss, gd)
            kind = kind if kind in kinds else kinds[0]
            roll = recruit.animal_roll(self._ss, gd, kind, seed, self._previewer().animal_counts())
            return self._ok(kind=kind, kinds=self._made_kinds(kinds), name=roll['name'], level=roll['level'], top=roll['top'],
                            coat=roll['tex'] is not None or roll['skin'] is not None,
                            will=self._made_will(kind, roll), traits=self._made_traits(roll))
        except Exception as ex:
            return self._err(ex)

    def _made_will(self, kind, roll):
        gd = self._data
        base = next((s.get('value') for s in gd.classes[kind].get('stats') or [] if s['attribute'] == 'Willpower'), None)
        return {'roll': roll['morale'], 'max': ops.will_max(gd), 'base': base}

    def _made_kinds(self, kinds):
        group = {k: g for k, g, _ in classrules.class_choices(self._data)}
        gd = self._data
        tree = lambda k: classrules.home_tree(gd, k) if group[k] == 'faction' else None
        return [{'id': k, 'name': gd.name('unitClass', k), 'group': group[k],
                 'tree': classrules.tree_name(gd, tree(k)) if tree(k) else None} for k in kinds]

    def _made_traits(self, roll):
        gd = self._data
        return [{'icon': 'trait:' + t if gd.traits[t].get('icon') else None, 'name': gd.name('trait', t),
                 'desc': gd.describe('trait', t)} for t in roll['traits']]

    def outside(self):
        try:
            return self._ok(rows=recruit.outside(self._ss, self._data))
        except Exception as ex:
            return self._err(ex)

    def preview(self, uid):
        try:
            return self._ok(**self._sheet(uid))
        except Exception as ex:
            return self._err(ex)

    def has_changes(self):
        """Edits not written yet (main.py asks before the window closes)."""
        return self._ss is not None and bool(self._net)   # as of the last edit: this call does not wait for the lock

    # ---------- edits
    def do(self, op, args):
        """Run one edit; on refusal nothing changes. Each edit only writes the graph again (a cheap check); the
        whole result is verified against the file by write(), before anything is written."""
        if self._ss is None:
            return {'ok': False, 'error': tr('Open a save first.')}
        n = len(self._ss.log)
        try:
            args = _whole(args)
            keys = changes.slots(op, args, self._ss)
            self._log_at = n
            OPS[op](self, self._ss, self._data, args)
            self._ss.body()  # light check at each edit: the graph is written again; the full check runs at Save
        except Exception as ex:
            self._replay(self._done)  # back to the last good state
            return self._err(ex)
        label = self._pretty('; '.join(self._ss.log[n:]) or op)
        self._done.append(Step(self._ss.me, op, args, label, keys))
        return self._ok(**self.state())

    def batch(self, steps):
        """Several edits as one undo step (for example recruiting several units)."""
        if self._ss is None:
            return {'ok': False, 'error': tr('Open a save first.')}
        n = len(self._ss.log)
        try:
            steps = [(op, _whole(args)) for op, args in steps]
            for op, args in steps:
                self._log_at = len(self._ss.log)
                OPS[op](self, self._ss, self._data, args)
            self._ss.body()
        except Exception as ex:
            self._replay(self._done)
            return self._err(ex)
        self._done.append(Step(self._ss.me, 'batch', steps, self._pretty('; '.join(self._ss.log[n:])), None))
        return self._ok(**self.state())

    def _pretty(self, text):
        """Game ids in a change label -> the names the game shows."""
        gd = self._data
        tabs = (('item', gd.items), ('trait', gd.traits), ('skill', gd.skills), ('status', gd.statuses),
                ('unitClass', gd.classes), ('groupType', gd.group_types))

        def name(m):
            w = m.group(0)
            for sheet, tab in tabs:
                if w in tab and gd.text(sheet, w):
                    return gd.name(sheet, w)
            return w
        return re.sub(r'(?<![A-Za-z0-9_])[A-Z][A-Za-z0-9_]+', name, text)

    def _replay(self, steps):
        me = self._ss.me
        self._ss = edit.Session(self._sv)
        self._log_at = 0    # the log is only read for the edit being made
        for step in steps:
            op, args, _, _ = step
            self._ss.me = step.me
            if op == 'batch':
                for o, a in args:
                    OPS[o](self, self._ss, self._data, a)
            else:
                OPS[op](self, self._ss, self._data, args)
        self._ss.me = me
        self._done = list(steps)

    def set_player(self, uid):
        """Co-op saves: the player whose units and inventory are shown and edited from now on."""
        try:
            pl = next((p for p in self._ss.players() if p.uid == uid), None)
            if pl is None:
                raise edit.Refuse(tr('player not found'))
            self._ss.me = pl.uid
            return self._ok(**self.state())
        except Exception as ex:
            return self._err(ex)

    def undo(self):
        try:
            if self._done:
                self._ss.me = self._done[-1].me    # show the company the undone change belongs to
                self._replay(self._done[:-1])
            return self._ok(**self.state())
        except Exception as ex:
            return self._err(ex)

    def discard(self):
        try:
            self._replay([])
            return self._ok(**self.state())
        except Exception as ex:
            return self._err(ex)

    def write(self):
        if self._ss is None or not self._changes():
            return {'ok': False, 'error': tr('Nothing to save.')}
        if game_running():
            return {'ok': False, 'error': tr('Wartales is running. Close the game before saving (it would overwrite '
                                             'the file, or load an old copy).')}
        try:
            # the full check (the written graph read back and compared with the file, object by object); until
            # 2026-12-16 it ran at every edit, about 2 s each
            try:
                body = self._ss.result()
            except edit.Refuse as ex:
                raise edit.Refuse(tr('The check before saving refused the changes (%s). Nothing was written: undo '
                                     'the last changes and save again.', ex))
            # the game may have saved since this file was opened: writing now would throw that progress away
            if self._sv.changed_on_disk():
                raise edit.Refuse(tr('This save changed after the editor opened it (the game saved again, or the file '
                                     'was replaced). Nothing was written.'))
            # runs under the session lock (_locked): main.quit_now waits for it before ending the process
            bak = edit.backup_and_write(self._sv, body)
            self._complete_icons()
            path, me = self._sv.path, self._ss.me
            r = self.open(path)
            if r['ok'] and me in self._ss.objs and self._ss.objs[me].cls == self._ss.player().cls:
                self._ss.me = me
                r.update(self.state())
            r['backup'] = bak
            self._clean_backups(os.path.dirname(os.path.abspath(path)))
            return r
        except Exception as ex:
            return self._err(ex)


# ---------- one call at a time on the open save
# pywebview runs each js_api call on its own thread, so two quick clicks could run two edits on the same session at
# once (seen in the 2026-12-16 review: the screen and the undo list disagreed). Every method that reads or changes
# the open save takes this lock; the ones that only read the game data, open a dialog or answer the close prompt
# (has_changes, which must not wait behind a save being written) do not.
def _locked(fn):
    import functools

    @functools.wraps(fn)
    def run(self, *args, **kwargs):
        with self._lock:
            return fn(self, *args, **kwargs)
    return run


for _name in ('modded_content', 'backup_delete', 'backup_restore', 'backup_days', 'set_lang', 'open', 'state', 'banner', 'add_banner_icon', 'unit', 'inventory', 'item_colours',
              'candidates', 'stable', 'human', 'animal', 'outside', 'preview', 'set_player', 'do', 'batch', 'undo', 'discard', 'write'):
    setattr(Api, _name, _locked(getattr(Api, _name)))
del _name
