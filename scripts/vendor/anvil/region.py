"""Read blocks straight from a saved world's region files - ground truth for what actually generated.

Anvil: a 4 KiB location table (3-byte sector offset + 1-byte count per chunk), then per chunk a
4-byte length, a 1-byte compression id and an NBT payload. Block states live per 16-high section
as a palette plus a packed long array; since 1.16 an index never spans two longs.
"""
import gzip
import math
import pathlib
import struct
import zlib

from . import nbt

_DECOMPRESS = {1: gzip.decompress, 2: zlib.decompress, 3: lambda x: x}


def _palette_id(p):
    """26.3 chunk palette entries come in three shapes (surveyed from a real 26.3 world):
    a bare string "minecraft:stone"; the same string wrapped as {"": "minecraft:stone"}, which is
    how NBT stores a plain value inside a mixed-type list; and {id, properties} for blocks with
    state. Older chunks used {Name, Properties}. Returns the bare block id."""
    if isinstance(p, str):
        s = p
    elif "" in p:
        s = p[""]
    else:
        s = p.get("id", p.get("Name"))
    return s.split("[")[0]


class World:
    def __init__(self, world_dir, dimension="overworld"):
        w = pathlib.Path(world_dir)
        cands = [w / "dimensions" / "minecraft" / dimension / "region", w / "region"]
        self.dir = next((c for c in cands if c.is_dir()), cands[0])
        self._chunks = {}
        self._biomes = {}

    def _chunk(self, cx, cz):
        key = (cx, cz)
        if key in self._chunks:
            return self._chunks[key]
        sections = None
        f = self.dir / ("r.%d.%d.mca" % (cx >> 5, cz >> 5))
        if f.exists():
            b = f.read_bytes()
            i = 4 * ((cx & 31) + (cz & 31) * 32)
            off = int.from_bytes(b[i:i + 3], "big") * 4096
            if off:
                n = struct.unpack(">i", b[off:off + 4])[0]
                comp = b[off + 4]
                if comp not in _DECOMPRESS:
                    raise ValueError("unsupported chunk compression %d in %s" % (comp, f.name))
                raw = _DECOMPRESS[comp](b[off + 5:off + 4 + n])
                _, root = nbt.load(gzip.compress(raw))
                sections = {}
                for sec in nbt.to_py(root).get("sections", []):
                    bs = sec.get("block_states")
                    if bs:
                        pal = [_palette_id(p) for p in bs["palette"]]
                        sections[sec["Y"]] = (pal, bs.get("data"))
                    bi = sec.get("biomes")
                    if bi:
                        self._biomes[(cx, cz, sec["Y"])] = ([_palette_id(p) for p in bi["palette"]], bi.get("data"))
        self._chunks[key] = sections
        return sections

    def block(self, x, y, z):
        secs = self._chunk(x >> 4, z >> 4)
        if not secs or (y >> 4) not in secs:
            return "minecraft:air"
        pal, data = secs[y >> 4]
        if data is None:
            return pal[0]
        bits = max(4, math.ceil(math.log2(len(pal))))
        idx = ((y & 15) * 16 + (z & 15)) * 16 + (x & 15)
        per = 64 // bits
        word = data[idx // per] & 0xFFFFFFFFFFFFFFFF
        return pal[(word >> ((idx % per) * bits)) & ((1 << bits) - 1)]

    # — the whole chunk NBT, for reading structure starts (census_village.py)
    def raw_chunk(self, cx, cz):
        f = self.dir / ("r.%d.%d.mca" % (cx >> 5, cz >> 5))
        if not f.exists():
            return None
        b = f.read_bytes()
        i = 4 * ((cx & 31) + (cz & 31) * 32)
        off = int.from_bytes(b[i:i + 3], "big") * 4096
        if not off:
            return None
        n = struct.unpack(">i", b[off:off + 4])[0]
        raw = _DECOMPRESS[b[off + 4]](b[off + 5:off + 4 + n])
        return nbt.to_py(nbt.load(gzip.compress(raw))[1])

    # the chunk's entities: 26.x keeps them beside region/ in entities/, same Anvil format
    def entities(self, cx, cz):
        f = self.dir.parent / "entities" / ("r.%d.%d.mca" % (cx >> 5, cz >> 5))
        if not f.exists():
            return []
        b = f.read_bytes()
        i = 4 * ((cx & 31) + (cz & 31) * 32)
        off = int.from_bytes(b[i:i + 3], "big") * 4096
        if not off:
            return []
        n = struct.unpack(">i", b[off:off + 4])[0]
        raw = _DECOMPRESS[b[off + 4]](b[off + 5:off + 4 + n])
        return nbt.to_py(nbt.load(gzip.compress(raw))[1]).get("Entities", [])

    def column(self, x, z, y0, y1):
        return [self.block(x, y, z) for y in range(y0, y1)]

    # — biomes are stored per section in 4x4x4 cells (64 entries); bits = ceil(log2(n)), no minimum
    def biome(self, x, y, z):
        cx, cz = x >> 4, z >> 4
        self._chunk(cx, cz)
        entry = self._biomes.get((cx, cz, y >> 4))
        if entry is None:
            return None
        pal, data = entry
        if data is None or len(pal) == 1:
            return pal[0]
        bits = max(1, math.ceil(math.log2(len(pal))))
        idx = (((y & 15) >> 2) * 4 + ((z & 15) >> 2)) * 4 + ((x & 15) >> 2)
        per = 64 // bits
        word = data[idx // per] & 0xFFFFFFFFFFFFFFFF
        return pal[(word >> ((idx % per) * bits)) & ((1 << bits) - 1)]
