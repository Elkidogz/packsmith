"""Voxel model -> 32x32 jigsaw tiles -> structure NBT, for the pack's generators.

Copied from gen.py, with its globals turned into parameters: gen.py builds the whole castle at import time,
so it cannot be imported, and it must not be edited while its own revision is open. Same contract as gen.py:
every tile is authored in its final orientation and carries exactly one receiving jigsaw, so the only rotation
that attaches it is the identity and 60-degree geometry survives jigsaw's 90-degree rotations.
"""
import gzip
import io
import struct

import numpy as np

OMIT, AIR = 0, 1           # palette index 0 = cell left alone (not written), 1 = minecraft:air


class Palette:
    """Block states by index; index 0 is OMIT, 1 is air."""

    def __init__(self):
        self.entries = ["", ("minecraft:air", ())]
        self.index = {self.entries[1]: AIR}

    def state(self, name, **props):
        key = (name, tuple(sorted(props.items())))
        if key not in self.index:
            self.index[key] = len(self.entries)
            self.entries.append(key)
        return self.index[key]

    def entry(self, i):
        p = self.entries[i]
        return ("", {}) if p == "" else (p[0], dict(p[1]))

    def string(self, i):
        n, props = self.entry(i)
        return n + ("[" + ",".join(f"{k}={v}" for k, v in sorted(props.items())) + "]" if props else "")

    def name(self, i):
        return self.entry(i)[0]

    def __len__(self):
        return len(self.entries)


# --- minimal NBT writer (nbtlib is far too slow for big block lists) - gen.py w_str .. p_value
def w_str(s):
    # Java modified UTF-8, as 26.3's StringTag reads with DataInput.readUTF (a 4-byte sequence throws there): a character
    # above U+FFFF is written as two 3-byte surrogate units and NUL as C0 80. The same encoding as vendor/anvil/nbt.py
    # _mutf8_encode; a string plain UTF-8 can carry is written byte-identically, as before. See
    # docs/ORIGINS.md.
    if "\x00" not in s and all(ord(ch) <= 0xFFFF and not 0xD800 <= ord(ch) <= 0xDFFF for ch in s):
        b = s.encode("utf-8")
    else:
        out = bytearray()
        for ch in s:
            cp = ord(ch)
            units = [cp] if cp <= 0xFFFF else [0xD800 + ((cp - 0x10000) >> 10), 0xDC00 + ((cp - 0x10000) & 0x3FF)]
            for u in units:
                if 0 < u <= 0x7F:
                    out.append(u)
                elif u <= 0x7FF:  # NUL lands here: C0 80
                    out += bytes((0xC0 | (u >> 6), 0x80 | (u & 0x3F)))
                else:
                    out += bytes((0xE0 | (u >> 12), 0x80 | ((u >> 6) & 0x3F), 0x80 | (u & 0x3F)))
        b = bytes(out)
    if len(b) > 0xFFFF:
        raise ValueError(f"an NBT string is {len(b)} bytes in modified UTF-8; the limit is 65535 ({s[:40]!r}...)")
    return struct.pack(">H", len(b)) + b


def w_named(tagid, name, payload):
    return bytes([tagid]) + w_str(name) + payload


def p_int(v):
    return struct.pack(">i", v)


def p_compound(items):
    return b"".join(items) + b"\x00"


def p_list_int(vals):
    return bytes([3]) + struct.pack(">i", len(vals)) + b"".join(struct.pack(">i", v) for v in vals)


def p_str_compound(d):
    return p_compound([w_named(8, k, w_str(v)) for k, v in d.items()])


class Byte(int):
    """an int written as an NBT byte (a container item's Slot)."""


def p_value(v):
    """(tag id, payload): dict -> compound, list -> list, str -> string, bool/Byte -> byte, int -> int, float -> double."""
    if isinstance(v, Byte):
        return 1, bytes([int(v) & 0xFF])
    if isinstance(v, dict):
        items = []
        for k, x in v.items():
            tid, payload = p_value(x)
            items.append(w_named(tid, k, payload))
        return 10, p_compound(items)
    if isinstance(v, list):
        if not v:
            return 9, bytes([0]) + p_int(0)
        tid = p_value(v[0])[0]
        return 9, bytes([tid]) + p_int(len(v)) + b"".join(p_value(x)[1] for x in v)
    if isinstance(v, bool):
        return 1, bytes([1 if v else 0])
    if isinstance(v, int):
        return 3, p_int(v)
    if isinstance(v, float):
        return 6, struct.pack(">d", v)
    return 8, w_str(str(v))


def pack_template(sub, pal, origin, jlookup, be, height, data_version, keys=("Name", "Properties"), entities=None):
    """sub: the tile's cells (local x, y, z); origin: (model ix, iz) of local (0, 0); jlookup(ix, y, iz) ->
    (orientation, jigsaw nbt) or None; be: {(ix, y, iz): block entity nbt}; keys: the palette's name/properties keys -
    ("Name", "Properties") up to 26.2, ("id", "properties") in 26.3 (read from 26.3's vanilla structures);
    entities: [(pos [x, y, z] floats, blockPos [x, y, z] ints, entity nbt)] in LOCAL coordinates - None
    writes the empty list as before. Returns (gzipped NBT, block count)."""
    ox, oz = origin
    local_pal, remap, blocks = [], {}, []
    for (lx, y, lz) in np.argwhere(sub != OMIT):
        gx, gy, gz = ox + int(lx), int(y), oz + int(lz)
        jj = jlookup(gx, gy, gz)
        key = ("minecraft:jigsaw", (("orientation", jj[0]),)) if jj else int(sub[lx, y, lz])
        if key not in remap:
            remap[key] = len(local_pal)
            local_pal.append(key)
        items = [w_named(9, "pos", p_list_int([int(lx), int(y), int(lz)])), w_named(3, "state", p_int(remap[key]))]
        if jj:
            items.append(w_named(10, "nbt", p_str_compound(dict(jj[1], id="minecraft:jigsaw"))))
        elif (gx, gy, gz) in be:
            items.append(w_named(10, "nbt", p_value(be[(gx, gy, gz)])[1]))
        blocks.append(p_compound(items))
    pal_bytes = []
    for key in local_pal:
        name, props = pal.entry(key) if isinstance(key, int) else (key[0], dict(key[1]))
        items = [w_named(8, keys[0], w_str(name))]
        if props:
            items.append(w_named(10, keys[1], p_str_compound(props)))
        pal_bytes.append(p_compound(items))
    root = p_compound([
        w_named(9, "size", p_list_int([int(sub.shape[0]), height, int(sub.shape[2])])),
        w_named(9, "entities", (bytes([10]) + p_int(len(entities)) + b"".join(
            p_value({"pos": [float(v) for v in p_], "blockPos": [int(v) for v in bp_], "nbt": n_})[1]
            for p_, bp_, n_ in entities)) if entities else bytes([0]) + p_int(0)),   # template entities
        w_named(9, "blocks", bytes([10]) + p_int(len(blocks)) + b"".join(blocks)),
        w_named(9, "palette", bytes([10]) + p_int(len(pal_bytes)) + b"".join(pal_bytes)),
        w_named(3, "DataVersion", p_int(data_version)),
    ])
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(bytes([10]) + w_str("") + root)
    return buf.getvalue(), len(blocks)


def tile_tree(B, tile, root, pal, ns_pack, prefix=""):
    """gen.py's tile BFS: join neighbouring non-empty tiles through the foundation course (y=0), one receiving
    jigsaw per tile. Returns (jigsaws {(ix, iz): (orientation, nbt)}, depth {tile: depth}, tiles)."""
    nt = B.shape[0] // tile
    nonempty = {(a, b) for a in range(nt) for b in range(nt)
                if (B[a * tile:(a + 1) * tile, :, b * tile:(b + 1) * tile] != OMIT).any()}
    assert root in nonempty, "the root tile must hold blocks"
    parent, depth, order, jig = {root: None}, {root: 0}, [root], {}
    for t in order:
        a, b = t
        for (da, db), (fac, back) in (((1, 0), ("east", "west")), ((-1, 0), ("west", "east")),
                                       ((0, 1), ("south", "north")), ((0, -1), ("north", "south"))):
            n = (a + da, b + db)
            if n not in nonempty or n in parent:
                continue
            cands = []
            for i in range(tile):
                if da:
                    pix = a * tile + (tile - 1 if da > 0 else 0)
                    cix, piz, ciz = pix + da, b * tile + i, b * tile + i
                else:
                    piz = b * tile + (tile - 1 if db > 0 else 0)
                    ciz, pix, cix = piz + db, a * tile + i, a * tile + i
                if B[pix, 0, piz] not in (OMIT, AIR) and B[cix, 0, ciz] not in (OMIT, AIR):
                    cands.append((pix, piz, cix, ciz))
            if not cands:
                continue
            parent[n] = t
            depth[n] = depth[t] + 1
            order.append(n)
            pix, piz, cix, ciz = cands[len(cands) // 2]
            tn = f"{n[0]}_{n[1]}"
            jig[(pix, piz)] = (fac + "_up", dict(name="minecraft:empty", target=f"{ns_pack}/{prefix}e_{tn}",
                                                 pool=f"{ns_pack}/{prefix}t_{tn}", joint="aligned",
                                                 final_state=pal.string(int(B[pix, 0, piz]))))
            jig[(cix, ciz)] = (back + "_up", dict(name=f"{ns_pack}/{prefix}e_{tn}", target="minecraft:empty",
                                                  pool="minecraft:empty", joint="aligned",
                                                  final_state=pal.string(int(B[cix, 0, ciz]))))
    missing = nonempty - set(parent)
    if missing:
        raise SystemExit(f"FAIL tiles with no solid seam to their neighbours: {sorted(missing)}")
    return jig, depth, sorted(nonempty)
