"""Reader for Heaps HMD models (the game's chars/*.fbx files are HMD v6, converted by the Heaps engine).

Written from the public format description in HeapsIO/heaps (MIT): hxd/fmt/hmd/Reader.hx (header),
hxd/fmt/hmd/Library.hx (vertex/index buffers) and hxd/BufferFormat.hx (input types and precisions).
Only what a static preview needs: geometries, materials, models (with their positions); skins are parsed to stay in
step with the stream but their joints are not used (the bind pose of the vertex data is drawn as is).
"""
import struct

DFLOAT, DVEC2, DVEC3, DVEC4, DBYTES4, DMAT3X4, DMAT4 = 1, 2, 3, 4, 9, 12, 16
F32, F16, U8, S8 = 0, 1, 2, 3
PREC_SIZE = [4, 2, 1, 1]
PROPS = {0: 'CameraFOVY', 2: 'HasExtraTextures', 3: 'FourBonesByVertex', 4: 'HasLod', 5: 'HasCollider',
         6: 'HasColliders', 7: 'HasCustomCollider'}


class _In:
    def __init__(self, b, pos=0):
        self.b, self.p = b, pos

    def byte(self):
        v = self.b[self.p]
        self.p += 1
        return v

    def i32(self):
        v = struct.unpack_from('<i', self.b, self.p)[0]
        self.p += 4
        return v

    def u16(self):
        v = struct.unpack_from('<H', self.b, self.p)[0]
        self.p += 2
        return v

    def f32(self, n=1):
        v = struct.unpack_from('<%df' % n, self.b, self.p)
        self.p += 4 * n
        return v if n > 1 else v[0]

    def string(self, n):
        v = self.b[self.p:self.p + n].decode('utf-8', 'replace')
        self.p += n
        return v

    def name(self):
        n = self.byte()
        return None if n == 0xFF else self.string(n)


def _props(i, version):
    if version == 1:
        return []
    out = []
    for _ in range(i.byte()):
        k = i.byte()
        if k == 1:
            raise ValueError('obsolete HMD property HasMaterialFlags')
        if k not in PROPS:
            raise ValueError('unknown HMD property %d' % k)
        out.append(PROPS[k])
        if k == 0:
            i.f32()
    return out


def _position(i, scale=True):
    x, y, z, qx, qy, qz = i.f32(6)
    sx, sy, sz = i.f32(3) if scale else (1.0, 1.0, 1.0)
    return {'pos': (x, y, z), 'quat': (qx, qy, qz), 'scale': (sx, sy, sz)}


def _format(i):
    stride = i.byte()
    inputs, off, total = [], 0, 0
    for _ in range(i.byte()):
        name = i.name()
        t = i.byte()
        typ, prec = t & 15, t >> 4
        size = 1 if typ == DBYTES4 else typ
        inputs.append({'name': name, 'type': typ, 'prec': prec, 'size': size, 'offset': off})
        total += size
        off += size * PREC_SIZE[prec]
        if off & 3:
            off += 4 - (off & 3)
    if total != stride:
        raise ValueError('HMD vertex format stride mismatch')
    return inputs, off


def _skin(i, version):
    name = i.name()
    if name is None:
        return None
    _props(i, version)
    joints = []
    for _ in range(i.u16()):
        _props(i, version)
        jn = i.name()
        pid = i.u16()
        scale = bool(pid & 0x8000)
        j = {'name': jn, 'parent': (pid & 0x7FFF) - 1, 'position': _position(i, scale)}
        bind = i.u16() - 1   # the number the vertices use for this joint
        if bind >= 0:
            j['bind'] = bind
            j['transpos'] = _position(i, scale)
        joints.append(j)
    for _ in range(i.byte()):
        i.byte()
        for _ in range(i.byte()):
            i.u16()
    return {'name': name, 'joints': joints}


def read(b):
    """Header of an HMD file: {version, geometries, materials, models, data_pos}."""
    i = _In(b)
    if b[:3] != b'HMD':
        raise ValueError('not an HMD model')
    i.p = 3
    version = i.byte()
    if version > 6:
        raise ValueError('HMD v%d is newer than this reader' % version)
    data_pos = i.i32()
    _props(i, version)
    geoms = []
    for _ in range(i.i32()):
        _props(i, version)
        vcount = i.i32()
        fmt, stride = _format(i)
        vpos = i.i32()
        n = i.byte()
        if n == 0xFF:
            n = i.i32()
        icounts = [i.i32() for _ in range(n)]
        ipos = i.i32()
        i.f32(6)  # bounds
        geoms.append({'vcount': vcount, 'format': fmt, 'stride': stride, 'vpos': vpos, 'icounts': icounts,
                      'ipos': ipos})
    mats = []
    for _ in range(i.i32()):
        mp = _props(i, version)
        m = {'name': i.name(), 'diffuse': i.name()}
        i.byte(); i.byte(); i.f32()  # blend mode, old culling, old killalpha
        if 'HasExtraTextures' in mp:
            m['specular'] = i.name()
            m['normal'] = i.name()
        mats.append(m)
    models = []
    for _ in range(i.i32()):
        mp = _props(i, version)
        m = {'name': i.name(), 'parent': i.i32() - 1, 'follow': i.name(), 'position': _position(i),
             'geometry': i.i32() - 1}
        models.append(m)
        if m['geometry'] < 0:
            continue
        n = i.byte()
        if n == 0xFF:
            n = i.i32()
        m['materials'] = [i.i32() for _ in range(n)]
        m['skin'] = _skin(i, version)
        if 'HasLod' in mp:
            m['lods'] = [i.i32() for _ in range(i.i32())]
        if 'HasCollider' in mp:
            i.i32()
        if 'HasColliders' in mp:
            for _ in range(i.i32()):
                i.i32()
    return {'version': version, 'geometries': geoms, 'materials': mats, 'models': models, 'data_pos': data_pos}


def _values(b, base, inp):
    prec, n = inp['prec'], inp['size']
    if prec == F32:
        return struct.unpack_from('<%df' % n, b, base)
    if prec == F16:
        return struct.unpack_from('<%de' % n, b, base)
    raw = b[base:base + n]
    if prec == U8:
        return tuple(v / 255 for v in raw)
    return tuple(-(0x7F - (v & 0x7F)) / 128 if v & 0x80 else (v & 0x7F) / 128 for v in raw)  # S8


def skin_weights(b, h, g):
    """Per vertex, [(joint 'bind' number, weight), ...] of a skinned geometry."""
    geo = h['geometries'][g]
    base = h['data_pos'] + geo['vpos']
    inp = {x['name']: x for x in geo['format']}
    if 'weights' not in inp or 'indexes' not in inp:
        return []
    out = []
    for v in range(geo['vcount']):
        at = base + v * geo['stride']
        w = _values(b, at + inp['weights']['offset'], inp['weights'])
        joints = b[at + inp['indexes']['offset']:at + inp['indexes']['offset'] + len(w)]
        out.append([(j, x) for j, x in zip(joints, w) if x > 0])
    return out


def geometry(b, h, g, wanted=('position', 'normal', 'uv')):
    """{input name: flat list of floats, 'indexes': [[...] per material]} of one geometry."""
    geo = h['geometries'][g]
    base = h['data_pos'] + geo['vpos']
    out = {}
    for inp in geo['format']:
        if inp['name'] not in wanted:
            continue
        vals = []
        for v in range(geo['vcount']):
            vals.extend(_values(b, base + v * geo['stride'] + inp['offset'], inp))
        out[inp['name']] = vals
    small = geo['vcount'] <= 0x10000
    p = h['data_pos'] + geo['ipos']
    idx = []
    for c in geo['icounts']:
        idx.append(list(struct.unpack_from('<%d%s' % (c, 'H' if small else 'I'), b, p)))
        p += c * (2 if small else 4)
    out['indexes'] = idx
    return out
