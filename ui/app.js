'use strict';
/* Wartales Character Editor - interface. All data and edits go through window.pywebview.api (core/api.py). */

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const S = {state: null, uid: null, sheet: null, sub: 'main', page: 'troop', cat: {}, texts: null, relOpen: false,
  relSearch: '', inv: [], invSel: null, invFilter: 'All', rec: [], recSel: new Set(), recSource: 'new',
  recOpts: {animals: true, humans: true, bosses: true, named: false, cut: true, prisoner: false, tree: ''}, recPrev: null};

// ---------- texts of the app (language add-ons, core/i18n.py): T(english, args...) gives the text in the
// chosen language; %s in the text is replaced by the next argument. Game texts come translated from the game itself.
let TX = {};
const N = s => s; // marks a text that is translated later with T(variable), so the text list (tools/i18n_texts.py) finds it
function T(s, ...a) {
  let r = TX[s];
  if (r == null || r === '') r = s;
  let i = 0;
  return a.length ? r.replace(/%[sd]/g, () => String(a[i++] ?? '')) : r;
}
function applyStaticTexts() {
  $$('[data-t]').forEach(el => { el.textContent = T(el.dataset.t); });
  $$('[data-t-title]').forEach(el => { el.title = T(el.dataset.tTitle); el.setAttribute('aria-label', el.title); });
  $$('[data-t-ph]').forEach(el => { el.placeholder = T(el.dataset.tPh); });
}

// ---------- api
async function api(name, ...args) {
  let r;
  try { r = await window.pywebview.api[name](...args); }
  catch (e) { toast(T('Error: %s', e), true); return null; }
  if (r && r.ok === false) { toast(r.error, true); if (r.trace) console.error(r.trace); return null; }
  return r;
}
let toastT = null;
function toast(msg, bad = false) {
  const t = $('#toast');
  t.textContent = msg; t.className = bad ? 'bad' : '';
  clearTimeout(toastT); toastT = setTimeout(() => t.className = 'hidden', bad ? 7000 : 3500);
}

// ---------- icons (loaded lazily, one at a time, cached)
const iconCache = {}; let iconQ = Promise.resolve();
function ico(key, cls = '', letter = '') { return key ? `<img data-icon="${esc(key)}" class="${cls}" alt="" ${letter ? `data-letter="${esc(letter)}"` : ''}>` : `<span class="noimg ${cls}"></span>`; }
function fillIcons(root = document) {
  const wait = [];
  for (const img of $$('img[data-icon]:not([src])', root)) {
    if (img.dataset.icon in iconCache) setIcon(img, iconCache[img.dataset.icon]); else wait.push(img);
  }
  if (!wait.length) return;
  // one call for every missing icon (a call per icon took seconds on long lists)
  iconQ = iconQ.then(async () => {
    const need = [...new Set(wait.map(i => i.dataset.icon))].filter(k => !(k in iconCache));
    if (need.length) Object.assign(iconCache, await window.pywebview.api.icons(need));
    for (const img of wait) if (img.dataset.icon) setIcon(img, iconCache[img.dataset.icon]);
  }).catch(() => {});
}
function setIcon(img, url) {
  if (url) { img.src = url; return; }
  img.removeAttribute('data-icon');
  if (img.dataset.letter) {  // class without an icon in the game data: a letter avatar
    const s = document.createElement('span');
    s.className = img.className + ' noimg letter'; s.textContent = img.dataset.letter;
    img.replaceWith(s);
  } else img.style.visibility = 'hidden';
}

// ---------- catalogs
async function cat(name) {
  if (!S.cat[name]) { const r = await api('catalog', name); S.cat[name] = r ? r.rows : []; }
  return S.cat[name];
}

// ---------- modal
function modal(title, body, buttons = [], wide = false) {
  $('#mTitle').textContent = title;
  $('#mBody').innerHTML = body;
  const f = $('#mFoot'); f.innerHTML = '';
  for (const b of buttons) {
    const el = document.createElement('button');
    el.textContent = b.label; if (b.cls) el.className = b.cls;
    el.onclick = async () => { const keep = b.fn ? await b.fn() : false; if (!keep) closeModal(); };
    f.appendChild(el);
  }
  $('#modal .win').style.width = wide ? 'min(980px,95vw)' : '';
  $('#modal').classList.remove('hidden');
  fillIcons($('#modal'));
}
function closeModal() { $('#modal').classList.add('hidden'); }
$('#mClose').onclick = closeModal;
$('#modal').onclick = e => { if (e.target.id === 'modal') closeModal(); };

/* picker: rows [{id,name,icon,desc,extra}] ; onPick(row) ; filters [{label, test}] */
function picker(title, rows, onPick, opts = {}) {
  let q = '', f = 0, sel = null;
  const filters = opts.filters || [];
  const draw = () => {
    const t = q.toLowerCase();
    const list = rows.filter(r => (!filters.length || filters[f].test(r)) &&
      (!t || (r.name || '').toLowerCase().includes(t) || r.id.toLowerCase().includes(t) || (r.desc || '').toLowerCase().includes(t)));
    $('#pList').innerHTML = list.slice(0, 400).map(r => `<div class="pi${sel && sel.id === r.id ? ' on' : ''}${r.off ? ' off' : ''}" data-id="${esc(r.id)}">
      ${opts.noIcons ? '' : ico(r.icon)}<div class="grow"><div>${esc(r.name)}${opts.kind ? moddedTag(r.modded, opts.kind) : ''} ${r.extra || ''}</div>
      ${r.desc ? `<div class="d">${esc(r.desc.replace(/\s*\n+\s*/g, ' · ')).slice(0, 220)}</div>` : ''}</div></div>`).join('') +
      (list.length > 400 ? `<p class="dim">${T('%s more, refine the search.', list.length - 400)}</p>` : '') +
      (!list.length ? `<p class="dim">${T('Nothing found.')}</p>` : '');
    fillIcons($('#pList'));
    $$('#pList .pi:not(.off)').forEach(el => el.onclick = () => { sel = rows.find(r => r.id === el.dataset.id); draw(); showSel(); });
    $$('#pList .pi:not(.off)').forEach(el => el.ondblclick = () => { sel = rows.find(r => r.id === el.dataset.id); go(); });
  };
  const showSel = () => { $('#pSel').innerHTML = sel ? (opts.detail ? opts.detail(sel) : `<b>${esc(sel.name)}</b>`) : `<span class="dim">${T('Nothing picked.')}</span>`; fillIcons($('#pSel')); };
  const go = async () => { if (!sel) { toast(T('Pick one first.'), true); return true; } closeModal(); await onPick(sel); return true; };
  modal(title, `<div class="row" style="margin-bottom:8px"><input id="pQ" class="grow" placeholder="${esc(T('Search'))}">
    ${filters.length ? `<span class="filters" id="pF" style="margin:0">${filters.map((x, i) => `<button class="small${i === 0 ? ' on' : ''}" data-i="${i}">${esc(x.label)}</button>`).join('')}</span>` : ''}</div>
    <div class="plist" id="pList" style="max-height:${opts.listH || '48vh'};overflow:auto"></div>
    <div id="pSel" class="box" style="margin-top:10px"></div>`,
    [{label: T('Cancel')}, {label: opts.okLabel || T('Add'), cls: 'primary', fn: go}], opts.wide);
  $('#pQ').oninput = e => { q = e.target.value; draw(); };
  $$('#pF button').forEach(b => b.onclick = () => { f = +b.dataset.i; $$('#pF button').forEach(x => x.classList.toggle('on', x === b)); draw(); });
  $('#pQ').focus(); draw(); showSel();
}

// ---------- header / file
async function start() {
  const r = await api('init');
  if (r) { TX = r.texts || {}; applyStaticTexts(); }
  $('#loading').classList.add('hidden');
  if (r && r.no_game) { drawLangs(r.languages, r.language); askGame(); return; }
  if (!r) { notReadable({}); return; }
  if (r.unreadable) { drawLangs(r.languages, r.language); notReadable(r); return; }
  drawLangs(r.languages, r.language);
  S.mod = r.mod;
  fillSaves(r.saves);
  $('#btnBackups').disabled = false;
  if (r.cleaned) toast(T('%s old backups deleted.', r.cleaned));
  if (r.addons.length) toast(T('Add-ons: %s', r.addons.join(', ')));
  S.texts = await cat('texts');
  if (r.saves.length) await openSave(r.saves[0].path); else noSaves(r.save_folder);
  if (r.missing.length && $('#modal').classList.contains('hidden')) missingTables(r);
}
// the game's data has no such tables (an older game, or a mod made for one): the editor works without them, and says so
function missingTables(r) {
  modal(T('Part of the game data is missing'), `<p>${T('The file <b>%s</b> does not have these tables: <b>%s</b>. It is probably from another version of Wartales, or from a mod made for one.', esc(r.data_pak), esc(r.missing.join(', ')))}</p>
    <p>${T('You can use the editor, but it leaves out what depends on them, and some values, such as the wage, may differ from the game.')}</p>
    <div class="note">${r.data_pak === 'res.pak' ? T('To fix it, update the game. Keep a copy of your save before you change it.') : T('To fix it, update the mod or take its file out of the game folder. Keep a copy of your save before you change it.')}</div>`,
    [{label: T('Support info'), fn: async () => { await supportInfo(); return true; }}, {label: T('Close')}]);
}
// the game is here but its save folder is empty: say where the editor looked and the usual reasons
function noSaves(folder) {
  modal(T('No saves were found'), `<p>${T('The editor looked in this folder and in its <b>beta</b> folder, and there is no save there:')}</p>
    <p class="path">${esc(folder)}</p>
    <p>${T('The usual reasons:')}</p>
    <ul><li>${T('Wartales is installed in more than one place, and your saves are in the other one. Press <b>Choose another folder…</b> to pick it.')}</li>
    <li>${T('The campaign was in the <b>Ironmen</b> save mode: the game deletes that save after a Game Over.')}</li>
    <li>${T('The campaign was not saved yet. Save it in the game, then press <b>Look again</b>.')}</li></ul>
    <div class="note">${T('If your save is somewhere else, close this window and use <b>Open…</b> at the top.')}</div>`,
    [{label: T('Choose another folder…'), fn: async () => !await chooseGame()},
     {label: T('Look again'), cls: 'primary', fn: async () => {
       const l = await api('list_saves');
       if (!l) return true;
       fillSaves(l.saves);
       if (!l.saves.length) { toast(T('There is still no save there.'), true); return true; }
       closeModal();   // first: openSave has a window of its own for a save it cannot read
       await openSave(l.saves[0].path);
       return true;
     }}]);
}
// the folder of the game: asked when it is not found, or changed with the button (api.choose_game keeps it)
function askGame() {
  $('#btnBrowse').disabled = true;
  modal(T('Where is Wartales?'), `<p>${T('The editor did not find Wartales on this computer. It reads the names, pictures and rules from your own game.')}</p>
    <p>${T('Choose the folder where the game is installed: the one with <b>Wartales.exe</b> and <b>res.pak</b> in it.')}</p>
    <div class="note">${T('In Steam: right-click Wartales in your library, then Manage, then Browse local files. The folder that opens is the one.')}</div>`,
    [{label: T('Choose the folder…'), cls: 'primary', fn: async () => !await chooseGame()}]);
}
// the folder is right but a file in it cannot be read (gamedata.Unreadable): often a mod that replaces res.pak
function notReadable(r) {
  $('#btnBrowse').disabled = true;
  const pak = r.unreadable, mod = pak && pak !== 'res.pak';
  modal(T('Wartales was found, but not read'), !pak ? `<p>${T('Something went wrong while the editor was starting. Close it and open it again.')}</p>`
    : `<p>${T('The game folder is right, but the editor could not read the file <b>%s</b> in it.', esc(pak))}</p>
    <p>${mod ? T('This file comes from a mod. It may be damaged, or made for another version of the game: update the mod, or take the file out of the folder.')
      : T('This usually happens when a mod replaces the <b>res.pak</b> of the game, or when that file is damaged or from another version. The editor needs the original file.')}</p>
    ${mod ? '' : `<div class="note">${T('To get the original back, in Steam: right-click Wartales in your library, then Properties, then Installed Files, then Verify integrity of game files. This removes the mod that replaced the file. Mods that come as <b>res1.pak</b> work with the editor.')}</div>`}
    <p class="dim">${T('Game folder: %s', esc(r.folder))}<br>${T('Details: %s', esc(r.why))}</p>`,
    [{label: T('Support info'), fn: async () => { await supportInfo(); return true; }},
     {label: T('Choose another folder…'), fn: async () => !await chooseGame()},
     {label: T('Try again'), cls: 'primary', fn: () => { location.reload(); return true; }}]);
}
async function chooseGame() {
  const r = await api('choose_game');
  if (!r || !r.path) return false;
  location.reload(); // everything on the screen came from the other folder
  return true;
}
$('#btnGame').onclick = async () => { if (await confirmLose()) await chooseGame(); };
// what a report of a problem needs (core/support.py), shown before it is copied
async function supportInfo() {
  const r = await api('support_info');
  if (!r) return;
  modal(T('Support info'), `<p>${T('Reporting a problem? Copy this text and paste it into your comment, along with what you were doing at the time.')}</p>
    <pre class="support" id="supText">${esc(r.text)}</pre>
    <p class="dim">${T('The editor leaves out folders and the names of players, units and saves. Nothing is sent: the text only goes where you paste it, so have a look at it first.')}</p>`,
    [{label: T('Close')}, {label: T('Copy'), cls: 'primary', fn: () => {
      const s = getSelection(); s.removeAllRanges();
      const g = document.createRange(); g.selectNodeContents($('#supText')); s.addRange(g);
      if (document.execCommand('copy')) toast(T('Copied.')); else toast(T('It could not be copied. The text is selected: press Ctrl+C.'), true);
      return true;
    }}]);
}
$('#btnSupport').onclick = supportInfo;
function fillSaves(saves) {
  S.saves = saves;
  $('#saveSel').innerHTML = `<option value="">${esc(saves.length ? T('Pick a save…') : T('No saves were found'))}</option>` + saves.map(s =>
    `<option value="${esc(s.path)}">${esc(s.name)}${s.beta ? ' (beta)' : ''} — ${new Date(s.mtime * 1000).toLocaleString()}</option>`).join('');
}
async function confirmLose() {
  if (!S.state || !S.state.changed) return true;
  return confirm(T('There are changes that were not saved. Forget them?'));
}
$('#saveSel').onchange = async e => {
  if (!e.target.value) return;
  if (!await confirmLose()) { e.target.value = S.state ? S.state.file : ''; return; }
  await openSave(e.target.value);
};
$('#btnBrowse').onclick = async () => {
  if (!await confirmLose()) return;
  const r = await api('pick_file');
  if (r && r.path) await openSave(r.path);
};
// language buttons: one flag per language add-on; a language sets both the app texts and the game texts
function drawLangs(langs, cur) {
  $('#langSel').innerHTML = (langs || []).map(l => `<button class="flag${l.code === cur ? ' on' : ''}" data-lang="${esc(l.code)}"
    title="${esc(l.name)}" aria-label="${esc(l.name)}">${l.flag ? `<img src="${l.flag}" alt="">` : esc(l.code)}</button>`).join('');
  $$('#langSel [data-lang]').forEach(b => b.onclick = () => setLang(b.dataset.lang));
}
async function setLang(code) {
  const r = await api('set_lang', code);
  for (const k in _itemInfo) delete _itemInfo[k]; // item descriptions are in the game's language
  if (!r) return;
  TX = r.texts || {};
  applyStaticTexts();
  drawLangs(r.languages, r.language);
  fillSaves(S.saves || []);
  if (S.state) $('#saveSel').value = S.state.file;
  S.cat = {}; for (const k in iconCache) delete iconCache[k];
  S.texts = await cat('texts');
  if (S.state) {
    // class names and the change list come from Python: read them again in the new language
    const st = await api('state');
    setState(st || S.state);
    if (S.showAll) await loadOutside();
    await refreshAll();
  }
}
async function openSave(path, uid) {
  let r;
  try { r = await window.pywebview.api.open(path); } catch (e) { toast(T('Error: %s', e), true); return; }
  if (!r.ok) {
    // what was open stays open, with its changes (api.open)
    if (r.trace) console.error(r.trace);
    $('#saveSel').value = S.state ? S.state.file : '';
    modal(T('This save could not be opened'), `<p>${r.why ? T('<b>%s</b> could not be read: %s', esc(r.unreadable), esc(r.why)) : T('<b>%s</b> is damaged, or it is not a Wartales save.', esc(r.unreadable))}</p>
      <p>${T('The file was not changed.')} ${r.kept ? T('The save you had open is still here, with your changes.') : T('Pick another save at the top.')}</p>`,
      [{label: T('Support info'), fn: async () => { await supportInfo(); return true; }}, {label: T('Close')}]);
    return;
  }
  S.stale = S.staleAsked = false;
  S.uid = null; S.sheet = null; S.invSel = null; S.recSel.clear(); S.recPrev = null; S.outside = [];
  setState(r);
  if (S.showAll) await loadOutside();
  $('#saveSel').value = path;
  const u = r.troop.find(x => x.uid === uid) || r.troop[0];
  if (u) await selectUnit(u.uid);
  await loadInv(); await loadRec();
  iconNote(r);
}
// the banner icon of the save lacked the game's pictures for the fief and the sails (api._fill_icon)
function iconNote(r) {
  if (r.icon_filled) modal(T('Banner icon'), `<p>${T('The game has no pictures of banner icon %s for the fief and for some sails, and without them the Throne Room stays on a black screen. The editor added them to <b>%s</b>, in the game folder. Keep that file while a save uses this icon.', r.icon_filled[0], esc(r.icon_filled[1]))}</p>`, [{label: T('Close')}]);
  if (r.icon_lacks) modal(T('Banner icon'), `<p>${T('The game has no pictures of banner icon %s for the fief and for some sails, and the editor could not add them: %s', r.icon_lacks[0], esc(r.icon_lacks[1]))}</p><p>${T('With this icon the Throne Room stays on a black screen. Choose another one with <b>Change banner icon</b> before you go there.')}</p>`, [{label: T('Close')}]);
}
function setState(st) {
  S.state = st;
  const n = st.log.length;
  $('#changes').classList.toggle('hidden', !n);
  $('#changes').textContent = n === 1 ? T('1 change') : T('%s changes', n);
  $('#changes').title = st.log.join('\n');
  drawUnmod();
  $('#btnUndo').disabled = $('#btnDiscard').disabled = !st.steps; // clicks that cancel out can still be undone
  drawSave();
  $('#fileInfo').textContent = (st.troop_name ? st.troop_name + ' · ' : '') + T('%s units', st.troop.length) + (st.sig_ok ? '' : ' · ' + T('signature differs'));
  drawTroop();
}
// ---------- the game and the file, looked at every few seconds (api.status): with Wartales open Save is off, and a
// save that changed on the disk is read again before anything can be written over it (user 2026-12-21)
function drawSave() {
  const b = $('#btnSave'), n = S.state ? S.state.log.length : 0;
  b.disabled = !n || !!S.gameOpen;
  b.title = S.gameOpen ? T('Close Wartales to save') : T('Verify, back up and write the save');
  const el = $('#notice');
  const t = S.gameOpen ? T('Wartales is open: close the game to save.') : S.stale ? T('The save changed on the disk: Save is off until it is read again.') : '';
  el.classList.toggle('hidden', !t);
  el.textContent = t; el.title = t;
}
async function checkStatus() {
  let r;
  try { r = await window.pywebview.api.status(); } catch (e) { return; }
  if (!r || !r.ok) return;
  if (r.changed === null) r.changed = !!S.stale; // the save is busy (being read or written): ask again later
  if (S.gameOpen !== r.game || S.stale !== r.changed) { S.gameOpen = r.game; S.stale = r.changed; drawSave(); }
  if (!r.changed || r.game || !S.state || S.staleAsked || !$('#modal').classList.contains('hidden')) return;
  S.staleAsked = true;
  if (!S.state.changed) { await readAgain(); return; }
  staleModal();
}
async function readAgain() {
  await queued(async () => {
    const l = await api('list_saves');
    if (l) fillSaves(l.saves);
    await openSave(S.state.file, S.uid);
    if (!S.stale) toast(T('The save changed on the disk, so it was read again.'));
  });
}
function staleModal() {
  modal(T('This save has changed'), `<p>${T('<b>%s</b> is not the file the editor opened any more: the game saved again, or the file was replaced.', esc(S.state.file.split(/[\\/]/).pop()))}</p>
    <p>${T('To keep that progress, read the save again and redo your changes. These are lost:')}</p><ul>${S.state.log.map(l => `<li>${esc(l)}</li>`).join('')}</ul>`,
    [{label: T('Not now')}, {label: T('Read the save again'), cls: 'primary', fn: readAgain}]);
}
setInterval(() => { if (S.state && !document.hidden) checkStatus(); }, 3000);
addEventListener('focus', () => { if (S.state) checkStatus(); });
// true when the edit went in (the caller may then say so)
async function afterEdit(r) {
  if (!r) { await reloadSheet(); return false; }
  setState(r);
  if (S.showAll) await loadOutside();
  await reloadSheet();
  if (S.page === 'inventory') await loadInv();
  if (S.page === 'recruit') await loadRec();
  return true;
}
// Edits run one at a time, in the order clicked: a click made while an edit is still running waits for it (the
// API also takes them one by one). args may be a function, read when the edit's turn comes, so a stepper clicked
// three times quickly counts from the value the previous click left (S.sheet / S.inv are fresh by then).
let editQueue = Promise.resolve();
function queued(fn) {
  const run = editQueue.then(fn, fn);
  editQueue = run.catch(() => {});
  return run;
}
function doEdit(op, args) {
  return queued(async () => afterEdit(await api('do', op, typeof args === 'function' ? args() : args)));
}
async function refreshAll() { if (S.showAll) await loadOutside(); await reloadSheet(); await loadInv(); await loadRec(); }
// Remove modded content: on only when the editor sees a mod (user 2026-12-21); core/unmod.py does the work
function drawUnmod() {
  const b = $('#btnUnmod');
  b.disabled = !S.mod || !S.state;
  b.title = S.mod ? T('Take everything the mod added out of this save, so that it opens without the mod') : T('No mod was found in the game folder');
}
$('#btnUnmod').onclick = () => queued(async () => {
  const r = await api('modded_content');
  if (!r) return;
  const list = a => `<ul>${a.map(x => `<li>${esc(x)}</li>`).join('')}</ul>`;
  const left = r.left.length ? `<div class="note red">${T('This has to be changed by hand, and the save needs the mod until then:')}${list(r.left)}</div>` : '';
  const stays = `<p class="dim">${T('Everything that belongs to the original game stays, including what you changed with this editor.')}</p>`;
  if (!r.rows.length && !r.other) {
    modal(T('Remove modded content'), `<p>${T('This save has nothing from a mod.')}</p>${left}${stays}`, [{label: T('Close')}]);
    return;
  }
  modal(T('Remove modded content'), `${r.rows.length ? `<p>${T('This will be taken out of the save:')}</p>${list(r.rows)}` : ''}
    ${r.other ? `<p class="dim">${T('Records of the mod in the game\'s own lists, such as items already owned: %s', r.other)}</p>` : ''}${left}
    <p>${T('Seals, patterns and armour layers of the original game on the troop\'s modded items go to the party chest.')}</p>${stays}
    <div class="note">${T('Then press Save, and remove the mod before opening the game again. Until you save, Undo brings everything back.')}</div>`,
    [{label: T('Cancel')}, {label: T('Remove'), cls: 'primary', fn: () => queued(async () => {
      const x = await api('do', 'unmod', []);
      if (x) { setState(x); await refreshAll(); toast(T('Modded content removed. Press Save to write the file.')); }
    })}]);
});
$('#btnUndo').onclick = () => queued(async () => { const r = await api('undo'); if (r) { setState(r); await refreshAll(); toast(T('Undone.')); } });
$('#btnDiscard').onclick = async () => {
  if (!confirm(T('Forget every change since the file was opened?'))) return;
  await queued(async () => { const r = await api('discard'); if (r) { setState(r); await refreshAll(); } });
};
$('#btnSave').onclick = async () => {
  await checkStatus();
  if (S.gameOpen) return;
  if (S.stale) { staleModal(); return; }
  modal(T('Save the changes'), `<p>${T('These changes will be written to <b>%s</b>:', esc(S.state.file))}</p>
    <ul>${S.state.log.map(l => `<li>${esc(l)}</li>`).join('')}</ul>
    <div class="note">${T('The editor checks the whole file again, copies the original to the <b>chareditor_backups</b> folder next to the save, writes, and reads it back.')}</div>`,
    [{label: T('Cancel')}, {label: T('Save'), cls: 'primary', fn: async () => {
      await queued(async () => {  // edits still waiting go in first
        const r = await api('write');
        if (r) { setState(r); await refreshAll(); toast(T('Saved. Backup: %s', r.backup)); iconNote(r); } else checkStatus();
      });
    }}]);
};
// ---------- backups (core/backups.py)
const mb = n => n < 1048576 ? T('%s KB', Math.max(1, Math.round(n / 1024))) : T('%s MB', (n / 1048576).toLocaleString(i18nLocale(), {maximumFractionDigits: 1}));
const i18nLocale = () => (document.querySelector('#langSel .on') || {dataset: {lang: 'en'}}).dataset.lang === 'en' ? 'en-GB' : document.querySelector('#langSel .on').dataset.lang;
$('#btnBackups').onclick = async () => { const r = await api('backup_list'); if (r) backupsModal(r); };
function backupsModal(r) {
  const picked = new Set(), saves = [...new Set(r.rows.map(x => x.save))].sort(), days = d => d ? T('%s days', d) : T('Forever');
  const total = l => l.reduce((a, x) => a + x.size, 0);
  let only = '';
  modal(T('Manage backups'), `<p>${T('Every Save first copies the original here. Deleting a backup never touches your saves.')}</p>
    <div class="row" style="margin-bottom:8px"><label>${T('Keep backups for')} <select id="bkDays">${r.choices.map(d => `<option value="${d}" ${d === r.days ? 'selected' : ''}>${days(d)}</option>`).join('')}</select></label>
      <span class="dim">${T('Older ones are deleted by themselves; the newest of each save always stays.')}</span></div>
    <div class="row bkbar"><label><input type="checkbox" id="bkAll"> ${T('Select all')}</label>
      ${saves.length > 1 ? `<select id="bkSave"><option value="">${T('All saves')}</option>${saves.map(s => `<option>${esc(s)}</option>`).join('')}</select>` : ''}
      <span class="grow"></span><span class="dim" id="bkInfo"></span></div>
    <div class="plist" id="bkList"></div>
    <p class="dim mnote">${T('Restore puts a backup back in place of its save. The save that is there now is backed up first, so you can change your mind. The files are in this folder:')}<br><span class="path">${esc(r.folder)}</span></p>`,
    [{label: T('Close')}, {label: T('Delete selected'), cls: 'danger', fn: async () => {
      const n = picked.size;
      if (!n) { toast(T('Tick the backups to delete first.'), true); return true; }
      if (!confirm(n === 1 ? T('Delete this backup for good?') : T('Delete these %s backups for good?', n))) return true;
      const x = await api('backup_delete', [...picked]);
      if (x) { toast(x.deleted === 1 ? T('1 backup deleted.') : T('%s backups deleted.', x.deleted)); backupsModal(x); }
      return true;
    }}]);
  const shown = () => r.rows.filter(x => !only || x.save === only);
  const info = () => {
    const l = shown();
    $('#bkInfo').textContent = picked.size ? T('%s selected · %s', picked.size, mb(total(r.rows.filter(x => picked.has(x.name))))) : T('%s backups · %s', l.length, mb(total(l)));
    $('#bkAll').checked = l.length > 0 && l.every(x => picked.has(x.name));
    $('#mFoot .danger').disabled = !picked.size;
  };
  const draw = () => {
    $('#bkList').innerHTML = shown().map(x => `<label class="bkrow"><input type="checkbox" data-n="${esc(x.name)}" ${picked.has(x.name) ? 'checked' : ''}>
      <span>${esc(new Date(x.time * 1000).toLocaleString(i18nLocale(), {dateStyle: 'medium', timeStyle: 'medium'}))}</span><span class="dim">${esc(x.save)}</span><span class="grow"></span><span class="dim">${mb(x.size)}</span><button class="small" data-restore="${esc(x.name)}">${T('Restore')}</button></label>`).join('')
      || `<p class="dim">${T('No backups yet.')}</p>`;
    $$('#bkList [data-restore]').forEach(b => b.onclick = e => { e.preventDefault(); restoreModal(r.rows.find(x => x.name === b.dataset.restore), r); });
    $$('#bkList input').forEach(c => c.onchange = () => { c.checked ? picked.add(c.dataset.n) : picked.delete(c.dataset.n); info(); });
    info();
  };
  $('#bkAll').onchange = e => { shown().forEach(x => e.target.checked ? picked.add(x.name) : picked.delete(x.name)); draw(); };
  if ($('#bkSave')) $('#bkSave').onchange = e => { only = e.target.value; picked.clear(); draw(); };
  $('#bkDays').onchange = async e => {
    const d = +e.target.value, o = await api('backup_old', d);
    if (!o || (o.count && !confirm(T('%s backups are older than this and will be deleted now. Continue?', o.count)))) { e.target.value = r.days; return; }
    const x = await api('backup_days', d);
    if (x) { if (x.deleted) toast(x.deleted === 1 ? T('1 backup deleted.') : T('%s backups deleted.', x.deleted)); backupsModal(x); }
  };
  draw();
}

async function restoreModal(x, list) {
  const when = new Date(x.time * 1000).toLocaleString(i18nLocale(), {dateStyle: 'medium', timeStyle: 'medium'});
  await checkStatus();
  modal(T('Restore a backup'), `<p>${T('<b>%s</b> goes back to how it was on <b>%s</b>. What you played or changed after that is no longer in the save.', esc(x.save), esc(when))}</p>
    <p>${T('The save that is there now is copied to the backups first.')}</p>
    ${S.state && S.state.changed ? `<div class="note red">${T('The changes you made here and did not save will be lost if this save is the one open.')}</div>` : ''}
    ${S.gameOpen ? `<div class="note red">${T('Wartales is open. Close the game first.')}</div>` : ''}`,
    [{label: T('Back'), fn: () => { backupsModal(list); return true; }}, {label: T('Restore'), cls: 'primary', fn: async () => {
      const uid = S.uid;
      let r;
      await queued(async () => { r = await api('backup_restore', x.name); });
      if (!r) return true;
      closeModal();
      const l = await api('list_saves');
      if (l) fillSaves(l.saves);
      if (r.mine) await openSave(r.path, uid); else $('#saveSel').value = S.state.file;
      toast(T('%s is back as it was on %s.', r.save, when));
      return true;
    }}]);
}

// ---------- pages
$$('nav.tabs [data-page]').forEach(b => b.onclick = async () => {
  S.page = b.dataset.page;
  $$('nav.tabs [data-page]').forEach(x => x.classList.toggle('on', x === b));
  $$('.page').forEach(p => p.classList.toggle('on', p.id === 'page-' + S.page));
  if (S.page === 'inventory') await loadInv();
  if (S.page === 'recruit') await loadRec();
});
$$('.subtabs button').forEach(b => b.onclick = () => {
  S.sub = b.dataset.sub;
  $$('.subtabs button').forEach(x => x.classList.toggle('on', x === b));
  $$('.sub').forEach(p => p.classList.toggle('on', p.id === 'sub-' + S.sub));
});

// ---------- troop list portraits: humans of the troop get their head drawn by ui/preview3d.js, one at a time in the
// background (the letter / class icon shows meanwhile), kept on disk by the core (portrait_get / portrait_put)
const portraits = {}; let portraitQ = Promise.resolve();
const PORTRAIT_VER = 'p8';   // bump when the portrait look changes: older files are then left unused
const lookKey = l => l.horse ? [PORTRAIT_VER + 'h', l.coatColor, l.coatPattern, l.patternColor, l.faceMark, l.legMark].join('_')
  : l.pony ? [PORTRAIT_VER + 'p', l.tex].join('_')
  : [PORTRAIT_VER, l.woman ? 1 : 0, l.face, l.hair, l.beard, l.skinColor >>> 0, l.hairColor >>> 0,
    // the mark's colour counts only while there is a mark
    ...(l.tattoo || l.warpaint ? [l.tattoo, l.tattoo ? l.tattooColor >>> 0 : 0, l.warpaint, l.warpaint ? l.warpaintColor >>> 0 : 0] : [])].join('_');
function lookFromKey(k) {
  const v = k.split('_');
  if (v[0].endsWith('h')) {
    const [coatColor, coatPattern, patternColor, faceMark, legMark] = v.slice(1).map(Number);
    return {horse: 1, coatColor, coatPattern, patternColor, faceMark, legMark: legMark || 0};
  }
  if (v[0].endsWith('p')) return {pony: 1, tex: +v[1]};
  const [w, face, hair, beard, sc, hc, tattoo = 0, tc = 0, warpaint = 0, wc = 0] = v.slice(1).map(Number);
  return {woman: !!w, face, hair, beard, skinColor: sc | 0, hairColor: hc | 0,
    tattoo, tattooColor: tc | 0, warpaint, warpaintColor: wc | 0};
}
// the unit's portrait (same cache as the troop list) or its class icon / initial
function headPortraitHtml(u, cls) {
  const t = S.state && S.state.troop.find(x => x.uid === u.uid);
  const url = t && t.look ? portraits[lookKey(t.look)] : null;
  return url ? `<img class="${cls} portrait" src="${url}" alt="">` : ico((t && t.icon) || 'class:' + u.kind, cls, (u.name || '?')[0]);
}
function drawHeadPortraits() {
  if (!S.sheet) return;
  $('#shPortrait').innerHTML = headPortraitHtml(S.sheet, 'shportrait');
  const th = $('#sub-main .apthumb');
  if (th) th.outerHTML = headPortraitHtml(S.sheet, 'apthumb');
  fillIcons($('#sheetHead'));
}
function applyPortraits() {
  for (const c of $$('#troopList .card[data-look]')) {
    const url = portraits[c.dataset.look], el = c.firstElementChild;
    if (!url || (el.classList.contains('portrait') && el.getAttribute('src') === url)) continue;
    const i = document.createElement('img'); i.className = 'portrait'; i.alt = ''; i.src = url;
    el.replaceWith(i);
  }
  drawHeadPortraits();
}
const headPreviewReady = () => window.HeadPreview ? Promise.resolve()
  : new Promise(ok => addEventListener('headpreviewready', ok, {once: true}));
function fillPortraits() {
  applyPortraits();
  const need = [...new Set($$('#troopList .card[data-look]').map(c => c.dataset.look))].filter(k => !(k in portraits));
  if (!need.length) return;
  portraitQ = portraitQ.then(async () => {
    let todo = need.filter(k => !(k in portraits));
    if (!todo.length) return;
    Object.assign(portraits, await window.pywebview.api.portrait_get(todo) || {});
    applyPortraits();
    todo = todo.filter(k => !(k in portraits));
    if (todo.length) await headPreviewReady();
    for (const k of todo) {
      try {
        portraits[k] = await window.HeadPreview.portrait(lookFromKey(k));
        window.pywebview.api.portrait_put(k, portraits[k]);
      } catch (e) { portraits[k] = null; }   // keeps the class icon
      applyPortraits();
    }
  }).catch(() => {});
}

// ---------- troop list
function drawTroop() {
  const t = S.state ? S.state.troop : [];
  const card = (u, out) => `<div class="card${out ? ' out' : ''}${u.uid === S.uid ? ' on' : ''}" data-${out ? 'out' : 'uid'}="${u.uid}"${!out && u.look ? ` data-look="${lookKey(u.look)}"` : ''}>
    ${ico(u.icon || 'class:' + u.kind, '', (u.name || '?')[0])}<div><div class="n">${esc(u.name)}</div><div class="c">${esc(u.class_name)} · ${T('level %s', u.level ?? '?')}
    ${u.prisoner ? `<span class="badge prisoner">${T('Prisoner')}</span>` : ''}${u.werewolf ? `<span class="badge werewolf">${esc(S.state.werewolf_name)}</span>` : ''}${u.reserve ? `<span class="badge">${T('Reserve')}</span>` : ''}${u.out ? `<span class="badge">${T('Out of battles')}</span>` : ''}
    ${out ? (u.source === 'dead' ? `<span class="badge dead">${T('Dead')}</span>` : `<span class="badge">${T('At the estate')}</span>`) : ''}</div></div></div>`;
  const pl = S.state ? S.state.players : [];
  let h = pl.length ? `<label class="plsel" title="${esc(T('This is a multiplayer save. Each player has their own units and inventory; Krowns, Influence, Happiness and Valour Points are shared.'))}">${T('Player')}
    <select id="selPlayer">${pl.map(p => `<option value="${p.uid}" ${p.uid === S.state.player ? 'selected' : ''}>${esc(p.name)} (${p.units})</option>`).join('')}</select></label>` : '';
  h += S.state ? `<button id="btnShowAll" class="small showall${S.showAll ? ' on' : ''}">${S.showAll ? T('Hide units out of the troop') : T('Show all units')}</button>` : '';
  h += t.map(u => card(u, false)).join('');
  if (S.state && S.showAll) {
    const o = S.outside || [];
    h += `<div class="outhead">${T('Out of the troop')}</div>` + (o.length ? o.map(u => card(u, true)).join('')
      : `<div class="dim outnone">${T('No dead units in the Graveyard and nobody left at the estate.')}</div>`);
  }
  $('#troopList').innerHTML = h;
  $$('#troopList .card[data-uid]').forEach(c => {
    c.onclick = () => { if (!S.dragged) selectUnit(+c.dataset.uid); };
    if (S.state.can_order && t.length > 1) {
      c.title = T('Drag to change the order of the units, as in the game.');
      c.onpointerdown = e => dragUnit(e, c);
    }
  });
  $$('#troopList .card[data-out]').forEach(c => c.onclick = () => outsideCard(+c.dataset.out));
  if ($('#selPlayer')) $('#selPlayer').onchange = e => { const id = +e.target.value; queued(async () => { S.invSel = null; const r = await api('set_player', id); if (r) { S.uid = (r.troop[0] || {}).uid || null; await afterEdit(r); } }); };
  const b = $('#btnShowAll');
  if (b) b.onclick = async () => { S.showAll = !S.showAll; if (S.showAll) await loadOutside(); else drawTroop(); };
  fillIcons($('#troopList'));
  fillPortraits();
}
// drag a unit up or down the list: the order the game shows (core/order.py). A line marks where it will go.
function dragUnit(e, card) {
  if (e.button !== 0 || e.pointerType === 'touch') return;   // a finger scrolls the list
  const box = $('#troopList'), uid = +card.dataset.uid, y0 = e.clientY;
  let on = false, before = uid, y = y0, timer = 0;
  const cards = () => $$('#troopList .card[data-uid]');
  S.dragged = false;
  const mark = () => {
    const l = [...cards()], next = l.find(c => { const r = c.getBoundingClientRect(); return y < r.top + r.height / 2; });
    before = next ? +next.dataset.uid : null;
    l.forEach(c => c.classList.toggle('dropbefore', c === next));
    l[l.length - 1].classList.toggle('dropafter', !next);
  };
  const move = ev => {
    y = ev.clientY;
    if (!on) {
      if (Math.abs(y - y0) < 6) return;
      on = S.dragged = true;
      card.setPointerCapture(e.pointerId);
      card.classList.add('dragging'); box.classList.add('sorting');
      timer = setInterval(() => {   // near the edges the list scrolls
        const r = box.getBoundingClientRect(), d = y < r.top + 36 ? -10 : y > r.bottom - 36 ? 10 : 0;
        if (d) { box.scrollTop += d; mark(); }
      }, 30);
    }
    mark();
  };
  const end = async ev => {
    window.removeEventListener('pointermove', move);
    window.removeEventListener('pointerup', end); window.removeEventListener('pointercancel', end);
    clearInterval(timer);
    if (!on) return;
    card.classList.remove('dragging'); box.classList.remove('sorting');
    cards().forEach(c => c.classList.remove('dropbefore', 'dropafter'));
    setTimeout(() => { S.dragged = false; });   // the click that follows the release does not pick the unit
    if (ev.type === 'pointercancel') return;
    const l = S.state.troop.map(u => u.uid), i = l.indexOf(uid);
    if (before !== uid && before !== (i + 1 < l.length ? l[i + 1] : null)) await doEdit('move_unit', [uid, before]);
  };
  window.addEventListener('pointermove', move);   // a quick drag leaves the card before its first move
  window.addEventListener('pointerup', end); window.addEventListener('pointercancel', end);
}
async function loadOutside() {
  const r = S.state ? await api('outside') : null;
  S.outside = r ? r.rows : [];
  drawTroop();
}
function outsideCard(uid) {
  const u = (S.outside || []).find(x => x.uid === uid);
  if (!u) return;
  const dead = u.source === 'dead';
  const body = `<div class="info">${ico('class:' + u.kind, 'bigicon')}<div class="desc">
      <b>${esc(u.name)}</b> · ${esc(u.class_name)} · ${T('level %s', u.level ?? '?')}<br>
      ${dead ? (u.where ? T('Died in %s. Buried in the estate Graveyard.', esc(u.where)) : T('Died. Buried in the estate Graveyard.')) : T('Left at the estate.')}</div><div style="clear:both"></div>
    ${dead ? `<div class="note">${T('Comes back alive, with the level, traits, skills and relationships kept.')}${u.gear ? '' : ' ' + T('The game took the equipment off at death, so the unit returns without gear: equip it again in the game.')}${u.named ? ' ' + T('A story character: the game may still treat them as dead in their own quest.') : ''} ${T('If the troop has not rested since the death, a companion may still mourn them at the next camp rest.')}</div>` : ''}</div>`;
  modal(u.name, body, [{label: T('Cancel')}, {label: dead ? T('Bring back to life') : T('Return to the troop'), cls: 'primary', fn: async () => {
    const r = await api('do', dead ? 'revive' : 'recruit', [uid]);
    if (!r) return;
    setState(r);
    S.uid = uid;
    await loadOutside();
    await refreshAll();
    toast(dead ? T('%s is alive and back in the troop.', u.name) : T('%s is back in the troop.', u.name));
  }}]);
}
async function selectUnit(uid) { S.uid = uid; drawTroop(); await reloadSheet(); }
async function reloadSheet() {
  if (S.uid == null || !S.state || !S.state.troop.some(u => u.uid === S.uid)) {
    S.sheet = null; $('#sheetEmpty').classList.remove('hidden'); $('#sheetBody').classList.add('hidden'); return;
  }
  const r = await api('unit', S.uid);
  if (!r) return;
  S.sheet = r;
  $('#sheetEmpty').classList.add('hidden'); $('#sheetBody').classList.remove('hidden');
  $('#shName').textContent = r.name;
  $('#shClass').innerHTML = `${esc(r.class_name)} · ${T('level %s', r.level)}${r.horseman ? ' · ' + esc(r.horseman.class_name) : ''}${r.prisoner ? ` <span class="badge prisoner">${T('Prisoner')}</span>` : ''}${r.werewolf ? ` <span class="badge werewolf">${esc(r.werewolf_name)}</span>` : ''}`;
  $('#shChips').innerHTML = `<span class="hchip">${T('XP %s', r.xp ?? 0)}</span>${r.traits.slice(0, 6).map(t => `<span class="hchip">${esc(t.name)}</span>`).join('')}${r.traits.length > 6 ? `<span class="hchip" title="${esc(r.traits.slice(6).map(t => t.name).join(', '))}">+${r.traits.length - 6}</span>` : ''}${!r.animal && !r.prisoner && r.base_salary != null ? `<span class="hchip">${T('Base salary')} ${r.base_salary}</span>` : ''}`;
  drawHeadPortraits();
  $('#subHorseman').classList.toggle('hidden', !r.horseman);
  if (!r.horseman && S.sub === 'horseman') $('.subtabs button[data-sub="main"]').click();
  // Werewolf tab: named as the game names the trait (Lycanthrope / Licantropia)
  $('#subWerewolf').classList.toggle('hidden', !r.werewolf_tab);
  $('#subWerewolf').textContent = r.werewolf_name || 'Lycanthrope';
  if (!r.werewolf_tab && S.sub === 'werewolf') $('.subtabs button[data-sub="main"]').click();
  await drawMain(); await drawTraits(); await drawClass(); drawGear(); drawHorseman(); drawWerewolf();
}

const stepper = (val, id, label = null) => `<span class="stepper"><button data-step="${id}" data-d="-1">−</button><span>${esc(label ?? val)}</span><button data-step="${id}" data-d="1">+</button></span>`;

// ---------- Main tab
// ---------- Appearance (Main tab): the same choices as the game's barber (Barber Kit), api unit().appearance
const argbCss = v => '#' + ((v >>> 0) & 0xFFFFFF).toString(16).padStart(6, '0');
// the customization is hidden behind "Edit appearance" (user 2026-12-13); it stays open while editing the same unit
function appearanceHtml(u) {
  const a = u.appearance;
  if (!a) return '';
  if (S.apOpen !== u.uid) return '';
  const head = `<h2>${T('Appearance')}</h2>`;
  return head + (a.kind === 'horse' || a.kind === 'pony' ? animalAppearanceHtml(a) : humanAppearanceHtml(a));
}
// the barber's choices, for a unit of the troop and for the one being made in Recruit
function humanAppearanceHtml(a, host = 'headPreview', under = '') {
  const o = a.options;
  const step = (key, list, label) => {
    const i = list.indexOf(a[key]);
    return `<span class="stepper"><button class="small" data-ap="${key}" data-dir="-1" ${list.length < 2 ? 'disabled' : ''} aria-label="${esc(T('Previous'))}">‹</button>
      <b style="display:inline-block;min-width:92px;text-align:center">${label}</b>
      <button class="small" data-ap="${key}" data-dir="1" ${list.length < 2 ? 'disabled' : ''} aria-label="${esc(T('Next'))}">›</button>
      <span class="dim" style="font-size:12px">${key === 'tattoo' || key === 'warpaint' ? (a[key] ? T('%s of %s', a[key], list.length - 1) : '')
        : i >= 0 ? T('%s of %s', i + 1, list.length) : T('not a barber choice')}</span></span>`;
  };
  const sw = (key, list, off) => `<span class="swatches">${list.map(c => `<button class="swatch${c === a[key] && !off ? ' on' : ''}" ${off ? 'disabled' : ''} data-apc="${key}" data-v="${c}" style="background:${argbCss(c)}" title="${argbCss(c)}" aria-label="${esc(T('Colour %s', argbCss(c)))}"></button>`).join('')}</span>`;
  return `<div class="appearance-wrap"><table class="attrs appearance">
    <tr><td>${T('Sex')}</td><td><button class="small${a.woman ? '' : ' on'}" data-sex="0">${T('Man')}</button> <button class="small${a.woman ? ' on' : ''}" data-sex="1">${T('Woman')}</button></td></tr>
    ${(a.sets || []).length > 1 ? `<tr><td>${T('Face set')}</td><td>${a.sets.map(s => `<button class="small${s.id === a.set ? ' on' : ''}" data-apset="${s.id}" ${s.available ? '' : 'disabled'}>${esc(s.name)}</button>`).join(' ')}</td></tr>` : ''}
    <tr><td>${T('Face')}</td><td>${step('face', o.faces, T('Face %s', a.face + 1))}</td></tr>
    <tr><td>${T('Skin Tone')}</td><td>${sw('skinColor', o.skin_colors)}</td></tr>
    <tr><td>${T('Hair')}</td><td>${step('hair', o.hairs, a.hair < 0 ? T('No hair') : T('Hair %s', a.hair + 1))}</td></tr>
    <tr><td>${T('Hair colour')}</td><td>${sw('hairColor', o.hair_colors)}</td></tr>
    <tr><td>${T('Facial Hair')}</td><td>${a.woman ? `<span class="dim">${T('Women have no beard.')}</span>` : step('beard', o.beards, a.beard < 0 ? T('No beard') : T('Beard %s', a.beard + 1))}</td></tr>
    <tr><td>${T('Tattoo')}</td><td>${step('tattoo', o.tattoos, a.tattoo ? T('Tattoo %s', a.tattoo) : T('No tattoo'))}</td></tr>
    <tr><td>${T('Tattoo colour')}</td><td>${sw('tattooColor', o.mark_colors, !a.tattoo)}</td></tr>
    <tr><td>${T('War paint')}</td><td>${step('warpaint', o.warpaints, a.warpaint ? T('War paint %s', a.warpaint) : T('No war paint'))}</td></tr>
    <tr><td>${T('War paint colour')}</td><td>${sw('warpaintColor', o.mark_colors, !a.warpaint)}</td></tr>
  </table><div class="pvcol"><div id="${host}" class="headpreview" title="${esc(T('Drag to turn, wheel to zoom'))}"></div>${under}</div></div>
  <p class="dim" style="font-size:12px">${T("The same choices as the game's barber (Barber Kit): faces from the unit's face set, hairstyles and colours from its skin palette. Changing sex removes the beard, as the barber does. Face set: the faces, hairstyles and skin colours of each origin only fit together (Belerion has its own); changing it works like the character customisation at the start of a new game, which the barber cannot do. Tattoo and war paint go on the head only; the game has no tattoos for the body. The 3D preview uses the game's own models, textures and colour rules; the light is close to the game but not exact.")}</p>`;
}
// war horses and ponies: the coat choices the game itself makes (core/ops.py horse_options)
function animalAppearanceHtml(a, host = 'headPreview', beside = false) {   // beside: the text under the options, next to the picture
  const o = a.options;
  const step = (key, list, label) => {
    const i = list.indexOf(a[key]);
    return `<span class="stepper"><button class="small" data-aps="${key}" data-dir="-1" ${list.length < 2 ? 'disabled' : ''} aria-label="${esc(T('Previous'))}">‹</button>
      <b style="display:inline-block;min-width:92px;text-align:center">${label}</b>
      <button class="small" data-aps="${key}" data-dir="1" ${list.length < 2 ? 'disabled' : ''} aria-label="${esc(T('Next'))}">›</button>
      <span class="dim" style="font-size:12px">${i >= 0 ? T('%s of %s', i + 1, list.length) : ''}</span></span>`;
  };
  const mark = (v, what) => v ? T(what, v) : T('None');
  const preview = `<div id="${host}" class="headpreview animal" title="${esc(T('Drag to turn, wheel to zoom'))}"></div>`;
  const unset = a.unset ? `<p class="dim" style="font-size:12px">${a.kind === 'pony' ? T('No coat chosen yet: the game picks one the first time it shows this pony (its class was changed). Pick one here to choose it yourself.') : T('No coat chosen yet: the game picks one the first time it shows this horse (its class was changed). Pick one here to choose it yourself.')}</p>` : '';
  const pv = a.unset ? '' : preview;
  const wrap = (table, text) => { const p = `<p class="dim" style="font-size:12px">${text}</p>`;
    return `${unset}<div class="appearance-wrap">${beside ? `<div class="apopts">${table}${p}</div>${pv}</div>` : `${table}${pv}</div>${p}`}`; };
  if (a.kind === 'pony') return wrap(`<table class="attrs appearance">
      <tr><td>${T('Coat')}</td><td>${step('tex', o.coats, a.unset ? T('Not chosen') : T('Coat %s', a.tex + 1))}</td></tr></table>`,
    T("The pony coats of the game (its 11 textures). The 3D preview uses the game's own model and textures; the light is close to the game but not exact."));
  const pinto = a.coatPattern > 0;
  return wrap(`<table class="attrs appearance">
      <tr><td>${T('Coat')}</td><td>${a.unset ? step('coatColor', o.coats, T('Not chosen')) : pinto ? `<b>${T('Coat %s', a.coatColor)}</b> <span class="dim" style="font-size:12px">${T('fixed by the pinto pattern')}</span>` : step('coatColor', o.coats, T('Coat %s', a.coatColor))}</td></tr>
      <tr><td>${T('Pinto pattern')}</td><td>${step('coatPattern', o.patterns, mark(a.coatPattern, N('Pattern %s')))}</td></tr>
      ${pinto ? `<tr><td>${T('Pattern colour')}</td><td>${step('patternColor', o.pattern_colors, T('Coat %s', a.patternColor))}</td></tr>` : ''}
      <tr><td>${T('Face mark')}</td><td>${step('faceMark', o.face_marks, mark(a.faceMark, N('Mark %s')))}</td></tr>
      <tr><td>${T('Leg marks')}</td><td>${step('legMark', o.leg_marks, mark(a.legMark, N('Marks %s')))}</td></tr>
    </table>`,
    T("The game's own rules: coats 1–12 (coat 13 is a special one the game never rolls, kept only if the horse already has it); a pinto keeps the base coat of its pattern and gets a second coat for the patches; white marks on the face and legs, or none. The 3D preview mixes the game's own textures close to its shader, not exactly."));
}

const animalLook = a => a.kind === 'pony' ? {pony: 1, tex: a.tex} : {horse: 1, coatColor: a.coatColor, coatPattern: a.coatPattern,
  patternColor: a.patternColor, faceMark: a.faceMark, legMark: a.legMark};
// draws the coat in its preview box and calls pick(field, value) when a ‹ › button changes it
function animalWire(a, root, host, pick) {
  const draw = () => { const el = $('#' + host); if (el && !a.unset && window.HeadPreview) window.HeadPreview.show(el, animalLook(a)); };
  if (window.HeadPreview) draw(); else addEventListener('headpreviewready', draw, {once: true});
  const lists = {tex: a.options.coats, coatColor: a.options.coats, coatPattern: a.options.patterns,
    patternColor: a.options.pattern_colors, faceMark: a.options.face_marks, legMark: a.options.leg_marks};
  $$(root + ' [data-aps]').forEach(b => b.onclick = () => {
    const k = b.dataset.aps, l = lists[k], i = l.indexOf(a[k]);
    pick(k, l[((i < 0 ? 0 : i + +b.dataset.dir) + l.length) % l.length]);
  });
}

function appearanceWire(u) {
  const a = u.appearance;
  if (!a) return;
  // the editor opens in the wide panel under the three columns: bring it into view
  if ($('#btnApClose')) $('#btnApClose').onclick = async () => { S.apOpen = null; await drawMain(); $('#btnApEdit').scrollIntoView({behavior: 'smooth', block: 'center'}); };
  $('#btnApEdit').onclick = async () => { S.apOpen = S.apOpen === u.uid ? null : u.uid; await drawMain(); if (S.apOpen) $('#apPanel').scrollIntoView({behavior: 'smooth', block: 'start'}); };
  if (S.apOpen !== u.uid) return;
  if (a.kind === 'horse' || a.kind === 'pony') {
    animalWire(a, '#sub-main', 'headPreview', (k, v) => {
      if (a.kind === 'pony') doEdit('set_pony_look', [u.uid, v]); else doEdit('set_horse_look', [u.uid, {[k]: v}]);
    });
    return;
  }
  humanWire(a, '#sub-main', 'headPreview', c => doEdit('set_appearance', [u.uid, c]));
}
// draws the head in its preview box and calls pick({field: value}) when a choice changes
function humanWire(a, root, host, pick) {
  const look = {woman: a.woman, face: a.face, hair: a.hair, beard: a.beard, skinColor: a.skinColor, hairColor: a.hairColor,
    tattoo: a.tattoo, tattooColor: a.tattooColor, warpaint: a.warpaint, warpaintColor: a.warpaintColor};
  const draw = () => { const el = $('#' + host); if (el && window.HeadPreview) window.HeadPreview.show(el, look); };
  if (window.HeadPreview) draw(); else addEventListener('headpreviewready', draw, {once: true});
  const lists = {face: a.options.faces, hair: a.options.hairs, beard: a.options.beards,
    tattoo: a.options.tattoos, warpaint: a.options.warpaints};
  $$(root + ' [data-ap]').forEach(b => b.onclick = () => {
    const k = b.dataset.ap, l = lists[k], i = l.indexOf(a[k]);
    pick({[k]: l[((i < 0 ? 0 : i + +b.dataset.dir) + l.length) % l.length]});
  });
  $$(root + ' [data-apset]').forEach(b => b.onclick = () => { if (+b.dataset.apset !== a.set) pick({set: +b.dataset.apset}); });
  $$(root + ' [data-apc]').forEach(b => b.onclick = () => pick({[b.dataset.apc]: +b.dataset.v}));
  $$(root + ' [data-sex]').forEach(b => b.onclick = () => { const w = b.dataset.sex === '1'; if (w !== a.woman) pick({woman: w}); });
}

// the exact faction, and how the game shows it under the class (core/origin.py)
function originHtml(o) {
  if (!o) return '';
  const cur = o.name;   // same row as Title and Rank (user 2026-12-27)
  return `<div class="row"><span>${T('Origin')}</span><span class="${cur ? 'gold' : 'dim'}">${cur ? esc(cur) : T('none held')}</span>
    <button id="btnOrigin"${o.why ? ' disabled' : ''}>${cur ? T('Change origin') : T('Add origin')}</button></div>
    <p class="dim mnote">${cur && !o.shown ? T('The game does not show this faction in the character sheet.')
      : cur && o.shown !== cur ? T('The game shows it as %s.', esc(o.shown))
      : o.why ? '' : T('The faction the game shows under the class. Changing the class does not change it.')}${o.why ? ' ' + esc(o.why[0].toUpperCase() + o.why.slice(1)) + '.' : ''}</p>`;
}
async function drawMain() {
  const u = S.sheet, prof = await cat('professions');
  const names = u.level_names.length ? u.level_names : ['0', '1', '2', '3', '4', '5'];
  const lvName = l => names[Math.max(0, Math.min(names.length - 1, l ?? 0))];
  // three columns of panels (user 2026-12-20, proposal "Main em três colunas"): who the unit is | combat numbers |
  // looks and life in the troop. The appearance editor and the relationship list open in a full-width panel below.
  const col1 = `<div class="ipanel"><h2>${T('Identity')}</h2><div class="idgrid"><div class="row"><input id="inName" value="${esc(u.name)}" maxlength="40"><button id="btnRename">${T('Rename')}</button></div>
  ${u.prisoner && !u.title ? '' : `<div class="row"><span>${T('Title')}</span><span id="titleName" class="${u.title ? 'gold' : 'dim'}">${u.title ? esc(u.title_name || u.title) + moddedMark(u.title_modded, 'title') : T('none')}</span>
    ${u.title ? `<button id="btnTitleOff">${T('Remove title')}</button>` : `<button id="btnTitle">${T('Add title')}</button>`}</div>`}
  ${u.prisoner && !u.rank ? '' : `<div class="row"><span>${T('Rank')}</span><span id="rankName" class="${u.rank ? 'gold' : 'dim'}">${u.rank ? esc(u.rank_name) + moddedMark(u.rank_modded, 'rank') : T('none held')}</span>
    ${u.rank ? `<button id="btnRankOff">${T('Remove rank')}</button>` : `<button id="btnRank">${T('Add rank')}</button>`}</div>`}${originHtml(u.origin)}</div></div>
  <div class="ipanel"><h2>${T('Level')}</h2><div class="krow lvrow"><span>${T('Level')}</span>${stepper(u.level, 'level')}<span class="dim">${T('XP %s', u.xp ?? 0)}</span></div>
    <div class="krow lvrow"><span>${T('Attribute points')}</span>${stepper(u.apt, 'apt')}<span class="dim">${T('%s spent', u.used_apt)}</span></div></div>
  ${u.prisoner ? `<div class="ipanel">${trustHtml(u)}</div>` : !u.animal && u.base_salary != null ? `<div class="ipanel"><h2>${T('Wages')}</h2><div class="krow"><span>${T('Base salary')}</span><input id="inSalary" type="number" min="0" max="999" value="${u.base_salary}" style="width:80px"><button id="btnSalary">${T('Set')}</button></div>
  <div class="krow"><span>${T('Daily wage')}</span><b id="dailyWage" class="gold">${u.wage.daily}</b></div>
  ${u.wage.extras.map(x => `<p class="dim mnote">${x.start ? T('This campaign began with “%s”: it adds %s to the base salary of every companion.', esc(x.name), x.n) : T('%s adds %s to the base salary.', esc(x.name), x.n)}</p>`).join('')}
  ${u.wage.extras.length ? `<p class="dim mnote">${T('So this unit is paid even with a base salary of 0.')}</p>` : ''}
  <p class="dim mnote">${T('Base salary: rolled once on recruitment (14–19). The daily wage is this × the difficulty factor, plus level² ÷ a difficulty divisor and the rank, then the trait percentages. Banner Resolutions are not counted.')} ${u.wage.extras.length ? '' : T('With a base salary of 0 the unit costs nothing.')}</p></div>` : ''}`;
  const col2 = `<div class="ipanel"><h2>${T('Attributes')}</h2><table class="attrs"><tr class="dim"><td></td><td>${T('Class base')}</td><td>${T('Added')}</td><td class="tot">${T('Total')}</td></tr>
  ${u.attrs.map(a => `<tr><td>${esc(a.name)}</td><td class="dim">${a.base ?? '—'}${a.rolled ? (a.rolled > 0 ? ' + ' : ' − ') + Math.abs(a.rolled) : ''}</td><td>${stepper(a.added, 'attr:' + a.id, (a.added > 0 ? '+' : '') + a.added)}</td><td class="tot">${a.base == null ? '—' : a.base + a.rolled + a.added}</td></tr>`).join('')}</table>
  <p class="dim mnote">${T('Added = what level-ups put on top of the class base (the game adds 2 per point spent).')}</p>
  ${u.attrs.filter(a => a.rolled).map(a => `<p class="dim mnote">${T('%s: the second number is the roll that comes with the unit.', esc(a.name))}</p>`).join('')}
  <div class="row" style="margin-top:10px"><button id="btnWill" title="${esc(T('Draws a new Willpower roll, 1 to %s up or down, as the game does for units offered for hire.', u.will_max))}">${T('Willpower reroll')}</button></div></div>
  ${u.animal ? '' : `<div class="ipanel"><h2>${T('Profession')}</h2><div class="row"><select id="selProf"><option value="">${T('None')}</option>
      ${prof.map(p => `<option value="${esc(p.id)}" ${p.id === u.profession ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}</select>
      ${u.profession ? stepper(u.profession_level, 'prof', lvName(u.profession_level)) : ''}</div></div>`}`;
  const apOpen = u.appearance && S.apOpen === u.uid;
  const col3 = `${u.appearance ? `<div class="ipanel"><h2>${T('Appearance')}</h2><div class="row">${headPortraitHtml(u, 'apthumb')}<button id="btnApEdit" class="${apOpen ? 'on' : ''}">${apOpen ? T('Hide appearance') : T('Edit appearance')}</button></div></div>` : ''}
  <div class="ipanel"><h2>${T('Status')}</h2><div class="chips">${u.status.map(s => `<span class="chip" data-status="${esc(s.id)}" title="${esc(s.desc)}">${ico(s.icon)}${esc(s.name)}${moddedMark(s.modded, 'status')}${s.kept ? '' : `<span class="x" data-rmstatus="${esc(s.id)}">×</span>`}</span>`).join('')}
    <button class="small" id="btnAddStatus">${T('+ Add status')}</button></div></div>
  ${u.werewolf_can ? `<div class="ipanel"><h2>${T('Lycanthropy')}</h2><div class="row"><button id="btnLycan" ${u.werewolf_can.why ? 'disabled' : ''}>${T('Turn into a %s…', esc(u.werewolf_can.forms[0].name))}</button>
    ${u.werewolf_can.why ? `<span class="dim">${esc(u.werewolf_can.why[0].toUpperCase() + u.werewolf_can.why.slice(1))}.</span>` : ''}</div></div>` : ''}
  ${u.horseman_can ? `<div class="ipanel"><h2>${esc(u.horseman_can.name)}</h2><div class="row"><button id="btnHorse" ${u.horseman_can.why ? 'disabled' : ''}>${T('Add %s class', esc(u.horseman_can.name))}</button>
    ${u.horseman_can.why ? `<span class="dim">${esc(u.horseman_can.why[0].toUpperCase() + u.horseman_can.why.slice(1))}.</span>` : ''}</div></div>` : ''}
  <div class="ipanel"><h2>${T('Relationships')}</h2><button id="btnRel" class="${S.relOpen ? 'on' : ''}">${S.relOpen ? T('Hide relationships') : T('Relationship')}</button></div>
  ${u.out ? `<div class="ipanel"><h2>${T('Battles')}</h2><div class="row"><button id="btnOut" ${u.out.why ? 'disabled' : ''}>${u.out.on ? T('Let this unit fight again') : T('Keep out of battles')}</button>
    ${u.out.why ? `<span class="dim">${esc(u.out.why[0].toUpperCase() + u.out.why.slice(1))}.</span>` : u.out.on ? `<span class="gold">${T('This unit stays out of battles.')}</span>` : ''}</div>
  <p class="dim mnote">${T('A unit kept out of battles stays in the troop: it still eats, is paid and works, gets 80% of the battle XP, and does not count when the game sizes enemy groups. The game does this with quest guests, but has no button for it: only the editor can turn it on or off.')}</p></div>` : ''}
  <div class="dismiss"><button id="btnDismiss" class="danger" ${u.no_dismiss ? 'disabled' : ''}>${T('Dismiss from the troop…')}</button>
    ${u.no_dismiss ? `<span class="dim">${esc(u.no_dismiss[0].toUpperCase() + u.no_dismiss.slice(1))}.</span>` : ''}</div>`;
  const h = `<div class="maingrid"><div class="mcol">${col1}</div><div class="mcol">${col2}</div><div class="mcol">${col3}</div>
    ${apOpen ? `<div class="ipanel mwide" id="apPanel">${appearanceHtml(u)}<div class="row" style="margin-top:12px"><button id="btnApClose">${T('Hide appearance')}</button></div></div>` : ''}
    <div id="relPanel" class="mwide ${S.relOpen ? '' : 'hidden'}"></div></div>`;
  $('#sub-main').innerHTML = h;
  fillIcons($('#sub-main'));
  if ($('#btnOut')) $('#btnOut').onclick = () => doEdit('set_out', [u.uid, !u.out.on]);
  $('#btnDismiss').onclick = () => modal(T('Dismiss %s?', u.name), `<div class="note red"><b>${T('%s will be permanently deleted.', esc(u.name))}</b><br>
    ${T('The level, traits, skills and relationships are lost. Once you save, this unit cannot be restored.')}</div>
    <p>${T('Equipment goes to the party chest, as when the game dismisses a unit.')}</p>`,
    [{label: T('Cancel')}, {label: T('Dismiss permanently'), cls: 'danger', fn: async () => {
      await doEdit('dismiss', [u.uid]);
      if (!S.state.troop.some(x => x.uid === u.uid)) toast(T('%s left the troop. Save to make it permanent.', u.name));
    }}]);
  if ($('#btnLycan')) $('#btnLycan').onclick = () => {
    const w = u.werewolf_can, name = id => esc((u.lycan_traits || {})[id] || id);
    modal(T('Turn %s into a %s', u.name, w.forms[0].name), `<p>${T('Choose the form. In the game it is drawn by chance: 70% the first, 30% the second.')}</p>
      <div class="lyforms">${w.forms.map((f, n) => `<label><input type="radio" name="lyForm" value="${esc(f.id)}" ${n ? '' : 'checked'}> ${ico(f.icon)} ${esc(f.name)}</label>`).join('')}</div>
      <p>${T('As in the game, the unit gets the traits <b>%s</b> and <b>%s</b>, and loses <b>%s</b> if it has it.', name('Werewolf'), name('Carnivorous'), name('Vegetarian'))}</p>
      <p class="dim">${T('The mutations are chosen afterwards, in the tab that appears on this unit. It can be cured there too.')}</p>`,
      [{label: T('Cancel')}, {label: T('Turn'), cls: 'primary', fn: () => { doEdit('make_werewolf', [u.uid, $('#mBody input[name=lyForm]:checked').value]); }}]);
  };
  if ($('#btnHorse')) $('#btnHorse').onclick = () => {
    const c = u.horseman_can;
    modal(T('Make %s a %s', u.name, c.name), `<p>${T('The same as reading the <b>%s</b>: the unit gets the %s class on top of its own.', esc(c.book), esc(c.name))}</p>
      ${c.lance ? `<p>${T('It also gets its first lance: <b>%s</b>.', esc(c.lance))}</p>` : ''}
      <p class="dim">${T('The skills are chosen afterwards, in the tab that appears on this unit. The horse is chosen in the game.')}</p>`,
      [{label: T('Cancel')}, {label: T('Confirm'), cls: 'primary', fn: () => { doEdit('make_horseman', [u.uid]); }}]);
  };
  $('#btnRename').onclick = () => doEdit('rename', [u.uid, $('#inName').value]);
  appearanceWire(u);
  $('#btnWill').onclick = () => {
    const now = (u.attrs.find(a => a.id === 'Willpower') || {}).rolled;
    doEdit('set_will_roll', [u.uid, otherRoll(now, u.will_max)]);
  };
  if ($('#btnSalary')) $('#btnSalary').onclick = () => {
    const v = $('#inSalary').value.trim();
    if (v === '') return toast(T('Type a base salary first (0 to 999).'), true);
    return doEdit('set_salary', [u.uid, +v]);
  };
  if ($('#btnTrust')) $('#btnTrust').onclick = () => {
    const v = $('#inTrust').value.trim(), [lo, hi] = u.trust_limits;
    if (v === '' || !(+v >= lo && +v <= hi)) return toast(T('Type a value from %s to %s.', lo, hi), true);
    return doEdit('set_trust', [u.uid, Math.round(+v)]);
  };
  if ($('#btnTitle')) $('#btnTitle').onclick = async () => {
    const rows = (await cat('titles')).filter(x => !(u.animal && x.not_animal) && !u.titles_taken[x.id])
      .map(x => ({...x, name: (u.woman && !u.animal && x.name_woman) || x.name}));
    picker(T('Add title'), rows, x => doEdit('set_title', [u.uid, x.id]), {noIcons: true, kind: 'title', okLabel: T('Give title'),
      detail: x => `<b>${esc(u.name)} ${esc(x.name)}</b>${x.modded ? moddedNote(true, 'title') : `<div class="desc">${T('The game gives it at %s × %s.', x.required, esc(x.desc))}</div>`}
        <div class="note">${T('A unit keeps one title for good: while it has one, the game gives it no other.')}</div>`});
  };
  if ($('#btnTitleOff')) $('#btnTitleOff').onclick = () => modal(T('Remove title'),
    `<p>${T('%s loses <b>%s</b>.', esc(u.name), esc(u.title_name || u.title))}</p><p class="dim">${T('Its counter goes back to 0 (now %s), so the game does not give it back at the next count.', u.title_count)}</p>`,
    [{label: T('Cancel')}, {label: T('Remove title'), cls: 'primary', fn: () => { closeModal(); doEdit('set_title', [u.uid, null]); return true; }}]);
  if ($('#btnRank')) $('#btnRank').onclick = async () => {
    const full = x => x.max >= 0 && (u.rank_holders[x.id] || []).length >= x.max;
    const rows = (await cat('ranks')).map(x => ({...x, icon: (x.skills[0] || {}).icon, off: full(x) || (x.horseman && !u.horseman),
      desc: x.horseman && !u.horseman ? T('Only a Horseman can hold this rank.') : full(x) ? T('Held by %s.', u.rank_holders[x.id].join(', ')) : x.skills.map(s => s.name).join(', ')}));
    picker(T('Add rank'), rows, x => doEdit('set_rank', [u.uid, x.id]), {kind: 'rank', okLabel: T('Give rank'),
      detail: x => `<b>${esc(x.name)}</b>${x.skills.map(s => `<div class="desc"><b>${esc(s.name)}</b><br>${esc(s.desc).replace(/\n+/g, '<br>')}</div>`).join('')}
        <div class="note">${x.max < 0 ? '' : T('Up to %s in the troop.', x.max)}${u.animal ? '' : ' ' + T('Adds %s to the daily wage.', x.salary)}
        ${x.horseman ? ' ' + T('In the game, the %s in the camp gives this rank, only to a Horseman.', esc(x.cup)) : ''}
        ${x.id === 'Captain' ? ' ' + T('The first Captain also unlocks the Strategy Table, as in the game.') : ''}</div>`});
  };
  if ($('#btnRankOff')) $('#btnRankOff').onclick = () => modal(T('Remove rank'),
    `<p>${T('%s loses the rank <b>%s</b> and its skill.', esc(u.name), esc(u.rank_name))}</p>`,
    [{label: T('Cancel')}, {label: T('Remove rank'), cls: 'primary', fn: () => { closeModal(); doEdit('set_rank', [u.uid, null]); return true; }}]);
  $$('#sub-main [data-step]').forEach(b => b.onclick = () => {
    const d = +b.dataset.d, k = b.dataset.step, uid = u.uid;
    // the unit as it is when this edit's turn comes (an earlier click may have changed it)
    const cur = () => (S.sheet && S.sheet.uid === uid ? S.sheet : u);
    if (k === 'level') return doEdit('set_level', () => [uid, cur().level + d]);
    if (k === 'apt') return doEdit('set_apt', () => [uid, cur().apt + d]);
    if (k === 'prof') return doEdit('set_profession', () => [uid, cur().profession, Math.max(0, Math.min(5, cur().profession_level + d))]);
    if (k.startsWith('attr:')) return doEdit('set_attr', () => { const a = cur().attrs.find(x => x.id === k.slice(5)); return [uid, a.id, Math.max(0, a.added + d)]; });
  });
  if ($('#btnOrigin')) $('#btnOrigin').onclick = () => {
    const o = u.origin, tag = `<span class="hasTag">${T('Current')}</span>`;
    const rows = (o.kind ? [{id: '', name: T('No origin')}] : []).concat(o.choices.map(c => ({...c, off: c.name === o.name, extra: c.name === o.name ? tag : ''})));
    picker(o.kind ? T('Change origin') : T('Add origin'), rows, x => doEdit('set_origin', [u.uid, x.id || null]), {noIcons: true, okLabel: T('Choose')});
  };
  const sp = $('#selProf');
  if (sp) sp.onchange = () => doEdit('set_profession', [u.uid, sp.value || null, sp.value ? (u.job_levels[sp.value] ?? 0) : 0]);
  $$('#sub-main [data-rmstatus]').forEach(x => x.onclick = e => { e.stopPropagation(); doEdit('remove_status', [u.uid, x.dataset.rmstatus]); });
  $$('#sub-main [data-status]').forEach(x => x.onclick = () => { const s = u.status.find(y => y.id === x.dataset.status); infoCard(s.name, s.icon, s.desc, moddedNote(s.modded, 'status')); });
  $('#btnAddStatus').onclick = async () => {
    // the ones the unit already has stay in the list, dimmed: hidden, they looked lost (user, 2026-12-21)
    const has = id => u.status.some(x => x.id === id);
    const rows = (await cat('statuses')).filter(s => has(s.id) || u.status_ok.includes(s.id))
      .map(s => has(s.id) ? {...s, off: true, extra: `<span class="hasTag">${T('Already added')}</span>`} : s);
    picker(T('Add a status'), rows, s => doEdit('add_status', [u.uid, s.id]),
      {kind: 'status', listH: '34vh', filters: [{label: T('All'), test: () => true}, {label: T('Distinctions'), test: s => s.lasts === 'mark'}, {label: T('Lasting'), test: s => s.lasts === 'kept'},
        {label: T('Injuries and illness'), test: s => s.lasts === 'injury'}, {label: T('Until a Rest'), test: s => s.lasts === 'rest'},
        {label: T('Until the next battle'), test: s => s.lasts === 'battle'}],
      detail: s => `${ico(s.icon)} <b>${esc(s.name)}</b>${moddedNote(s.modded, 'status')}<div class="desc">${esc(s.desc)}</div>${refsHtml(s.refs)}${s.note ? `<div class="note">${esc(s.note)}</div>` : ''}`});
  };
  $('#btnRel').onclick = async () => { S.relOpen = !S.relOpen; await drawMain(); if (S.relOpen) $('#relPanel').scrollIntoView({behavior: 'smooth', block: 'start'}); };
  if (S.relOpen) drawRel();
}
// a prisoner of the troop: Trust (the game's counter PrisonerTrust) instead of Wages
function trustHtml(u) {
  const [lo, hi, rec] = u.trust_limits, label = esc(u.trust_label || 'Trust');
  return `<h2>${label}</h2>${u.trust >= 1000 ? `<div class="note">${T('The prisoner has already asked to join the troop.')}</div>` : ''}
  <div class="row"><input id="inTrust" type="number" min="${lo}" max="${hi}" value="${Math.max(lo, Math.min(hi, u.trust))}" style="width:80px"><button id="btnTrust">${T('Set')}</button></div>
  <p class="dim" style="font-size:12px">${u.trust_desc ? esc(u.trust_desc) + ' ' : ''}${T('From %s to %s. At %s or more, the game gives the prisoner a chance to ask to join the troop.', lo, hi, rec)}</p>`;
}
function relClass(i) { return i >= 5 ? 'neg' : i <= 1 ? 'pos' : 'mid'; }
function drawRel() {
  const u = S.sheet, names = u.rel_names.length === 7 ? u.rel_names : ['Adores', 'Loves', 'Likes', 'Accepts', 'Tolerates', 'Dislikes', 'Hates'];
  const order = [6, 5, 4, 3, 2, 1, 0]; // left to right: Hates ... Adores
  const t = S.relSearch.toLowerCase();
  const rows = u.others.filter(o => !t || o.name.toLowerCase().includes(t) || o.class_name.toLowerCase().includes(t));
  $('#relPanel').innerHTML = `<div class="box"><div class="row" style="margin-bottom:6px"><input id="relQ" placeholder="${esc(T('Search the troop'))}" value="${esc(S.relSearch)}" class="grow">
    <span class="dim" style="font-size:12px">${T('Both units always change together, as in the game.')}</span></div>
    ${rows.map(o => {
      const cur = 3 - o.rel.level; // index in names
      return `<div class="relrow"><div class="who">${esc(o.name)} <span class="dim" style="font-size:12px">${esc(o.class_name)}</span></div>
      <span class="scale">${order.map(i => `<button data-rel="${o.uid}" data-lv="${3 - i}" class="${i === cur ? 'on ' + relClass(i) : ''}" ${o.rel.locked ? 'disabled' : ''}>${esc(names[i])}</button>`).join('')}</span>
      ${o.rel.locked ? `<span class="dim">${T('locked by the story')}</span>` : ''}</div>`;
    }).join('') || `<p class="dim">${T('Nobody else in the troop.')}</p>`}</div>`;
  const q = $('#relQ');
  q.oninput = () => { S.relSearch = q.value; const p = q.selectionStart; drawRel(); const n = $('#relQ'); n.focus(); n.setSelectionRange(p, p); };
  $$('#relPanel [data-rel]').forEach(b => b.onclick = () => doEdit('set_relation', [u.uid, +b.dataset.rel, +b.dataset.lv]));
}
// content a mod added (gamedata.modded): a tag, a small mark for tight places, and the warning
const MODDED = {
  item: [N('Modded item'), N('Before uninstalling the mod, remove this item from your save: send it to the party chest in the Equipment tab of the unit that wears it, then remove it from the chest.')],
  skill: [N('Modded skill'), N('Before uninstalling the mod, remove this skill here from every unit that has it.')],
  status: [N('Modded status'), N('Before uninstalling the mod, remove this status here from every unit that has it.')],
  rank: [N('Modded rank'), N('Before uninstalling the mod, remove this rank here from the unit that has it.')],
  title: [N('Modded title'), N('Before uninstalling the mod, remove this title here from the unit that has it.')],
  trait: [N('Modded trait'), N('Before uninstalling the mod, remove this trait here from every unit that has it.')],
  cls: [N('Modded class'), N('Before uninstalling the mod, change every unit of this class to another class here.')],
  banner: [N('Modded banner icon'), N('Before uninstalling the mod, change your banner icon to one of the game\'s own here.')],
};
const moddedTag = (m, k = 'item') => m ? `<span class="moddedTag">${T(MODDED[k][0])}</span>` : '';
const moddedMark = (m, k = 'item') => m ? `<span class="modMark" title="${esc(T(MODDED[k][0]))}">MOD</span>` : '';
const moddedNote = (m, k = 'item') => m ? `<div class="note red"><b>${T(MODDED[k][0])}</b><br>${T('This is custom content added by a mod: it is not part of the original game.')} ${T(MODDED[k][1])} ${T('Otherwise the save may be corrupted.')}</div>` : '';
function infoCard(title, icon, desc, extra = '', buttons = [{label: T('Close')}]) {
  modal(title, `<div class="info">${icon ? ico(icon, 'bigicon') : ''}<div class="desc">${esc(desc) || `<span class="dim">${T('No description in the game data.')}</span>`}</div>
    <div style="clear:both"></div>${extra}</div>`, buttons);
}

// ---------- Traits tab
const LINK_KIND = {AnimalOwner: 'pet', Pet: 'pet', Relationship: 'couple', Twin: 'twin'};   // link traits -> link kind
async function drawTraits() {
  const u = S.sheet;
  const optsOf = list => list.map(o => `<option value="${o.uid}">${esc(o.name)} (${esc(o.class_name)})</option>`).join('');
  const linkRow = (kind) => {
    const l = u.links[kind];
    const cur = l ? (kind === 'pet' ? (l.trait === 'Pet' ? T('%s is the <b>pet</b> of <b>%s</b>', esc(u.name), esc(l.other_name)) : T('%s is the <b>owner</b> of <b>%s</b>', esc(u.name), esc(l.other_name))) : T('Couple with <b>%s</b>', esc(l.other_name))) +
      ` <button class="small danger" data-unlink="${kind}">${T('Unlink')}</button>` : `<span class="dim">${kind === 'pet' ? T('No link.') : T('No couple.')}</span>`;
    if (kind === 'pet') {
      // owner: a human; pet: an animal or the Pony (war horses cannot: the game leaves them out of the pet event)
      const isPet = b => b === 'animal' || b === 'pack';
      const role = u.body === 'human' ? 'owner' : isPet(u.body) ? 'pet' : null;
      const list = u.others.filter(o => !o.prisoner && (role === 'owner' ? isPet(o.body) : o.body === 'human'));
      const form = !role ? `<div class="dim">${T('Horses cannot be pets: the game leaves war horses out of the pet event.')}</div>`
        : list.length ? `<div class="row"><span>${role === 'owner' ? T('%s is the owner of', esc(u.name)) : T('%s is the pet of', esc(u.name))}</span><select id="petOther">${optsOf(list)}</select><button id="btnPet" data-role="${role}">${T('Link')}</button></div>`
        : `<div class="dim">${role === 'owner' ? T('No animal that can be a pet (war horses cannot) in the troop.') : T('No human in the troop.')}</div>`;
      const pony = u.body === 'pack' || (role === 'owner' && list.some(o => o.body === 'pack'));
      return `<div class="box"><b>${T('Owner / Pet')}</b><div style="margin:6px 0">${cur}</div>${form}
        ${role ? `<div class="note">${T('A pet is controlled while its owner is alive in the battle.')}${pony ? ' ' + T('A Pony enters battle only with War Pony.') : ''}</div>` : ''}
        <div class="dim" style="font-size:12px;margin-top:4px">${T('The owner is a human and the pet an animal or the Pony.')}</div></div>`;
    }
    if (kind === 'twin') {
      // Fated Twin: war horses only; a link other units already have can still be removed
      if (!u.twin_group && !l) return '';
      const list = u.twin_group ? u.others.filter(o => !o.prisoner && o.twin_group === u.twin_group) : [];
      const tcur = l ? T('Twin of <b>%s</b>', esc(l.other_name)) + ` <button class="small danger" data-unlink="twin">${T('Unlink')}</button>` : `<span class="dim">${T('No twin.')}</span>`;
      const form = !u.twin_group ? ''
        : list.length ? `<div class="row"><select id="twinOther">${optsOf(list)}</select><button id="btnTwin">${T('Link as twins')}</button></div>`
        : `<div class="dim">${T('No other war horse in the troop.')}</div>`;
      return `<div class="box"><b>${esc(u.twin_name)}</b><div style="margin:6px 0">${tcur}</div>${form}
        <div class="dim" style="font-size:12px;margin-top:4px">${T('Twins are two war horses. In the game, only twin foals from horse breeding get this trait.')}</div></div>`;
    }
    const list = u.others.filter(o => !o.prisoner && o.body === 'human');
    const form = u.body !== 'human' ? `<div class="dim">${T('Only humans can be a couple.')}</div>`
      : list.length ? `<div class="row"><select id="coupleOther">${optsOf(list)}</select><button id="btnCouple">${T('Link as couple')}</button></div>`
      : `<div class="dim">${T('No other human in the troop.')}</div>`;
    return `<div class="box"><b>${T('Couple')}</b><div style="margin:6px 0">${cur}</div>${form}
      <div class="dim" style="font-size:12px;margin-top:4px">${T('In the game a couple comes from an event between two units at the top of the relationship scale.')}</div></div>`;
  };
  // two panels (user 2026-12-20): every trait in a vertical list, as the game lists them (the link traits too), and
  // beside it the traits that tie this unit to another one: Links and the traits pointed at a companion
  const tname = t => `${esc(t.name)}${t.levels ? ` <span class="lv">${T('Lv %s', t.cur_level)}</span>` : ''}${moddedMark(t.modded, 'trait')}${t.target ? ` <span class="dim">→ ${esc(t.target)}</span>` : ''}`;
  const list = u.traits.map(t => `<div class="trow" data-trait="${esc(t.id)}"><span class="ti">✦</span><div class="tx"><b>${tname(t)}</b>
      <div class="dim">${esc(t.target ? (t.desc || '').split('…').join(t.target) : t.desc || '')}</div></div>
      <button class="x" data-rmtrait="${esc(t.id)}" title="${esc(T('Remove'))}" aria-label="${esc(T('Remove'))}">${XICON}</button></div>`).join('')
    || `<p class="dim">${T('No traits.')}</p>`;
  const humans = u.others.filter(o => !o.prisoner && o.body === 'human');
  const targetRow = k => {
    const have = u.traits.find(t => t.id === k.id);
    const opts = humans.map(o => `<option value="${o.uid}" ${have && have.target_uid === o.uid ? 'selected' : ''}>${esc(o.name)} (${esc(o.class_name)})</option>`).join('');
    return `<div class="box tgt"><span class="ti">✦</span><div class="tx"><b>${esc(k.name)}</b>${have ? ` <span class="dim">→ ${esc(have.target || T('nobody'))}</span>` : ''}
        <div class="dim">${esc(k.desc || '')}</div>
        ${humans.length ? `<div class="row" style="margin-top:6px"><select data-tsel="${esc(k.id)}">${opts}</select>
          <button class="small" data-tgive="${esc(k.id)}">${have ? T('Point at this companion') : T('Give')}</button>
          ${have ? `<button class="small danger" data-rmtrait="${esc(k.id)}">${T('Remove')}</button>` : ''}</div>`
          : `<div class="dim" style="margin-top:6px">${T('No other human in the troop.')}</div>`}</div></div>`;
  };
  const links = u.prisoner ? (u.links.pet || u.links.couple || u.links.twin ? linkRow('pet') + linkRow('couple') + linkRow('twin') : '')
    : u.others.length ? linkRow('pet') + linkRow('couple') + linkRow('twin') : `<p class="dim">${T('Linking needs another unit in the troop.')}</p>`;
  const pointed = u.prisoner || u.body !== 'human' ? '' : `<h3>${T('Pointed at a companion')}</h3>${u.targeted.map(targetRow).join('')}
    <p class="dim mnote">${T('The game gives these in a confession event between two companions. Their effect follows the relationship between the two.')}</p>`;
  $('#sub-traits').innerHTML = `<div class="tgrid"><div class="ipanel"><h2>${T('Traits')}</h2><div class="tlist">${list}</div>
      <button id="btnAddTrait" style="margin-top:10px">${T('+ Add trait')}</button>
      <p class="dim mnote">${T('The profession is edited in the Main tab.')}</p></div>
    ${links || pointed ? `<div class="ipanel"><h2>${T('Relationship and link traits')}</h2>${links ? `<h3>${T('Links')}</h3>${links}` : ''}${pointed}</div>` : ''}</div>`;
  fillIcons($('#sub-traits'));
  $$('#sub-traits [data-rmtrait]').forEach(x => x.onclick = e => {
    e.stopPropagation();
    const id = x.dataset.rmtrait;
    if (LINK_KIND[id]) return doEdit('unlink', [u.uid, LINK_KIND[id]]);
    doEdit('remove_trait', [u.uid, id]);
  });
  $$('#sub-traits [data-trait]').forEach(x => x.onclick = () => traitCard(u.traits.find(t => t.id === x.dataset.trait), true));
  $('#btnAddTrait').onclick = async () => {
    const have = new Set(u.traits.map(t => t.name)), haveIds = new Set(u.traits.map(t => t.id));
    const rows = (await cat('traits')).filter(t => !haveIds.has(t.id) && t.bodies.includes(u.body) && (!t.only_with || haveIds.has(t.only_with)))
      .map(t => Object.assign({}, t, {extra: t.cant_be_with.some(n => have.has(n)) ? `<span class="warn">${T('⚠ conflicts')}</span>` : t.warn ? '<span class="warn">⚠</span>' : ''}));
    picker(T('Add a trait'), rows, t => doEdit('add_trait', [u.uid, t.id]), {kind: 'trait', detail: t => traitDetail(t, have)});
  };
  $$('#sub-traits [data-unlink]').forEach(b => b.onclick = () => doEdit('unlink', [u.uid, b.dataset.unlink]));
  $$('#sub-traits [data-tgive]').forEach(b => b.onclick = () => {
    const k = b.dataset.tgive, sel = $(`#sub-traits [data-tsel="${k}"]`);
    doEdit('target_trait', [u.uid, k, +sel.value]);
  });
  const bp = $('#btnPet');
  if (bp) bp.onclick = () => {
    const other = +$('#petOther').value, role = bp.dataset.role;
    doEdit('link', role === 'owner' ? [u.uid, other, 'pet'] : [other, u.uid, 'pet']);
  };
  const bt = $('#btnTwin');
  if (bt) bt.onclick = () => doEdit('link', [u.uid, +$('#twinOther').value, 'twin']);
  const bc = $('#btnCouple');
  if (bc) bc.onclick = () => {
    const other = +$('#coupleOther').value, o = u.others.find(x => x.uid === other);
    const go = () => doEdit('link', [u.uid, other, 'couple']);
    if (o && o.rel.level < 3) {
      const names = u.rel_names.length === 7 ? u.rel_names : ['Adores'];
      modal(T('Couple'), `<div class="note">${T('%s and %s are not at <b>%s</b>. In the game a couple only forms between units at the top of the scale. Link anyway?', esc(u.name), esc(o.name), esc(names[0]))}</div>`,
        [{label: T('Cancel')}, {label: T('Link anyway'), cls: 'primary', fn: go}]);
    } else go();
  };
}
function traitDetail(t, have = new Set()) {
  const conflicts = t.cant_be_with.filter(n => have.has(n));
  return `${ico(t.icon)} <b>${esc(t.name)}</b><div class="desc">${esc(t.desc) || `<span class="dim">${T('No description.')}</span>`}</div>
    ${t.shared_with_mount ? `<div class="dim">${T('Shared with the mount.')}</div>` : ''}
    ${t.cant_be_with.length ? `<div class="dim">${T('Cannot be with: %s', esc(t.cant_be_with.join(', ')))}</div>` : ''}
    ${conflicts.length ? `<div class="note">${T('This unit already has %s, which the game keeps apart from this trait.', esc(conflicts.join(', ')))}</div>` : ''}
    ${t.weapon ? `<div class="dim">${esc(t.weapon)}</div>` : ''}${t.warn ? `<div class="note">${esc(t.warn)}</div>` : ''}
    ${t.note ? `<div class="note">${esc(t.note)}</div>` : ''}${moddedNote(t.modded, 'trait')}`;
}
function traitCard(t, removable) {
  const u = S.sheet;
  const extra = `${t.target ? `<p>${T('Linked to <b>%s</b>.', esc(t.target))}</p>` : ''}${t.shared_with_mount ? `<p class="dim">${T('Shared with the mount.')}</p>` : ''}
    ${t.cant_be_with.length ? `<p class="dim">${T('Cannot be with: %s', esc(t.cant_be_with.join(', ')))}</p>` : ''}${t.weapon ? `<p class="dim">${esc(t.weapon)}</p>` : ''}
    ${t.warn ? `<div class="note">${esc(t.warn)}</div>` : ''}${t.note ? `<div class="note">${esc(t.note)}</div>` : ''}${moddedNote(t.modded, 'trait')}`;
  let lvl = '';
  if (removable && t.levels) {
    const b = [];
    for (let i = 1; i <= t.levels; i++) b.push(`<button class="small${i === t.cur_level ? ' on' : ''}" data-tlevel="${i}">${i}</button>`);
    lvl = `<h2>${T('Level')}</h2><div class="row">${b.join('')}<span class="dim">${T('of %s', t.levels)}</span></div>`;
  } else if (t.levels) lvl = `<p class="dim">${T('%s levels; it starts at level 1.', t.levels)}</p>`;
  const btns = [{label: T('Close')}];
  if (removable) btns.unshift({label: T('Remove'), cls: 'danger', fn: () => {
    if (LINK_KIND[t.id]) return doEdit('unlink', [u.uid, LINK_KIND[t.id]]);
    return doEdit('remove_trait', [u.uid, t.id]);
  }});
  infoCard(t.name, t.icon, t.desc, lvl + extra, btns);
  $$('#modal [data-tlevel]').forEach(b => b.onclick = async () => {
    closeModal();
    await doEdit('trait_level', [u.uid, t.id, +b.dataset.tlevel]);
  });
}

const XICON = '<svg viewBox="0 0 10 10" aria-hidden="true"><path d="M1.5 1.5l7 7M8.5 1.5l-7 7" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>';
// statuses, keywords and skills a skill names, each with what it does (Leader's Brutality: Damage increased by 20%)
const refsHtml = refs => refs && refs.length ? `<div class="refs">${refs.map(r =>
  `<div class="ref"><b>${esc(r.name)}</b>${r.kind === 'skill' ? ` <span class="dim">${T('skill')}</span>` : ''}<div class="desc">${esc(r.desc)}</div></div>`).join('')}</div>` : '';
// ---------- Class and skills tab
async function drawClass() {
  const u = S.sheet;
  if (u.prisoner) return drawPrisonerClass(u);
  const trees = await cat('trees');
  // the tree as the game draws it (user 2026-12-20): one row per level going down, up to 5 skills a row (the
  // specialisations add theirs to rows 3, 5 and 8), and the picked skill's card beside it
  const rows = new Map();
  for (const s of u.tree_rows) { if (!rows.has(s.row)) rows.set(s.row, []); rows.get(s.row).push(s); }
  const inTree = new Set(u.tree_rows.map(s => s.id));
  const other = u.skills.filter(s => !inTree.has(s.id));
  if (!S.skPick || (!inTree.has(S.skPick) && !u.skills.some(s => s.id === S.skPick))) S.skPick = (u.skills[0] || u.tree_rows[0] || {}).id;
  const cell = s => `<button class="sk${s.learnt ? ' got' : ''}${s.locked ? ' lk' : ''}${s.above ? ' above' : ''}${s.id === S.skPick ? ' pick' : ''}" data-sk="${esc(s.id)}">
      ${ico(s.icon)}<span class="nm"><span>${esc(s.name)}</span>${s.spec ? `<span class="sp">${s.locked ? '🔒 ' : ''}${s.dlc ? 'DLC · ' : ''}${esc(s.spec)}</span>` : ''}</span>
      ${s.learnt && (u.skills.find(x => x.id === s.id) || {}).warn ? '<span class="w">⚠</span>' : ''}${moddedMark(s.modded, 'skill')}</button>`;
  const treeHtml = [...rows.entries()].map(([r, list]) => `<div class="trw${r > u.level ? ' above' : ''}${list.every(s => s.spec) ? ' spec' : ''}">
      <div class="lvb"><b>${r}</b><span>${T('Level')}</span></div><div class="cells">${list.map(cell).join('')}</div></div>`).join('');
  $('#sub-class').innerHTML = `<div class="skwrap"><div class="skleft">
    <div class="ipanel"><div class="row">${ico('class:' + u.kind)}<span class="dim">${T('Class')}</span><b>${esc(u.class_name)}</b>${moddedTag(u.class_modded, 'cls')}
      <button id="btnClass">${T('Change class…')}</button>
      ${u.animal ? '' : `<span class="dim" style="margin-left:14px">${T('Skill tree')}</span><select id="selTree"><option value="">${T('Class tree')}</option>
      ${trees.map(t => `<option value="${esc(t.id)}" ${u.captured && t.id === u.was_type ? 'selected' : ''}>${T('Recruited prisoner: %s', esc(t.name))}</option>`).join('')}</select>`}</div>
    ${u.horseman ? `<p class="dim mnote">${T('Base class. The Horseman class of this rider is in the Horseman tab.')}</p>` : ''}
    ${u.werewolf_tab ? `<p class="dim mnote">${T('Human form. The werewolf skills are in the %s tab: the game uses them only in werewolf form.', esc(u.werewolf_name))}</p>` : ''}
    ${u.animal ? '' : `<p class="dim mnote">${u.captured ? (u.tree_passives.length ? T('Prisoner tree with the passives %s.', esc(u.tree_passives.join(', '))) : T('Prisoner tree.')) : T('Tree of every playable class that uses the same weapon.')}
      ${u.horseman ? T('A recruited prisoner cannot be a Horseman: with a prisoner tree the game refuses the Horse-Riding Manual, so this rider cannot take one.') : T('A recruited prisoner cannot be a Horseman: with a prisoner tree the game refuses the Horse-Riding Manual and removes the Horseman class when it loads the save.')}</p>`}</div>
    ${treeHtml ? `<div class="ipanel vtree"><div class="row" style="margin-bottom:10px;flex-wrap:nowrap"><h2 style="margin:0">${T('Skill tree')} <span class="dim legend">${T('gold = learnt · faded = above this unit\'s level · 🔒 = specialisation not unlocked in this save')}</span></h2>
      <span class="grow"></span><button id="btnRespec" style="flex:none"${u.respec ? '' : ' disabled'} title="${esc(u.respec ? T('Forget the skills of the tree and choose them again') : T('Nothing to respec'))}">${T('Respec')}</button>
      <button id="btnAddSkill" class="primary" style="flex:none">${T('+ Add skill')}</button></div>${treeHtml}</div>` : ''}
    ${!treeHtml || other.length ? `<div class="ipanel"><div class="row" style="margin-bottom:10px"><h2 style="margin:0">${treeHtml ? T('Other skills') : T('Skills')}</h2>
      <span class="grow"></span>${treeHtml ? '' : `<button id="btnAddSkill" class="primary">${T('+ Add skill')}</button>`}</div>
      <div class="cells free">${other.map(s => cell(Object.assign({}, s, {learnt: true}))).join('') || `<span class="dim">${T('None learnt.')}</span>`}</div>
      ${treeHtml ? `<p class="dim mnote">${T("Learnt skills that are not in this unit's tree.")}</p>` : ''}</div>` : ''}
    </div><div class="ipanel skcard" id="skCard"></div></div>`;
  fillIcons($('#sub-class'));
  const drawCard = () => {
    const id = S.skPick, t = u.tree_rows.find(s => s.id === id), l = u.skills.find(s => s.id === id), s = l || t;
    $$('#sub-class [data-sk]').forEach(b => b.classList.toggle('pick', b.dataset.sk === id));
    if (!s) { $('#skCard').innerHTML = `<div class="empty">${T('Pick a skill.')}</div>`; return; }
    const row = t ? t.row : l.row, sp = t && t.class ? u.specs[t.class] : null;
    // a unit has one class skill at a time: another one comes only with its specialisation (user 2026-12-24 horses, 2026-12-25 every class).
    // Master Class must be learnt in the game (core/spec.py unlocks)
    const own = !!(t && t.own), single = !l && !own && u.single_skills.includes(id), mine = u.tree_rows.find(x => x.own);
    // Change specialisation belongs to the skill a specialisation begins with, not to its later passives (user 2026-12-27)
    const first = u.single_skills.includes(id);
    $('#skCard').innerHTML = `<div class="row">${ico(s.icon)}<div><b class="big2">${esc(s.name)}</b>${moddedTag(s.modded, 'skill')}
        <div class="dim">${row != null ? T('Level %s', row) : T("Not in this unit's tree.")}${l || own ? ' · ' + T('learnt') : ''}${t && t.spec ? ' · ' + esc(t.spec) : ''}</div></div></div>
      <div class="desc">${esc(s.desc || '') || `<span class="dim">${T('No description.')}</span>`}</div>${refsHtml(s.refs)}
      ${t && t.dlc ? `<div class="note">${T('Restricted to the Knights of Fardensa DLC: %s belongs to it, and this save was last played without the DLC. If you own it, load and save the game once.', esc(t.spec || ''))}</div>`
        : t && t.locked ? `<div class="note">${T('The specialisation %s is not unlocked in this save yet. The game unlocks a specialisation for the whole troop.', esc(t.spec || ''))}</div>` : ''}
      ${own ? `<div class="note">${T('This skill comes with the class %s. To have another one in its place, change the specialisation.', esc(u.class_name))}</div>` : ''}
      ${single && !t.dlc ? `<div class="note">${mine ? T('This unit has one class skill at a time. Changing to %s gives %s in place of %s.', esc(t.spec), esc(s.name), esc(mine.name)) : T('This unit has one class skill at a time. It comes with the specialisation %s.', esc(t.spec))}</div>` : ''}
      ${t && t.unlocks ? `<div class="note">${l ? T('In the game, learning this skill is what starts the unlock of %s. If it was added with an editor and the unlock never started, remove it here and learn it in the game.', esc(t.unlocks)) : T('Learn this one in the game: that is what starts the unlock of %s. Learnt here, it would spend the level-up choice and unlock nothing.', esc(t.unlocks))}</div>` : ''}
      ${t && t.game_only && !t.unlocks ? `<div class="note">${l ? T('Its skill is picked in the game: any one left behind on an earlier level of the tree.') : T('Learn this one in the game: at its level, it lets the unit pick one skill left behind on an earlier level of the tree.')}</div>` : ''}
      ${l && l.warn ? `<div class="note">${esc(l.warn)}</div>` : ''}
      ${!l && t && t.above && !t.dlc && !single && !t.game_only ? `<div class="note">${T('Row %s is above level %s: learning it now can lock the level up at row %s.', row, u.level, row)}</div>` : ''}
      ${s.note ? `<div class="note">${esc(s.note)}</div>` : ''}${moddedNote(s.modded, 'skill')}
      <div class="row" style="margin-top:12px">${l ? `<button class="danger" id="btnForget">${T('Remove this skill')}</button>`
        : t && !t.dlc && !own && !single && !t.game_only ? `<button class="primary" id="btnLearn">${T('Learn')}</button>` : ''}
        ${sp && !sp.dlc && first ? `<button id="btnSpec"${single ? ' class="primary"' : ''} title="${esc(T('The class of this unit becomes %s', sp.name))}">${T('Change specialisation')}</button>` : ''}</div>`;
    fillIcons($('#skCard'));
    if ($('#btnForget')) $('#btnForget').onclick = () => doEdit('set_skills', [u.uid, u.skills.map(z => z.id).filter(z => z !== id)]);
    if ($('#btnLearn')) $('#btnLearn').onclick = () => {
      const learn = () => doEdit('set_skills', [u.uid, [...u.skills.map(z => z.id), id]]);
      if (t && t.locked) askLocked(t, learn); else learn();
    };
    if ($('#btnSpec')) $('#btnSpec').onclick = () => askSpec(u, t.class);
  };
  $$('#sub-class [data-sk]').forEach(b => b.onclick = () => { S.skPick = b.dataset.sk; drawCard(); });
  drawCard();
  if ($('#btnRespec')) $('#btnRespec').onclick = () => askRespec(u);
  $('#btnAddSkill').onclick = async () => {
    // skills the class already gives by itself (innate) are not offered
    const all = await cat('skills'), have = new Set([...u.skills.map(s => s.id), ...(u.innate || [])]);
    // Censer / Crossbow mechanics (Inhalation, Purge, Reload, Aim): only for a unit whose tree has them
    // skills made for animals only for animals (not war horses), Stability (mount) skills only for war horses
    // Attack / Defence Stance skills only for Brawling Weapon classes (only = 'FistWeapon');
    // Self-Defence Technique / Nimble Shooter only for Crossbow classes (only = 'Crossbow')
    // werewolf skills (mutations, the werewolf forms' skills) never: the game drops them from every class but the
    // werewolf form; a werewolf gets them in its own tab (Licking Wounds counts only on a werewolf: wolves have it)
    // only = 'captured': Craftsman / Faction Tactics work only on a recruited prisoner
    // only = 'class:<id>': a skill made for one class (Ragnarök of the mod: Ferocious Wolf)
    const fits = s => !(u.werewolf_tab ? s.ww : s.ww_any) && (!s.only || (s.only.startsWith('class:') ? u.kind === s.only.slice(6) : s.only === 'captured' ? u.captured : s.only === 'horse' ? u.body === 'horse'
      : s.only === 'animal' ? u.animal && u.body !== 'horse' : s.only === 'werewolf' ? false : u.weapon === s.only));
    // the skills of a locked specialisation are in the tree too, and ask first; those of a DLC the save lacks and the class skills of the other specialisations are left out
    const cells = new Map(u.tree_rows.map(s => [s.id, s])), closed = new Set([...u.dlc_skills, ...u.single_skills]);
    const rows = all.filter(s => !have.has(s.id) && !closed.has(s.id) && fits(s) && (!s.mech || u.tree[s.id] !== undefined || cells.has(s.id))).map(s => {
      const c = cells.get(s.id), row = c ? c.row : u.tree[s.id];
      return Object.assign({}, s, {row, inTree: row !== undefined, locked: !!(c && c.locked), spec: c && c.spec,
        extra: c && c.locked ? `<span class="dim">🔒 ${esc(c.spec || '')}</span>` : row !== undefined ? `<span class="dim">${T('row %s', row)}</span>${row > u.level ? ' <span class="warn">⚠</span>' : ''}` : ''});
    }).sort((a, b) => (b.inTree - a.inTree) || ((a.row ?? 99) - (b.row ?? 99)) || a.name.localeCompare(b.name));
    const add = s => doEdit('set_skills', [u.uid, [...u.skills.map(x => x.id), s.id]]);
    picker(T('Add a skill'), rows, s => s.locked ? askLocked(s, () => add(s)) : add(s), {kind: 'skill',
      filters: [{label: T('This tree'), test: r => r.inTree}, {label: T('All skills'), test: () => true}],
      detail: s => `${ico(s.icon)} <b>${esc(s.name)}</b> ${s.inTree ? `<span class="dim">${T('row %s', s.row)}</span>` : `<span class="dim">${T('not in this tree')}</span>`}${moddedNote(s.modded, 'skill')}
        <div class="desc">${esc(s.desc) || `<span class="dim">${T('No description.')}</span>`}</div>
        ${refsHtml(s.refs)}
        ${s.note ? `<div class="note">${esc(s.note)}</div>` : ''}
        ${s.row > u.level ? `<div class="note">${T('Row %s is above level %s: learning it now can lock the level up at row %s.', s.row, u.level, s.row)}</div>` : ''}`});
  };
  $('#btnClass').onclick = async () => {
    const dr = await pywebview.api.class_drops(u.uid), drops = (dr.ok && dr.drops) || {}, trees = (dr.ok && dr.trees) || {};  // skills each class cannot keep
    const rows = (await cat('classes')).map(c => Object.assign({}, c, {icon: 'class:' + c.id,
      extra: c.group === 'animal' ? `<span class="badge">${T('animal')}</span>` : c.group === 'faction' ? `<span class="badge">${esc(c.factions[0])}</span>` : ''}));
    picker(T('Change class'), rows, c => doEdit('set_class', [u.uid, c.id]), {okLabel: T('Change'), kind: 'cls',
      filters: [{label: T('Base classes'), test: c => c.group === 'base'}, {label: T('Faction enemies'), test: c => c.group === 'faction'},
        {label: T('Animals'), test: c => c.group === 'animal'}, {label: T('All'), test: () => true}],
      detail: c => `${ico('class:' + c.id)} <b>${esc(c.name)}</b>${moddedNote(c.modded, 'cls')}
        ${c.factions.length ? `<div class="dim">${T('Fielded by: %s', esc(c.factions.join(', ')))}</div>` : ''}
        ${c.group !== 'faction' ? '' : u.horseman ? `<div class="note">${T('An enemy class. A Horseman cannot be a recruited prisoner, so this unit does not get the prisoner skill tree of the faction: its skill tree and traits stay as they are.')}</div>` : treeNote({tree: trees[c.id]}, dr.freed)}
        ${drops[c.id] ? `<div class="note">${T('This class cannot have these skills, so they are removed: %s.', esc(drops[c.id].join(', ')))}</div>` : ''}
        ${c.animal !== u.animal ? `<div class="note red">${T('Changing between an animal and a human class can break the unit (equipment, profession).')}</div>` : ''}`});
  };
  const st = $('#selTree');
  if (st) st.onchange = () => doEdit('set_tree', [u.uid, st.value || null]);
}

// a specialisation this save has not unlocked: allowed, after a warning (user 2026-12-24)
const lockedNote = name => `<div class="note">${T('<b>%s</b> is not unlocked in this save. This change is for this unit only and does not unlock it for the troop: until you unlock it in the game, the skills of its rows stay out of the skill tree the game shows.', esc(name))}</div>`;
// ---------- Equipment tab (user 2026-12-29): what the unit wears, placed as in the game's unit window (core/gear.py).
// Only to look at: the one action sends the piece to the party chest, where the editor can change it
function drawGear() {
  const u = S.sheet, el = $('#sub-gear');
  const worn = u.gear.filter(g => g.item);
  if (!worn.some(g => g.field === S.gearPick)) S.gearPick = (worn[0] || {}).field;
  const cell = g => {
    const i = g.item, tile = !i ? `<div class="gslot${g.tall ? ' tall' : ''}"></div>`
      : `<button class="tile gslot${g.tall ? ' tall' : ''} b${i.rarity}${i.stolen ? ' stolen' : ''}${i.damage ? ' damaged' : ''}${g.field === S.gearPick ? ' on' : ''}" data-gear="${g.field}" title="${esc(i.name)}">
        ${ico('item:' + i.kind)}${i.quality ? `<span class="st">${'★'.repeat(i.quality)}</span>` : ''}${moddedMark(i.modded)}${i.stolen ? `<span class="thief" title="${esc(T('Stolen'))}">!</span>` : ''}</button>`;
    return `<div class="gplace">${tile}<span class="dim">${esc(g.label)}</span></div>`;
  };
  const row = r => { const l = u.gear.filter(g => g.row === r); return l.length ? `<div class="grow-${r}">${l.map(cell).join('')}</div>` : ''; };
  el.innerHTML = `<div class="gearwrap"><div class="ipanel gearleft"><h2>${T('Equipment')}</h2>
      ${u.gear.length ? row('top') + row('mid') + row('low') : `<div class="empty">${T('This unit has no equipment slots.')}</div>`}</div>
    <div class="ipanel" id="gearCard"></div></div>`;
  $$('#sub-gear [data-gear]').forEach(b => b.onclick = () => { S.gearPick = b.dataset.gear; drawGear(); });
  fillIcons(el);
  const g = worn.find(x => x.field === S.gearPick), card = $('#gearCard');
  if (!g) { card.innerHTML = `<div class="empty">${T('Nothing equipped.')}</div>`; return; }
  const i = g.item;
  card.innerHTML = `<div class="row">${ico('item:' + i.kind)}<div><b>${esc(i.name)}</b><div class="r${i.rarity}">${esc(rarName(i.rarity))}</div>${i.stolen ? `<span class="stolenTag">${T('Stolen')}</span>` : ''}${i.damage ? `<span class="damagedTag">${T('Damaged')}</span>` : ''}${moddedTag(i.modded)}</div></div>
    <p class="dim">${esc(g.label)}${'level' in i ? ' · ' + T('level %s', i.level) : ''}${i.quality ? ` · <span class="gstars">${'★'.repeat(i.quality)}</span>` : ''}${i.known ? '' : ' · ' + T('not in the game data')}</p>
    <button id="btnToChest" class="primary"${i.why ? ' disabled' : ''}>${T('Send to the party chest')}</button>
    ${i.why ? `<div class="note">${esc(i.why)}</div>` : ''}
    ${moddedNote(i.modded)}
    <div class="iteminfo" id="gearInfo" data-kind="${esc(i.kind)}"></div>
    ${i.pattern ? `<h2>${T('Pattern')}</h2><div class="dim">${esc(Object.values(i.pattern).join(' · '))}</div>` : ''}
    ${Object.entries(ADDON).filter(([, a]) => (i[a.list] || []).length).map(([what, a]) => `<h2>${T(a.title)}</h2><div class="chips">${i[a.list].map((x, n) => `<span class="chip" data-gaddon="${what}" data-n="${n}">${ico('item:' + x.kind)}${esc(x.name)}</span>`).join('')}</div>`).join('')}
    ${i.damage ? `<div class="note">${T('Damaged: %s Armour lost until it is repaired.', i.damage)}</div>` : ''}
    <p class="dim mnote">${T('This tab only shows the equipment. To change a piece, send it to the party chest and edit it in the Resources tab.')}</p>`;
  fillIcons(card);
  itemInfoInto($('#gearInfo'), i.kind, i.pattern ? {level: i.pattern.level, quality: i.pattern.quality, src: i.pattern.itemSrc, layers: i.layers}
    : {level: i.level, quality: i.quality, layers: i.layers});
  $$('#gearCard [data-gaddon]').forEach(c => c.onclick = async () => {
    const x = i[ADDON[c.dataset.gaddon].list][+c.dataset.n], r = (await addonRows(c.dataset.gaddon)).find(y => y.id === x.kind);
    infoCard(x.name, 'item:' + x.kind, r ? r.desc : '', r ? refsHtml(r.refs) : '');
  });
  $('#btnToChest').onclick = () => doEdit('gear_to_chest', [u.uid, g.field]);
}
function askLocked(s, fn) {
  modal(T('Specialisation not unlocked'), `<p>${T('Add the skill %s all the same?', '<b>' + esc(s.name) + '</b>')}</p>${lockedNote(s.spec || '')}`,
    [{label: T('Cancel')}, {label: T('Add all the same'), cls: 'primary', fn: () => { closeModal(); fn(); return true; }}]);
}
// Respec by the game's rules (core/spec.py): free here, confirmed because it takes several things away at once
function askRespec(u) {
  const r = u.respec, list = a => esc(a.join(', '));
  modal(T('Respec'), `<p>${T('%s goes back to the start of its skill tree, as with a respec in the game. Its level-up choices are made again in the game.', '<b>' + esc(u.name || u.class_name) + '</b>')}</p><ul>
      ${r.class ? `<li>${T('The specialisation goes too: the class becomes %s again.', '<b>' + esc(r.class) + '</b>')}</li>` : ''}
      ${r.lost.length ? `<li>${T('Skills forgotten: %s.', list(r.lost))}</li>` : ''}
      ${r.stay.length ? `<li>${T('Skills that stay: %s.', list(r.stay))}</li>` : ''}
      ${r.gear.length ? `<li>${T('These go to the party chest: %s.', list(r.gear))}</li>` : ''}
      <li>${T('Level and attributes stay as they are.')}</li></ul>`,
    [{label: T('Cancel')}, {label: T('Respec'), cls: 'primary', fn: () => { closeModal(); doEdit('respec', [u.uid]); return true; }}]);
}
function askSpec(u, cls) {
  const s = u.specs[cls], list = a => esc(a.join(', '));
  modal(T('Change specialisation'), `<p>${T('%s changes from %s to %s.', '<b>' + esc(u.name || u.class_name) + '</b>', esc(u.class_name), '<b>' + esc(s.name) + '</b>')}</p><ul>
      <li>${T('The first skill of a specialisation comes with it: this unit gets the one of %s and loses the one of its present specialisation, if it has one.', esc(s.name))}</li>
      ${s.drops.length ? '' : `<li>${T('Its learnt skills stay.')}</li>`}
      ${s.drops.length ? `<li>${T('This class cannot have these skills, so they are removed: %s.', list(s.drops))}</li>` : ''}
      ${s.gear.length ? `<li>${T('This class cannot wear these, so they go to the party chest: %s.', list(s.gear))}</li>` : ''}
      ${s.early ? `<li>${T('The unit is below the level of this choice: the game will still ask for a specialisation when it gets there.')}</li>` : ''}</ul>
    ${s.locked ? lockedNote(s.name) : ''}`,
    [{label: T('Cancel')}, {label: s.locked ? T('Change all the same') : T('Change'), cls: 'primary', fn: () => { closeModal(); doEdit('set_spec', [u.uid, cls]); return true; }}]);
}

// a prisoner: class and skills stay closed until it is recruited, as in the game
function drawPrisonerClass(u) {
  $('#sub-class').innerHTML = `<h2>${T('Class')}</h2><div class="row">${ico('class:' + u.kind)}<b>${esc(u.class_name)}</b></div>
    <div class="note">${T('A prisoner has no class or skills to edit. Recruit it to open this tab.')}</div>
    <div class="row" style="margin-top:12px"><button id="btnRecruitPr" class="primary">${T('Recruit and join the troop')}</button></div>`;
  fillIcons($('#sub-class'));
  $('#btnRecruitPr').onclick = () => modal(T('Recruit and join the troop'),
    `<p>${T('%s stops being a prisoner and joins the troop, as when the game recruits a prisoner:', esc(u.name))}</p><ul>
      <li>${T('%s go to the party inventory.', esc(u.chains_name || 'Chains'))}</li>
      ${u.flags & 8192 ? `<li>${T('Gets the trait %s.', esc(u.freed_name || 'Freed'))}</li>` : ''}
      <li>${T('%s goes back to 0 and its history is cleared.', esc(u.trust_label || 'Trust'))}</li>
      <li>${T('Keeps its class and its prisoner skill tree.')}</li></ul>
    <p class="dim">${T('The editor charges no Influence.')}</p>`,
    [{label: T('Cancel')}, {label: T('Recruit'), cls: 'primary', fn: () => { closeModal(); doEdit('recruit_prisoner', [u.uid]); return true; }}]);
}

// ---------- Horseman tab: the skills the game gives for quests (core/horseman.py)
function drawHorseman() {
  const u = S.sheet, h = u.horseman, el = $('#sub-horseman');
  if (!h) { el.innerHTML = ''; return; }
  const all = h.rows.flatMap(r => r.skills);
  const states = [N('Locked'), N('Unlocked'), N('Upgraded')];
  const quest = (s, n) => s.quests[n] ? `<div class="hq${s.state > n ? ' done' : ''}"><span class="dim">${esc(n ? h.texts.upgrade : h.texts.unlock)}:</span> ${esc(s.quests[n].text)} <span class="dim">(${s.quests[n].count}×)</span></div>` : '';
  const cell = (r, s) => `<div class="hskill${s.state ? ' got' : ''}${s.active ? ' use' : ''}">
      <div class="hshead" data-hskill="${esc(s.id)}">${ico(s.icon)}<div><b>${esc(s.name)}</b>${s.class_name ? `<span class="dim">${esc(s.class_name)}${s.dlc ? ' · DLC' : ''}</span>` : s.dlc ? '<span class="dim">DLC</span>' : ''}</div></div>
      <div class="seg hseg">${states.slice(0, s.levels + 1).map((t, n) => `<button class="${s.state === n ? 'on' : ''}" data-hs="${esc(s.id)}" data-v="${n}" ${n && !r.open && !s.state ? 'disabled' : ''}>${T(t)}</button>`).join('')}</div>
      ${quest(s, 0)}${quest(s, 1)}
      ${s.running ? `<div class="gold hq">${T('Objective in progress')}</div>` : ''}
      ${s.state ? s.active ? `<div class="gold hq">${T('In use')}</div>` : `<button class="small" data-huse="${esc(s.id)}">${T('Use this one')}</button>` : ''}</div>`;
  el.innerHTML = `<h2>${T('Horseman class')}</h2><div class="row">${ico(h.icon, '', 'H')}<b>${esc(h.class_name)}</b>
      <span class="dim">${h.mount ? T('Mount: <b>%s</b>', esc(h.mount)) : T('No mount: choose the horse in the game.')}</span>${h.lance ? `<span class="dim">${T('Lance: <b>%s</b>', esc(h.lance))}</span>` : ''}
      <button id="btnUnhorse" class="danger small" style="margin-left:auto">${T('Remove the Horseman class…')}</button></div>
    <p class="dim mnote">${T('A second class on top of the base class (%s). In the game each skill comes from an objective, not from level-ups. The unit uses one skill of each row.', esc(u.class_name))}
      ${T('Unlocking a skill here closes its objective, if it is the one in progress. The game counters and achievements stay as they are.')}${all.some(s => s.dlc) ? ' ' + T('Skills marked DLC belong to classes that the game offers only to those who own that DLC.') : ''}</p>
    ${h.rows.map((r, n) => `<h2>${T('Row %s', n + 1)}${r.open ? '' : ` <span class="dim hclosed">${T('unlock a skill of the row before first')}</span>`}</h2><div class="hrow">${r.skills.map(s => cell(r, s)).join('')}</div>`).join('')}`;
  fillIcons(el);
  $$('#sub-horseman [data-hskill]').forEach(x => x.onclick = () => {
    const s = all.find(y => y.id === x.dataset.hskill);
    infoCard(s.name, s.icon, s.desc, moddedNote(s.modded, 'skill'));
  });
  $$('#sub-horseman [data-hs]').forEach(b => b.onclick = () => {
    if (!b.classList.contains('on')) doEdit('horse_skill', [u.uid, b.dataset.hs, +b.dataset.v]);
  });
  $$('#sub-horseman [data-huse]').forEach(b => b.onclick = () => doEdit('horse_active', [u.uid, b.dataset.huse]));
  $('#btnUnhorse').onclick = () => modal(T('Remove the Horseman class'), `<p>${T('%s goes back to the base class only (%s).', esc(u.name), esc(u.class_name))}</p>
    <ul>${h.lance ? `<li>${T('The lance (%s) goes to the party chest.', esc(h.lance))}</li>` : ''}${h.mount ? `<li>${T('%s stays in the troop, without a rider.', esc(h.mount))}</li>` : ''}
    <li>${T('The unlocked Horseman skills and the objective in progress are lost.')}</li>${u.rank_horseman ? `<li>${T('The rank %s goes too: only a Horseman can hold it.', esc(u.rank_name))}</li>` : ''}</ul>`,
    [{label: T('Cancel')}, {label: T('Remove'), cls: 'danger', fn: () => { doEdit('remove_horseman', [u.uid]); }}]);
}

// ---------- Werewolf tab: the werewolf form and its skills (mutations)
function drawWerewolf() {
  const u = S.sheet, w = u.werewolf_tab, el = $('#sub-werewolf');
  if (!w) { el.innerHTML = ''; return; }
  const chip = s => `<span class="chip" data-wskill="${esc(s.id)}">${ico(s.icon)}${esc(s.name)}</span>`;
  const all = [...w.innate, ...w.skills, ...w.offer];
  el.innerHTML = `<h2>${T('Werewolf form')}</h2><div class="row">${ico(w.icon)}<select id="selWForm">${w.forms.map(f => `<option value="${esc(f.id)}" ${f.id === w.kind ? 'selected' : ''}>${esc(f.name)}</option>`).join('')}</select></div>
    <p class="dim" style="font-size:12px">${T('The werewolf form is a second class on top of the human class (%s). The game switches to it while the unit is transformed, and only then uses the skills below.', esc(u.class_name))}
      ${T('The game draws the form when the unit becomes a werewolf and keeps it in a hidden status; changing it here changes that status.')}
      ${w.made ? '' : T('The save has no werewolf form yet: the game makes it the first time the unit transforms.')}</p>
    <h2>${T('Form skills')}</h2><div class="chips">${w.innate.map(chip).join('')}</div>
    <p class="dim" style="font-size:12px">${T('The form gives these by itself.')}</p>
    <h2>${T('Mutations')}</h2><div class="skills">${w.skills.map(s => `<div class="skill" data-wskill="${esc(s.id)}">
      ${ico(s.icon)}<button class="x" data-rmwskill="${esc(s.id)}" title="${esc(T('Remove this skill'))}" aria-label="${esc(T('Remove this skill'))}">${XICON}</button>
      <div class="lbl">${esc(s.name)}</div></div>`).join('')}
      ${w.offer.length ? `<div class="skill" id="btnAddWSkill"><span class="noimg" style="display:inline-flex;align-items:center;justify-content:center;font-size:26px;width:56px;height:56px;border:1px dashed var(--line);border-radius:8px">+</span><div class="lbl">${T('Add mutation')}</div></div>` : ''}</div>
    <p class="dim" style="font-size:12px">${T('In the game a werewolf learns these with mutation injections. Each one only once.')}</p>
    <h2>${T('Cure')}</h2><button id="btnCure" class="danger">${T('Cure lycanthropy…')}</button>`;
  $('#btnCure').onclick = () => { const name = id => esc((u.lycan_traits || {})[id] || id); modal(T('Cure %s of lycanthropy', u.name), `<p>${T('As the cure of the game does, the unit goes back to human form and loses:')}</p>
    <ul><li>${T('the trait <b>%s</b>, and <b>%s</b> if it has it', name('Werewolf'), name('WerewolfEasyTransform'))}</li><li>${w.skills.length ? T('its mutations: %s', w.skills.map(s => esc(s.name)).join(', ')) : T('its mutations (it has none)')}</li></ul>
    <p class="dim">${T('The trait %s stays, as in the game. You can take it off in the Traits tab.', name('Carnivorous'))}</p>`,
    [{label: T('Cancel')}, {label: T('Cure'), cls: 'primary', fn: () => { doEdit('cure_werewolf', [u.uid]); }}]); };
  fillIcons(el);
  const ids = w.skills.map(s => s.id);
  $$('#sub-werewolf [data-rmwskill]').forEach(b => b.onclick = e => { e.stopPropagation(); doEdit('set_ww_skills', [u.uid, ids.filter(x => x !== b.dataset.rmwskill)]); });
  $$('#sub-werewolf [data-wskill]').forEach(x => x.onclick = () => {
    const s = all.find(y => y.id === x.dataset.wskill), mine = ids.includes(s.id);
    infoCard(s.name, s.icon, s.desc, `${refsHtml(s.refs)}${s.item ? `<p class="dim">${T('Mutation: %s', esc(s.item))}</p>` : ''}${moddedNote(s.modded, 'skill')}`,
      mine ? [{label: T('Remove'), cls: 'danger', fn: () => doEdit('set_ww_skills', [u.uid, ids.filter(z => z !== s.id)])}, {label: T('Close')}] : undefined);
  });
  $('#selWForm').onchange = e => doEdit('set_ww_form', [u.uid, e.target.value]);
  const add = $('#btnAddWSkill');
  if (add) add.onclick = () => picker(T('Add a mutation'), w.offer.map(s => Object.assign({}, s, {extra: s.item ? `<span class="dim">${esc(s.item)}</span>` : ''})),
    s => doEdit('set_ww_skills', [u.uid, [...ids, s.id]]), {kind: 'skill',
      detail: s => `${ico(s.icon)} <b>${esc(s.name)}</b>${s.item ? ` <span class="dim">${esc(s.item)}</span>` : ''}
        <div class="desc">${esc(s.desc) || `<span class="dim">${T('No description.')}</span>`}</div>${refsHtml(s.refs)}${moddedNote(s.modded, 'skill')}`});
}

// ---------- Inventory
const CATS = ['All', 'Weapons', 'Armour', 'Helmets', N('Accessories'), 'Consumables', 'Resources', 'Misc']; // N(): shown with T()
// the item window has finer ones, in this order (core/gamedata.py item_group)
const GROUPS = ['Weapons', 'Armour', 'Helmets', 'Accessories', N('Animal Gear'), N('Food and Drink'), 'Consumables', 'Resources', N('Camp'), N('Tavern'),
  N('Ship'), N('Maps and Books'), 'Misc'];
N('All'); N('Weapons'); N('Armour'); N('Helmets'); N('Consumables'); N('Resources'); N('Misc');
const rarName = r => (S.texts && S.texts.rarity[r]) || ['Common', 'Unusual', 'Rare', 'Legendary'][r] || '';
async function loadInv() {
  if (!S.state) return;
  const r = await api('inventory');
  S.inv = r ? r.items : [];
  S.money = r ? r.money : null; S.morale = r ? r.morale : null; S.moneyNames = r ? r.money_names : null; S.wanted = r ? r.wanted : null;
  S.invWidth = r ? r.width : 6; S.invSorts = r ? r.sorts : [];
  if (S.invSel != null && !S.inv.some(i => i.uid === S.invSel)) S.invSel = null;
  drawInv();
  await loadBanner();
}

// ---------- camp banner icon (core/banner.py)
async function loadBanner() {
  S.banner = S.state ? await api('banner') : null;
  drawBanner();
}
function drawBanner() {
  const b = S.banner, el = $('#invBanner');
  if (!b) { el.innerHTML = ''; return; }
  if (b.current == null) { el.innerHTML = `<span class="dim">${T('This save has no camp banner.')}</span>`; return; }
  const cur = b.icons.find(i => i.n === b.current);
  el.innerHTML = `<span>${T('Banner icon')}</span><span class="bicon">${cur ? `<img src="${cur.thumb}" alt="">` : ''}</span>
    <span class="dim">${b.current === 0 ? T('None') : esc(cur ? cur.name : T('Icon %s', b.current))}</span>
    <button id="btnBannerPick">${T('Change banner icon')}</button>
    <button id="btnBannerAdd">${T('Add custom banner icon')}</button>${moddedNote(cur && cur.modded, 'banner')}`;
  $('#btnBannerPick').onclick = bannerPicker;
  $('#btnBannerAdd').onclick = bannerAdd;
}
function bannerPicker() {
  const b = S.banner;
  const cell = i => `<span class="bcell${i.n === b.current ? ' on' : ''}" data-n="${i.n}" title="${esc(i.name)}">${i.n ? `<img src="${i.thumb}" alt=""><span class="n">${i.n}</span>` : T('None')}</span>`;
  const shown = b.icons.filter(i => !i.custom && !i.hidden && !i.modded), hidden = b.icons.filter(i => !i.custom && i.hidden && !i.modded);
  const mod = b.icons.filter(i => i.modded);
  const custom = b.icons.filter(i => i.custom && i.usable !== false);
  modal(T('Banner icon'), `
    <p class="dim" style="font-size:12px">${T("The icon on your camp's banner. The game's Banner window offers only its first %s icons; the others still show on the banner. If you open the Banner window later it shows no icon selected, and picking one there replaces this one.", b.cells)}</p>
    ${b.lacking.length ? `<p class="dim" style="font-size:12px">${T("Icons %s to %s: the game has no pictures of them for the fief and for some sails, and the Throne Room would stay on a black screen. When you save, the editor adds the missing ones to a file of its own in the game folder (%s).", b.lacking[0], b.lacking[b.lacking.length - 1], esc(b.pak))}</p>` : ''}
    <h3>${T('Offered by the Banner window')}</h3><div class="bgrid">${cell({n: 0, name: T('None')})}${shown.map(cell).join('')}</div>
    ${hidden.length ? `<h3>${T('In the game but not offered')}</h3><div class="bgrid">${hidden.map(cell).join('')}</div>` : ''}
    ${mod.length ? `<h3>${T('Added by a mod (%s)', esc([...new Set(mod.map(i => i.modded))].join(', ')))}</h3>${moddedNote(true, 'banner')}<div class="bgrid">${mod.map(cell).join('')}</div>` : ''}
    ${custom.length ? `<h3>${T('Custom (%s)', esc(b.pak))}</h3><div class="bgrid">${custom.map(cell).join('')}</div>` : ''}`,
    [{label: T('Close')}], true);
  $$('#mBody .bcell').forEach(c => c.onclick = async () => { closeModal(); await doEdit('set_banner_logo', [+c.dataset.n]); });
}
async function bannerAdd() {
  const r = await api('pick_image');
  if (!r || !r.path) return;
  const path = r.path;
  let mode = 'centre';
  modal(T('Add custom banner icon'), `
    <div class="bprev"><div id="bPrev" class="dim">${T('Reading the picture…')}</div>
    <div style="flex:1">
      <p><label>${T('Name')} <input id="bName" maxlength="40" placeholder="${esc(T('Custom icon'))}"></label></p>
      <p><label><input type="radio" name="bMode" value="centre" checked> ${T("In the middle, like the game's icons")}</label><br>
         <label><input type="radio" name="bMode" value="face"> ${T('Over the whole banner face (for designs made for its quarters)')}</label></p>
      <p class="dim" style="font-size:12px">${T('Format: PNG, JPG or WebP, at least 64 px, a light symbol on a dark or transparent background (a dark symbol on a light background is inverted). The game paints the symbol in the icon colour chosen in its Banner window; only its shape counts.')}</p>
      <div class="pakinfo">
        <p><b>⚠️</b> ${S.banner.pak_ours ? T("The icon is kept in a file of its own in the game folder, <b>%s</b>: it holds only icon pictures and changes none of the game's files, but it can clash with mods that use the same kind of file. Close the game before clicking Add.", esc(S.banner.pak)) : T("The icon is kept in a file of its own in the game folder, <b>%s</b> (new): it holds only icon pictures and changes none of the game's files, but it can clash with mods that use the same kind of file. Close the game before clicking Add.", esc(S.banner.pak))}
          <button class="small showinfo" id="bMore" aria-expanded="false">${T('Learn more')}</button></p>
        <div id="bMoreText" hidden>
          <p><b>${T('What the file is')}</b></p>
          <p>${T("Wartales reads its data from <b>.pak</b> files in its folder. The game's own are res.pak, assets.pak, content.pak and map.pak. A custom icon is a new picture, and the game only finds new pictures inside a .pak, so the editor makes a small one of its own. It contains the icon pictures and a short list of them (chareditor/banner_icons.json), nothing else. The game's own files are not touched.")}</p>
          <p>${T("The banner in the save does not hold the picture, only the icon's number (76, 77…). The picture itself lives in that .pak.")}</p>
          <p><b>${T('Why it is called res1.pak, res2.pak…')}</b></p>
          <p>${T('Besides its own files, the game reads extra files named <b>res1.pak</b>, <b>res2.pak</b>, <b>res3.pak</b>… one after the other, and <b>stops at the first number that is missing</b>: if there is no res2.pak, it never looks for res3.pak. A file with any other name, or a number after a gap (say res9.pak), is not read at all. Mods for Wartales are installed the same way, so the editor takes the first free number right after them:')}</p>
          <ul>
            <li>${T('No mod installed: the editor makes <b>res1.pak</b>.')}</li>
            <li>${T('One mod installed as res1.pak: the editor makes <b>res2.pak</b>.')}</li>
            <li>${T('Two mods (res1.pak and res2.pak): the editor makes <b>res3.pak</b>, and so on.')}</li>
            <li>${T('Once the editor has its file, every later icon goes into that same file.')}</li>
            <li>${T('The editor marks its file so it can recognise it, and it never writes over a file that belongs to a mod.')}</li>
          </ul>
          <p><b>${T('Is the game "modded" now?')}</b></p>
          <p>${T("Not in the way the game checks. At start Wartales checks its data file (data.cdb) and, if a mod has changed it, warns that some game files were not installed properly. The editor's file holds no data.cdb, so on its own it does not bring that warning. If you do see it, it comes from a mod that changes the game's data.")}</p>
          <p><b>${T('When it can go wrong')}</b></p>
          <ul>
            <li>${T("<b>Installing a mod later.</b> If the mod comes as a file with the same name as the editor's (often res1.pak), copying it in replaces the editor's file and your icons are gone.")}</li>
            <li>${T("<b>Removing a mod later.</b> If you remove a mod whose number comes before the editor's file (for example res1.pak while the icons are in res2.pak), the game stops at the gap and no longer reads the editor's file.")}</li>
            <li>${T('<b>Deleting the file.</b> The game then cannot find the picture.')}</li>
          </ul>
          <p>${T("In those cases the saves that use a custom icon can no longer show their banner. To be safe, before you change your mods choose one of the game's own icons with <b>Change banner icon</b> and save; you can put your icon back afterwards.")}</p>
          <p><b>${T('Good to know')}</b></p>
          <ul>
            <li>${T('The file is written as soon as you click Add, so close the game first. The banner of this save changes only when you click Save.')}</li>
            <li>${T("Verifying the game files in Steam checks the game's own files; extra files like this one are normally left alone.")}</li>
            <li>${T('Keep a copy of the file if you care about your icons: it is all that is needed to bring them back.')}</li>
          </ul>
        </div>
      </div>
    </div></div>`,
    [{label: T('Add'), cls: 'primary', fn: async () => {
        const res = await api('add_banner_icon', path, mode, $('#bName').value);
        if (!res) return true;
        await afterEdit(res);
        toast(T('Icon %s added to %s and put on the banner.', res.icon, res.pak));
        return false;
      }}, {label: T('Cancel')}]);
  const show = async () => {
    const p = await api('banner_icon_preview', path, mode);
    $('#bPrev').innerHTML = p ? `<img class="face" src="${p.preview}" alt="">` : `<span class="dim">${T('Cannot use this picture.')}</span>`;
  };
  $$('#mBody input[name=bMode]').forEach(x => x.onchange = () => { mode = x.value; show(); });
  $('#bMore').onclick = () => {
    const t = $('#bMoreText'), open = t.hidden;
    t.hidden = !open;
    $('#bMore').textContent = open ? T('Show less') : T('Learn more');
    $('#bMore').setAttribute('aria-expanded', open);
  };
  await show();
}
function drawMoney() {
  const m = S.money;
  $('#invMoney').innerHTML = m ? ['Gold', 'Influence'].map(k => `<span class="money">${ico('item:' + k)}${esc((S.moneyNames || {})[k] || k)}
    <input id="inMoney${k}" type="number" min="0" max="9999999" value="${m[k]}" style="width:100px"><button class="small" data-money="${k}">${T('Set')}</button></span>`).join('') : '';
  // Happiness as the game shows it; its lowest value depends on the campfire (core/invops.py morale)
  const mo = S.morale, tip = {Happiness: v => T('The Happiness the game shows: from %s to %s with your campfire.', v.min, v.max),
    ActionPoint: v => T('The Valour Points you have now. The maximum of your troop is %s: camp, Happiness, food, Paths and traits raise it.', v.max)};
  if (mo) $('#invMoney').innerHTML += ['Happiness', 'ActionPoint'].map(k => `<span class="money" title="${esc(tip[k](mo[k]))}">${ico('item:' + k)}${esc((S.moneyNames || {})[k] || k)}
    <input id="inMorale${k}" type="number" min="${mo[k].min}" max="${mo[k].max}" value="${mo[k].value}" style="width:100px"><button class="small" data-morale="${k}">${T('Set')}</button></span>`).join('');
  fillIcons($('#invMoney'));
  $$('#invMoney [data-money]').forEach(b => b.onclick = () => doEdit('set_money', [b.dataset.money, +$('#inMoney' + b.dataset.money).value]));
  $$('#invMoney [data-morale]').forEach(b => b.onclick = () => {
    const k = b.dataset.morale, v = $('#inMorale' + k).value.trim(), {min, max} = mo[k];
    if (v === '' || !(+v >= min && +v <= max)) return toast(T('Type a value from %s to %s.', min, max), true);
    return doEdit('set_morale', [k, +v]);
  });
}
// Wanted (user 2026-12-27): hours counted, Wanted Level and the two ways back; the rules are in core/wanted.py
function drawWanted() {
  const w = S.wanted, el = $('#invWanted');
  el.classList.toggle('hidden', !w);
  if (!w) { el.innerHTML = ''; return; }
  const pips = Array.from({length: w.levels}, (_, i) => `<i class="${i < w.level ? 'on' : ''}"></i>`).join('');
  el.innerHTML = `<div class="whead">${ico('item:StartWanted')}<b>${T('Wanted')}</b><span class="${w.active ? 'yes' : 'dim'}">${w.active ? T('The Guard is after you') : T('Not wanted')}</span></div>
    <div class="wrow"><span>${T('Wanted Level')}</span><span class="pips">${pips}</span><b>${w.level} / ${w.levels}</b></div>
    <div class="wrow" title="${esc(T('At 100 the Guard starts looking for you, and every 100 more raises the Wanted Level. The hunt ends below 50.'))}"><span>${T('Suspicion')}</span><b>${w.suspicion} / ${w.max}</b></div>
    <div class="wrow" title="${esc(T('While this is 0, the game asks you to confirm a theft that would make you wanted.'))}"><span>${T('Hours spent being Wanted')}</span><b>${w.hours}</b></div>
    <div class="wbtns"><button id="btnWantedClear"${w.clean ? ' disabled' : ''} title="${esc(T('Suspicion, Wanted Level and fines go to 0, as when you pay the Guard. The hours stay.'))}">${T('Clear Wanted')}</button><button
      id="btnWantedReset"${w.clean && !w.hours ? ' disabled' : ''} title="${esc(T('Clears everything and the hours too, so the game warns you again before the theft that makes you wanted.'))}">${T('Reset Wanted')}</button></div>
    <div class="note">${T('This affects other events in the game: Guard patrols, fines, danger while you rest, and quests and dialogues that depend on being Wanted.')}</div>`;
  fillIcons(el);
  $('#btnWantedClear').onclick = () => doEdit('wanted_clear', []);
  $('#btnWantedReset').onclick = () => doEdit('wanted_reset', []);
}
function drawInv() {
  drawMoney();
  drawWanted();
  const cnt = c => c === 'All' ? S.inv.length : S.inv.filter(i => i.category === c).length;
  $('#invFilters').innerHTML = CATS.map(c => `<button class="${c === S.invFilter ? 'on' : ''}" data-c="${c}" title="${esc(T(c))} (${cnt(c)})">${T(c)}<span class="cnt">${cnt(c)}</span></button>`).join('');
  { const b = $('#invFilters'); b.classList.remove('tight'); b.classList.toggle('tight', b.scrollWidth > b.clientWidth); } // no room: the counts stay in the tooltips
  $$('#invFilters button').forEach(b => b.onclick = () => { S.invFilter = b.dataset.c; drawInv(); });
  // the chest as the game keeps it: the content list is the grid row by row, W wide (core/invops.py _covered / _put);
  // an item sits at its own index and covers the cells to its right / below. A filter dims the other items instead of
  // moving them, so every item keeps its place.
  const W = S.invWidth || 6, used = new Set();
  for (const i of S.inv) for (let dy = 0; dy < i.h; dy++) for (let dx = 0; dx < i.w; dx++) used.add(i.index + dy * W + dx);
  let free = 0; while (used.has(free)) free++; // where Add items puts a one-cell item
  const last = Math.max(free, ...used);
  const rows = Math.max(Math.floor(last / W) + 2, 8), pos = (n, w = 1, h = 1) => `grid-column:${n % W + 1} / span ${w};grid-row:${Math.floor(n / W) + 1} / span ${h}`;
  const tiles = S.inv.map(i => `<div class="tile b${i.rarity}${i.stolen ? ' stolen' : ''}${i.damage ? ' damaged' : ''}${i.uid === S.invSel ? ' on' : ''}${S.invFilter === 'All' || i.category === S.invFilter ? '' : ' off'}" data-uid="${i.uid}" title="${esc(i.name)}${i.stolen ? ' · ' + esc(T('Stolen')) : ''}${i.damage ? ' · ' + esc(T('Damaged')) : ''}"
    style="${pos(i.index, i.w, i.h)}">${ico('item:' + i.kind)}${i.count > 1 ? `<span class="q">${i.count}</span>` : ''}
    ${i.quality ? `<span class="st">${'★'.repeat(i.quality)}</span>` : ''}${moddedMark(i.modded)}${i.stolen ? `<span class="thief" title="${esc(T('Stolen'))}">!</span>` : ''}</div>`);
  const slots = [];
  for (let n = 0; n < rows * W; n++) if (!used.has(n))
    slots.push(n === free ? `<div class="slot add" id="invAddSlot" style="${pos(n)}" title="${esc(T('Add items'))}">+</div>` : `<div class="slot" style="${pos(n)}"></div>`);
  $('#invGrid').innerHTML = slots.join('') + tiles.join('');
  $('#invInfo').textContent = T('%s stacks', S.inv.length);
  $$('#invGrid .tile').forEach(t => {
    t.onclick = () => { if (!S.dragged) { S.invSel = +t.dataset.uid; drawInv(); } };
    t.onpointerdown = e => dragItem(e, t);
  });
  $('#invSort').disabled = !S.inv.length;
  $('#invAddSlot').onclick = () => $('#btnAddItems').click();
  fillIcons($('#invGrid'));
  drawItemCard();
}
// drag an item to another place of the chest (core/invops.py move): a frame shows the cells it will take
function dragItem(e, tile) {
  if (e.button !== 0 || e.pointerType === 'touch') return;
  const grid = $('#invGrid'), box = $('#invScroll'), i = S.inv.find(x => x.uid === +tile.dataset.uid), W = S.invWidth || 6;
  if (!i) return;
  const x0 = e.clientX, y0 = e.clientY, r0 = tile.getBoundingClientRect();
  let on = false, x = x0, y = y0, to = i.index, ghost = null, drop = null, timer = 0;
  S.dragged = false;
  const cell = () => {   // the size of a cell and the gap between two, from the drawn grid
    const c = getComputedStyle(grid), w = parseFloat(c.gridTemplateColumns), h = parseFloat(c.gridTemplateRows);
    return [w + (parseFloat(c.columnGap) || 0), h + (parseFloat(c.rowGap) || 0), parseFloat(c.paddingLeft) || 0, parseFloat(c.paddingTop) || 0];
  };
  const mark = () => {
    ghost.style.left = x - (x0 - r0.left) + 'px'; ghost.style.top = y - (y0 - r0.top) + 'px';
    const g = grid.getBoundingClientRect(), [cw, ch, pl, pt] = cell();
    const col = Math.round((x - (x0 - r0.left) - g.left - pl) / cw), row = Math.round((y - (y0 - r0.top) - g.top - pt) / ch);
    const rows = getComputedStyle(grid).gridTemplateRows.split(' ').length;
    const inside = x >= g.left - 8 && x <= g.right + 8;
    to = inside ? Math.max(0, Math.min(rows - i.h, row)) * W + Math.max(0, Math.min(W - i.w, col)) : i.index;
    drop.style.gridColumn = `${to % W + 1} / span ${i.w}`; drop.style.gridRow = `${Math.floor(to / W) + 1} / span ${i.h}`;
  };
  const move = ev => {
    x = ev.clientX; y = ev.clientY;
    if (!on) {
      if (Math.abs(x - x0) + Math.abs(y - y0) < 6) return;
      on = S.dragged = true;
      tile.setPointerCapture(e.pointerId);
      ghost = tile.cloneNode(true); ghost.className += ' dragghost'; ghost.removeAttribute('style');
      ghost.style.width = r0.width + 'px'; ghost.style.height = r0.height + 'px';
      document.body.appendChild(ghost);
      drop = document.createElement('div'); drop.className = 'dropcell'; grid.appendChild(drop);
      tile.classList.add('dragging');
      timer = setInterval(() => {
        const r = box.getBoundingClientRect(), d = y < r.top + 30 ? -10 : y > r.bottom - 30 ? 10 : 0;
        if (d) { box.scrollTop += d; mark(); }
      }, 30);
    }
    mark();
  };
  const end = async ev => {
    window.removeEventListener('pointermove', move);
    window.removeEventListener('pointerup', end); window.removeEventListener('pointercancel', end);
    clearInterval(timer);
    if (!on) return;
    ghost.remove(); drop.remove(); tile.classList.remove('dragging');
    setTimeout(() => { S.dragged = false; });
    if (ev.type !== 'pointercancel' && to !== i.index) await doEdit('inv_move', [i.index, to]);
  };
  window.addEventListener('pointermove', move);
  window.addEventListener('pointerup', end); window.addEventListener('pointercancel', end);
}
$('#invSort').onclick = () => {
  const hint = {type: T('Items of the same type together.'), prix: T('The most valuable first. The local market and the bonuses of the troop are not counted.'),
    poids: T('The heaviest stacks first.'), raret: T('The rarest first.')};
  modal(T('Sort'), `<p>${T('Puts the whole party chest in order, as the same button does in the game.')}</p>
    <div class="lyforms">${S.invSorts.map((s, n) => `<label><input type="radio" name="invSort" value="${esc(s.id)}" ${n ? '' : 'checked'}> <span><b>${esc(s.name)}</b><br><span class="dim">${esc(hint[s.id])}</span></span></label>`).join('')}</div>`,
    [{label: T('Cancel')}, {label: T('Sort'), cls: 'primary', fn: () => { doEdit('inv_sort', [$('#mBody input[name=invSort]:checked').value]); }}]);
};
function drawItemCard() {
  const i = S.inv.find(x => x.uid === S.invSel);
  if (!i) { $('#invRight').innerHTML = `<div class="empty">${T('Pick an item.')}</div>`; return; }
  const gear = 'quality' in i, made = i.cls === 'st.item.Pattern' || i.cls === 'st.item.Seal', infoKind = i.src || i.kind;
  $('#invRight').innerHTML = `<div class="row">${ico('item:' + i.kind)}<div><b>${esc(i.name)}</b><div class="r${i.rarity}">${esc(rarName(i.rarity))}</div>${i.stolen ? `<span class="stolenTag">${T('Stolen')}</span>` : ''}${i.damage ? `<span class="damagedTag">${T('Damaged')}</span>` : ''}${moddedTag(i.modded)}</div></div>
    <p class="dim">${esc(T(i.category))}${i.known ? '' : ' · ' + T('not in the game data')}</p>
    ${i.cls === 'st.item.Pattern' ? `<div class="note">${T('Gives the stats of <b>%s</b> to an item of the same type. Below: what %s does.', esc(i.src_name), esc(i.src_name))}</div>
      <div class="dim mnote">${T('A loose Pattern cannot hold armour layers or a Seal. Put them on the armour or helmet that carries it.')}</div>` : ''}
    ${i.cls === 'st.item.Seal' ? `<div class="note">${T('Gives the skill or passive of <b>%s</b> to any helmet. Below: what %s does.', esc(i.src_name), esc(i.src_name))}</div>` : ''}
    ${moddedNote(i.modded)}
    <div class="iteminfo" id="invItemInfo" data-kind="${esc(infoKind)}"></div>
    ${gear ? `<h2>${T('Quality')}</h2><div class="stars">${[1, 2, 3].map(n => `<span data-q="${n}" class="${n <= i.quality ? 'on' : ''}">★</span>`).join('')}
      <button class="small" data-q="0">${T('No stars')}</button></div>` : ''}
    ${'level' in i ? `<h2>${T('Level')}</h2>${stepper(i.level, 'ilevel')}` : ''}
    ${gear ? '<div id="invColours"></div>' : ''}
    ${i.pattern ? `<h2>${T('Pattern')}</h2><div class="dim">${esc(Object.values(i.pattern).join(' · '))}</div>` : ''}
    ${addonsHtml(i)}
    <h2>${T('Quantity')}</h2><div class="row"><input id="inQty" type="number" min="1" max="${i.stack ? 9999 : 50}" value="${i.count}" style="width:100px"><button id="btnQty">${T('Set')}</button></div>
    ${!i.stack && i.count > 1 ? `<div class="note">${T('%s identical copies in one stack, as the game keeps them. Every change here (quality, level, colour, replace, remove) applies to all of them.', i.count)}</div>` : ''}
    ${i.stolen ? `<div class="note">${T('Stolen: the Guard can recognise it, and selling or using it adds to your fine while you are wanted. Launder does what the Thief does at camp: the item stops being stolen.')}</div>` : ''}
    ${i.damage ? `<div class="note">${T('Damaged: %s Armour lost until it is repaired. Repair restores it in full, without using Raw Materials.', i.damage)}</div>` : ''}
    <h2>${T('Actions')}</h2><div class="row">${i.damage ? `<button id="btnRepair">${T('Repair')}</button>` : ''}${i.stolen ? `<button id="btnLaunder">${T('Launder')}</button>` : ''}${made ? '' : `<button id="btnRepl">${T('Replace with…')}</button>`}<button id="btnDup">${T('Duplicate')}</button><button id="btnRm" class="danger">${T('Remove')}</button></div>`;
  fillIcons($('#invRight'));
  // stats: a Pattern shows its source at its own level / stars; gear carrying a pattern shows the pattern's source
  itemInfoInto($('#invItemInfo'), infoKind, i.cls === 'st.item.Seal' ? {} : i.pattern
    ? {level: i.pattern.level, quality: i.pattern.quality, src: i.pattern.itemSrc, layers: i.layers}
    : {level: i.level, quality: i.quality, layers: i.layers});
  const idx = i.index;
  addonsWire(i);
  $$('#invRight [data-q]').forEach(s => s.onclick = () => doEdit('inv_quality', [idx, +s.dataset.q]));
  $$('#invRight [data-step]').forEach(b => b.onclick = () => doEdit('inv_level', () => {
    const now = S.inv.find(x => x.uid === i.uid) || i;
    return [now.index, Math.max(1, Math.min(16, now.level + +b.dataset.d))];
  }));
  const bq = $('#btnQty'); if (bq) bq.onclick = () => doEdit('inv_count', [idx, +$('#inQty').value]);
  $('#btnDup').onclick = () => doEdit('inv_duplicate', [idx]);
  if ($('#btnLaunder')) $('#btnLaunder').onclick = () => doEdit('inv_launder', [idx]);
  if ($('#btnRepair')) $('#btnRepair').onclick = () => doEdit('inv_repair', [idx]);
  $('#btnRm').onclick = () => { S.invSel = null; doEdit('inv_remove', [idx]); };
  if ($('#btnRepl')) $('#btnRepl').onclick = () => itemPicker(T('Replace %s', i.name), false, it => doEdit('inv_replace', [idx, it.id]), i.group);
  if (gear) drawItemColours(i);
}
// colour of a chest item: cloth tint (armours with HasColor) and dye variant (items with colorSwap), api.item_colours
const hex6 = v => '#' + (v & 0xFFFFFF).toString(16).padStart(6, '0');
// oils of a weapon and layers of an armour: chips with an x, and + Add while there is a free place (core/invops.py)
const ADDON = {
  layer: {list: 'layer_list', places: 'layer_places', title: N('Layers'), add: N('+ Add layer'), pick: N('Add a layer')},
  oil: {list: 'oil_list', places: 'oil_places', title: N('Oils'), add: N('+ Add oil'), pick: N('Add an oil')},
  seal: {list: 'seal_list', places: 'seal_places', title: N('Seal'), add: N('+ Add seal'), pick: N('Add a seal')},
};
function addonsHtml(i) {
  return Object.entries(ADDON).filter(([, a]) => i[a.list]).map(([what, a]) => {
    const l = i[a.list], top = i[a.places];
    return `<h2>${T(a.title)} <span class="dim">${T('%s of %s', l.length, Math.max(top, l.length))}</span></h2>
    <div class="chips">${l.map((x, n) => `<span class="chip" data-addon="${what}" data-n="${n}">${ico('item:' + x.kind)}${esc(x.name)}<span class="x" data-rmaddon="${what}" data-n="${n}" title="${esc(T('Remove'))}">×</span></span>`).join('')}
      ${l.length < top ? `<button class="small" data-addaddon="${what}">${T(a.add)}</button>` : ''}</div>
    ${what === 'layer' && l.length >= top && top < 3 ? `<p class="dim mnote">${T('An armour takes one layer for each star. Give it more stars to add more.')}</p>` : ''}
    ${what === 'seal' ? `<p class="dim mnote">${T('The Seal takes the place of the helmet\'s own skill or passive.')}</p>` : ''}
    ${what === 'oil' ? `<p class="dim mnote">${T('In the game the second oil comes with the path Mysteries and Wisdom. Here it works without it.')}</p>` : ''}`;
  }).join('');
}
async function addonRows(what) {
  const k = 'addon:' + what;
  if (!S.cat[k]) { const r = await api('add_ons', what); if (!r) return []; S.cat[k] = r.rows; }
  return S.cat[k];
}
const addonDetail = r => `${ico(r.icon)} <b class="r${r.rarity}">${esc(r.name)}</b>${moddedNote(r.modded)}<div class="desc">${esc(r.desc)}</div>${refsHtml(r.refs)}`;
function addonsWire(i) {
  const idx = i.index;
  $$('#invRight [data-addaddon]').forEach(b => b.onclick = async () => {
    const what = b.dataset.addaddon, a = ADDON[what], has = x => what === 'oil' && i.oil_list.some(o => o.kind === x.id);
    const all = await addonRows(what), own = what === 'seal' && all.find(r => r.id === i.kind);
    const rows = all.filter(r => !r.dup).map(r => own && own.skill === r.skill ? {...r, off: true, extra: `<span class="hasTag">${T('The helmet has it')}</span>`} : has(r) ? {...r, off: true, extra: `<span class="hasTag">${T('Already added')}</span>`}
      : r.level > i.layer_level ? {...r, off: true, extra: `<span class="hasTag">${T('Needs level %s', r.level)}</span>`} : r);
    picker(T(a.pick), rows, r => doEdit(`inv_${what}_add`, [idx, r.id]), {listH: '40vh', detail: addonDetail});
  });
  $$('#invRight [data-addon]').forEach(c => c.onclick = async () => {
    const x = i[ADDON[c.dataset.addon].list][+c.dataset.n], r = (await addonRows(c.dataset.addon)).find(y => y.id === x.kind);
    infoCard(x.name, 'item:' + x.kind, r ? r.desc : '', r ? refsHtml(r.refs) : '');
  });
  $$('#invRight [data-rmaddon]').forEach(c => c.onclick = e => {
    e.stopPropagation();
    const what = c.dataset.rmaddon, n = +c.dataset.n, x = i[ADDON[what].list][n];
    const off = keep => () => { doEdit(`inv_${what}_remove`, what === 'seal' ? [idx, keep] : [idx, what === 'oil' ? x.kind : n, keep]); };
    modal(T('Remove %s', x.name), `<p>${T('Take <b>%s</b> off <b>%s</b>. What should happen to it?', esc(x.name), esc(i.name))}</p>
      ${i.count > 1 ? `<div class="note">${T('This stack has %s copies: it comes off all of them, and all go to the same place.', i.count)}</div>` : ''}`,
      [{label: T('Cancel')}, {label: T('Destroy it'), cls: 'danger', fn: off(false)}, {label: T('Keep it in the inventory'), cls: 'primary', fn: off(true)}]);
  });
}
async function drawItemColours(i) {
  const el = $('#invColours');
  if (!el) return;
  const r = await api('item_colours', i.index);
  if (!r || !el.isConnected || S.invSel !== i.uid) return;
  const idx = i.index;
  let h = '';
  if (r.tint) {
    const t = r.tint;
    const sw = (part, cur) => t.palette.map(c => `<button class="swatch${c === cur ? ' on' : ''}" data-part="${part}" data-c="${c}"
      style="background:${hex6(c)}" title="${hex6(c)}" aria-label="${esc(T('Colour %s', hex6(c)))}"></button>`).join('') +
      ((own => `<label class="swatch custom${own ? ' on' : ''}" title="${esc(own ? T('Current colour %s — click for any colour', hex6(cur)) : T('Any colour'))}"
        ${own ? `style="background:${hex6(cur)}"` : ''}><input type="color" data-part="${part}" value="${hex6(cur ?? t.color)}"></label>`)(cur !== null && cur !== undefined && !t.palette.includes(cur)));
    h += `<h2>${T('Colour')}</h2>
      <div class="dim" style="font-size:12px">${T('Tint of the cloth parts. The first colours are the ones the game offers when a new game starts; any other colour works too.')}</div>
      <div class="swatches">${sw('top', t.color)}</div>
      <div class="dim" style="margin-top:6px">${T('Lower part (trousers, on models that have them)')}</div>
      <div class="swatches"><button class="small${t.bottom === null ? ' on' : ''}" data-part="bottom" data-c="-1">${T('Same as above')}</button></div>
      <div class="swatches">${sw('bottom', t.bottom)}</div>`;
  }
  if (r.dye) {
    const d = r.dye;
    const cell = (n, name, icon, note) => `<button class="dyecell${n === d.index ? ' on' : ''}" data-dye="${n}" title="${esc(name + (note ? ' — ' + note : ''))}">
      ${icon ? `<img src="${icon}" alt="">` : ''}<span>${esc(name)}</span>${note ? `<span class="dim">${esc(note)}</span>` : ''}</button>`;
    h += `<h2>${T('Dye')}</h2>
      <div class="dim" style="font-size:12px">${T("Another look for this item, as the game's Dye window gives (without spending a Dye).")}</div>
      <div class="dyes">${cell(-1, T('Own look'), d.icon, '')}${d.options.map(o => cell(o.n, o.name, o.icon,
        !o.craft ? T('not in the Dye window') : o.dlc ? T('DLC colour') : '')).join('')}</div>`;
  }
  el.innerHTML = h;
  $$('#invColours button[data-part]').forEach(b => b.onclick = () => doEdit('inv_tint', [idx, b.dataset.part, +b.dataset.c]));
  $$('#invColours input[type=color]').forEach(x => x.onchange = () => doEdit('inv_tint', [idx, x.dataset.part, parseInt(x.value.slice(1), 16)]));
  $$('#invColours [data-dye]').forEach(b => b.onclick = () => doEdit('inv_dye', [idx, +b.dataset.dye]));
}
$('#btnAddItems').onclick = () => itemPicker(T('Add items'), true, null);
$('#btnPattern').onclick = () => itemPicker(T('Create Pattern'), true, null, 'All', 'pattern');
$('#btnSeal').onclick = () => itemPicker(T('Create Seal'), true, null, 'Helmets', 'seal');


// what an item does: lore, bonuses, skill and passive (api.item_info)
const _itemInfo = {};
// o = {level, quality, src (pattern source), layers}: gear stats at that level / quality, as the game computes them
async function itemInfoInto(el, kind, o = {}) {
  if (!el) return;
  const key = JSON.stringify([kind, o.level ?? null, o.quality ?? null, o.src || null, o.layers || null]);
  el.dataset.key = key;
  let r = _itemInfo[key];
  if (!r) { r = await api('item_info', kind, o.level ?? null, o.quality ?? null, o.src || null, o.layers || null); if (!r) return; _itemInfo[key] = r; }
  if (!el.isConnected || el.dataset.kind !== kind || el.dataset.key !== key) return;
  // closed by the player: keep it closed (remembered) and offer a small button to show it again
  if (localStorage.getItem('itemInfoHidden') === '1') {
    el.classList.add('closed');
    el.innerHTML = `<button class="small showinfo" title="${esc(T('Show what this item does'))}">${T('Show description')}</button>`;
    el.querySelector('.showinfo').onclick = () => { localStorage.removeItem('itemInfoHidden'); el.classList.remove('closed'); itemInfoInto(el, kind, o); };
    return;
  }
  el.classList.remove('closed');
  const sk = (s, label) => s ? `<div class="iskill" data-sk="${esc(s.id)}">${ico(s.icon)}<div><div><span class="dim">${label}</span> <b>${esc(s.name)}</b></div>
    <div class="desc">${esc(s.desc) || `<span class="dim">${T('No description.')}</span>`}</div>${refsHtml(s.refs)}
    ${(s.switch || []).map(x => `<div class="iskill sub">${ico(x.icon)}<div><div><b>${esc(x.name)}</b>${x.when ? ` <span class="dim">— ${esc(x.when)}</span>` : ''}</div>
      <div class="desc">${esc(x.desc) || `<span class="dim">${T('No description.')}</span>`}</div>${refsHtml(x.refs)}</div></div>`).join('')}</div></div>` : '';
  el.innerHTML = `<button class="x" title="${esc(T('Close the description'))}" aria-label="${esc(T('Close the description'))}">${XICON}</button>${r.lore ? `<div class="lore">${esc(r.lore)}</div>` : ''}
    ${r.faction ? `<div class="faction"><span class="dim">${T('Faction')}</span> <b>${esc(r.faction)}</b></div>` : ''}
    ${r.bonuses.length ? `<div class="bon">${r.bonuses.map(b => `<span>${esc(b.name)} <b class="${b.value < 0 ? 'err' : ''}">${b.value < 0 ? '' : '+'}${b.value}${b.pct ? '%' : ''}</b></span>`).join('')}</div>
      <div class="dim" style="font-size:11px">${r.real ? (() => {
        const q = r.real.quality === 10 ? T('quality 10') : r.real.quality ? r.real.quality + '★' : T('no stars');
        return (r.real.pattern ? T('Values at level %s, %s (pattern of %s), as the game calculates them.', r.real.level, q, esc(r.real.pattern))
          : T('Values at level %s, %s, as the game calculates them.', r.real.level, q)) + ' ' + T('Research bonuses for crafted armour are not included.');
      })() : T('Values listed in the game data.')}</div>` : ''}
    ${r.food ? `<div class="food"><span>${T('Food')} <b>${r.food.qty}</b></span>
      <span class="${r.food.meat ? 'yes' : 'no'}" title="${esc(T('Counts for Carnivorous (meat or fish at every meal)'))}">${T('Meat')} <b>${r.food.meat}</b></span>
      <span class="${r.food.veg ? 'yes' : 'no'}" title="${esc(T('Counts for Vegetarian (fruit or vegetables at every meal)'))}">${T('Vegetables')} <b>${r.food.veg}</b></span></div>
      <div class="dim" style="font-size:11px">${T('Meat counts for Carnivorous, Vegetables for Vegetarian, per item. A cooked meal counts the meat and vegetables in its recipe.')}</div>` : ''}
    ${(r.effects || []).length ? `<ul class="effects">${r.effects.map(t => `<li>${esc(t)}</li>`).join('')}</ul>` : ''}
    ${sk(r.skill, T('Skill'))}${sk(r.passive, T('Passive'))}
    ${r.note ? `<div class="note">${esc(r.note)}</div>` : ''}`;
  fillIcons(el);
  el.querySelector('.x').onclick = () => { localStorage.setItem('itemInfoHidden', '1'); itemInfoInto(el, kind, o); };
}

// what tells items with the same name apart (api._tell_apart)
const apart = i => ((i.twin_skills || []).length ? ` · ${T('Skill')}: <b>${esc(i.twin_skills.join(', '))}</b>` : '') + (i.look ? ` · <b>${T('Look %s', i.look)}</b>` : '');
const ofFaction = i => i.twin_faction ? ` · ${T('Faction')} <b>${esc(i.twin_faction)}</b>` : '';
async function itemPicker(title, adding, onPick, startCat = 'All', mode = null) {
  // mode 'pattern' / 'seal': pick the SOURCE item of a new Pattern or Seal
  const all = (await cat('items')).filter(i => mode === 'pattern' ? i.pattern_ok : mode === 'seal' ? i.seal_ok : true);
  let f = {q: '', cat: startCat, sub: '', rar: -1, story: true, craft: false}, sel = null, q = 0, lv = 1, n = 1;
  const groups = GROUPS.filter(g => all.some(i => i.group === g));
  // armour and helmets go by weight (user, 2026-12-28): basic, light, medium, heavy, then the rest; everything else by name
  const weight = t => /Heavy/.test(t) ? 3 : /Medium/.test(t) ? 2 : /Light/.test(t) ? 1 : ['Armor', 'Helmet', 'HorseArmor'].includes(t) ? 0 : 4;
  const subs = g => { const m = new Map(all.filter(i => i.group === g && i.type_name).map(i => [i.type_name, weight(i.type)]));
    return [...m.keys()].sort((a, b) => m.get(a) - m.get(b) || a.localeCompare(b)); };
  const draw = () => {
    const t = f.q.toLowerCase();
    let list = all.filter(i => (f.cat === 'All' || i.group === f.cat) && (!f.sub || i.type_name === f.sub) &&
      (f.rar < 0 || i.rarity === f.rar) && (f.craft ? i.craft : !f.story || !(i.story || i.npc)) && (!t || i.name.toLowerCase().includes(t) || i.id.toLowerCase().includes(t)
        || (mode === 'seal' && (i.seal_skills || []).some(x => x.toLowerCase().includes(t)))));
    // the seal gives the skill only: helmets with the same name and skill give the same one, so one row is enough
    // and the pattern gives the stats and the faction
    if (mode) { const seen = new Set(); list = list.filter(i => { const k = [i.name, i.type, i.rarity, i.modded, ...(mode === 'seal' ? i.seal_skills : [i.pat])].join('|'); return !seen.has(k) && seen.add(k); }); }
    $('#ipList').innerHTML = list.slice(0, 300).map(i => `<div class="pi${sel && sel.id === i.id ? ' on' : ''}" data-id="${esc(i.id)}">${ico(i.icon)}
      <div class="grow"><div class="r${i.rarity}">${esc(i.name)}${moddedTag(i.modded)}</div><div class="d">${esc(i.type_name || T(i.category))} · ${esc(rarName(i.rarity))}${mode === 'pattern' ? ofFaction(i) : mode ? '' : apart(i)}${mode === 'seal' && (i.seal_skills || []).length ? ` · ${T('Skill')}: <b>${esc(i.seal_skills.join(', '))}</b>` : ''}</div></div></div>`).join('') +
      (list.length > 300 ? `<p class="dim">${T('%s more, refine the filters.', list.length - 300)}</p>` : '') + (list.length ? '' : `<p class="dim">${T('Nothing found.')}</p>`);
    fillIcons($('#ipList'));
    $$('#ipList .pi').forEach(el => el.onclick = () => { sel = all.find(i => i.id === el.dataset.id); draw(); drawSel(); });
  };
  const drawSel = () => {
    if (!sel) { $('#ipSel').innerHTML = `<span class="dim">${T('Pick an item.')}</span>`; return; }
    const gear = mode !== 'seal' && ['st.item.Weapon', 'st.item.Armor', 'st.item.Helmet'].includes(sel.cls), stack = !mode && sel.cls === 'st.Item';
    $('#ipSel').innerHTML = `<div class="row">${ico(sel.icon)}<b class="r${sel.rarity}">${esc(sel.name)}</b><span class="dim">${esc(rarName(sel.rarity))}${mode === 'pattern' ? ofFaction(sel) : mode ? '' : apart(sel)}</span></div>
      ${moddedNote(sel.modded)}
      ${adding ? `<div class="row" style="margin-top:8px">${gear ? `<span class="stars" id="ipStars">${[1, 2, 3].map(k => `<span data-k="${k}" class="${k <= q ? 'on' : ''}">★</span>`).join('')}</span>
        ${T('Level')} <input id="ipLv" type="number" min="1" max="16" value="${lv}" style="width:60px">` : ''}
        ${mode ? '' : `${stack ? T('Quantity') : T('Copies')} <input id="ipN" type="number" min="1" max="${stack ? 9999 : 50}" value="${n}" style="width:80px">`}</div>` : ''}
      ${mode === 'pattern' ? `<div class="note">${T('The Pattern gives these stats to another item of exactly the same type, applied at the workbench in the game. Stars and level go with the pattern.')}</div>` : ''}
      ${mode === 'seal' ? `<div class="note">${T('The Seal gives the skill or passive of this helmet to any other helmet, applied in the game.')}</div>` : ''}
      ${sel.story || sel.quest ? `<div class="note">${T('Story item: having it out of place can confuse quests.')}</div>` : ''}
      <div class="iteminfo" id="ipInfo" data-kind="${esc(sel.id)}"></div>`;
    fillIcons($('#ipSel'));
    const info = () => itemInfoInto($('#ipInfo'), sel.id, gear || mode === 'pattern' ? {level: lv, quality: q} : {});
    info();
    $$('#ipStars span').forEach(s => s.onclick = () => { q = +s.dataset.k === q ? 0 : +s.dataset.k; drawSel(); });
    const a = $('#ipLv'); if (a) { a.oninput = () => lv = +a.value; a.onchange = () => { lv = Math.max(1, Math.min(16, +a.value || 1)); info(); }; }
    const b = $('#ipN'); if (b) b.oninput = () => n = +b.value;
  };
  modal(title, `<div class="row" style="margin-bottom:8px"><input id="ipQ" placeholder="${esc(mode === 'seal' ? T('Search by helmet or skill name') : T('Search'))}" class="grow">
      <select id="ipCat">${['All', ...groups].map(c => `<option value="${c}" ${c === f.cat ? 'selected' : ''}>${T(c)}</option>`).join('')}</select>
      <select id="ipSub"></select>
      <select id="ipRar"><option value="-1">${T('Any rarity')}</option>${[0, 1, 2, 3].map(r => `<option value="${r}">${esc(rarName(r))}</option>`).join('')}</select>
      <label title="${esc(T('Story items, and gear that only characters of the game wear: it cannot be obtained by playing.'))}"><input type="checkbox" id="ipStory" checked> ${T('Hide story and NPC items')}</label>
      <label title="${esc(T('Items made by crafting and not found in chests, shops, loot or rewards.'))}"><input type="checkbox" id="ipCraft"> ${T('Crafting only')}</label></div>
    <div class="plist" id="ipList" style="max-height:34vh;overflow:auto"></div><div class="box" id="ipSel" style="margin-top:10px;max-height:30vh;overflow:auto"></div>`,
    [{label: adding ? T('Close') : T('Cancel')}, {label: mode === 'pattern' ? T('Create Pattern') : mode === 'seal' ? T('Create Seal') : adding ? T('Add') : T('Replace'), cls: 'primary', fn: async () => {
      if (!sel) { toast(T('Pick an item first.'), true); return true; }
      if (mode === 'pattern') { if (await doEdit('inv_pattern', [sel.id, q, lv])) toast(T('Pattern of %s added.', sel.name)); return true; }
      if (mode === 'seal') { if (await doEdit('inv_seal', [sel.id])) toast(T('Seal of %s added.', sel.name)); return true; }
      if (adding) { if (await doEdit('inv_add', [sel.id, q, lv, n])) toast(T('%s added.', sel.name)); return true; }
      await onPick(sel); return false;
    }}], true);
  const fillSub = () => { $('#ipSub').innerHTML = `<option value="">${T('Any type')}</option>` + (f.cat === 'All' && groups.length > 1
    ? groups.map(g => `<optgroup label="${esc(T(g))}">${subs(g).map(s => `<option>${esc(s)}</option>`).join('')}</optgroup>`)
    : (f.cat === 'All' ? groups : [f.cat]).flatMap(subs).map(s => `<option>${esc(s)}</option>`)).join(''); };
  fillSub();
  $('#ipQ').oninput = e => { f.q = e.target.value; draw(); };
  $('#ipCat').onchange = e => { f.cat = e.target.value; f.sub = ''; fillSub(); draw(); };
  $('#ipSub').onchange = e => { f.sub = e.target.value; draw(); };
  $('#ipRar').onchange = e => { f.rar = +e.target.value; draw(); };
  $('#ipStory').onchange = e => { f.story = e.target.checked; draw(); };
  $('#ipCraft').onchange = e => { f.craft = e.target.checked; $('#ipStory').disabled = f.craft; draw(); };
  $('#ipQ').focus(); draw(); drawSel();
}

// ---------- Recruit
const SOURCES = [['new', N('Generate new companion')], ['animal', N('Generate animal companion')], ['tavern', N('Taverns')], ['stable', N('Stables')], ['handed', N('Handed over')], ['estate', N('Estate')], ['group', N('Map groups')]];
const GENERATE = ['new', 'animal'];   // made from nothing, shown first
// the Stables always have a Pony and a War Horse to make, by the game's own rules (core/recruit.py stable_unit)
// the game's Willpower roll: 1 to max, up or down, never 0
const willRoll = max => (Math.random() < 0.5 ? 1 : -1) * (1 + Math.floor(Math.random() * max));
const otherRoll = (now, max) => { let n; do n = willRoll(max); while (n === now); return n; };   // a click always brings a new number
const newSeed = () => Math.floor(Math.random() * 2 ** 31);
S.stb = {kind: 'Pony', looks: {}, seed: newSeed(), r: null};
async function loadStable(change) {
  const b = S.stb, r = await api('stable', b.kind, b.looks[b.kind] || {}, change || {}, b.seed);
  if (!r) return;
  b.r = r;
  const a = r.appearance;
  b.looks[b.kind] = a.kind === 'pony' ? {tex: a.tex} : Object.fromEntries(['coatColor', 'coatPattern', 'patternColor', 'faceMark', 'legMark'].map(k => [k, a[k]]));
  if (S.recSource === 'stable') { drawStable(); recFoot(); }
}
function drawStable() {
  const b = S.stb, r = b.r;
  if (!r) return;
  $('#recMake').innerHTML = `<div class="rg"><div class="rgh"><b>${T('New animal')}</b><span class="dim">${T('level %s', r.level)}</span></div>
    <div class="stb"><div class="row">${Object.entries(r.names).map(([k, n]) => `<button class="small${k === b.kind ? ' on' : ''}" data-stk="${k}">${esc(n)}</button>`).join('')}</div>
    ${animalAppearanceHtml(r.appearance, 'stbPreview', true)}</div></div>`;
  $$('#recMake [data-stk]').forEach(x => x.onclick = () => { if (x.dataset.stk === b.kind) return; b.kind = x.dataset.stk; b.seed = newSeed(); S.recPrev = null; loadStable(); });
  animalWire(r.appearance, '#recMake', 'stbPreview', (k, v) => loadStable({[k]: v}));
  if (S.recPrev != null) return;
  $('#recRight').innerHTML = `<div class="row"><div><b>${esc(r.names[b.kind])}</b><div class="dim">${T('level %s', r.level)}</div></div></div>
    <h2>${T('Traits')}</h2><div class="chips">${r.traits.map(t => `<span class="chip" title="${esc(t.desc || '')}">${ico(t.icon)}${esc(t.name)}</span>`).join('')}</div>
    <div class="row" style="margin-top:10px"><button id="btnStbRoll" class="small">${T('Roll other traits')}</button></div>
    <p class="dim" style="font-size:12px">${T("Made by the game's own rules for its stables: the level follows your troop, the traits are drawn as the game draws them. Here it is free of charge. Name, level, attributes and traits can be changed afterwards in its own tabs.")}</p>`;
  $('#btnStbRoll').onclick = () => { b.seed = newSeed(); loadStable(); };
  fillIcons($('#recRight'));
}
// Generate new companion: a human unit that did not exist, by the game's rules for its recruits (core/recruit.py human_unit).
// name, level and Willpower roll are null while the player has not chosen them: they then follow the roll
S.mk = {kind: null, seed: newSeed(), state: {}, name: null, level: null, will: null, r: null};
async function loadHuman(change) {
  const m = S.mk, r = await api('human', m.kind, m.seed, m.state, change || {});
  if (!r) return;
  m.r = r; m.kind = r.kind; m.state = {woman: r.woman, look: r.look};
  if (S.recSource === 'new') { drawHuman(); recFoot(); }
}
const mkName = () => S.mk.name ?? S.mk.r.names[S.mk.r.woman ? 1 : 0];
const mkLevel = () => Math.min(S.mk.level ?? S.mk.r.level, S.mk.r.top);
const mkWill = m => m.will ?? m.r.will.roll;
const mkClass = m => m.r.kinds.find(k => k.id === m.r.kind);
// the class of the unit being made, picked as in Change class
async function pickMade(m, title, filters, reload) {
  const ok = new Set(m.r.kinds.map(k => k.id));
  const rows = (await cat('classes')).filter(c => ok.has(c.id)).map(c => Object.assign({}, c, {icon: 'class:' + c.id,
    extra: c.group === 'faction' ? `<span class="badge">${esc(c.factions[0])}</span>` : ''}));
  picker(title, rows, c => { m.kind = c.id; reload(); }, {okLabel: T('Choose'), kind: 'cls', filters,
    detail: c => `${ico('class:' + c.id)} <b>${esc(c.name)}</b>${moddedNote(c.modded, 'cls')}
      ${c.factions.length ? `<div class="dim">${T('Fielded by: %s', esc(c.factions.join(', ')))}</div>` : ''}
      ${c.group === 'faction' ? treeNote(m.r.kinds.find(k => k.id === c.id), m.r.freed) : ''}`});
}
// a faction class joins as a recruited prisoner of its faction (core/classrules.py home_tree)
const treeNote = (k, freed) => k.tree ? `<div class="note">${T('An enemy class: it comes with the prisoner skill tree of its faction, <b>%s</b>, and the trait <b>%s</b>. As in the game, a recruited prisoner cannot become a Horseman.', esc(k.tree), esc(freed))}</div>`
  : `<div class="note">${T('An enemy class: it has no player skill tree of its own. Use a recruited-prisoner tree to give it one.')}</div>`;
const mkHead = (m, title, name, level) => `<div class="rgh"><b>${title}</b></div>
    <div class="stb"><div class="mkid"><span class="dim">${T('Class')}</span><button id="mkClass" class="mkclass">${mkClass(m).group === 'animal' ? ico('class:' + m.r.kind) : ''}<b>${esc(mkClass(m).name)}</b><span class="dim">${T('Change…')}</span></button>
    <span class="dim">${T('Name')}</span><input id="mkName" value="${esc(name)}" maxlength="40" aria-label="${esc(T('Name'))}">
    <span class="dim">${T('Level')}</span>${stepper(level, 'mklevel')}
    <span class="dim">${T('Willpower roll')}</span><span class="mkwill" title="${esc(T('The game draws 1 to %s, up or down, for a unit offered for hire, and adds it to the Willpower of the class.', m.r.will.max))}"><b>${(mkWill(m) > 0 ? '+' : '−') + Math.abs(mkWill(m))}</b><button id="mkWill">${T('Willpower reroll')}</button>${m.r.will.base == null ? '' : `<span class="dim">${T('Willpower %s', m.r.will.base + mkWill(m))}</span>`}</span></div>`;
const mkRandom = () => `<button id="btnMkRoll" class="mkroll" title="${esc(T('Draws everything again except the class. A name, level or Willpower roll you chose stays.'))}">${T('Randomise')}</button>`;
// what the game's rules drew for the unit: only to look at here
const mkInfo = (r, human) => `<div class="mklater">${human ? T('<b>For information only.</b> This is what the unit starts with. You can change all of it later in the Companions tab: traits in <b>Traits</b>, profession and salary in <b>Main</b>.')
      : T('<b>For information only.</b> This is what the animal starts with. You can change it later in the Companions tab, under <b>Traits</b>.')}</div>
    <h2>${T('Traits')}</h2><div class="chips">${r.traits.map(t => `<span class="chip" title="${esc(t.desc || '')}">${ico(t.icon)}${esc(t.name)}</span>`).join('') || `<span class="dim">${T('None.')}</span>`}</div>
    ${human ? `<h2>${T('Profession')}</h2><div class="chips">${r.job ? `<span class="chip">${ico(r.job.icon)}${esc(r.job.name)}</span>` : `<span class="dim">${T('None')}</span>`}</div>
    <h2>${T('Base salary')}</h2><div>${r.salary}</div>` : ''}`;
function mkWire(m, title, filters, reload, draw, level) {
  $('#mkClass').onclick = () => pickMade(m, title, filters, reload);
  $('#mkName').oninput = e => { m.name = e.target.value; recFoot(); };
  $$('#recMake [data-step=mklevel]').forEach(b => b.onclick = () => { m.level = Math.max(1, Math.min(m.r.top, level() + +b.dataset.d)); draw(); });
  $('#mkWill').onclick = () => { m.will = otherRoll(mkWill(m), m.r.will.max); draw(); };
  $('#btnMkRoll').onclick = () => { m.seed = newSeed(); m.state = {}; reload(); };
  fillIcons($('#recMake')); fillIcons($('#recRight'));
}
function drawHuman() {
  const m = S.mk, r = m.r;
  if (!r) return;
  $('#recMake').innerHTML = `<div class="rg">${mkHead(m, T('Generate new companion'), mkName(), mkLevel())}
    ${humanAppearanceHtml(r.appearance, 'mkPreview', mkRandom())}</div></div>`;
  $('#recRight').innerHTML = mkInfo(r, true) + (mkClass(m).group === 'faction' ? treeNote(mkClass(m), m.r.freed) : '') +
    `<p class="dim" style="font-size:12px">${T("Made by the game's own rules for its recruits. The unit joins without equipment: give it some from the troop's chest in the game.")}</p>`;
  mkWire(m, T('Choose the class'), [{label: T('Base classes'), test: c => c.group === 'base'},
    {label: T('Faction enemies'), test: c => c.group === 'faction'}, {label: T('All'), test: () => true}], () => loadHuman(), drawHuman, mkLevel);
  humanWire(r.appearance, '#recMake', 'mkPreview', c => loadHuman(c));
}
// Generate animal companion: the same without the appearance (user 2026-12-29)
S.ma = {kind: null, seed: newSeed(), name: null, level: null, will: null, r: null};
async function loadAnimal() {
  const m = S.ma, r = await api('animal', m.kind, m.seed);
  if (!r) return;
  m.r = r; m.kind = r.kind;
  if (S.recSource === 'animal') { drawAnimal(); recFoot(); }
}
const maName = () => S.ma.name ?? S.ma.r.name;
const maLevel = () => Math.min(S.ma.level ?? S.ma.r.level, S.ma.r.top);
function drawAnimal() {
  const m = S.ma, r = m.r;
  if (!r) return;
  $('#recMake').innerHTML = `<div class="rg">${mkHead(m, T('Generate animal companion'), maName(), maLevel())}
    ${mkRandom()}${r.coat ? `<p class="dim" style="font-size:12px">${T('The coat is drawn at random. To choose it, use Stables, or change it later in the Main tab.')}</p>` : ''}</div></div>`;
  $('#recRight').innerHTML = mkInfo(r, false) + `<p class="dim" style="font-size:12px">${T("Made by the game's own rules. The class's own trait always comes with it.")}</p>`;
  mkWire(m, T('Choose the animal'), [], loadAnimal, drawAnimal, maLevel);
}
async function loadRec() {
  if (!S.state) return;
  const r = await api('candidates');
  S.rec = r ? r.rows : [];
  for (const uid of [...S.recSel]) if (!S.rec.some(c => c.uid === uid)) S.recSel.delete(uid);
  if (!S.cat.trees) await cat('trees');
  drawRec();
  if (S.recSource === 'stable') await loadStable();   // the level follows the troop
  if (S.recSource === 'new') await loadHuman();
  if (S.recSource === 'animal') await loadAnimal();
}
function recFiltered() {
  const o = S.recOpts, t = $('#recSearch').value.toLowerCase();
  return S.rec.filter(c => c.source === S.recSource &&
    (S.recSource !== 'group' || ((c.animal ? o.animals : o.humans) && (!c.boss || o.bosses) && (!c.named || o.named))) &&
    (!t || [c.name, c.class_name, c.where, c.who, c.region].some(x => (x || '').toLowerCase().includes(t))));
}
function drawRec() {
  $('#recSources').innerHTML = SOURCES.map(([k, l]) => `<button class="small${k === S.recSource ? ' on' : ''}" data-s="${k}">${T(l)}${(n => (k === 'stable' || GENERATE.includes(k)) && !n ? '' : ` (${n})`)(S.rec.filter(c => c.source === k).length)}</button>`).join('');
  $$('#recSources button').forEach(b => b.onclick = () => {
    const was = S.recSource;
    S.recSource = b.dataset.s; $('#recScroll').scrollTop = 0; S.recSel.clear();
    if (was !== S.recSource) { S.recPrev = null; $('#recRight').innerHTML = `<div class="empty">${T('Pick a unit to see it.')}</div>`; }
    drawRec();
    if (S.recSource === 'stable') loadStable();
    if (S.recSource === 'new') loadHuman();
    if (S.recSource === 'animal') loadAnimal();
  });
  const stable = S.recSource === 'stable', make = stable || GENERATE.includes(S.recSource), sale = S.rec.some(c => c.source === 'stable');
  $('#recMake').classList.toggle('hidden', !make);
  if (!make) $('#recMake').innerHTML = '';
  $('#recList').classList.toggle('hidden', make && !(stable && sale));
  $('#recSearch').classList.toggle('hidden', make);
  $('#recCount').classList.toggle('hidden', make);
  const o = S.recOpts;
  const cb = (k, l) => `<label><input type="checkbox" data-o="${k}" ${o[k] ? 'checked' : ''}> ${T(l)}</label>`;
  let opts = '';
  if (S.recSource === 'group') opts = cb('animals', N('Animals')) + cb('humans', N('Humans')) + cb('bosses', N('Bosses')) + cb('named', N('Named')) +
    '<span style="width:20px"></span>' + cb('cut', N('Remove from their group'));
  if (S.recSource === 'handed') opts = `<label><input type="radio" name="hand" data-hand="1" ${o.prisoner ? 'checked' : ''}> ${T('Return as Prisoner')}</label>
    <label><input type="radio" name="hand" data-hand="0" ${!o.prisoner ? 'checked' : ''}> ${T('Return as Companion')}</label>
    ${!o.prisoner ? `<select id="recTree"><option value="">${T('Keep the current tree')}</option>${(S.cat.trees || []).map(t => `<option value="${esc(t.id)}" ${t.id === o.tree ? 'selected' : ''}>${T('Prisoner tree: %s', esc(t.name))}</option>`).join('')}</select>` : ''}
    <span class="dim" style="font-size:12px">${T('A town keeps a handed-over prisoner 1 to 3 days.')}</span>`;
  if (S.recSource === 'tavern') opts = `<span class="dim" style="font-size:12px">${T('Units for hire where the troop is now.')}</span>`;
  if (stable) opts = `<span class="dim" style="font-size:12px">${sale ? T('Make a new animal, or tick one that is for sale where the troop is now.') : T('Make a new animal with the coat you want.')}</span>`;
  if (S.recSource === 'new') opts = `<span class="dim" style="font-size:12px">${T('Make a new companion: pick the class, name, level and looks.')}</span>`;
  if (S.recSource === 'animal') opts = `<span class="dim" style="font-size:12px">${T('Make a new animal: pick the class, name and level.')}</span>`;
  if (S.recSource === 'estate') opts = `<span class="dim" style="font-size:12px">${T('Units left at the estate.')}</span>`;
  $('#recOpts').innerHTML = opts;
  $$('#recOpts [data-o]').forEach(x => x.onchange = () => { o[x.dataset.o] = x.checked; drawRec(); });
  $$('#recOpts [data-hand]').forEach(x => x.onchange = () => { o.prisoner = x.dataset.hand === '1'; drawRec(); });
  const rt = $('#recTree'); if (rt) rt.onchange = () => o.tree = rt.value;
  const list = recFiltered();
  // grouped by origin as the game names it (who · region), in the order found
  const groups = new Map();
  for (const c of list) {
    const k = (c.who || c.where || '') + '\u0000' + (c.region || '');
    if (!groups.has(k)) groups.set(k, {who: c.who || c.where || '', region: c.region || '', rows: []});
    groups.get(k).rows.push(c);
  }
  $('#recList').innerHTML = [...groups.values()].map(g => `<div class="rg"><div class="rgh"><b>${esc(g.who)}</b><span class="dim">${g.region ? esc(g.region) + ' · ' : ''}${g.rows.length}</span></div>
    ${g.rows.map(c => `<div class="rrow${S.recPrev === c.uid ? ' on' : ''}" data-uid="${c.uid}">
    <input type="checkbox" data-sel="${c.uid}" ${S.recSel.has(c.uid) ? 'checked' : ''}>
    <span><b>${esc(c.name)}</b>${c.name !== c.class_name ? `<span class="dim"> · ${esc(c.class_name)}</span>` : ''}${c.boss ? `<span class="badge">${T('boss')}</span>` : ''}${c.named ? `<span class="badge">${T('named')}</span>` : ''}</span>
    <span class="lv">${T('lvl %s', c.level ?? '?')}</span></div>`).join('')}</div>`).join('') ||
    `<p class="dim" style="padding:10px">${T('Nobody here.')}</p>`;
  $$('#recList [data-sel]').forEach(x => x.onclick = e => { e.stopPropagation(); x.checked ? S.recSel.add(+x.dataset.sel) : S.recSel.delete(+x.dataset.sel); recFoot(); });
  $$('#recList .rrow').forEach(r => r.onclick = () => recPreview(+r.dataset.uid));
  $('#recCount').textContent = T('%s shown', list.length);
  recFoot();
}
$('#recSearch').oninput = () => drawRec();
function recFoot() {
  const sel = S.rec.filter(c => S.recSel.has(c.uid));
  const w = [];
  if (sel.some(c => c.named)) w.push(T('Named units belong to the story: taking them can break quests or events.'));
  if (sel.some(c => c.boss)) w.push(T('A boss keeps its enemy class (no player skill tree).'));
  if (S.recSource === 'group' && !S.recOpts.cut && sel.length) w.push(T('Left in their group too: they can also show up as enemies.'));
  if (sel.some(c => !c.known_class)) w.push(T('A class unknown to the game data: check the add-ons.'));
  $('#recWarn').textContent = w.join(' ');
  $('#btnRecruit').disabled = !sel.length;
  $('#btnRecruit').textContent = sel.length ? T('Recruit %s to the troop', sel.length) : T('Recruit');
  $('#recPicked').textContent = sel.length ? T('%s picked', sel.length) : T('Tick units to recruit them.');
  if (S.recSource === 'stable' && !sel.length) {   // nothing ticked: the button brings in the new animal
    const r = S.stb.r;
    $('#btnRecruit').disabled = !r;
    if (r) $('#btnRecruit').textContent = T('Recruit this %s', r.names[r.kind]);
    $('#recPicked').textContent = '';
  }
  if (GENERATE.includes(S.recSource)) {
    const m = S.recSource === 'new' ? S.mk : S.ma, r = m.r;
    $('#btnRecruit').disabled = !r || !(m === S.mk ? mkName() : maName()).trim();
    if (r) $('#btnRecruit').textContent = T('Recruit this %s', mkClass(m).name);
    $('#recPicked').textContent = '';
  }
}
async function recPreview(uid) {
  S.recPrev = uid;
  $$('#recList .rrow').forEach(r => r.classList.toggle('on', +r.dataset.uid === uid));
  const r = await api('preview', uid);
  if (!r) return;
  const c = S.rec.find(x => x.uid === uid) || {};
  // no class picture in Recruit (user 2026-12-13: only animals had one, not useful there)
  $('#recRight').innerHTML = `<div class="row"><div><b>${esc(r.name)}</b><div class="dim">${esc(r.class_name)} · ${T('level %s', r.level)}</div></div></div>
    <h2>${T('Where')}</h2><div>${esc(c.who || c.where || '')}${c.region ? ` · ${esc(c.region)}` : ''}</div>
    <h2>${T('Traits')}</h2><div class="chips">${r.traits.map(t => `<span class="chip">${ico(t.icon)}${esc(t.name)}</span>`).join('') || `<span class="dim">${T('None.')}</span>`}</div>
    <h2>${T('Skills')}</h2><div class="chips">${r.skills.map(s => `<span class="chip">${ico(s.icon)}${esc(s.name)}</span>`).join('') || `<span class="dim">${T('None learnt.')}</span>`}</div>
    <h2>${T('Status')}</h2><div class="chips">${r.status.map(s => `<span class="chip">${ico(s.icon)}${esc(s.name)}</span>`).join('') || `<span class="dim">${T('None.')}</span>`}</div>
    ${c.boss ? `<div class="note">${T('Boss: keeps its enemy class, without a player skill tree.')}</div>` : ''}
    ${c.named ? `<div class="note red">${T('Named unit: part of the story. Taking it can break quests or events.')}</div>` : ''}
    ${c.source === 'group' && !r.traits.length ? `<p class="dim" style="font-size:12px">${T('Map units come without the traits and profession the game rolls for recruits. Add them in the Traits and Main tabs if you want.')}</p>` : ''}`;
  fillIcons($('#recRight'));
}
$('#btnRecruit').onclick = async () => {
  const sel = S.rec.filter(c => S.recSel.has(c.uid));
  if (!sel.length && S.recSource === 'stable' && S.stb.r) {
    const b = S.stb, name = b.r.names[b.kind];
    if (await doEdit('stable', [b.kind, b.looks[b.kind], b.seed])) { b.seed = newSeed(); await loadStable(); toast(T('%s joined the troop.', name)); }
    return;
  }
  if (S.recSource === 'new' && S.mk.r) {
    const m = S.mk, name = mkName().trim();
    if (await doEdit('human', [m.kind, {woman: m.r.woman, name, level: mkLevel(), look: m.r.look, will: mkWill(m)}, m.seed])) {
      Object.assign(m, {seed: newSeed(), state: {}, name: null, will: null}); await loadHuman(); toast(T('%s joined the troop.', name));
    }
    return;
  }
  if (S.recSource === 'animal' && S.ma.r) {
    const m = S.ma, name = maName().trim();
    if (await doEdit('animal', [m.kind, {name, level: maLevel(), will: mkWill(m)}, m.seed])) {
      Object.assign(m, {seed: newSeed(), name: null, will: null}); await loadAnimal(); toast(T('%s joined the troop.', name));
    }
    return;
  }
  if (!sel.length) return;
  const o = S.recOpts;
  const steps = sel.map(c => ['recruit', [c.uid, c.source === 'group' ? o.cut : true, c.source === 'handed' && o.prisoner,
    c.source === 'handed' && !o.prisoner && o.tree ? o.tree : null]]);
  const r = await api('batch', steps);
  if (r) { S.recSel.clear(); setState(r); await loadRec(); toast(T('%s joined the troop.', sel.length)); }
};

window.addEventListener('pywebviewready', start);
