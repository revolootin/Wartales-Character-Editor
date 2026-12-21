"""Wartales save: decode/encode save*.dat (format from notes in wt_save_dis.txt)."""
import struct, zlib, hashlib

def crypt(b):
    n = len(b) // 4
    w = list(struct.unpack('<%dI' % n, b[:n * 4]))
    w = [x ^ (i * 4) ^ 0xCAFECAFE for i, x in enumerate(w)]
    return struct.pack('<%dI' % n, *w) + b[n * 4:]

def load(path):
    raw = open(path, 'rb').read()
    head, p, secs = raw[:4], 4, []
    for _ in range(3):
        ln, = struct.unpack('<i', raw[p:p + 4]); p += 4
        secs.append(crypt(raw[p:p + ln])); p += ln
    assert p == len(raw), (p, len(raw))
    return head, secs[0], secs[1], zlib.decompress(secs[2])


def signature(body):
    h = hashlib.sha1(body).digest()
    return bytes(h[i] ^ h[i + 8] if i < 12 else h[i] for i in range(20))


def save(path, head, meta, body, level=9):
    out = head
    for s in (meta, signature(body), zlib.compress(body, level)):
        out += struct.pack('<i', len(s)) + crypt(s)
    open(path, 'wb').write(out)
