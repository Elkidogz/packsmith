"""Read a building or a saved box as blocks: .litematic, .schem (Sponge v2 and v3) or structure .nbt.

    load(path) -> Blocks: names (list of full block states), idx (numpy [y, z, x] into names), origin (world x, y, z of
    the min corner, or None when the file does not say). Air, cave_air, void_air and structure_void all read as AIR.

The world position is Offset in Sponge v2 as FAWE and our own writers save it, and Metadata.WorldEdit.Origin + Offset
in v3 (measured on FAWE 2.16.3 files). A litematic or an .nbt carries no world position. A file is read as
data only. BlockFileError says what is wrong in one line."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))
import mcjig_nbt as nbt  # noqa: E402

AIR = "minecraft:air"
AIRS = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air", "minecraft:structure_void"}


class BlockFileError(ValueError):
    pass


class Blocks:
    def __init__(self, names, idx, origin=None):
        self.names, self.idx, self.origin = names, idx, origin

    @property
    def size(self):
        h, d, w = self.idx.shape
        return w, h, d

    def cells(self):
        """{(x, y, z): state} of every block that is not air (index 0)."""
        ys, zs, xs = np.nonzero(self.idx)
        vals = self.idx[ys, zs, xs]
        return {(x, y, z): self.names[v]
                for x, y, z, v in zip(xs.tolist(), ys.tolist(), zs.tolist(), vals.tolist())}


def _state(p):
    props = p.get("Properties") or {}
    return str(p["Name"]) + ("[" + ",".join(f"{k}={props[k]}" for k in sorted(props)) + "]" if props else "")


def _norm(names, idx, origin):
    """Index 0 is every kind of air; the same state twice in a palette becomes one."""
    if idx.size and (int(idx.max()) >= len(names) or int(idx.min()) < 0):
        raise BlockFileError("block data points past the palette (misread or damaged file)")
    out, seen, remap = [AIR], {AIR: 0}, np.zeros(len(names), dtype=np.int32)
    for i, n in enumerate(names):
        n = n if ":" in n.split("[")[0] else "minecraft:" + n
        if n.split("[")[0] in AIRS:
            continue
        if n not in seen:
            seen[n] = len(out)
            out.append(n)
        remap[i] = seen[n]
    return Blocks(out, remap[idx], origin)


def _varints(raw, n):
    b = np.asarray(raw, dtype=np.int64) & 0xFF
    ends = np.nonzero((b & 0x80) == 0)[0]
    if len(ends) != n or (n and ends[-1] != len(b) - 1):
        raise BlockFileError(f"block data holds {len(ends)} values, the size says {n}")
    starts = np.concatenate(([0], ends[:-1] + 1)).astype(np.int64)
    out = np.zeros(n, dtype=np.int64)
    for k in range(int((ends - starts).max()) + 1 if n else 0):
        m = starts + k <= ends
        out[m] |= (b[starts[m] + k] & 0x7F) << (7 * k)
    return out.astype(np.int32)


def _schem(root):
    q = root.get("Schematic", root)
    ver = int(q.get("Version", 0))
    w, h, d = (int(q[k]) & 0xFFFF for k in ("Width", "Height", "Length"))
    box = q["Blocks"] if ver >= 3 else q
    pal = box["Palette"]
    names = [AIR] * (max(int(v) for v in pal.values()) + 1)
    for k, v in pal.items():
        names[int(v)] = str(k)
    idx = _varints(box["Data"] if ver >= 3 else box["BlockData"], w * h * d).reshape(h, d, w)
    off = [int(v) for v in q.get("Offset", [0, 0, 0])]
    we = (q.get("Metadata") or {}).get("WorldEdit") or {}
    if ver >= 3:
        origin = tuple(int(o) + f for o, f in zip(we["Origin"], off)) if "Origin" in we else None
    else:
        origin = tuple(off) if "Offset" in q else None
    return _norm(names, idx, origin)


def _region(reg):
    sz = [int(reg["Size"][k]) for k in "xyz"]
    ax, ay, az = (abs(s) for s in sz)
    lo = [int(reg["Position"][k]) + (s + 1 if s < 0 else 0) for k, s in zip("xyz", sz)]
    names = [_state(p) for p in reg["BlockStatePalette"]]
    bits, n = max(2, (len(names) - 1).bit_length()), ax * ay * az
    words = np.array([int(v) & 0xFFFFFFFFFFFFFFFF for v in reg["BlockStates"]], dtype=np.uint64)
    if len(words) < (n * bits + 63) // 64:
        raise BlockFileError(f"region holds {len(words)} longs, {n} blocks need {(n * bits + 63) // 64}")
    start = np.arange(n, dtype=np.uint64) * np.uint64(bits)
    word, off = (start >> np.uint64(6)).astype(np.int64), start & np.uint64(63)
    v = words[word] >> off
    span = off + np.uint64(bits) > np.uint64(64)                  # a value may span two longs
    v[span] |= words[word[span] + 1] << (np.uint64(64) - off[span])
    idx = (v & np.uint64((1 << bits) - 1)).astype(np.int32).reshape(ay, az, ax)
    return lo, _norm(names, idx, None)


def _litematic(root):
    parts = [_region(r) for r in root["Regions"].values()]
    if not parts:
        raise BlockFileError("no regions")
    if len(parts) == 1:
        return parts[0][1]
    lo = [min(at[i] for at, _ in parts) for i in range(3)]
    hi = [max(at[i] + b.size[i] for at, b in parts) for i in range(3)]
    names, seen = [AIR], {AIR: 0}
    out = np.zeros((hi[1] - lo[1], hi[2] - lo[2], hi[0] - lo[0]), dtype=np.int32)
    for at, b in parts:
        for n in b.names:
            if n not in seen:
                seen[n] = len(names)
                names.append(n)
        new = np.array([seen[n] for n in b.names], dtype=np.int32)[b.idx]
        x, y, z = (at[i] - lo[i] for i in range(3))
        w, h, d = b.size
        view = out[y:y + h, z:z + d, x:x + w]
        view[new != 0] = new[new != 0]
    return Blocks(names, out)


def _structure(root):
    w, h, d = (int(v) for v in root["size"])
    pal = root["palette"] if "palette" in root else root["palettes"][0]
    idx = np.zeros((h, d, w), dtype=np.int32)
    for b in root["blocks"]:
        x, y, z = (int(v) for v in b["pos"])
        idx[y, z, x] = int(b["state"]) + 1
    return _norm([AIR] + [_state(p) for p in pal], idx, None)


def load(path) -> Blocks:
    path = Path(path)
    try:
        raw = path.read_bytes()
        if raw[:2] == b"PK":
            raise BlockFileError("this is a zip archive, not a schematic")
        root = nbt.load(raw)[0]
        if "Regions" in root:
            return _litematic(root)
        if "Schematic" in root or "BlockData" in root:
            return _schem(root)
        if "blocks" in root and "size" in root:
            return _structure(root)
        raise BlockFileError("not a litematic, a Sponge schematic or a structure template")
    except BlockFileError as e:
        raise BlockFileError(f"{path.name}: {e}") from None
    except Exception as e:  # noqa: BLE001 - a damaged file can fail in gzip, struct, or any lookup: all mean unreadable
        raise BlockFileError(f"{path.name}: unreadable ({type(e).__name__}: {e})") from None
