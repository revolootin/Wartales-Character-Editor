"""3D head preview for the Appearance section: the game's own models (assets.pak chars/*.fbx, HMD) read at runtime.

Pieces, as the game names them: chars/Basemesh/ModelFace<face+1>[W].fbx (head and body, skinned, bind pose drawn as
is), chars/Hair/Hair<hair+1>[W].fbx (not skinned: the game hangs it on the head joint) and chars/Hair/Beard<beard+1>.fbx
(skinned, men only). Only the part of the body around the head is sent, with the three textures of each material
(colour, relief, gloss); ui/preview3d.js draws them with the game's own formulas.
"""
import io
import math
import re
import struct

import hmd

HEAD_JOINT = 'JNT_HeadJ'
FEATURE_JOINT = re.compile(r'F\d\dJ$')   # JNT_ChinF01J, JNT_lMustacheF07J... (F + the face's number)
STILL = ([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], [0.0, 0.0, 0.0])
CROP_BELOW = 0.20   # metres under the head joint kept (neck; the shoulders would show the bare chest)
# How the game hangs the hair on the head joint: chars/Prefabs/Prefab_[W]<prefab>.prefab (HBSON), object "Hair",
# following JNT_HeadJ, rotationX 90 rotationZ -90. The hair model's own rotation comes first (most hairs carry a
# 90 degree turn around X, hairs 16-23 none); after it, the prefab rotation composed with the joint's bind rotation
# maps (a, b, c) -> (b, c, a) in the face's mesh space. The prefab's x / y offsets become -y / -z here and its
# scaleX scales a (the front-back axis). Values read from the four prefabs:
#   SS: none; WSS: x 0.01 y 0.002; SS_2 (Belerion faces): x 0.01 scaleX 0.96; WSS_2: x 0.02.
HAIR_PLACE = {('SS', False): ((0.0, 0.0, 0.0), 1.0), ('SS', True): ((0.0, -0.01, -0.002), 1.0),
              ('SS_2', False): ((0.0, -0.01, 0.0), 0.96), ('SS_2', True): ((0.0, -0.02, 0.0), 1.0)}
TEX_SIZE = 1024

# War horses (troop list portrait): chars/WarHorse/Model.fbx in bind pose, only the head and the front of the neck.
# The game's coat (ent.HorseView.applyAnimalSkin + prefab.HorseShader) is one texture array; the save's skinData
# values are 1-based (0 / missing = none): coatColor -> WarHorse<n>, coatPattern -> WarHorse_PintoMask<n> painted with
# coat patternColor, faceMark / legMark -> WarHorse_FaceMark<n> / _LegsMark<n> painted with coat 1 (markColorID 0).
# The mane is WarHorseHair<coat>, the pinto pattern there uses WarHorseHair_PintoMask. Mixed here, once, into one
# texture (an approximation of the shader's blend).
HORSE_MODEL = 'chars/WarHorse/Model.fbx'
HORSE_CROP = (2, 0.95)   # head only: keep what is in front of z 0.95 (head at z 1.14, muzzle up to 1.63)
# Ponies (ent.UnitView.applyAnimalSkin): chars/Horse/Model.fbx, the unit's skinTextureIndex n (0-based) swaps
# Horse01_Albedo / Horse01_Fur_Albedo for Horse<n+1, 2 digits>. The pony model faces +x.
PONY_MODEL = 'chars/Horse/Model.fbx'
PONY_CROP = (0, 0.40)    # head only: keep what is in front of x 0.40 (head at x 0.73)


def _qmat(qx, qy, qz):
    w = math.sqrt(max(0.0, 1 - qx * qx - qy * qy - qz * qz))
    x, y, z = qx, qy, qz
    return [[1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w)],
            [2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w)],
            [2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)]]


def _rot(q):
    """Rotation matrix (column vectors) of a Heaps quaternion stored as x, y, z."""
    x, y, z = q
    w = math.sqrt(max(0.0, 1 - x * x - y * y - z * z))
    return [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]


def _joint_bind_pos(joint):
    """Position of a joint in the mesh space: inverse of its inverse-bind transform (rotation + translation)."""
    tp = joint['transpos']
    r, t = _qmat(*tp['quat']), tp['pos']
    return [-sum(t[k] * r[i][k] for k in range(3)) for i in range(3)]


class Preview:
    def __init__(self, gd):
        self.gd = gd
        self._models = {}
        self._tex = {}

    def _model(self, path):
        if path not in self._models:
            b = self.gd._asset(path)
            self._models[path] = (b, hmd.read(b)) if b else None
        return self._models[path]

    def _meshes(self, path, crop=None, tint=None, turn=None, crop_axis=None, source=False):
        m = self._model(path)
        if m is None:
            return []
        b, h = m
        out = []
        for mod in h['models']:
            if mod['geometry'] < 0:
                continue
            g = hmd.geometry(b, h, mod['geometry'])
            pos, nor, uv = g['position'], g.get('normal') or [], g.get('uv') or []
            for k, idx in enumerate(g['indexes']):
                mat = h['materials'][mod['materials'][k]] if k < len(mod['materials']) else {}
                if crop is not None or crop_axis is not None:
                    ax, lim = crop_axis or (1, crop)
                    keep = []
                    for t in range(0, len(idx) - 2, 3):
                        tri = idx[t:t + 3]
                        if all(pos[v * 3 + ax] >= lim for v in tri):
                            keep.extend(tri)
                    idx = keep
                if not idx:
                    continue
                used = sorted(set(idx))
                remap = {v: n for n, v in enumerate(used)}
                P, N, U = [], [], []
                rm = _rot(mod['position']['quat']) if turn is not None else None
                for v in used:
                    x, y, z = pos[v * 3:v * 3 + 3]
                    if turn is not None:
                        (ox, oy, oz), sc = turn
                        a_, b_, c_ = (rm[i][0] * x + rm[i][1] * y + rm[i][2] * z for i in range(3))
                        x, y, z = b_ + ox, c_ + oy, a_ * sc + oz
                    P.extend((round(x, 4), round(y, 4), round(z, 4)))
                    if nor:
                        x, y, z = nor[v * 3:v * 3 + 3]
                        if turn is not None:
                            a_, b_, c_ = (rm[i][0] * x + rm[i][1] * y + rm[i][2] * z for i in range(3))
                            x, y, z = b_, c_, a_
                        N.extend((round(x, 3), round(y, 3), round(z, 3)))
                    if uv:
                        U.extend((round(uv[v * 2], 4), round(uv[v * 2 + 1], 4)))
                tex = mat.get('diffuse') or ''
                low = tex.lower().rsplit('/', 1)[-1]
                if tint == 'hair':  # hair and beard textures are grey; other materials (jewellery) keep their colour
                    t = 'hair' if ('hair' in low or 'beard' in low) else 'none'
                else:
                    t = 'skin' if 'basemesh' in low else 'none'
                out.append({'positions': P, 'normals': N, 'uvs': U, 'indexes': [remap[v] for v in idx],
                            'texture': tex or None, 'normal': mat.get('normal') or None,
                            'props': mat.get('specular') or None, 'tint': t, 'alpha': tint == 'hair'})
                if source:   # where each vertex came from, for the skinning
                    out[-1].update(vertices=used, geometry=mod['geometry'])
        return out

    def _joints(self, path):
        m = self._model(path)
        return next((x['skin']['joints'] for x in m[1]['models'] if x.get('skin')), []) if m else []

    @staticmethod
    def _joint_place(joints, j):
        """(rotation, position) of a joint in the mesh space (row vectors: point x rotation + position). The joints
        of a face's features stand where their parent joint puts them, as in the game: some have no bind pose, and in
        faces 5 and 14 it is up to 2 cm away from the place the game uses."""
        if 'transpos' in j and not FEATURE_JOINT.search(j['name']):
            r = _qmat(*j['transpos']['quat'])
            return [[r[k][i] for k in range(3)] for i in range(3)], _joint_bind_pos(j)
        r, t = _qmat(*j['position']['quat']), j['position']['pos']
        if j['parent'] < 0:
            return r, list(t)
        pr, pt = Preview._joint_place(joints, joints[j['parent']])
        return ([[sum(r[i][k] * pr[k][n] for k in range(3)) for n in range(3)] for i in range(3)],
                [sum(t[k] * pr[k][n] for k in range(3)) + pt[n] for n in range(3)])

    def _beard(self, path, face):
        """A beard's meshes on a face. Every beard was modelled on face 1 and is skinned to its head, jaw, chin,
        cheek and moustache joints (JNT_ChinF01J...). The game (ent.UnitView.applySkin + gfx.SubSkin.linkFollow) makes
        each of them follow the joint of the same name in the unit's own face, F01 becoming F<face>; so does this."""
        meshes = self._meshes(path, tint='hair', source=True)
        mine = self._joints(path)
        theirs = self._joints('chars/Basemesh/ModelFace%d.fbx' % (face + 1)) or self._joints('chars/Basemesh/ModelFace1.fbx')
        named = {j['name']: j for j in theirs}
        move = {}   # bind number -> (rotation, offset) from the beard's mesh space to the face's
        for j in mine:
            if 'transpos' not in j:
                continue
            to = named.get(j['name']) or named.get('%sF%02d%s' % (j['name'][:-4], face + 1, j['name'][-1])) or named.get(HEAD_JOINT)
            if to is None:
                continue
            ra, ta = _qmat(*j['transpos']['quat']), j['transpos']['pos']
            rb, pb = self._joint_place(theirs, to)
            move[j['bind']] = ([[sum(ra[i][k] * rb[k][n] for k in range(3)) for n in range(3)] for i in range(3)],
                               [sum(ta[k] * rb[k][n] for k in range(3)) + pb[n] for n in range(3)])
        return self._skinned(path, meshes, move)

    def _face(self, path, crop):
        """A face's meshes. Its feature joints rest where the game puts them (see _joint_place), which moves the skin
        a little in the faces where that is not the place they were modelled at (5 and 14)."""
        joints, move = self._joints(path), {}
        for j in joints:
            if 'transpos' in j and FEATURE_JOINT.search(j['name']):
                a, b = _joint_bind_pos(j), self._joint_place(joints, j)[1]
                if max(abs(a[n] - b[n]) for n in range(3)) > 0.004:
                    move[j['bind']] = (STILL[0], [b[n] - a[n] for n in range(3)])
        return self._skinned(path, self._meshes(path, crop=crop, source=True), move)

    def _skinned(self, path, meshes, move):
        """Moves the vertices with their joints: move = {bind number: (rotation, offset)}; other joints stay still."""
        b, h = self._model(path)
        weights = {m['geometry']: hmd.skin_weights(b, h, m['geometry']) for m in h['models'] if m['geometry'] >= 0}
        for x in meshes:
            w = weights[x.pop('geometry')]
            P, N = x['positions'], x['normals']
            for n, v in enumerate(x.pop('vertices')):
                if not any(bind in move for bind, k in w[v]):
                    continue
                p, q = P[n * 3:n * 3 + 3], N[n * 3:n * 3 + 3]
                np, nq = [0.0] * 3, [0.0] * 3
                for bind, k in w[v]:
                    r, t = move.get(bind, STILL)
                    for c in range(3):
                        np[c] += k * (p[0] * r[0][c] + p[1] * r[1][c] + p[2] * r[2][c] + t[c])
                        if q:
                            nq[c] += k * (q[0] * r[0][c] + q[1] * r[1][c] + q[2] * r[2][c])
                P[n * 3:n * 3 + 3] = [round(c, 4) for c in np]
                if q:
                    N[n * 3:n * 3 + 3] = [round(c, 3) for c in nq]
        return meshes

    def piece(self, kind, woman, n, face=None):
        """One piece of the head, in the face's mesh space except hair (centred on the head joint: the client moves
        it to the face's 'head'). kind face / hair / beard, n = the save value (face, hair, beard index)."""
        w = 'W' if woman else ''
        if kind == 'face':
            path = 'chars/Basemesh/ModelFace%d%s.fbx' % (n + 1, w)
            fm = self._model(path)
            if fm is None:
                raise ValueError('face model %s not found' % path)
            joints = next((m['skin']['joints'] for m in fm[1]['models'] if m.get('skin')), [])
            hj = next((j for j in joints if j['name'] == HEAD_JOINT and 'transpos' in j), None)
            head = _joint_bind_pos(hj) if hj else [0.0, 1.58, 0.0]
            return {'meshes': self._face(path, head[1] - CROP_BELOW), 'head': [round(v, 4) for v in head]}
        if kind == 'hair':
            path = 'chars/Hair/Hair%d%s.fbx' % (n + 1, w)
            if self._model(path) is None:
                path = 'chars/Hair/Hair%d.fbx' % (n + 1)
            prefab = self.gd.face_prefab(face) if face is not None else 'SS'
            place = HAIR_PLACE.get((prefab, bool(woman)), HAIR_PLACE[('SS', bool(woman))])
            return {'meshes': self._meshes(path, tint='hair', turn=place)}
        if kind == 'beard':
            path = 'chars/Hair/Beard%d.fbx' % (n + 1)
            return {'meshes': self._beard(path, face or 0)}
        raise ValueError('unknown piece %s' % kind)

    def animal(self, look, body=False):
        """War horse (look.horse: the save's skinData coat values) or pony (look.pony: skinTextureIndex 'tex'):
        {'meshes', 'head', 'box'}; the head only (troop list portrait) or the whole animal (Appearance preview)."""
        def n(k, lo=0):
            try:
                return max(lo, int(look.get(k) or 0))
            except (TypeError, ValueError):
                return lo
        pony = bool(look.get('pony'))
        path = PONY_MODEL if pony else HORSE_MODEL
        m = self._model(path)
        if m is None:
            raise ValueError('model %s not found' % path)
        joints = next((x['skin']['joints'] for x in m[1]['models'] if x.get('skin')), [])
        hj = next((j for j in joints if j['name'] == HEAD_JOINT and 'transpos' in j), None)
        head = _joint_bind_pos(hj) if hj else ([0.73, 1.69, 0.0] if pony else [0.0, 1.78, 1.14])
        crop = None if body else (PONY_CROP if pony else HORSE_CROP)
        meshes = self._meshes(path, crop_axis=crop)
        coat = '%d_%d_%d_%d_%d' % (n('coatColor', 1), n('coatPattern'), n('patternColor', 1), n('faceMark'), n('legMark'))
        for x in meshes:
            low = (x['texture'] or '').lower()
            name = low.rsplit('/', 1)[-1]
            x['tint'] = 'none'
            if pony:
                x['alpha'] = '_fur_' in name
                if x['texture'] and name.startswith('horse01_'):
                    x['texture'] = x['texture'].replace('Horse01_', 'Horse%02d_' % (n('tex') + 1))
            else:
                x['alpha'] = 'warhorsehair' in low
                if 'warhorsehair' in low:
                    x['texture'] = 'horsemane:' + coat
                elif name.startswith('warhorse1_'):
                    x['texture'] = 'horsecoat:' + coat
        pts = [p for x in meshes for p in zip(x['positions'][0::3], x['positions'][1::3], x['positions'][2::3])]
        box = [[round(min(p[i] for p in pts), 3) for i in range(3)], [round(max(p[i] for p in pts), 3) for i in range(3)]]
        return {'meshes': meshes, 'head': [round(v, 4) for v in head], 'box': box}

    def animal_counts(self):
        """How many coats, pinto patterns, marks (war horses) and pony coats the game files have (the game counts
        them the same way, from the files)."""
        if not hasattr(self, '_counts'):
            def count(fmt):
                k = 0
                while self.gd._asset(fmt % (k + 1)):
                    k += 1
                return k
            self._counts = {'coats': count('chars/WarHorse/WarHorse%d_Albedo_1K.png'),
                            'patterns': count('chars/WarHorse/WarHorse_PintoMask%d_1K.png'),
                            'face_marks': count('chars/WarHorse/WarHorse_FaceMark%d_1K.png'),
                            'leg_marks': count('chars/WarHorse/WarHorse_LegsMark%d_1K.png'),
                            'pony_coats': count('chars/Horse/Horse%02d_Albedo_1K.png')}
        return self._counts

    def _horse_texture(self, kind, key):
        from PIL import Image, ImageChops
        base, pattern, pcol, face, leg = (int(v) for v in key.split('_'))

        def img(path, mode='RGBA'):
            b = self.gd._asset(path)
            if not b:
                return None
            im = Image.open(io.BytesIO(b)).convert(mode)
            return im.resize((TEX_SIZE, TEX_SIZE), Image.LANCZOS) if im.size != (TEX_SIZE, TEX_SIZE) else im

        if kind == 'horsecoat':
            out = img('chars/WarHorse/WarHorse%d_Albedo_1K.png' % base)
            if out is None:
                return None
            layers = []
            if pattern:
                layers.append(('chars/WarHorse/WarHorse%d_Albedo_1K.png' % pcol,
                               'chars/WarHorse/WarHorse_PintoMask%d_1K.png' % pattern))
            if face:
                layers.append(('chars/WarHorse/WarHorse1_Albedo_1K.png', 'chars/WarHorse/WarHorse_FaceMark%d_1K.png' % face))
            if leg:
                layers.append(('chars/WarHorse/WarHorse1_Albedo_1K.png', 'chars/WarHorse/WarHorse_LegsMark%d_1K.png' % leg))
        else:
            out = img('chars/WarHorse/WarHorseHair%d_Albedo_256.png' % base)
            if out is None:
                return None
            layers = [('chars/WarHorse/WarHorseHair%d_Albedo_256.png' % pcol,
                       'chars/WarHorse/WarHorseHair_PintoMask_256.png')] if pattern else []
        for col, mask in layers:
            c, mk = img(col), img(mask, 'L')
            if c is None or mk is None:
                continue
            a = out.getchannel('A')
            out = Image.composite(c, out, mk)
            out.putalpha(a)   # the mane keeps its strands
        o = io.BytesIO()
        out.save(o, 'PNG', compress_level=1)
        return o.getvalue()

    def dds(self, path):
        """The texture as the game ships it (DXT1 / DXT5 with its smaller copies), without the copies over TEX_SIZE:
        the graphics card reads it as it is. None when it is of another kind."""
        b = None if ':' in path else self.gd._asset(path)
        if not b or b[:4] != b'DDS ' or b[84:88] not in (b'DXT1', b'DXT5'):
            return None
        h, w = struct.unpack('<II', b[12:20])
        mips, block, at = struct.unpack('<I', b[28:32])[0], 8 if b[84:88] == b'DXT1' else 16, 128
        while max(w, h) > TEX_SIZE and mips > 1:
            at += max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * block
            w, h, mips = max(1, w // 2), max(1, h // 2), mips - 1
        head = b[:12] + struct.pack('<II', h, w) + b[20:28] + struct.pack('<I', mips) + b[32:128]
        return bytes(head) + b[at:]

    def texture(self, path):
        """PNG bytes of a model texture, downscaled to TEX_SIZE (the game ships 1K-4K ones)."""
        if path not in self._tex and path.split(':', 1)[0] in ('horsecoat', 'horsemane'):
            kind, key = path.split(':', 1)
            self._tex[path] = self._horse_texture(kind, key)
        if path not in self._tex:
            from PIL import Image
            b = self.gd._asset(path)
            if not b:
                self._tex[path] = None
            else:
                im = Image.open(io.BytesIO(b)).convert('RGBA')
                if max(im.size) > TEX_SIZE:
                    im = im.resize((TEX_SIZE, TEX_SIZE), Image.LANCZOS)
                o = io.BytesIO()
                im.save(o, 'PNG', compress_level=1)
                self._tex[path] = o.getvalue()
        return self._tex[path]
