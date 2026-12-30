"""Preview renders of a vox Model through the ice castle's renderer, vendored byte-exact (vendor/ice/render.py, T16):
a plan view shaded by height (<prefix>_top.png) and a south-east isometric (<prefix>_iso.png; it shows the +x east
and +z south faces - turn the model to see the others).

The vendored file is a script that runs main() on sys.argv at import, and its colour table is the ice castle's (any
other block draws orange). So it is loaded here without its closing main() call, its COL table is extended with the
Nether blocks in memory (never on disk), and main() runs against an npz this module writes, with its own argv.

Its isometric is then redrawn by iso(): the vendored main() paints offset by offset over ALL voxels, so a far voxel's
pixel from a later offset overwrites a near voxel's pixel from an earlier one - measured on the vox demo, lava
striping through a solid curtain face. iso() keeps its
projection, shading and painter's order and adds the missing per-pixel depth test.

    render(model, "out/tower", scale=3, turn=0) -> ["out/tower_top.png", "out/tower_iso.png"]
"""
from __future__ import annotations

import os
import tempfile
import types
from pathlib import Path

import numpy as np
from PIL import Image

VENDORED = Path(__file__).resolve().parent.parent / "vendor" / "ice" / "render.py"
_TAIL = "\n\n\nmain()\n"

# Nether blocks, lifted about 1.5x from their texture averages so the dark stone reads on the renderer's dark ground.
_BASE = {
    "blackstone": (63, 53, 60), "polished_blackstone": (80, 72, 84), "polished_blackstone_bricks": (72, 63, 74),
    "cracked_polished_blackstone_bricks": (60, 52, 61), "chiseled_polished_blackstone": (88, 78, 92),
    "gilded_blackstone": (150, 105, 50), "basalt": (110, 108, 116), "polished_basalt": (128, 126, 134),
    "smooth_basalt": (100, 100, 108), "nether_bricks": (88, 42, 52), "cracked_nether_bricks": (76, 38, 46),
    "chiseled_nether_bricks": (94, 46, 56), "red_nether_bricks": (138, 22, 26), "nether_wart_block": (172, 20, 16),
    "warped_wart_block": (33, 170, 170), "shroomlight": (255, 180, 100), "magma_block": (200, 90, 40),
    "lava": (255, 120, 30), "crying_obsidian": (70, 25, 120), "obsidian": (34, 24, 50), "iron_bars": (150, 150, 158),
    "lantern": (255, 210, 110), "soul_lantern": (90, 210, 225), "soul_fire": (90, 220, 230), "fire": (255, 170, 60),
    "crimson_planks": (150, 70, 105), "warped_planks": (60, 150, 140), "netherrack": (140, 55, 55),
    "soul_sand": (110, 85, 70), "soul_soil": (100, 78, 64), "glowstone": (230, 190, 120), "gold_block": (250, 210, 60),
    "deepslate_bricks": (90, 90, 94), "deepslate_tiles": (70, 70, 74), "polished_deepslate": (85, 85, 88),
    "iron_chain": (60, 62, 72), "chain": (60, 62, 72), "end_rod": (240, 230, 220),
}
_FAMILY = {                                                # shaped blocks drawn in their full block's colour
    "polished_blackstone_brick": "polished_blackstone_bricks", "polished_blackstone": "polished_blackstone",
    "blackstone": "blackstone", "nether_brick": "nether_bricks", "red_nether_brick": "red_nether_bricks",
    "deepslate_brick": "deepslate_bricks", "deepslate_tile": "deepslate_tiles", "polished_deepslate": "polished_deepslate",
}
NETHER_COL = {f"minecraft:{k}": v for k, v in _BASE.items()}
for _stem, _full in _FAMILY.items():
    for _shape in ("_stairs", "_slab", "_wall", "_fence"):
        NETHER_COL[f"minecraft:{_stem}{_shape}"] = _BASE[_full]


def load_vendored():
    """The vendored renderer's namespace (COL, color_of, main), its closing main() call left off."""
    src = VENDORED.read_text(encoding="utf-8")
    if not src.endswith(_TAIL):
        raise RuntimeError(f"{VENDORED} no longer ends in its main() call: re-check proc/render.py against it")
    ns = {"__name__": "ice_render", "__file__": str(VENDORED)}
    exec(compile(src[:-len("main()\n")], str(VENDORED), "exec"), ns)
    return ns


def iso(B, pal, color_of, s, path):
    """port: tooling/render.py:main@5ba83c0, its isometric half - the same exposure test, projection, shades and
    painter's order (x + z, then y), plus a depth test: each pixel takes its colour from the latest voxel in that
    order that covers it, whichever offset of the voxel's footprint covers it."""
    lut = np.array([(0, 0, 0)] + [color_of(p) for p in pal[1:]], float)
    solid_ids = [i for i, p in enumerate(pal) if p and p != "minecraft:air"]
    S = np.isin(B, solid_ids)
    NX, NY, NZ = B.shape
    exp = np.zeros_like(S)
    exp[:-1] |= ~S[1:]
    exp[-1] = True
    exp[:, :, :-1] |= ~S[:, :, 1:]
    exp[:, :, -1] = True
    ex_top = np.ones_like(S)
    ex_top[:, :-1, :] = ~S[:, 1:, :]
    exp |= ex_top
    vis = S & exp
    x, y, z = np.nonzero(vis)
    order = np.lexsort((y, x + z))
    x, y, z = x[order], y[order], z[order]
    c = lut[B[x, y, z]]
    up = ex_top[x, y, z]
    W = (NX + NZ) * s + 8
    H = int((NX + NZ) * s / 2 + NY * s * 1.2) + 8
    can = np.zeros((H, W, 3))
    can[:] = (34, 38, 46)
    px = ((x - z) + NZ) * s + 4
    py = ((x + z) * s / 2 - y * s * 1.2 + NY * s * 1.2).astype(int) + 4
    shades = (np.where(up[:, None], np.minimum(c * 1.08, 255), c * 0.95), c * 0.72, c * 0.86)
    offsets = [(dy, dx) for dy in range(-s, int(s * 1.2) + 1) for dx in range(-s, s)]
    rank = np.arange(len(x))
    zbuf = np.full((H, W), -1, np.int64)
    for dy, dx in offsets:
        np.maximum.at(zbuf, (py + dy, px + dx), rank)
    for dy, dx in offsets:
        win = zbuf[py + dy, px + dx] == rank
        col = shades[0] if dy < 0 else shades[1] if dx < 0 else shades[2]
        can[(py + dy)[win], (px + dx)[win]] = col[win]
    Image.fromarray(can.astype(np.uint8)).save(path)


def render(model, prefix, scale=3, turn=0, colors=None, keep_vendored_iso=False):
    """Write <prefix>_top.png (the vendored main()) and <prefix>_iso.png (iso(), depth-tested) for a vox Model (or
    anything with .B and .pal). turn: quarter turns of the view about the vertical (colours only - block states are
    not turned). colors: {block id: (r, g, b)} over NETHER_COL. keep_vendored_iso: keep main()'s own isometric as
    <prefix>_iso_vendored.png. Returns [top, iso]."""
    ns = load_vendored()
    ns["COL"].update(NETHER_COL)
    ns["COL"].update(colors or {})
    B = np.ascontiguousarray(np.rot90(model.B, k=turn, axes=(0, 2)) if turn % 4 else model.B)
    pal = [model.pal.string(i) for i in range(len(model.pal))]
    prefix = str(prefix)
    Path(prefix).parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vox_render_") as td:
        npz = Path(td) / "model.npz"
        np.savez_compressed(npz, B=B, pal=np.array(pal))
        ns["sys"] = types.SimpleNamespace(argv=["render.py", str(npz), prefix, str(int(scale))])
        ns["main"]()
    if keep_vendored_iso:
        os.replace(prefix + "_iso.png", prefix + "_iso_vendored.png")
    iso(B, pal, ns["color_of"], int(scale), prefix + "_iso.png")
    return [prefix + "_top.png", prefix + "_iso.png"]
