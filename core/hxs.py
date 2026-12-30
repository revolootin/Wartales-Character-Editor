"""Reader for the hxbit "HXS" stream inside a Wartales save body.

Written from the public hxbit format (HeapsIO/hxbit, MIT licence, Nicolas Cannasse): the header lists every class,
enum and struct used by the save, followed by their schemas (field names and types). This module reads those schemas
from the save itself, so a game update that adds or moves fields does not need a code change here.

Primitive encodings (hxbit Serializer):
  Int     one byte 0..0x7F, or 0x80 + int32 little endian
  Float   float32, Double float64, Int64 8 bytes, Bool one byte
  String  Int(len+1) + utf8 bytes, 0 = null           (Bytes the same)
  Array   Int(count+1) + items, 0 = null              (Vector the same)
  Map     Int(count+1) + key/value pairs, 0 = null
  CLID    two bytes, big endian
  Ref     Int uid (0 = null); the first time a uid appears its body follows (with a CLID first when the class is
          part of a hierarchy, i.e. its schema is not final)
  Enum    byte index+1 (0 = null), then the constructor arguments
  Anonymous object: Int(bits+1) where bit i = i-th nullable field present, then the fields (0 = null)
"""
import struct
import zlib

# hxbit.Macros.PropTypeDesc constructors, in declaration order (enum byte = index + 1)
PTD = ['Int', 'Float', 'Bool', 'String', 'Bytes', 'Serializable', 'Enum', 'Map', 'Array', 'Obj', 'Alias', 'Vector',
       'Null', 'Unknown', 'Dynamic', 'Int64', 'Flags', 'Custom', 'SerInterface', 'OldStruct', 'AliasCDB', 'NoSave',
       'Struct', 'Double', 'RPC']


class Bad(Exception):
    """The stream does not match what the schemas say."""


class Stream:
    def __init__(self, b, pos=0):
        self.b, self.p = b, pos

    def byte(self):
        v = self.b[self.p]
        self.p += 1
        return v

    def int(self):
        v = self.byte()
        if v == 0x80:
            v, = struct.unpack_from('<i', self.b, self.p)
            self.p += 4
        return v

    def int32(self):
        v, = struct.unpack_from('<i', self.b, self.p)
        self.p += 4
        return v

    def float(self):
        v, = struct.unpack_from('<f', self.b, self.p)
        self.p += 4
        return v

    def double(self):
        v, = struct.unpack_from('<d', self.b, self.p)
        self.p += 8
        return v

    def int64(self):
        v, = struct.unpack_from('<q', self.b, self.p)
        self.p += 8
        return v

    def string(self):
        n = self.int()
        if n == 0:
            return None
        s = self.b[self.p:self.p + n - 1]
        self.p += n - 1
        return s.decode('utf-8', 'surrogateescape')

    def bytes_(self):
        n = self.int()
        if n == 0:
            return None
        s = self.b[self.p:self.p + n - 1]
        self.p += n - 1
        return s

    def clid(self):
        v = (self.b[self.p] << 8) | self.b[self.p + 1]
        self.p += 2
        return v


def clid_hash(name):
    """hxbit Serializer.hash: the 2-byte id written before a hierarchy class body."""
    v = 1
    for ch in name:
        v = (v * 223 + ord(ch)) & 0xFFFFFFFF
    v = v - (1 << 32) if v & 0x80000000 else v  # Std.int on a 32-bit int
    return 1 + ((v & 0x3FFFFFFF) % 65423)


def read_type(s):
    """One PropTypeDesc value -> tuple (kind, *args) or None."""
    k = s.byte()
    if k == 0:
        return None
    if k > len(PTD):
        raise Bad('unknown type tag %d at %d' % (k, s.p - 1))
    n = PTD[k - 1]
    if n in ('Serializable', 'Enum', 'SerInterface', 'Struct'):
        return (n, s.string())
    if n == 'Map':
        return (n, read_type(s), read_type(s))
    if n in ('Array', 'Alias', 'Vector', 'Null', 'Flags', 'AliasCDB', 'NoSave'):
        return (n, read_type(s))
    if n == 'Obj':
        cnt = s.int()
        fields = []
        for _ in range(max(cnt - 1, 0)):
            bits = s.int() - 1  # {name, opt, type} (fields in that order); name and type nullable
            name = s.string() if bits & 1 else None
            opt = s.byte() != 0
            t = read_type(s) if bits & 2 else None
            fields.append((name, t, opt))
        return (n, fields)
    if n == 'OldStruct':
        name = s.string()
        cnt = s.int()
        fields = []
        for _ in range(max(cnt - 1, 0)):
            bits = s.int() - 1
            fname = s.string() if bits & 1 else None
            t = read_type(s) if bits & 2 else None
            fields.append((fname, t))
        return (n, name, fields)
    if n == 'RPC':
        raise Bad('RPC type in a save schema')
    return (n,)


def type_str(t):
    if t is None:
        return 'null'
    n = t[0]
    if n in ('Serializable', 'Enum', 'SerInterface', 'Struct'):
        return '%s(%s)' % ({'Serializable': 'Ser', 'SerInterface': 'SerI'}.get(n, n), t[1])
    if n == 'Map':
        return 'Map<%s,%s>' % (type_str(t[1]), type_str(t[2]))
    if n in ('Array', 'Alias', 'Vector', 'Null', 'Flags', 'AliasCDB', 'NoSave'):
        return '%s<%s>' % (n, type_str(t[1]))
    if n == 'Obj':
        return '{%s}' % ', '.join('%s%s:%s' % ('?' if o else '', a, type_str(b)) for a, b, o in t[1])
    return n


class Header:
    """Class / enum / struct list and their schemas, read from the save."""

    def __init__(self, body):
        s = Stream(body)
        if s.string() != 'HXS':
            raise Bad('not an HXS stream')
        if s.byte() != 1:
            raise Bad('unsupported HXS version')
        self.entries = []  # (name, index, crc)
        while True:
            name = s.string()
            if name is None:
                break
            self.entries.append((name, s.clid(), s.int32()))
        size = s.int()
        start = s.p
        self.schemas = {}  # name -> dict(final, fields=[(name, type)])
        self.raw = {}      # name -> schema record bytes (uid, final, names, types), written back as they were
        self.added = []    # classes added by the editor (see add_class)
        for name, idx, crc in self.entries:
            b0 = s.p
            uid = s.int()
            if uid == 0:
                raise Bad('null schema for %s' % name)
            final = s.byte() != 0
            names = [s.string() for _ in range(max(s.int() - 1, 0))]
            types = [read_type(s) for _ in range(max(s.int() - 1, 0))]
            self.schemas[name] = {'final': final, 'fields': list(zip(names, types)), 'index': idx}
            self.raw[name] = body[b0:s.p]
        if s.p != start + size:
            raise Bad('schema data size %d, read %d' % (size, s.p - start))
        self.content = s.p
        # endSave lists classes first, by increasing class index (the first one may be index 0), then enums and
        # structs with index 0
        ncls, last = 0, -1
        for n, i, c in self.entries:
            if i <= last:
                break
            ncls, last = ncls + 1, i
        self.classes = [n for n, i, c in self.entries[:ncls]]
        self.by_index = {self.schemas[n]['index']: n for n in self.classes}
        self.enums = {n: self.schemas[n] for n, i, c in self.entries[ncls:]}
        self.by_hash = {}
        for n in self.classes:
            self.by_hash.setdefault(clid_hash(n), []).append(n)

    def add_class(self, name, fields, final=False):
        """Declare a class the save never used, so objects of it can be written. The game's hxbit loader finds every
        class of the header by NAME and compares the schema checksum (crc32 of byte 0 + the schema record, the same as
        hxbit Schema.checkSum); the index is only a key inside this file, so a free one is taken between the classes."""
        if name in self.schemas:
            return
        used = {self.schemas[n]['index'] for n in self.classes}
        start = self.schemas['st.Item']['index'] + 1 if 'st.Item' in self.schemas else 1  # near the item classes
        idx = next(i for i in list(range(start, 0xFFFF)) + list(range(1, start)) if i not in used)
        rec = bytearray()
        rec.append(1)  # schema uid (every schema record of a save uses 1: the loader forgets it after reading)
        rec.append(1 if final else 0)
        wint_to(rec, len(fields) + 1)
        for n, t in fields:
            wstr_to(rec, n)
        wint_to(rec, len(fields) + 1)
        for n, t in fields:
            write_type(rec, t)
        crc = zlib.crc32(b'\x00' + bytes(rec[1:]))
        crc = crc - (1 << 32) if crc >= 1 << 31 else crc
        self.schemas[name] = {'final': final, 'fields': list(fields), 'index': idx}
        self.raw[name] = bytes(rec)
        self.classes.append(name)
        self.by_index[idx] = name
        self.by_hash.setdefault(clid_hash(name), []).append(name)
        self.entries.insert(len(self.classes) - 1, (name, idx, crc))
        self.added.append(name)

    def add_enum(self, name, cases):
        """Declare an enum the save never used (cases without arguments only): listed after the classes, index 0."""
        if name in self.schemas:
            return
        rec = bytearray((1, 0))
        wint_to(rec, len(cases) + 1)
        for n in cases:
            wstr_to(rec, n)
        wint_to(rec, len(cases) + 1)
        for _ in cases:
            write_type(rec, None)
        crc = zlib.crc32(b'\x00' + bytes(rec[1:]))
        crc = crc - (1 << 32) if crc >= 1 << 31 else crc
        self.schemas[name] = self.enums[name] = {'final': False, 'fields': [(n, None) for n in cases], 'index': 0}
        self.raw[name] = bytes(rec)
        self.entries.append((name, 0, crc))
        self.added.append(name)

    def bytes(self, original):
        """Header bytes: the original ones when nothing was added, else rebuilt (classes by increasing index first)."""
        if not self.added:
            return original[:self.content]
        out = bytearray()
        wstr_to(out, 'HXS')
        out.append(1)
        ncls = len(self.classes)
        cls = sorted(self.entries[:ncls], key=lambda e: e[1])
        for name, idx, crc in cls + self.entries[ncls:]:
            wstr_to(out, name)
            out += bytes([idx >> 8, idx & 0xFF])
            out += struct.pack('<i', crc)
        out.append(0)
        blob = b''.join(self.raw[n] for n, i, c in cls + self.entries[ncls:])
        wint_to(out, len(blob))
        out += blob
        return bytes(out)


def wint_to(out, v):
    if 0 <= v < 0x80:
        out.append(v)
    else:
        out.append(0x80)
        out += struct.pack('<i', v)


def wstr_to(out, s):
    if s is None:
        out.append(0)
    else:
        b = s.encode('utf-8', 'surrogateescape')
        wint_to(out, len(b) + 1)
        out += b


def write_type(out, t):
    """Inverse of read_type."""
    if t is None:
        out.append(0)
        return
    n = t[0]
    out.append(PTD.index(n) + 1)
    if n in ('Serializable', 'Enum', 'SerInterface', 'Struct'):
        wstr_to(out, t[1])
    elif n == 'Map':
        write_type(out, t[1])
        write_type(out, t[2])
    elif n in ('Array', 'Alias', 'Vector', 'Null', 'Flags', 'AliasCDB', 'NoSave'):
        write_type(out, t[1])
    elif n == 'Obj':
        wint_to(out, len(t[1]) + 1)
        for name, ft, opt in t[1]:
            wint_to(out, (1 if name is not None else 0) + (2 if ft is not None else 0) + 1)
            if name is not None:
                wstr_to(out, name)
            out.append(1 if opt else 0)
            if ft is not None:
                write_type(out, ft)
    elif n in ('OldStruct', 'RPC'):
        raise Bad('cannot write a %s type' % n)


class Value:
    """A field value with its byte range [b, e) in the body."""
    __slots__ = ('v', 'b', 'e')

    def __init__(self, v, b, e):
        self.v, self.b, self.e = v, b, e

    def __repr__(self):
        return 'Value(%r @%d-%d)' % (self.v, self.b, self.e)


class Obj:
    """One serialized object: class name, uid, byte range of its whole record, fields (name -> Value)."""
    __slots__ = ('cls', 'uid', 'b', 'e', 'f')

    def __init__(self, cls, uid, b):
        self.cls, self.uid, self.b, self.e, self.f = cls, uid, b, None, {}

    def __getitem__(self, k):
        return self.f[k].v

    def get(self, k, d=None):
        x = self.f.get(k)
        return d if x is None else x.v

    def __repr__(self):
        return '<%s #%d>' % (self.cls, self.uid)


class Ref:
    """A reference to an object (uid) whose body was written elsewhere (earlier) in the stream."""
    __slots__ = ('uid',)

    def __init__(self, uid):
        self.uid = uid

    def __repr__(self):
        return 'Ref(%d)' % self.uid


class Arr(list):
    """Array / Map value: items plus the byte span of each item (for a Map, of each key+value pair)."""
    __slots__ = ('spans', 'head')


class Walk:
    """Reads the whole object graph of a save body.
    objs: uid -> Obj (in stream order); refs: list of (uid, b, e) for every bare reference to an earlier body."""

    def __init__(self, body, header=None):
        self.b = body
        self.h = header or Header(body)
        self.s = Stream(body, self.h.content)
        self.objs = {}
        self.refs = []

    def run(self):
        root = self.anyref() if False else self.known(None)
        self.root = root
        if self.s.p != len(self.b):
            raise Bad('walk ended at %d of %d' % (self.s.p, len(self.b)))
        return root

    # --- references
    def _body(self, cls, uid, start):
        o = Obj(cls, uid, start)
        self.objs[uid] = o
        sc = self.h.schemas.get(cls)
        if sc is None:
            raise Bad('class %s has no schema' % cls)
        for name, t in sc['fields']:
            b = self.s.p
            v = self.value(t)
            o.f[name] = Value(v, b, self.s.p)
        o.e = self.s.p
        return o

    def known(self, cls):
        start = self.s.p
        uid = self.s.int()
        if uid == 0:
            return None
        if uid in self.objs:
            self.refs.append((uid, start, self.s.p))
            return Ref(uid)
        sc = self.h.schemas.get(cls) if cls else None
        if sc is None or not sc['final']:
            h = self.s.clid()
            names = self.h.by_hash.get(h)
            if not names:
                raise Bad('unknown class id %d at %d (declared %s)' % (h, self.s.p - 2, cls))
            if len(names) > 1:
                raise Bad('class id %d is ambiguous: %s' % (h, names))
            cls = names[0]
        return self._body(cls, uid, start)

    def anyref(self):
        start = self.s.p
        uid = self.s.int()
        if uid == 0:
            return None
        if uid in self.objs:
            self.refs.append((uid, start, self.s.p))
            return Ref(uid)
        idx = self.s.clid()
        cls = self.h.by_index.get(idx)
        if cls is None:
            raise Bad('unknown class index %d at %d' % (idx, self.s.p - 2))
        return self._body(cls, uid, start)

    # --- values
    def value(self, t):
        s = self.s
        if t is None:
            raise Bad('null type')
        k = t[0]
        if k == 'Int':
            return s.int()
        if k == 'Flags':
            return s.int()
        if k == 'Float':
            return s.float()
        if k == 'Double':
            return s.double()
        if k == 'Int64':
            return s.int64()
        if k == 'Bool':
            return s.byte() != 0
        if k == 'String':
            return s.string()
        if k == 'Bytes':
            return s.bytes_()
        if k in ('Alias', 'AliasCDB'):
            return self.value(t[1])
        if k == 'NoSave':
            return None
        if k == 'Null':
            return self.value(t[1]) if s.byte() else None
        if k in ('Array', 'Vector', 'Map'):
            h0 = s.p
            n = s.int()
            if n == 0:
                return None
            out = Arr()
            out.head, out.spans = (h0, s.p), []
            for _ in range(n - 1):
                b = s.p
                if k == 'Map':
                    kv = self.value(t[1])
                    out.append((kv, self.value(t[2])))
                else:
                    out.append(self.value(t[1]))
                out.spans.append((b, s.p))
            return out
        if k == 'Serializable':
            return self.known(t[1])
        if k == 'SerInterface':
            return self.anyref()
        if k == 'Enum':
            return self.enum(t[1])
        if k == 'Obj':
            bits = s.int()
            if bits == 0:
                return None
            bits -= 1
            out, i = {}, 0
            for name, ft, opt in t[1]:
                if nullable(ft):
                    present = bits & (1 << i)
                    i += 1
                    if not present:
                        out[name] = None
                        continue
                out[name] = self.value(ft)
            return out
        if k == 'Dynamic':
            return self.dynamic()
        raise Bad('type %s not supported at %d' % (type_str(t), s.p))

    def enum(self, name):
        s = self.s
        i = s.byte()
        if i == 0:
            return None
        sc = self.h.enums.get(name)
        if sc is None:
            raise Bad('enum %s has no schema' % name)
        if i > len(sc['fields']):
            raise Bad('enum %s index %d out of range at %d' % (name, i, s.p - 1))
        cname, args = sc['fields'][i - 1]
        if args is None:
            return cname
        return (cname, [self.value(ft) for an, ft, opt in args[1]])

    def dynamic(self):
        s = self.s
        k = s.byte()
        if k == 0:
            return None
        if k in (1, 2):
            return k == 2
        if k == 3:
            return s.int()
        if k == 4:
            return s.float()
        if k == 5:
            return {s.string(): self.dynamic() for _ in range(s.int())}
        if k == 6:
            return s.string()
        if k == 7:
            return [self.dynamic() for _ in range(s.int())]
        if k == 8:
            return s.bytes_()
        if k == 9:
            return self.anyref()
        if k == 10:
            en = s.string()
            return Dyn(10, (en, self.enum(en)))
        raise Bad('dynamic tag %d at %d' % (k, s.p - 1))


def nullable(t):
    """hxbit Macros.isNullable: which anonymous-object fields get a presence bit."""
    if t is None:
        return True
    if t[0] in ('Int', 'Float', 'Double', 'Bool', 'Flags', 'Int64'):
        return False
    if t[0] in ('Alias', 'AliasCDB', 'NoSave'):
        return nullable(t[1])
    return True


class Writer:
    """Writes an object graph back to an HXS body (header kept as it is).

    The body of an object is written where the object is met the first time in stream order; every later mention is
    its bare uid. So the graph can be changed freely (objects added, moved, removed) and the stream stays valid.
    Unchanged graphs give back the original bytes (checked on every save the tests could find)."""

    def __init__(self, header, objs, head_bytes):
        self.h, self.objs, self.head = header, objs, head_bytes
        self.done = set()
        self.out = bytearray()

    def run(self, root):
        self.out += self.head
        self.ser(root, ('Serializable', None))
        return bytes(self.out)

    def wint(self, v):
        if 0 <= v < 0x80:
            self.out.append(v)
        else:
            self.out.append(0x80)
            self.out += struct.pack('<i', v)

    def wstr(self, s):
        if s is None:
            self.out.append(0)
        else:
            b = s.encode('utf-8', 'surrogateescape')
            self.wint(len(b) + 1)
            self.out += b

    def ser(self, v, t):
        if v is None:
            self.out.append(0)
            return
        uid = v.uid
        self.wint(uid)
        if uid in self.done:
            return
        o = self.objs[uid]
        self.done.add(uid)
        sc = self.h.schemas[o.cls]
        if t[0] == 'SerInterface':
            i = sc['index']
            self.out += bytes([i >> 8, i & 0xFF])
        else:
            decl = self.h.schemas.get(t[1]) if t[1] else None
            if decl is None or not decl['final']:
                hh = clid_hash(o.cls)
                self.out += bytes([hh >> 8, hh & 0xFF])
        for name, ft in sc['fields']:
            self.value(o.f[name].v, ft)

    def value(self, v, t):
        k = t[0]
        out = self.out
        if k in ('Int', 'Flags'):
            self.wint(v)
        elif k == 'Float':
            out += struct.pack('<f', v)
        elif k == 'Double':
            out += struct.pack('<d', v)
        elif k == 'Int64':
            out += struct.pack('<q', v)
        elif k == 'Bool':
            out.append(1 if v else 0)
        elif k == 'String':
            self.wstr(v)
        elif k == 'Bytes':
            if v is None:
                out.append(0)
            else:
                self.wint(len(v) + 1)
                out += v
        elif k in ('Alias', 'AliasCDB'):
            self.value(v, t[1])
        elif k == 'NoSave':
            pass
        elif k == 'Null':
            if v is None:
                out.append(0)
            else:
                out.append(1)
                self.value(v, t[1])
        elif k in ('Array', 'Vector'):
            if v is None:
                out.append(0)
            else:
                self.wint(len(v) + 1)
                for x in v:
                    self.value(x, t[1])
        elif k == 'Map':
            if v is None:
                out.append(0)
            else:
                self.wint(len(v) + 1)
                for kk, vv in v:
                    self.value(kk, t[1])
                    self.value(vv, t[2])
        elif k in ('Serializable', 'SerInterface'):
            self.ser(v, t)
        elif k == 'Enum':
            self.enum(v, t[1])
        elif k == 'Obj':
            if v is None:
                out.append(0)
                return
            bits, i = 0, 0
            for name, ft, opt in t[1]:
                if nullable(ft):
                    if v.get(name) is not None:
                        bits |= 1 << i
                    i += 1
            self.wint(bits + 1)
            for name, ft, opt in t[1]:
                if nullable(ft) and v.get(name) is None:
                    continue
                self.value(v[name], ft)
        elif k == 'Dynamic':
            self.dynamic(v)
        else:
            raise Bad('cannot write type %s' % type_str(t))

    def enum(self, v, name):
        if v is None:
            self.out.append(0)
            return
        sc = self.h.enums[name]
        names = [n for n, a in sc['fields']]
        if isinstance(v, tuple):
            i = names.index(v[0])
            self.out.append(i + 1)
            for (an, ft, opt), a in zip(sc['fields'][i][1][1], v[1]):
                self.value(a, ft)
        else:
            self.out.append(names.index(v) + 1)

    def dynamic(self, v):
        out = self.out
        if v is None:
            out.append(0)
        elif isinstance(v, Dyn):
            out.append(v.tag)
            if v.tag == 4:
                out += struct.pack('<f', v.v)
            elif v.tag == 3:
                self.wint(v.v)
            elif v.tag == 10:
                self.wstr(v.v[0])
                self.enum(v.v[1], v.v[0])
        elif isinstance(v, bool):
            out.append(2 if v else 1)
        elif isinstance(v, int):
            out.append(3)
            self.wint(v)
        elif isinstance(v, float):
            out.append(4)
            out += struct.pack('<f', v)
        elif isinstance(v, dict):
            out.append(5)
            self.wint(len(v))
            for kk, vv in v.items():
                self.wstr(kk)
                self.dynamic(vv)
        elif isinstance(v, str):
            out.append(6)
            self.wstr(v)
        elif isinstance(v, list):
            out.append(7)
            self.wint(len(v))
            for x in v:
                self.dynamic(x)
        elif isinstance(v, (bytes, bytearray)):
            out.append(8)
            self.wint(len(v) + 1)
            out += v
        elif isinstance(v, (Obj, Ref)):
            out.append(9)
            self.ser(v, ('SerInterface', None))
        else:
            raise Bad('cannot write dynamic %r' % (v,))


class Dyn:
    """Dynamic value whose tag must be kept (an enum inside a Dynamic)."""
    __slots__ = ('tag', 'v')

    def __init__(self, tag, v):
        self.tag, self.v = tag, v


def write_body(walk):
    """Bytes of the walk's (possibly changed) graph."""
    return Writer(walk.h, walk.objs, walk.h.bytes(walk.b)).run(walk.root)
