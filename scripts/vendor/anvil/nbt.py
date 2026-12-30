"""Minimal big-endian NBT for structure files.

A tag is (type_id, value). Compounds are dict[str, tag]; lists are (element_type, [values]).
Exact tag types are kept, so dump(load(x)) re-encodes byte-identically - the converter rewrites
vanilla structures and must never change anything it did not mean to.

26.3 structure palettes use `id`/`properties`; older files use `Name`/`Properties`. palette()
reads both.
"""
import gzip
import struct


# NBT strings are Java MODIFIED UTF-8 - NUL as C0 80, a character above U+FFFF as two
# 3-byte surrogates. Plain UTF-8 is tried first so an ordinary string is untouched - but only when no byte could start
# a 4-byte sequence, which Java's readUTF refuses; anything that is neither form raises,
# because this module must never guess. dump(load(x)) is byte-identical for every string Java writes (a raw 00 byte,
# which Java reads but never writes, comes back as C0 80, as Java would write it).
def _mutf8_decode(raw):
    if max(raw, default=0) < 0xF0:
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            pass
    units, i, n = [], 0, len(raw)
    while i < n:
        c = raw[i]
        if c < 0x80:
            units.append(c)
            i += 1
        elif c & 0xE0 == 0xC0 and i + 1 < n and raw[i + 1] & 0xC0 == 0x80:
            units.append(((c & 0x1F) << 6) | (raw[i + 1] & 0x3F))
            i += 2
        elif c & 0xF0 == 0xE0 and i + 2 < n and raw[i + 1] & 0xC0 == 0x80 and raw[i + 2] & 0xC0 == 0x80:
            units.append(((c & 0x0F) << 12) | ((raw[i + 1] & 0x3F) << 6) | (raw[i + 2] & 0x3F))
            i += 3
        else:
            raise ValueError("NBT string is neither UTF-8 nor modified UTF-8 at byte %d" % i)
    out, j = [], 0
    while j < len(units):
        u = units[j]
        if 0xD800 <= u <= 0xDBFF and j + 1 < len(units) and 0xDC00 <= units[j + 1] <= 0xDFFF:
            out.append(chr(0x10000 + ((u - 0xD800) << 10) + (units[j + 1] - 0xDC00)))
            j += 2
        else:
            out.append(chr(u))                  # a lone surrogate is kept as itself, so it re-encodes as it came
            j += 1
    return "".join(out)


def _mutf8_encode(text):
    if "\x00" not in text and all(ord(ch) <= 0xFFFF and not 0xD800 <= ord(ch) <= 0xDFFF for ch in text):
        return text.encode("utf-8")
    out = bytearray()
    for ch in text:
        cp = ord(ch)
        units = [cp] if cp <= 0xFFFF else [0xD800 + ((cp - 0x10000) >> 10), 0xDC00 + ((cp - 0x10000) & 0x3FF)]
        for u in units:
            if 0 < u <= 0x7F:
                out.append(u)
            elif u <= 0x7FF:                    # NUL lands here: C0 80
                out += bytes((0xC0 | (u >> 6), 0x80 | (u & 0x3F)))
            else:
                out += bytes((0xE0 | (u >> 12), 0x80 | ((u >> 6) & 0x3F), 0x80 | (u & 0x3F)))
    return bytes(out)


def _r(b, i, t):
    if t == 1:
        return struct.unpack_from(">b", b, i)[0], i + 1
    if t == 2:
        return struct.unpack_from(">h", b, i)[0], i + 2
    if t == 3:
        return struct.unpack_from(">i", b, i)[0], i + 4
    if t == 4:
        return struct.unpack_from(">q", b, i)[0], i + 8
    if t == 5:
        return struct.unpack_from(">f", b, i)[0], i + 4
    if t == 6:
        return struct.unpack_from(">d", b, i)[0], i + 8
    if t == 7:
        n, i = _r(b, i, 3)
        return bytes(b[i:i + n]), i + n
    if t == 8:
        n = struct.unpack_from(">H", b, i)[0]
        i += 2
        return _mutf8_decode(b[i:i + n]), i + n
    if t == 9:
        et = b[i]
        i += 1
        n, i = _r(b, i, 3)
        out = []
        for _ in range(n):
            v, i = _r(b, i, et)
            out.append(v)
        return (et, out), i
    if t == 10:
        d = {}
        while True:
            tt = b[i]
            i += 1
            if tt == 0:
                return d, i
            k, i = _r(b, i, 8)
            v, i = _r(b, i, tt)
            d[k] = (tt, v)
    if t == 11:
        n, i = _r(b, i, 3)
        return list(struct.unpack_from(">%di" % n, b, i)), i + 4 * n
    if t == 12:
        n, i = _r(b, i, 3)
        return list(struct.unpack_from(">%dq" % n, b, i)), i + 8 * n
    raise ValueError("bad tag type %d at %d" % (t, i))


def _w(t, v, out):
    if t == 1:
        out += struct.pack(">b", v)
    elif t == 2:
        out += struct.pack(">h", v)
    elif t == 3:
        out += struct.pack(">i", v)
    elif t == 4:
        out += struct.pack(">q", v)
    elif t == 5:
        out += struct.pack(">f", v)
    elif t == 6:
        out += struct.pack(">d", v)
    elif t == 7:
        out += struct.pack(">i", len(v)) + v
    elif t == 8:
        e = _mutf8_encode(v)
        out += struct.pack(">H", len(e)) + e
    elif t == 9:
        et, items = v
        out += struct.pack(">bi", et, len(items))
        for x in items:
            _w(et, x, out)
    elif t == 10:
        for k, (tt, x) in v.items():
            out += bytes([tt])
            _w(8, k, out)
            _w(tt, x, out)
        out += b"\x00"
    elif t == 11:
        out += struct.pack(">i%di" % len(v), len(v), *v)
    elif t == 12:
        out += struct.pack(">i%dq" % len(v), len(v), *v)
    else:
        raise ValueError("bad tag type %d" % t)


def load(data):
    b = gzip.decompress(data)
    if b[0] != 10:
        raise ValueError("root tag must be a compound")
    name, i = _r(b, 1, 8)
    root, _ = _r(b, i, 10)
    return name, (10, root)


def dump(name, root):
    out = bytearray([10])
    _w(8, name, out)
    _w(10, root[1], out)
    return gzip.compress(bytes(out), mtime=0)


def to_py(tag):
    t, v = tag
    if t == 10:
        return {k: to_py(x) for k, x in v.items()}
    if t == 9:
        return [to_py((v[0], x)) for x in v[1]]
    return v


def palette(root):
    pal = to_py(root)["palette"]
    return [{"id": p.get("id", p.get("Name")), "properties": p.get("properties", p.get("Properties", {}))}
            for p in pal]
