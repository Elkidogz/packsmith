"""Preview renders of a voxel model (model.npz from gen.py, or blocks read back from a world).

    python render.py <model.npz> <outprefix> [scale]
writes <outprefix>_top.png (plan view, height shaded) and <outprefix>_iso.png (south-east isometric).
"""
import sys

import numpy as np
from PIL import Image

COL = {
    "minecraft:blue_ice": (96, 150, 245), "minecraft:packed_ice": (150, 186, 248),
    "minecraft:ice": (175, 210, 255), "minecraft:snow_block": (250, 253, 255),
    "minecraft:calcite": (214, 216, 212), "minecraft:lapis_block": (35, 70, 160),
    "minecraft:quartz_block": (236, 230, 222), "minecraft:quartz_pillar": (236, 230, 222),
    "minecraft:chiseled_quartz_block": (228, 222, 212), "minecraft:iron_chain": (60, 62, 72),
    "minecraft:soul_lantern": (90, 210, 225), "minecraft:sea_lantern": (190, 230, 225),
    "minecraft:packed_ice_terrain": (150, 186, 248),
}


def color_of(name):
    base = name.split("[")[0]
    if base in COL:
        return COL[base]
    if "quartz" in base:
        return (232, 226, 218)
    if "jigsaw" in base:
        return (255, 0, 255)
    return (255, 120, 0)


def main():
    src, prefix = sys.argv[1], sys.argv[2]
    s = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    d = np.load(src)
    B, pal = d["B"], [str(p) for p in d["pal"]]
    lut = np.array([(0, 0, 0)] + [color_of(p) for p in pal[1:]], float)
    solid_ids = [i for i, p in enumerate(pal) if p and p != "minecraft:air"]
    S = np.isin(B, solid_ids)
    NX, NY, NZ = B.shape

    # plan view
    top = np.where(S.any(1), NY - 1 - np.argmax(S[:, ::-1, :], axis=1), -1)
    ids = np.take_along_axis(B, np.maximum(top, 0)[:, None, :], 1)[:, 0, :]
    img = lut[ids] * (0.55 + 0.45 * np.clip(top / 70, 0, 1))[..., None]
    img[top < 0] = (40, 44, 52)
    Image.fromarray(img.transpose(1, 0, 2).astype(np.uint8)).resize(
        (NX * 4, NZ * 4), Image.NEAREST).save(prefix + "_top.png")

    # south-east isometric, painter's order; only voxels with an exposed +x, +z or +y face
    exp = np.zeros_like(S)
    exp[:-1] |= ~S[1:]; exp[-1] = True
    exp[:, :, :-1] |= ~S[:, :, 1:]; exp[:, :, -1] = True
    ex_top = np.ones_like(S); ex_top[:, :-1, :] = ~S[:, 1:, :]
    exp |= ex_top
    vis = S & exp
    x, y, z = np.nonzero(vis)
    order = np.lexsort((y, x + z))
    x, y, z = x[order], y[order], z[order]
    c = lut[B[x, y, z]]
    up = ex_top[x, y, z]
    W = (NX + NZ) * s + 8
    H = int((NX + NZ) * s / 2 + NY * s * 1.2) + 8
    can = np.zeros((H, W, 3)); can[:] = (34, 38, 46)
    px = ((x - z) + NZ) * s + 4
    py = ((x + z) * s / 2 - y * s * 1.2 + NY * s * 1.2).astype(int) + 4
    shade_l = c * 0.72
    shade_r = c * 0.86
    shade_t = np.where(up[:, None], np.minimum(c * 1.08, 255), c * 0.95)
    for dy in range(-s, int(s * 1.2) + 1):
        for dx in range(-s, s):
            if dy < 0:
                col = shade_t
            else:
                col = shade_l if dx < 0 else shade_r
            can[py + dy, px + dx] = col
    Image.fromarray(can.astype(np.uint8)).save(prefix + "_iso.png")
    print("wrote", prefix + "_top.png", prefix + "_iso.png")


main()
