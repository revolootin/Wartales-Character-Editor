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
x 92-487, y 290-800, quarterly splits x 288 / y 588), the right half the other face, mirrored. White symbol on black,
the game paints it in the chosen icon colour."""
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
MANIFEST = 'chareditor/banner_icons.json'
FACE = (92, 290, 487, 800)          # left face of the banner in the texture
SPLIT = (288, 588)                  # where the quarterly partition (Banner_Partition05) splits the face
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
    full.paste(ImageOps.mirror(left), (512, 0))
    out = Image.merge('RGBA', (full, full, full, Image.new('L', full.size, 255)))
    b = io.BytesIO()
    out.save(b, 'PNG', optimize=True)
    return b.getvalue()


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
    tex = texture(mask_from(image_bytes, trim=mode != 'face'), mode)
    used = set(vanilla_numbers(gd)) | {i['n'] for i in icons}
    n = max(used) + 1
    files = dict(files)
    files[LOGO % n] = tex
    icons = icons + [{'n': n, 'name': (name or '').strip()[:40] or 'Custom icon %d' % n, 'mode': mode,
                      'added': datetime.date.today().isoformat()}]
    files[MANIFEST] = json.dumps({'about': 'Custom banner icons made by the Wartales Character Editor. '
                                           'Saves that use them need this file in the game folder.',
                                  'icons': icons}, indent=1).encode('utf-8')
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
    return n, info['name']


def replace_custom(game_dir, n, image_bytes, mode):
    """Draws custom icon n again from a picture (same number, so saves that use it keep it)."""
    info, files, icons = custom_icons(game_dir)
    icon = [i for i in icons if i['n'] == n]
    if not icon:
        raise Refuse(tr('custom icon %d is not in the editor\'s pak', n))
    files = dict(files)
    files[LOGO % n] = texture(mask_from(image_bytes, trim=mode != 'face'), mode)
    icon[0]['mode'] = mode
    files[MANIFEST] = json.dumps(dict(json.loads(files[MANIFEST].decode('utf-8')), icons=icons), indent=1).encode('utf-8')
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
