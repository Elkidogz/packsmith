"""More varied custom trees. The shapes, from photographs of real trees and from game art:
  baobab     fat column, flat forked finger crown
  umbrella   short trunk, forks doubling in a fan, flat-bottom dome
  banyan     low wide limbs on straight prop roots, root skirt
  willow     thin trunk, dome crown, straight curtains with gaps
  windswept  hard lean, bleached deadwood, pads on the downwind side
  mushroom   bent stalk, domed cap with a pale rim, gills, little caps
  wisteria   short rope trunk of twisted strands, flat ceiling, hanging strands, petal carpet
  reclining  trunk runs along the ground then rises, weeping fringe
Extras from the findings: flared foot, surface-root ridges, glow vein up the trunk, shelf
mushrooms + moss on the trunk, crown as separate pads. No sculk.
Each type has a natural and a fantasy palette. tree_builder.py calls it (--method type).
"""
import sys, json, math, random, pathlib
H = pathlib.Path(__file__).resolve().parent; R = H.parent
sys.path.insert(0, str(H))

AX = ("_log", "_wood", "_stem", "_hyphae", "basalt", "bone_block", "froglight", "quartz_pillar", "mushroom_stem")


def mc(b, axis=None):
    b = b if b.startswith("minecraft:") else "minecraft:" + b
    if axis and any(k in b for k in AX) and "[" not in b and "mushroom_stem" not in b:
        b += f"[axis={axis}]"
    return b


PAL = {
    "baobab":    {"natural": dict(bark=["stripped_acacia_wood", "stripped_acacia_wood", "smooth_red_sandstone", "terracotta"], leaf="acacia_leaves", leaf2="jungle_leaves"),
                  "fantasy": dict(bark=["calcite", "smooth_quartz", "pale_oak_wood"], leaf="cherry_leaves", leaf2="pink_wool", glow="pearlescent_froglight")},
    "umbrella":  {"natural": dict(bark=["stripped_spruce_wood", "spruce_wood", "packed_mud"], leaf="dark_oak_leaves", leaf2="spruce_leaves", sap="red_terracotta"),
                  "fantasy": dict(bark=["crimson_hyphae", "stripped_crimson_hyphae"], leaf="warped_wart_block", leaf2="nether_wart_block", glow="shroomlight")},
    "banyan":    {"natural": dict(bark=["oak_wood", "stripped_oak_wood", "mangrove_wood"], leaf="jungle_leaves", leaf2="oak_leaves"),
                  "fantasy": dict(bark=["pale_oak_wood", "stripped_pale_oak_wood"], leaf="azalea_leaves", leaf2="flowering_azalea_leaves", glow="verdant_froglight")},
    "willow":    {"natural": dict(bark=["dark_oak_wood", "mangrove_wood"], leaf="mangrove_leaves", leaf2="oak_leaves", hang="vine"),
                  "fantasy": dict(bark=["warped_hyphae", "stripped_warped_hyphae"], leaf="warped_wart_block", leaf2="prismarine", hang="cyan_stained_glass_pane", glow="sea_lantern")},
    "windswept": {"natural": dict(bark=["spruce_wood", "stripped_spruce_wood"], dead=["stripped_birch_wood", "bone_block", "calcite"], leaf="spruce_leaves", leaf2="dark_oak_leaves"),
                  "fantasy": dict(bark=["basalt", "polished_basalt"], dead=["calcite", "smooth_quartz"], leaf="budding_amethyst", leaf2="amethyst_block", glow="pearlescent_froglight")},
    "mushroom":  {"natural": dict(stalk="mushroom_stem", cap="red_mushroom_block", rim="white_wool", gill="mushroom_stem", small="red_mushroom"),
                  "fantasy": dict(stalk="mushroom_stem", cap="purple_concrete", rim="magenta_wool", gill="purple_stained_glass", small="brown_mushroom", glow="ochre_froglight")},
    "wisteria":  {"natural": dict(bark=["oak_wood", "stripped_oak_wood", "spruce_wood"], leaf="flowering_azalea_leaves", flower="purple_stained_glass_pane", flower2="magenta_stained_glass_pane", petal="pink_petals"),
                  "fantasy": dict(bark=["pale_oak_wood", "calcite"], leaf="cherry_leaves", flower="pink_stained_glass_pane", flower2="purple_stained_glass_pane", petal="pink_petals", glow="pearlescent_froglight")},
    "reclining": {"natural": dict(bark=["birch_wood", "stripped_birch_wood"], leaf="birch_leaves", leaf2="azalea_leaves", hang="vine"),
                  "fantasy": dict(bark=["cherry_wood", "stripped_cherry_wood"], leaf="cherry_leaves", leaf2="pink_wool", hang="pink_stained_glass_pane", glow="ochre_froglight")},
}


class T:
    def __init__(self, seed, P):
        self.M, self.rnd, self.P = {}, random.Random(seed), P

    def put(self, p, b, over=True):
        p = (round(p[0]), round(p[1]), round(p[2]))
        if over or p not in self.M: self.M[p] = b

    def bark(self, axis="y"):
        return mc(self.rnd.choice(self.P["bark"]), axis)

    def disc(self, c, r, y, b, over=True, fill=1.0):
        for dx in range(-int(r) - 1, int(r) + 2):
            for dz in range(-int(r) - 1, int(r) + 2):
                if dx * dx + dz * dz <= r * r and self.rnd.random() < fill:
                    self.put((c[0] + dx, y, c[1] + dz), b() if callable(b) else b, over)

    def line(self, a, b, thick=0, block=None):
        n = max(1, int(max(abs(b[i] - a[i]) for i in range(3)) * 1.5))
        for i in range(n + 1):
            t = i / n; p = [a[k] + (b[k] - a[k]) * t for k in range(3)]
            d = [b[k] - a[k] for k in range(3)]
            axis = "y" if abs(d[1]) >= max(abs(d[0]), abs(d[2])) else ("x" if abs(d[0]) >= abs(d[2]) else "z")
            for dx in range(-thick, thick + 1):
                for dz in range(-thick, thick + 1):
                    if abs(dx) + abs(dz) <= thick:
                        self.put((p[0] + dx, p[1], p[2] + dz), block or self.bark(axis))

    def leaf(self):
        L = self.P.get("leaf2") if self.P.get("leaf2") and self.rnd.random() < 0.25 else self.P["leaf"]
        return mc(L) + ("[persistent=true]" if "leaves" in L else "")

    def pad(self, c, r, h=2):                       # a rounded crown pad
        for y in range(h + 1):
            rr = r * (1 - (y / (h + 1)) ** 2) if y else r * 0.8
            self.disc((c[0], c[2]), rr, c[1] + y, self.leaf, over=False, fill=0.92)

    def flare(self, r, h=3):                        # M01 flared foot
        for y in range(h):
            self.disc((0, 0), r + (h - y) * 0.7, y, self.bark)

    def roots(self, n, reach):                      # M03 surface ridges
        for i in range(n):
            a = 2 * math.pi * i / n + self.rnd.uniform(-0.3, 0.3); L = self.rnd.randint(reach // 2, reach)
            for k in range(2, L):
                self.put((k * math.cos(a), 0 if k > 3 else 1, k * math.sin(a)), self.bark("x"))

    def glow_vein(self, top):                       # M04, C04: a light line spiralling up the trunk surface
        g = self.P.get("glow")
        if not g: return
        for y in range(1, top):
            a = y * 0.5
            p = (round(2 * math.cos(a)), y, round(2 * math.sin(a)))
            if p in self.M: self.M[p] = mc(g, "y")

    def shelf(self, top):                           # M08 shelf mushrooms, M09 moss
        for _ in range(self.rnd.randint(2, 4)):
            y = self.rnd.randint(3, max(4, top - 3)); a = self.rnd.uniform(0, 2 * math.pi)
            c = (round(3 * math.cos(a)), y, round(3 * math.sin(a)))
            self.disc((c[0], c[2]), 1.5, y, mc("brown_mushroom_block"), over=False)
        for p in [p for p in self.M if p[1] <= 2]:
            if self.rnd.random() < 0.3 and (p[0], p[1] + 1, p[2]) not in self.M:
                self.put((p[0], p[1] + 1, p[2]), mc("moss_carpet"), over=False)


def baobab(t):
    Hh = t.rnd.randint(14, 19); t.flare(3.2, 2)
    for y in range(Hh):
        r = 2.6 + 0.6 * math.sin(math.pi * y / Hh)          # swells in the middle
        t.disc((0, 0), r, y, t.bark)
    for i in range(t.rnd.randint(5, 7)):                    # flat forked fingers
        a = 2 * math.pi * i / 6 + t.rnd.uniform(-0.3, 0.3); L = t.rnd.randint(5, 8)
        e = (L * math.cos(a), Hh + t.rnd.randint(0, 2), L * math.sin(a)); t.line((0, Hh - 1, 0), e, 0)
        for s in (-0.5, 0.5):
            f = (e[0] + 3 * math.cos(a + s), e[1] + 1, e[2] + 3 * math.sin(a + s)); t.line(e, f)
            t.pad(f, t.rnd.uniform(2.2, 3.2), 1)
    t.glow_vein(Hh)


def umbrella(t):
    Ht = t.rnd.randint(5, 7)
    for y in range(Ht): t.disc((0, 0), 1.2, y, t.bark)
    tips = []
    def fork(p, a, lvl):
        L = 3 if lvl else 2
        q = (p[0] + L * math.cos(a), p[1] + L, p[2] + L * math.sin(a)); t.line(p, q, 1 if lvl == 0 else 0)          # open fan, not a solid wedge
        if lvl < 3:
            fork(q, a - 0.45, lvl + 1); fork(q, a + 0.45, lvl + 1)
        else: tips.append(q)
    for i in range(4): fork((0, Ht, 0), 2 * math.pi * i / 4 + t.rnd.uniform(-0.2, 0.2), 0)
    top = max(p[1] for p in tips); R_ = max(math.hypot(p[0], p[2]) for p in tips) + 2
    for y in range(int(top), int(top) + 4):                 # flat-bottomed dome
        rr = R_ * math.sqrt(max(0, 1 - ((y - top) / 4) ** 2))
        t.disc((0, 0), rr, y, t.leaf, over=False, fill=0.96)
    if "sap" in t.P:
        for y in (2, 3): t.put((1, y, 0), mc(t.P["sap"]))
    t.roots(6, 6); t.glow_vein(Ht)


def banyan(t):
    Ht = t.rnd.randint(6, 8); t.flare(2.5, 2)
    for y in range(Ht + 2): t.disc((0, 0), 1.6, y, t.bark)
    for i in range(t.rnd.randint(4, 6)):
        a = 2 * math.pi * i / 5 + t.rnd.uniform(-0.3, 0.3); L = t.rnd.randint(8, 12); y0 = Ht + t.rnd.randint(-1, 2)
        e = (L * math.cos(a), y0 + 2, L * math.sin(a)); t.line((0, y0, 0), e, 1)
        for k in range(4, L, 4):                             # prop roots straight down, splayed foot
            x, z = round(k * math.cos(a)), round(k * math.sin(a))
            for y in range(0, y0 + k // 6): t.put((x, y, z), t.bark("y"))
            for d in ((1, 0), (0, 1), (-1, 0), (0, -1)): t.put((x + d[0], 0, z + d[1]), t.bark("y"))
        t.pad((e[0], e[1] + 1, e[2]), t.rnd.uniform(3, 4.2), 2)
    t.pad((0, Ht + 4, 0), 4.5, 2); t.roots(8, 7); t.glow_vein(Ht)


def willow(t):
    Hh = t.rnd.randint(9, 12); lean = t.rnd.uniform(-0.15, 0.15)
    for y in range(Hh): t.disc((lean * y, 0), 0.8 if y > 3 else 1.3, y, t.bark)
    R_ = t.rnd.uniform(6, 7.5); c = (lean * Hh, Hh, 0)
    for y in range(4):
        t.disc((c[0], 0), R_ * math.sqrt(max(0, 1 - (y / 4) ** 2)), Hh + y, t.leaf, over=False, fill=0.95)
    for k in range(int(2 * math.pi * R_ * 0.8)):            # straight curtains with gaps
        if t.rnd.random() < 0.3: continue
        a = 2 * math.pi * k / (2 * math.pi * R_ * 0.8); x, z = c[0] + R_ * math.cos(a), R_ * math.sin(a)
        L = t.rnd.randint(4, 9)
        for d in range(1, L + 1):
            b = t.leaf() if d < 3 else (mc(t.P["hang"]) if t.P["hang"] != "vine" else mc("vine[north=true]"))
            t.put((x, Hh - d, z), b, over=False)
    t.glow_vein(Hh)


def windswept(t):
    Hh = t.rnd.randint(10, 14); bend = t.rnd.choice([-1, 1])
    pts = [(bend * (y / Hh) ** 1.6 * 9, y, 0) for y in range(Hh)]
    for p in pts:
        t.disc((p[0], p[2]), 1.6 if p[1] < Hh // 2 else 1.1, p[1], t.bark)   # thicker below
        if t.rnd.random() < 0.55: t.put((p[0] - bend, p[1], 1), mc(t.rnd.choice(t.P["dead"]), "y"))   # deadwood strip
    for i in range(t.rnd.randint(6, 8)):                    # pads all downwind, fuller
        p = pts[t.rnd.randint(Hh // 3, Hh - 1)]; L = t.rnd.randint(3, 7)
        e = (p[0] + bend * L, p[1] + t.rnd.randint(-1, 1), p[2] + t.rnd.randint(-3, 3)); t.line(p, e)
        t.pad(e, t.rnd.uniform(2.4, 3.4), 2)
    t.flare(2, 2); t.roots(4, 5)


def mushroom(t):
    Hh = t.rnd.randint(10, 14); bend = t.rnd.uniform(0.1, 0.3)
    for y in range(Hh): t.disc((bend * y, 0), 1.6 if y < 3 else 1.1, y, mc(t.P["stalk"]))
    c = (bend * Hh, Hh, 0); R_ = t.rnd.uniform(6, 8)
    for y in range(5):                                       # domed cap
        rr = R_ * math.sqrt(max(0, 1 - (y / 5) ** 2))
        t.disc((c[0], 0), rr, Hh + y, mc(t.P["cap"]))
        if y: t.disc((c[0], 0), rr - 1.2, Hh + y, None if False else mc(t.P["cap"]))
    for k in range(int(2 * math.pi * R_)):                   # pale rim ring under the edge
        a = 2 * math.pi * k / (2 * math.pi * R_); t.put((c[0] + R_ * math.cos(a), Hh - 1, R_ * math.sin(a)), mc(t.P["rim"]))
    t.disc((c[0], 0), R_ - 1.5, Hh - 1, mc(t.P["gill"]), over=False)   # gills
    for _ in range(t.rnd.randint(4, 7)):                     # little ones at the foot
        a = t.rnd.uniform(0, 2 * math.pi); r = t.rnd.uniform(3, 6)
        t.put((r * math.cos(a), 0, r * math.sin(a)), mc(t.P["small"]))
    if t.P.get("glow"): t.put((c[0], Hh - 1, 0), mc(t.P["glow"], "y"))


def wisteria(t):
    Ht = t.rnd.randint(5, 7)
    for s in range(3):                                       # rope trunk of twisted strands
        for y in range(Ht + 1):
            a = y * 0.7 + s * 2.1; t.put((round(1.2 * math.cos(a)), y, round(1.2 * math.sin(a))), t.bark("y"))
    for i in range(6):                                       # flat ceiling limbs
        a = 2 * math.pi * i / 6 + t.rnd.uniform(-0.2, 0.2); L = t.rnd.randint(6, 9)
        t.line((0, Ht, 0), (L * math.cos(a), Ht + 2, L * math.sin(a)))
    R_ = 8.5
    for y in (Ht + 2, Ht + 3): t.disc((0, 0), R_ - (y - Ht - 2), y, t.leaf, over=False, fill=0.9)
    for dx in range(-9, 10):                                 # hanging racemes
        for dz in range(-9, 10):
            if dx * dx + dz * dz <= R_ * R_ and t.rnd.random() < 0.38:
                L = t.rnd.randint(2, 6)
                for d in range(1, L + 1): t.put((dx, Ht + 2 - d, dz), mc(t.P["flower"] if t.rnd.random() < 0.7 else t.P["flower2"]), over=False)
    for dx in range(-10, 11):                                # petal carpet
        for dz in range(-10, 11):
            if dx * dx + dz * dz <= 100 and t.rnd.random() < 0.35 and (dx, 0, dz) not in t.M:
                t.put((dx, 0, dz), mc(t.P["petal"]) + f"[facing=north,flower_amount={t.rnd.randint(1, 4)}]", over=False)
    t.glow_vein(Ht)


def reclining(t):
    L = t.rnd.randint(6, 10); a = t.rnd.uniform(0, 2 * math.pi)
    pts = [(k * math.cos(a), 1 + k * 0.25, k * math.sin(a)) for k in range(L)]
    end = pts[-1]; pts += [(end[0] + 0.3 * j * math.cos(a), end[1] + j, end[2] + 0.3 * j * math.sin(a)) for j in range(1, 8)]
    for p in pts: t.disc((p[0], p[2]), 1.0, p[1], t.bark)
    t.roots(5, 6)
    top = pts[-1]
    for i in range(5):
        b = 2 * math.pi * i / 5; e = (top[0] + 4 * math.cos(b), top[1] + 2, top[2] + 4 * math.sin(b)); t.line(top, e)
        t.pad(e, 2.6, 1)
        for k in range(t.rnd.randint(3, 6)):                 # weeping fringe
            t.put((e[0] + 2.5 * math.cos(b), e[1] - 1 - k, e[2] + 2.5 * math.sin(b)),
                  mc(t.P["hang"]) if t.P["hang"] != "vine" else mc("vine[north=true]"), over=False)
    t.shelf(int(top[1])) if t.P.get("glow") is None else t.glow_vein(int(top[1]))


TYPES = dict(baobab=baobab, umbrella=umbrella, banyan=banyan, willow=willow, windswept=windswept, mushroom=mushroom,
             wisteria=wisteria, reclining=reclining)
