"""Bare winter deciduous trees, built in layers the End-tree way. Sizes: sapling (fence trunk), young (fence trunk), mature (1 log), big (2x2 = 4 core), ancient (3x3
ring = 8 core). Limbs are logs with the axis of each step; thin ends are fences whose connections are worked out here
(setblock does not connect the last fence placed). Lines are 6-connected so fences meet face to face.
Layers written separately: wood (logs + fences), snow (snow layers on logs that face the sky + patchy ground snow).
tree_builder.py calls it (--method winter).
"""
import sys, json, math, random, pathlib

R = pathlib.Path(__file__).resolve().parents[1]
WOOD = {"oak": ("oak_log", "oak_fence"), "birch": ("birch_log", "birch_fence"), "dark_oak": ("dark_oak_log", "dark_oak_fence"),
        "dead": ("stripped_pale_oak_log", "pale_oak_fence")}
# size: trunk height, core offsets, limb count, limb length, generations drawn as log, total generations, x spacing
CORE1 = [(0, 0)]
CORE4 = [(0, 0), (1, 0), (0, 1), (1, 1)]
CORE8 = [(dx, dz) for dx in (-1, 0, 1) for dz in (-1, 0, 1) if (dx, dz) != (0, 0)]
SIZES = [("sapling", 3, CORE1, 3, 2, -1, 2, 8), ("young", 5, CORE1, 4, 3, -1, 3, 12), ("mature", 7, CORE1, 4, 5, 0, 3, 20),
         ("big", 10, CORE4, 5, 8, 0, 4, 28), ("ancient", 13, CORE8, 6, 10, 0, 4, 38)]


def line(a, b):
    """6-connected cells from a to b, each with the axis it was stepped on."""
    x, y, z = a; out = [((x, y, z), "y")]
    while (x, y, z) != tuple(b):
        d = [b[0] - x, b[1] - y, b[2] - z]
        i = max(range(3), key=lambda k: abs(d[k]) * (0.9 if k == 1 else 1.0))  # a little flatter
        s = 1 if d[i] > 0 else -1
        if i == 0: x += s
        elif i == 1: y += s
        else: z += s
        out.append(((x, y, z), "xyz"[i]))
    return out


def tree(species, size, ox, oz, rnd):
    log, fence = WOOD[species]
    name, H, core, nl, L, loggen, gens, _ = size
    cells = {}                                       # pos -> ("log", axis) | ("fence",)
    edges = set()                                    # fence links along a branch (pairs of positions)
    def put(p, kind):
        if kind[0] == "fence" and cells.get(p, ("",))[0] == "log": return
        cells[p] = kind
    trunk = "fence" if loggen < 0 else "log"
    y0 = -60
    lean = (rnd.uniform(-0.12, 0.12), rnd.uniform(-0.12, 0.12))
    for h in range(H):
        sx, sz = round(lean[0] * h), round(lean[1] * h)
        for dx, dz in core:
            if len(core) > 1 and h > H * 0.75 and (dx, dz) != core[0] and rnd.random() < 0.5: continue   # taper
            put((ox + dx + sx, y0 + h, oz + dz + sz), (trunk, "y"))
    if len(core) > 1:                                # root flare: logs laid out from the base
        for k in range(len(core) + 2):
            a = rnd.uniform(0, 2 * math.pi); r = 2 + (len(core) > 4)
            for i in range(1, r + 1):
                put((ox + round(math.cos(a) * i), y0 + (0 if i > 1 else rnd.randint(0, 1)), oz + round(math.sin(a) * i)),
                    ("log", "x" if abs(math.cos(a)) > abs(math.sin(a)) else "z"))
    top = (ox + round(lean[0] * H), y0 + H, oz + round(lean[1] * H))

    def branch(p, d, length, gen):
        e = (round(p[0] + d[0] * length), round(p[1] + d[1] * length), round(p[2] + d[2] * length))
        kind = "log" if gen <= loggen else "fence"
        seg = line(p, e)
        for q, ax in seg[1:]: put(q, (kind, ax))
        for (a, _), (b, _) in zip(seg, seg[1:]):
            if a[1] == b[1]: edges.add(frozenset((a, b)))
        if gen + 1 >= gens or length < 2: return
        for k in range(rnd.choice((1, 2, 2)) if gen else rnd.choice((2, 3))):
            yaw = math.atan2(d[2], d[0]) + rnd.uniform(-0.9, 0.9); up = max(-0.1, d[1] + rnd.uniform(-0.15, 0.35))
            twig = gen + 1 > loggen                  # the child is drawn in fences
            # in game: steep fence twigs climbed in zig-zags and children started along the parent ran
            # beside it - both read as LADDERS. Fence twigs stay mostly level (up <= 0.45), start at the tip only,
            # and are at most 4 long.
            cap = 0.45 if twig else 0.95
            hz = math.sqrt(max(0.0, 1 - min(up, cap) ** 2))
            nd = (math.cos(yaw) * hz, min(up, cap), math.sin(yaw) * hz)
            t = 1.0 if twig else rnd.uniform(0.55, 1.0)
            s = (round(p[0] + (e[0] - p[0]) * t), round(p[1] + (e[1] - p[1]) * t), round(p[2] + (e[2] - p[2]) * t))
            n = max(1, round(length * rnd.uniform(0.5, 0.7)))
            branch(s, nd, min(n, 4) if twig else n, gen + 1)

    for i in range(nl):
        yaw = 2 * math.pi * i / nl + rnd.uniform(-0.4, 0.4)
        up = rnd.uniform(0.35, 0.75)
        hz = math.sqrt(1 - up * up)
        hh = round(H * rnd.uniform(0.55, 0.95)) if i else H - 1
        sx, sz = round(lean[0] * hh), round(lean[1] * hh)
        start = (ox + sx + (1 if len(core) == 4 and math.cos(yaw) > 0 else 0), y0 + hh, oz + sz + (1 if len(core) == 4 and math.sin(yaw) > 0 else 0))
        branch(start, (math.cos(yaw) * hz, up, math.sin(yaw) * hz), L, 0)
    branch(top, (rnd.uniform(-0.2, 0.2), 1, rnd.uniform(-0.2, 0.2)), max(2, L // 2), 1 if loggen >= 0 else 0)
    return cells, edges


def states(species, cells, edges):
    log, fence = WOOD[species]; out = {}
    for (x, y, z), k in cells.items():
        if k[0] == "log": out[(x, y, z)] = f"minecraft:{log}[axis={k[1]}]"
        else:
            c = {}
            for n, (dx, dz) in (("north", (0, -1)), ("south", (0, 1)), ("east", (1, 0)), ("west", (-1, 0))):
                q = (x + dx, y, z + dz)
                c[n] = "true" if q in cells and (cells[q][0] == "log" or frozenset(((x, y, z), q)) in edges) else "false"
            out[(x, y, z)] = f"minecraft:{fence}[east={c['east']},north={c['north']},south={c['south']},waterlogged=false,west={c['west']}]"
    return out


def snow(cells, rnd, ground):
    s = {}
    for (x, y, z), k in cells.items():
        if k[0] == "log" and (x, y + 1, z) not in cells and rnd.random() < (0.85 if k[1] != "y" else 0.6):
            s[(x, y + 1, z)] = f"minecraft:snow[layers={rnd.choice((1, 1, 2))}]"
    for (cx, cz, r) in ground:                       # patchy ground snow under each crown
        for dx in range(-r, r + 1):
            for dz in range(-r, r + 1):
                p = (cx + dx, -60, cz + dz)
                if dx * dx + dz * dz <= r * r and p not in cells and rnd.random() < 0.7 - 0.4 * math.hypot(dx, dz) / r:
                    s[p] = f"minecraft:snow[layers={rnd.choice((1, 1, 1, 2))}]"
    return s
