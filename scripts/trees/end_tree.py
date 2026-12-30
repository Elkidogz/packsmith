"""Custom tree generator - the method of a basalt and amethyst tree (built in layers, with the five blocks as a palette so the same method makes different trees:
  1 WOOD      tapering, leaning trunk; 11 branches each different (long out, short, steep up, drooping down), curving,
              some forking; root flare. Even, symmetric arms are what did NOT land.
  2 LIGHT     a few light blocks close to the trunk inside the crown; tinted glass on their open faces, never against
              the wood (light glows through - hanging strands of lights read as white cubes and did NOT land)
  3 FOLIAGE   round the glass (sides, not under); branch tops; branch sides denser toward the ends; mostly the main
              foliage block, some of the second; a second layer on tops and sides
  4 ENDS      at each branch end: 2-3 foliage stacked down under the wood one in from the tip, a chain, a tinted pane;
              then pane drips under some foliage
tree_builder.py calls it (--method end).
"""
import sys, json, math, random, pathlib
H = pathlib.Path(__file__).resolve().parent; R = H.parent
sys.path.insert(0, str(H))

PALETTES = {   # wood (has axis), root, light (has axis?), glass, pane, foliage main, foliage second, hanging
    "basalt_amethyst": dict(wood="basalt", root="polished_basalt", light="pearlescent_froglight", glass="purple_stained_glass",
                            pane="purple_stained_glass_pane", fol="budding_amethyst", fol2="amethyst_block", hang="chain"),
    "crimson_wart":    dict(wood="crimson_stem", root="crimson_hyphae", light="shroomlight", glass="red_stained_glass",
                            pane="red_stained_glass_pane", fol="nether_wart_block", fol2="crimson_nylium", hang="chain"),
    "warped_sea":      dict(wood="warped_stem", root="warped_hyphae", light="sea_lantern", glass="cyan_stained_glass",
                            pane="cyan_stained_glass_pane", fol="warped_wart_block", fol2="prismarine", hang="chain"),
    "cherry_ochre":    dict(wood="cherry_log", root="cherry_wood", light="ochre_froglight", glass="pink_stained_glass",
                            pane="pink_stained_glass_pane", fol="cherry_leaves[persistent=true]", fol2="pink_wool", hang="chain"),
    "mangrove_verdant": dict(wood="mangrove_log", root="muddy_mangrove_roots", light="verdant_froglight", glass="lime_stained_glass",
                             pane="lime_stained_glass_pane", fol="mangrove_leaves[persistent=true]", fol2="moss_block", hang="chain"),
}
AXIS = ("basalt", "_stem", "_log", "_hyphae", "_wood", "froglight", "muddy_mangrove_roots")


def mc(b):
    return b if b.startswith("minecraft:") else "minecraft:" + b


def with_axis(block, axis):
    if any(k in block for k in AXIS) and "muddy" not in block:
        return mc(block) + f"[axis={axis}]"
    return mc(block)


def grow(P, seed):
    rnd = random.Random(seed)
    W, tips, bcells = {}, [], {}                     # wood cells, branch tips, branch cell -> fraction along
    def put(x, y, z, axis="y", root=False):
        W[(round(x), round(y), round(z))] = with_axis(P["root"] if root else P["wood"], axis)
    Ht = rnd.randint(15, 19); lean = (rnd.uniform(-0.2, 0.2), rnd.uniform(-0.2, 0.2))
    for k in range(Ht + 1):                           # 1 trunk: 3x3 foot, 2x2 middle, 1x1 top, leaning
        ox, oz = lean[0] * k, lean[1] * k
        w = 1 if k < 6 else (0.5 if k < 12 else 0)
        rng = [-1, 0, 1] if w == 1 else ([0, 1] if w == 0.5 else [0])
        for dx in rng:
            for dz in rng:
                if w == 1 and abs(dx) + abs(dz) == 2 and k > 3: continue
                put(ox + dx, k, oz + dz)
    for i in range(7):                                # roots, uneven
        a = math.radians(i * 51 + rnd.randint(-15, 15))
        for kk in range(2, rnd.randint(3, 5) + 1):
            for y in range(0, max(1, 4 - kk)):
                put(kk * math.cos(a), y, kk * math.sin(a), root=True)

    def branch(x, y, z, a, length, climb, droop, drift, thick, depth):
        px, py, pz = x, y, z
        for step in range(1, length + 1):
            a += drift
            nx, nz = px + math.cos(a), pz + math.sin(a)
            frac = step / length
            ny = py + (climb if frac < 0.55 else (-droop if frac > 0.75 else climb * 0.2))
            dx, dy, dz = nx - px, ny - py, nz - pz
            axis = "y" if abs(dy) > max(abs(dx), abs(dz)) else ("x" if abs(dx) >= abs(dz) else "z")
            put(nx, ny, nz, axis); bcells[(round(nx), round(ny), round(nz))] = frac
            if round(ny) != round(py): put(nx, py, nz, axis)
            if thick and step <= length // 3: put(nx, ny - 1, nz, "y")
            px, py, pz = nx, ny, nz
            if depth < 2 and step == length // 2 and rnd.random() < (0.55 if depth == 0 else 0.35):
                branch(px, py, pz, a + rnd.choice([-1, 1]) * rnd.uniform(0.5, 1.0), max(3, length // 2 + rnd.randint(-1, 2)),
                       climb * rnd.uniform(0.6, 1.2), droop * rnd.uniform(0.6, 1.3), -drift, False, depth + 1)
        tips.append(((round(px), round(py), round(pz)), a))

    KINDS = {"out": (10, 13, 0.5, 0.5), "short": (4, 6, 0.6, 0.4), "up": (6, 9, 1.3, 0.1), "down": (7, 10, 0.1, 1.0)}
    order = ["out", "short", "up", "down", "out", "short", "up", "down", "out", "short", "down"]; rnd.shuffle(order)
    for i, a in enumerate(sorted(rnd.uniform(0, 2 * math.pi) for _ in range(11))):
        lo, hi, climb, droop = KINDS[order[i]]
        k = rnd.randint(6, Ht - 1) if order[i] != "up" else rnd.randint(10, Ht - 1)
        length = rnd.randint(lo, hi)
        branch(lean[0] * k, k, lean[1] * k, a, length, climb * rnd.uniform(0.85, 1.15), droop * rnd.uniform(0.85, 1.15),
               rnd.uniform(-0.15, 0.15), length >= 10, 0)

    M = dict(W)
    N6 = [(1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1), (0, 1, 0), (0, -1, 0)]
    S4 = N6[:4]
    free = lambda p: p not in M
    add = lambda p, v: M.setdefault(p, v)
    wood = lambda p: p in W
    # 2 LIGHT: 3-4 lights against the trunk inside the crown; glass on their open faces, never against wood
    trunk_cells = [p for p in W if p not in bcells and 8 <= p[1] <= Ht - 2]
    lights = []
    for _ in range(rnd.randint(3, 4)):
        for _try in range(40):
            t = rnd.choice(trunk_cells); d = rnd.choice(S4); p = (t[0] + d[0], t[1], t[2] + d[2])
            if free(p) and all(abs(p[1] - q[1]) > 2 or abs(p[0] - q[0]) + abs(p[2] - q[2]) > 3 for q in lights):
                M[p] = with_axis(P["light"], "y"); lights.append(p); break
    glass = []
    for l in lights:
        for d in N6:
            q = (l[0] + d[0], l[1] + d[1], l[2] + d[2])
            if free(q) and not any(wood((q[0] + e[0], q[1] + e[1], q[2] + e[2])) for e in N6):
                M[q] = mc(P["glass"]); glass.append(q)
    fol = lambda: mc(P["fol"]) if rnd.random() < 0.75 else mc(P["fol2"])      # "mostly budding"
    # 3 FOLIAGE: round the glass (sides only, not under), branch tops, sides denser toward the ends, a second layer
    for g in glass:
        for d in S4 + [(0, 1, 0)]:
            q = (g[0] + d[0], g[1] + d[1], g[2] + d[2])
            if free(q) and not wood(q): add(q, fol())
    for b, frac in bcells.items():
        if frac < 0.25: continue
        add((b[0], b[1] + 1, b[2]), fol())                                    # tops
        for d in S4:                                                          # sides, denser toward the end
            if rnd.random() < 0.25 + 0.6 * frac: add((b[0] + d[0], b[1], b[2] + d[2]), fol())
    layer1 = [p for p, v in M.items() if v in (mc(P["fol"]), mc(P["fol2"]))]
    for p in layer1:                                                          # another layer on tops and sides
        if rnd.random() < 0.45: add((p[0], p[1] + 1, p[2]), fol())
        if rnd.random() < 0.25:
            d = rnd.choice(S4); add((p[0] + d[0], p[1], p[2] + d[2]), fol())
    # 4 ENDS: one in from each tip, 2-3 foliage stacked down under the wood, a chain, a tinted pane; then drips
    for (tx, ty, tz), a in tips:
        bx, bz = round(tx - math.cos(a)), round(tz - math.sin(a))
        under = [p for p in W if p[0] == bx and p[2] == bz]
        by = min((p[1] for p in under), default=ty) - 1
        n = rnd.randint(2, 3)
        for i in range(n): M[(bx, by - i, bz)] = mc(P["fol"])
        M[(bx, by - n, bz)] = mc(P["hang"]) + "[axis=y]"
        M[(bx, by - n - 1, bz)] = mc(P["pane"])
    for p in [p for p, v in M.items() if v in (mc(P["fol"]), mc(P["fol2"]))]:
        q = (p[0], p[1] - 1, p[2])
        if free(q) and rnd.random() < 0.12 and p[1] > 4:
            M[q] = mc(P["pane"])
            if rnd.random() < 0.4 and free((q[0], q[1] - 1, q[2])): M[(q[0], q[1] - 1, q[2])] = mc(P["pane"])
    return M
