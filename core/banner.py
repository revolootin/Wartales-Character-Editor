"""Camp banner icon (2026-12-14).

The save keeps the icon in the camp (st.player.Camp bannerData.logoIndex): -1 = none, n-1 = texture
assets/outdoor/camp/Banner_Camp/Logo/Logo_<nn>_Albedo.png (ent.BannerView.updateBanner).
The game's Banner window (ui.win.BannerCamp.initTiles) only offers the icons drawn in its selection sheet
Logo/Logo_UI.png (60 cells of 60 px); assets.pak holds textures 1-75, so 61-75 are in the game but never offered.
That sheet cannot be replaced by a mod: the game loads res.pak, res1.pak, res2.pak... and then assets.pak, and a later
pak replaces an earlier file (hxd.fmt.pak.FileSystem.addRec). A NEW file in a resN.pak is seen, so custom icons are new
textures (Logo_76, Logo_77...) in a pak of the editor's own, the next resN.pak after the ones installed; the editor
marks it with chareditor/banner_icons.json. Icons past 60 are set here; the Banner window then shows no icon
selected (an empty cell, Bitmap with a null tile) until another one is picked there.

Texture: 1024 x 1024; the left half is the banner face as the Banner window shows it (BannerCamp.fbx UVs, face
x 92-487, y 290-800, quarterly splits x 288 / y 588), the right half the other face, mirrored (splits x 702). White symbol on black,
the game paints it in the chosen icon colour.

The same icon number is drawn in two more places, each from pictures of its own (2026-12-27): the banners of the fief
(st.player.fief.FiefCity.updateBanners, FIEF) and the ship's sails (ent.NavigatingObject.updateSails, SAILS). The game
loads them unchecked: without the fief's picture the Throne Room stays a black screen that cannot be left. So a custom
icon always brings all of them (extras)."""
from i18n import tr
import base64
import datetime
import glob
import io
import json
import os
import re

import edit
import pakfile

B = 'assets/outdoor/camp/Banner_Camp/'
LOGO = B + 'Logo/Logo_%02d_Albedo.png'
FIEF = 'assets/interior/furnitures/DLC_fief/Fief_Banners_Logo/Fief_Banner_Logo_%02d.png'
_SAIL = 'assets/outdoor/belerion/boat/worldmap/player/sails_ship/sails_masks/{0}_Sails/{0}_Sails_Logo/{0}_Sails_Logo_%02d_Albedo.jpg'
# the two symbols on each kind of sail, measured on the game's own 512 px pictures: centre x, y, scale from the size of
# the symbol on the camp's banner, and the most room it has (w, h)
SAILS = {_SAIL.format('Lug'): ((120, 314, .83, 200, 215), (388, 320, .73, 175, 195)),
         _SAIL.format('Square'): ((292, 176, 1.10, 250, 240), (402, 422, .585, 130, 130)),
         _SAIL.format('Triangular'): ((158, 192, .40, 95, 100), (322, 354, .89, 200, 230))}
FIEF_ROOM = (860, 900)              # the fief's picture is 1024 px with one big symbol in the middle
MANIFEST = 'chareditor/banner_icons.json'
FACE = (92, 290, 487, 800)          # left face of the banner in the texture
SPLIT = (288, 588)                  # where the quarterly partition (Banner_Partition05) splits the face
BACK = 990                           # x on the front + x on the back of the same point: the splits are at 288 and 702, and the
                                     # game's own 75 icons are mirrored the same way (median 989.5), not round the middle, 1024
FACE_MARGIN = (34, 22, 34, 22)      # kept clear in 'face' mode: the cloth folds round its edges (seen in game 2026-12-14)
CENTRE = (290, 560, 360, 300)       # centre x, y and the biggest size of a centred icon, like the game's icons
MODES = ('centre', 'face')


class Refuse(edit.Refuse):
    pass


# ---------- the save
def camp(ss):
    camps = [o for o in ss.objs.values() if o.cls == 'st.player.Camp']
    return camps[0] if camps else None


def current(ss):
    """Icon number (texture n), 0 = none, None = no camp in this save."""
    c = camp(ss)
    if c is None:
        return None
    bd = c['bannerData']
    if not isinstance(bd, dict):
        return 0
    return int(bd.get('logoIndex', -1)) + 1


def set_logo(ss, n, available):
    c = camp(ss)
    if c is None:
        raise Refuse(tr('this save has no camp'))
    bd = c['bannerData']
    if not isinstance(bd, dict):
        raise Refuse(tr('the camp has no banner yet: make one in the game first (camp, Banner)'))
    n = int(n)
    if n != 0 and n not in available:
        raise Refuse(tr('banner icon %d is not available to the game', n))
    ss.set(c, 'bannerData', dict(bd, logoIndex=n - 1))
    ss.note(tr('banner icon: %s', tr('none') if n == 0 else n))


# ---------- the editor's pak of custom icons
def _paks(game_dir):
    out = {}
    for p in glob.glob(os.path.join(game_dir, 'res*.pak')):
        m = re.search(r'res(\d+)\.pak$', p, re.I)
        if m:
            out[int(m.group(1))] = p
    return out


def _is_ours(path):
    try:
        return MANIFEST in pakfile.read(path)
    except Exception:
        return False


def pak_info(game_dir):
    """Where the custom icons go: {'path', 'name', 'ours', 'loaded'}. The game reads res1.pak, res2.pak... while the
    next number exists, so the editor's pak must follow the installed ones without a gap."""
    paks = _paks(game_dir)
    chain = 0
    while chain + 1 in paks:
        chain += 1
    for n, p in sorted(paks.items()):
        if _is_ours(p):
            return {'path': p, 'name': os.path.basename(p), 'ours': True, 'loaded': n <= chain}
    n = chain + 1
    p = os.path.join(game_dir, 'res%d.pak' % n)
    return {'path': p, 'name': os.path.basename(p), 'ours': False, 'loaded': True}


def _read_pak(path):
    idx = pakfile.read(path)
    out = {}
    with open(path, 'rb') as f:
        for rel, (off, size, _) in idx.items():
            f.seek(off)
            out[rel] = f.read(size)
    return out


def custom_icons(game_dir):
    info = pak_info(game_dir)
    if not info['ours']:
        return info, {}, []
    files = _read_pak(info['path'])
    man = json.loads(files[MANIFEST].decode('utf-8'))
    return info, files, man.get('icons', [])


# ---------- pictures
def _img():
    from PIL import Image, ImageOps, ImageFilter, ImageDraw
    return Image, ImageOps, ImageFilter, ImageDraw


def _data_url(im):
    b = io.BytesIO()
    im.save(b, 'PNG')
    return 'data:image/png;base64,' + base64.b64encode(b.getvalue()).decode()


def thumb(texture_bytes, size=64):
    """White symbol on transparent: the left face of a logo texture, fitted."""
    Image, *_ = _img()
    im = Image.open(io.BytesIO(texture_bytes)).convert('L')
    face = im.crop((FACE[0] - 30, FACE[1] - 40, FACE[2] + 20, FACE[3] + 150))
    bb = face.point(lambda v: 255 if v > 60 else 0).getbbox()
    if bb:
        face = face.crop(bb)
    face.thumbnail((size - 4, size - 4), Image.LANCZOS)
    out = Image.new('RGBA', (size, size), (255, 255, 255, 0))
    out.paste(Image.new('RGBA', face.size, (255, 255, 255, 255)), ((size - face.width) // 2, (size - face.height) // 2), face)
    return out


def ui_cells(gd):
    """How many icons the game's Banner window offers (cells of 60 px in Logo_UI.png)."""
    Image, *_ = _img()
    b = gd._asset(B + 'Logo/Logo_UI.png')
    if not b:
        return 0
    w, h = Image.open(io.BytesIO(b)).size
    return (w // 60) * (h // 60)


def vanilla_numbers(gd):
    names = gd._asset_names()
    out = []
    n = 1
    while LOGO % n in names:
        out.append(n)
        n += 1
    return out


def mod_numbers(gd):
    """{number: pak name} of the icons a mod added: in a res1.pak, res2.pak... and not in the game's own files."""
    own = os.path.join(gd.game_dir, 'res.pak')
    out = {}
    for n in vanilla_numbers(gd):
        src = gd.paks.files.get(LOGO % n)
        if src and src[0] != own and not (gd._assets and LOGO % n in gd._assets[1]):
            out[n] = os.path.basename(src[0])
    return out


def mask_from(image_bytes, trim=True):
    """The symbol of a picture as a white-on-black mask. Light symbol on a dark or transparent background; a dark
    symbol on a light background is inverted."""
    Image, ImageOps, ImageFilter, _ = _img()
    try:
        im = Image.open(io.BytesIO(image_bytes))
        im.load()
    except Exception:
        raise Refuse(tr('not a picture the editor can read (use PNG, JPG or WebP)'))
    if min(im.size) < 64:
        raise Refuse(tr('the picture is too small (%dx%d): at least 64 px', *im.size))
    if max(im.size) > 8192:
        raise Refuse(tr('the picture is too big (%dx%d): at most 8192 px', *im.size))
    rgba = im.convert('RGBA')
    alpha = rgba.getchannel('A')
    if alpha.getextrema()[0] < 250:                      # transparent background: the opaque part is the symbol
        m = alpha
    else:
        m = rgba.convert('L')
        w, h = m.size
        edge = [m.getpixel((x, y)) for x in range(0, w, max(1, w // 40)) for y in (0, h - 1)] + \
               [m.getpixel((x, y)) for y in range(0, h, max(1, h // 40)) for x in (0, w - 1)]
        if sum(edge) / len(edge) > 128:                  # light background: dark symbol
            m = ImageOps.invert(m)
        m = ImageOps.autocontrast(m)
    if max(m.size) < 1024:                               # smooth edges when enlarged
        k = 1024 / max(m.size)
        m = m.resize((int(m.width * k), int(m.height * k)), Image.LANCZOS)
    m = m.filter(ImageFilter.GaussianBlur(1)).point(lambda v: 255 if v >= 128 else 0)
    bb = m.getbbox()
    if not bb:
        raise Refuse(tr('no symbol found: use a light symbol on a dark or transparent background'))
    if trim:
        m = m.crop(bb)
    filled = sum(1 for v in m.resize((64, 64)).getdata() if v > 127) / 4096
    if filled > 0.92:
        raise Refuse(tr('no background found: the symbol must stand on a dark or transparent background'))
    return m


def texture(mask, mode):
    """1024 logo texture: the symbol on the left face, its mirror on the right one."""
    Image, ImageOps, _, _ = _img()
    if mode not in MODES:
        raise Refuse(tr('unknown placement %s', mode))
    if mode == 'centre':
        cx, cy, mw, mh = CENTRE
        k = min(mw / mask.width, mh / mask.height)
        w, h = mask.width * k, mask.height * k
        px, py = cx - w / 2, cy - h / 2
    else:
        # the whole picture (not trimmed) is the face, then it shrinks towards the point where the game's quarterly
        # splits cross, so a design drawn for the quarters stays on them, until the margin is clear on every side
        x0, y0, x1, y1 = FACE
        k = min((x1 - x0) / mask.width, (y1 - y0) / mask.height)
        w, h = mask.width * k, mask.height * k
        px, py = (x0 + x1 - w) / 2, (y0 + y1 - h) / 2
        sx, sy = SPLIT
        ml, mt, mr, mb = FACE_MARGIN
        f = min((sx - x0 - ml) / (sx - px), (x1 - mr - sx) / (px + w - sx),
                (sy - y0 - mt) / (sy - py), (y1 - mb - sy) / (py + h - sy), 1)
        px, py, w, h = sx + (px - sx) * f, sy + (py - sy) * f, w * f, h * f
    m = mask.resize((max(1, round(w)), max(1, round(h))), Image.LANCZOS)
    left = Image.new('L', (512, 1024), 0)
    left.paste(m, (round(px), round(py)))
    full = Image.new('L', (1024, 1024), 0)
    full.paste(left, (0, 0))
    back = Image.new('L', full.size, 0)
    back.paste(ImageOps.mirror(left), (BACK - 512, 0))
    from PIL import ImageChops
    full = ImageChops.lighter(full, back)
    out = Image.merge('RGBA', (full, full, full, Image.new('L', full.size, 255)))
    b = io.BytesIO()
    out.save(b, 'PNG', optimize=True)
    return b.getvalue()


def extra_paths(n):
    """The pictures that icon n needs besides the camp's own."""
    return [FIEF % n] + [p % n for p in SAILS]


def _camp_symbol(tex, face=0):
    """The symbol alone, as it stands on the left (0) or right (1) face of a camp texture."""
    Image, *_ = _img()
    m = Image.open(io.BytesIO(tex)).convert('L').crop((512 * face, 0, 512 * face + 512, 1024))
    bb = m.point(lambda v: 255 if v > 100 else 0).getbbox()
    if not bb:
        raise Refuse(tr('no symbol found: use a light symbol on a dark or transparent background'))
    return m.crop(bb)


def extras(n, tex, mask=None, face=0):
    """{path: bytes} of extra_paths(n), drawn from the camp texture; mask: the picture it was made of, for sharper edges."""
    Image, *_ = _img()
    sym = _camp_symbol(tex, face)
    big = mask.crop(mask.getbbox()) if mask is not None else sym

    def put(im, cx, cy, k):
        w, h = max(1, round(sym.width * k)), max(1, round(sym.height * k))
        s = big.resize((w, h), Image.LANCZOS)
        im.paste(s, (round(cx - w / 2), round(cy - h / 2)))

    im = Image.new('L', (1024, 1024), 0)
    put(im, 512, 512, min(FIEF_ROOM[0] / sym.width, FIEF_ROOM[1] / sym.height))
    im = im.point(lambda v: 255 if v >= 128 else 0)      # the game paints every pixel that is not black
    b = io.BytesIO()
    Image.merge('RGBA', (im, im, im, Image.new('L', im.size, 255))).save(b, 'PNG', optimize=True)
    out = {FIEF % n: b.getvalue()}
    for path, slots in SAILS.items():
        im = Image.new('L', (512, 512), 0)
        for cx, cy, k, w, h in slots:
            put(im, cx, cy, min(k, w / sym.width, h / sym.height))
        b = io.BytesIO()
        im.convert('RGB').save(b, 'JPEG', quality=92)
        out[path % n] = b.getvalue()
    return out


def complete(game_dir):
    """Icons added by an editor up to 1.1 have only the camp's picture: draws the missing ones into the editor's pak.
    Returns the numbers completed. Nothing else in the pak changes."""
    info = pak_info(game_dir)
    if not info['ours']:
        return []
    have = pakfile.read(info['path'])
    short = [n for n in (int(m.group(1)) for m in (re.fullmatch(re.escape(LOGO).replace('%02d', r'(\d+)'), p) for p in have) if m)
             if any(p not in have for p in extra_paths(n))]
    if not short:
        return []
    files = _read_pak(info['path'])
    for n in short:
        for p, b in extras(n, files[LOGO % n]).items():
            files.setdefault(p, b)
    _write_pak(info, files)
    return short


def lacking(game_dir, gd):
    """The game's own icons (60-75), and those of a mod, that lack pictures for the fief or the sails."""
    info = pak_info(game_dir)
    names = gd._asset_names() | (set(pakfile.read(info['path'])) if info['ours'] and info['loaded'] else set())
    return [n for n in vanilla_numbers(gd) if any(p not in names for p in extra_paths(n))]


def fill(game_dir, gd, n):
    """Puts the pictures that icon n lacks into the editor's pak, made if there is none. Returns the pak's name, or
    None when nothing was missing."""
    if not n or n not in lacking(game_dir, gd):
        return None
    info, files, icons = custom_icons(game_dir)
    if info['ours'] and not info['loaded']:
        raise Refuse(tr('%s holds the custom icons but the game does not read it (a lower resN.pak is missing)', info['name']))
    names = gd._asset_names() | set(files)
    # the game's own sails 60-75 show the symbol the way the right face of the camp's banner does
    new = extras(n, gd._asset(LOGO % n), face=0 if n in mod_numbers(gd) else 1)
    files = dict(files, **{p: b for p, b in new.items() if p not in names})
    files.setdefault(MANIFEST, _manifest([]))
    _write_pak(info, files)
    return info['name']


def _manifest(icons):
    return json.dumps({'about': 'Custom banner icons made by the Wartales Character Editor. '
                                'Saves that use them need this file in the game folder.',
                       'icons': icons}, indent=1).encode('utf-8')


def _write_pak(info, files):
    tmp = info['path'] + '.tmp'
    try:
        pakfile.write(tmp, files)
        os.replace(tmp, info['path'])
    except PermissionError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise Refuse(tr('cannot write %s: close the game first', info['name']))


def face_preview(gd, texture_bytes, width=220):
    """The left face of the banner in neutral colours with the icon on it."""
    Image, _, _, ImageDraw = _img()
    import hmd
    bm = gd._asset(B + 'BannerCamp.fbx')
    shape = Image.new('L', (1024, 1024), 0)
    if bm:
        h = hmd.read(bm)
        g = hmd.geometry(bm, h, h['models'][0]['geometry'])
        U, I = g['uv'], g['indexes'][0]
        d = ImageDraw.Draw(shape)
        for t in range(0, len(I), 3):
            tri = I[t:t + 3]
            if all(0.08 <= U[v * 2] <= 0.49 and U[v * 2 + 1] >= 0.26 for v in tri):
                d.polygon([(U[v * 2] * 1024, U[v * 2 + 1] * 1024) for v in tri], fill=255)
    else:
        shape.paste(255, (FACE[0], FACE[1], FACE[2], 1000))
    logo = Image.open(io.BytesIO(texture_bytes)).convert('L')
    img = Image.new('RGB', (1024, 1024), (40, 36, 34))
    img.paste((150, 40, 40), (0, 0), shape)
    img.paste((230, 190, 70), (0, 0), Image.composite(logo, Image.new('L', logo.size, 0), shape))
    crop = img.crop((FACE[0] - 20, FACE[1] - 30, FACE[2] + 20, 1010))
    return crop.resize((width, int(crop.height * width / crop.width)), Image.LANCZOS)


# ---------- adding a custom icon
def add_custom(game_dir, gd, image_bytes, mode, name):
    """Writes the icon into the editor's pak and returns its number. The pak changes at once (not with the save)."""
    info, files, icons = custom_icons(game_dir)
    if info['ours'] and not info['loaded']:
        raise Refuse(tr('%s holds the custom icons but the game does not read it (a lower resN.pak is missing)', info['name']))
    if not info['ours'] and os.path.exists(info['path']):
        raise Refuse(tr('%s already exists and is not the editor\'s', info['name']))
    mask = mask_from(image_bytes, trim=mode != 'face')
    tex = texture(mask, mode)
    used = set(vanilla_numbers(gd)) | {i['n'] for i in icons}
    n = max(used) + 1
    files = dict(files)
    files[LOGO % n] = tex
    files.update(extras(n, tex, mask))
    icons = icons + [{'n': n, 'name': (name or '').strip()[:40] or 'Custom icon %d' % n, 'mode': mode,
                      'added': datetime.date.today().isoformat()}]
    files[MANIFEST] = _manifest(icons)
    _write_pak(info, files)
    return n, info['name']


def replace_custom(game_dir, n, image_bytes, mode):
    """Draws custom icon n again from a picture (same number, so saves that use it keep it)."""
    info, files, icons = custom_icons(game_dir)
    icon = [i for i in icons if i['n'] == n]
    if not icon:
        raise Refuse(tr('custom icon %d is not in the editor\'s pak', n))
    files = dict(files)
    mask = mask_from(image_bytes, trim=mode != 'face')
    files[LOGO % n] = texture(mask, mode)
    files.update(extras(n, files[LOGO % n], mask))
    icon[0]['mode'] = mode
    files[MANIFEST] = json.dumps(dict(json.loads(files[MANIFEST].decode('utf-8')), icons=icons), indent=1).encode('utf-8')
    _write_pak(info, files)
