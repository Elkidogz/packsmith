"""Draw the Packsmith icon: a smith's anvil with a block being put together from pieces. Voxels, drawn from code; no game texture is used.

    python -I -X utf8 tools/make_icon.py OUT.png [forge|slate] [--size 1024]
"""
import argparse
import math
import random

from PIL import Image, ImageDraw, ImageFilter

IRON = (92, 98, 112)
MATS = {
    "grass": (104, 170, 72), "dirt": (134, 94, 62), "wood": (178, 130, 78), "stone": (138, 140, 146),
    "brick": (122, 38, 46), "gold": (246, 196, 62), "amethyst": (150, 104, 214), "teal": (62, 184, 176),
}
THEMES = {
    "forge": dict(bg0=(94, 44, 30), bg1=(22, 16, 24), glow=(255, 150, 50), spark=(255, 205, 100)),
    "slate": dict(bg0=(48, 78, 104), bg1=(14, 20, 32), glow=(110, 220, 230), spark=(190, 245, 250)),
}


def box(v, x0, x1, y0, y1, z0, z1, col, noise=0.05, rng=None):
    for x in range(x0, x1):
        for y in range(y0, y1):
            for z in range(z0, z1):
                f = 1 + rng.uniform(-noise, noise)
                v[x, y, z] = tuple(min(255, int(c * f)) for c in col)


def anvil(rng):
    """Long axis x, horn at the high-x end (toward the viewer's right)."""
    v = {}
    box(v, 1, 15, 2, 12, 0, 2, IRON, rng=rng)             # foot
    box(v, 3, 13, 3, 11, 2, 3, IRON, rng=rng)
    box(v, 5, 11, 4, 10, 3, 8, IRON, rng=rng)             # waist
    box(v, 3, 13, 3, 11, 8, 9, IRON, rng=rng)
    box(v, 0, 15, 3, 11, 9, 13, IRON, rng=rng)            # body
    for x in range(15, 25):                               # horn: narrows to a point, its underside rising
        k = (x - 15) / 10
        half = 3.4 * (1 - k ** 1.6) + 0.3
        for y in range(3, 11):
            for z in range(9, 13):
                if abs(y + .5 - 7) <= half and z >= 9 + 3.2 * k:
                    box(v, x, x + 1, y, y + 1, z, z + 1, IRON, rng=rng)
    for (x, y, z) in list(v):                             # a worn, brighter working face
        if z == 12:
            v[x, y, z] = tuple(min(255, int(c * 1.22)) for c in v[x, y, z])
    return v


def block(rng, x0, y0, z0, n, lift):
    """A cube of 2 x 2 x 2 pieces, each its own material; the top front one still hovers above its place."""
    names = {(0, 0, 0): "stone", (1, 0, 0): "stone", (0, 1, 0): "wood", (1, 1, 0): "brick",
             (0, 0, 1): "amethyst", (1, 0, 1): "teal", (0, 1, 1): "grass", (1, 1, 1): "gold"}
    v = {}
    for (i, j, k), m in names.items():
        up = lift if (i, j, k) == (1, 1, 1) else 0
        a, b, c = x0 + i * n, y0 + j * n, z0 + k * n + up
        box(v, a, a + n, b, b + n, c, c + n, MATS[m], 0.07, rng)
        for (x, y, z) in list(v):                         # a darker rim, so each piece reads as one piece
            if a <= x < a + n and b <= y < b + n and c <= z < c + n:
                edge = sum((x in (a, a + n - 1), y in (b, b + n - 1), z in (c, c + n - 1)))
                if edge >= 2:
                    v[x, y, z] = tuple(int(q * 0.80) for q in v[x, y, z])
                if m == "grass" and z < c + n - 2:
                    v[x, y, z] = tuple(int(q * rng.uniform(0.92, 1.05)) for q in MATS["dirt"])
    return v


def draw(theme, size):
    t, rng = THEMES[theme], random.Random(7)
    S = size * 2
    img = Image.new("RGB", (S, S), t["bg1"])
    small = Image.new("RGB", (128, 128))
    for px in range(128):
        for py in range(128):
            d = min(1, math.hypot(px - 64, py - 58) / 84)
            small.putpixel((px, py), tuple(int(a + (b - a) * d ** 1.1) for a, b in zip(t["bg0"], t["bg1"])))
    img = small.resize((S, S), Image.BICUBIC)

    v = anvil(rng)
    n = 4
    v.update(block(rng, 3, 3, 13, n, 3))
    u = S / 38.0                                          # half the width of one voxel's top face
    hx, hy, hz = u * 0.866, u * 0.5, u
    pts = [((x - y) * hx, (x + y) * hy - z * hz) for (x, y, z) in v]
    cx, cy = (min(p[0] for p in pts) + max(p[0] for p in pts)) / 2, (min(p[1] for p in pts) + max(p[1] for p in pts)) / 2
    ox, oy = S / 2 - cx, S / 2 - cy

    def P(x, y, z):
        return (ox + (x - y) * hx, oy + (x + y) * hy - z * hz)

    # soft light behind the block, and a shadow on the ground
    lay = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    gx, gy = P(7, 7, 18)
    d.ellipse([gx - S * .27, gy - S * .27, gx + S * .27, gy + S * .27], fill=(*t["glow"], 120))
    lay = lay.filter(ImageFilter.GaussianBlur(S * .07))
    img.paste(lay, (0, 0), lay)
    lay = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(lay).polygon([P(0, 1, 0), P(18, 1, 0), P(18, 14, 0), P(0, 14, 0)], fill=(0, 0, 0, 170))
    lay = lay.filter(ImageFilter.GaussianBlur(S * .018))
    img.paste(lay, (0, 0), lay)

    d = ImageDraw.Draw(img)

    def shade(c, f):
        return tuple(max(0, min(255, int(q * f))) for q in c)

    for (x, y, z) in sorted(v, key=lambda p: (p[0] + p[1] + p[2], p[2])):
        c = v[x, y, z]
        if (x, y + 1, z) not in v:                        # left face
            d.polygon([P(x, y + 1, z + 1), P(x + 1, y + 1, z + 1), P(x + 1, y + 1, z), P(x, y + 1, z)], fill=shade(c, .82))
        if (x + 1, y, z) not in v:                        # right face
            d.polygon([P(x + 1, y, z + 1), P(x + 1, y + 1, z + 1), P(x + 1, y + 1, z), P(x + 1, y, z)], fill=shade(c, .60))
        if (x, y, z + 1) not in v:                        # top
            under = any((x, y, z + k) in v for k in range(2, 6))
            d.polygon([P(x, y, z + 1), P(x + 1, y, z + 1), P(x + 1, y + 1, z + 1), P(x, y + 1, z + 1)], fill=shade(c, .72 if under else 1.12))

    for (sx, sy, r) in [(.17, .30, .013), (.13, .17, .009), (.83, .27, .013), (.77, .15, .009), (.88, .42, .008), (.12, .45, .008)]:
        a, b, r = sx * S, sy * S, r * S
        d.polygon([(a, b - r), (a + r, b), (a, b + r), (a - r, b)], fill=t["spark"])
    return img.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("theme", nargs="?", default="forge", choices=sorted(THEMES))
    ap.add_argument("--size", type=int, default=1024)
    a = ap.parse_args()
    draw(a.theme, a.size).save(a.out, optimize=True)
