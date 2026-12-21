"""The game's .pak format (Heaps hxd.fmt.pak), read and written (2026-10-31).
The game loads res.pak, then res1.pak, res2.pak... while they exist (hxd/Res.hx 31-39); a file in a later pak
replaces the one with the same path, so a mod can ship only its changed files in res1.pak (as Wartales
Remastered does) and leave res.pak vanilla.
Layout: "PAK", version byte 0, int32 header size (data starts there), int32 data size, the root entry, "DATA",
then the file data. Entry: name (byte length + bytes), flags byte (1 = folder, 2 = 64-bit position); a folder has
an int32 count and its entries; a file has its position in the data (int32, or double with flag 2), int32 size and
int32 Adler-32 checksum. All little-endian."""
import struct, zlib


def read(path):
    """{relative path with '/': (offset in the file, size, checksum)}"""
    with open(path, 'rb') as f:  # header only (assets/content/map paks are 10+ GB)
        b = f.read(12)
        assert b[:4] == b'PAK\0', path
        hsize, = struct.unpack_from('<i', b, 4)
        b += f.read(hsize - 12)
    assert b[hsize - 4:hsize] == b'DATA', path
    out = {}

    def entry(p, folder):
        n = b[p]; name = b[p + 1:p + 1 + n].decode(); p += 1 + n
        flags = b[p]; p += 1
        full = folder + '/' + name if folder else name
        if flags & 1:
            count, = struct.unpack_from('<i', b, p); p += 4
            for _ in range(count): p = entry(p, full)
            return p
        if flags & 2: pos, = struct.unpack_from('<d', b, p); p += 8
        else: pos, = struct.unpack_from('<i', b, p); p += 4
        size, crc = struct.unpack_from('<iI', b, p)
        out[full] = (hsize + int(pos), size, crc)
        return p + 8
    entry(12, '')
    return out


def write(path, files):
    """files: {relative path with '/': bytes}"""
    tree = {}
    for rel, data in files.items():
        node = tree
        *dirs, name = rel.split('/')
        for d in dirs: node = node.setdefault(d, {})
        node[name] = data
    datas = []
    pos = [0]

    def entry(name, node):
        n = name.encode()
        h = bytes([len(n)]) + n
        if isinstance(node, dict):
            h += b'\1' + struct.pack('<i', len(node))
            for k in sorted(node): h += entry(k, node[k])
            return h
        h += b'\0' + struct.pack('<iiI', pos[0], len(node), zlib.adler32(node))
        datas.append(node); pos[0] += len(node)
        return h
    header = entry('', tree)
    assert pos[0] < 2 ** 31
    with open(path, 'wb') as f:
        f.write(b'PAK\0' + struct.pack('<ii', 16 + len(header), pos[0]) + header + b'DATA')
        for d in datas: f.write(d)
