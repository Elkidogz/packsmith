"""Connection states baked into a voxel model (design review T6). Jigsaw placement never recomputes them (X3, reproduced:
iron bars and a nether-brick fence stayed unjoined in 6 of 6 copies), so the model must carry the states the game
would compute after a neighbour update.

Ported from the ice castle (ice_castle): gen_fortress.py:connect (walls and
panes, names read live as the palette grows) and gen_village.py:connect (the same over any model M). Extended,
by vanilla's rules, to fences (FenceBlock), iron bars (IronBarsBlock), wall heights and posts (WallBlock), stair shapes
(StairBlock.getStairsShape) and redstone wire sides (RedStoneWireBlock.getConnectionState). Power is never touched:
puzzles settle it in the game (T7).

    n = apply(M, pal)            # rewrite every connectable cell in place; returns the cells changed
    bad = unjoined(M, pal)       # [((x, y, z), have, want)]: cells whose state is not the computed one
    P, inner = context(R, pal, openings, round_, mode, stand)   # a room padded with its cavity's walls (kit, T6)

Shapes are not in the game's reports, so `full()` and `sturdy()` are name tables, conservative where unsure (a block
the table does not know is not full). The same tables answer the fluid rule (`holds`, T8).
"""
from __future__ import annotations

import numpy as np

OMIT, AIR = 0, 1
DIRS = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}
OPP = {"north": "south", "south": "north", "east": "west", "west": "east"}
CW = {"north": "east", "east": "south", "south": "west", "west": "north"}
CCW = {v: k for k, v in CW.items()}

# --- shape tables (the last path segment of the id)
_EMPTY = {"air", "cave_air", "void_air", "light", "water", "lava", "bubble_column", "structure_void"}
_FULL_IDS = {"sea_lantern", "glass", "tinted_glass", "mushroom_stem", "spawner", "trial_spawner", "vault", "barrel",
             "jack_o_lantern", "carved_pumpkin", "pumpkin", "melon", "barrier", "jigsaw", "soul_sand",
             "budding_amethyst", "creaking_heart", "glowstone", "shroomlight", "obsidian", "crying_obsidian"}
_FULL_SUFFIX = ("_block", "_leaves", "_planks", "_bricks", "_tiles", "_wool", "_concrete", "_terracotta", "_ore", "_log",
                "_wood", "_glass")
_NOT_FULL = ("_stairs", "_slab", "_wall", "_fence", "fence_gate", "_pane", "_bars", "chain", "_door", "trapdoor",
             "_button", "lever", "pressure_plate", "torch", "_sign", "banner", "carpet", "rail", "redstone_wire",
             "repeater", "comparator", "_bed", "skull", "_head", "candle", "cake", "flower_pot", "potted_", "campfire",
             "anvil", "lectern", "brewing_stand", "cauldron", "hopper", "grindstone", "bell", "scaffolding", "fire",
             "cobweb", "end_rod", "lightning_rod", "cluster", "_bud", "pointed_dripstone", "ladder", "vine", "chest",
             "enchanting_table", "stonecutter", "daylight_detector", "coral", "kelp", "seagrass", "sapling", "roots",
             "fungus", "sprouts", "mushroom", "_plant", "azalea", "dripleaf", "snow", "dirt_path", "farmland",
             "conduit", "dragon_egg", "heavy_core", "pot", "tripwire", "lichen", "sculk_vein", "petals", "leaf_litter",
             "spore_blossom", "portal", "end_gateway", "frogspawn", "egg", "sea_pickle", "lily_pad", "cocoa", "berry",
             "nether_wart", "bamboo", "sugar_cane", "cactus", "chorus", "piston_head", "moving_piston",
             "grass", "fern", "bush", "flower", "tulip", "orchid",
             "allium", "bluet", "daisy", "poppy", "dandelion", "cornflower", "lily", "rose", "peony", "lilac",
             "wheat", "carrots", "potatoes", "beetroots", "melon_stem", "pumpkin_stem", "torchflower", "pitcher",
             "hanging", "frame", "_lantern", "lantern")
_EXCEPTION = ("leaves", "barrier", "carved_pumpkin", "jack_o_lantern", "melon", "pumpkin", "shulker_box")
# blocks lava cannot enter that are not full cubes (FlowingFluid.canHoldFluid; legacy-solid collision shapes)
_HOLDS = ("_door", "_sign", "ladder", "anvil", "cauldron", "enchanting_table", "brewing_stand", "stonecutter",
          "grindstone", "_bed", "cake", "lectern")
_SIGNAL = ("lever", "_button", "pressure_plate", "redstone_torch", "redstone_wall_torch", "redstone_block",
           "daylight_detector", "target", "trapped_chest", "tripwire_hook", "detector_rail", "comparator", "lectern",
           "sculk_sensor", "lightning_rod")
_NON_CONDUCTOR = ("glass", "redstone_block", "observer", "piston", "leaves", "barrier", "beacon", "slime_block",
                  "honey_block", "glowstone", "spawner", "vault", "shulker_box", "ice")
_POST_OVERRIDE = ("torch", "pressure_plate", "tripwire")      # WALL_POST_OVERRIDE (+ standing signs and banners)


def _seg(name: str) -> str:
    return name.split(":", 1)[-1]


def full(name: str, props=None) -> bool:
    """A full cube: it seals a fluid, carries a fence and stands a player (conservative: unknown is not full)."""
    s = _seg(name)
    if not name or s in _EMPTY:
        return False
    if s.endswith("_slab"):
        return (props or {}).get("type") == "double"
    if s in _FULL_IDS or s.endswith(_FULL_SUFFIX):    # every *_block id is a full cube (coral, wart, snow, mushroom)
        return True
    return not any(k in s for k in _NOT_FULL)


def exception(name: str) -> bool:
    """Block.isExceptionForConnection: never joined by walls, fences, panes or bars."""
    s = _seg(name)
    return any(k in s for k in _EXCEPTION)


def is_wall(name):
    return _seg(name).endswith("_wall")


def is_fence(name):
    return _seg(name).endswith("_fence")


def is_gate(name):
    return _seg(name).endswith("fence_gate")


def is_pane(name):
    s = _seg(name)
    return s.endswith("glass_pane") or s.endswith("_bars")


def is_stairs(name):
    return _seg(name).endswith("_stairs")


def is_wire(name):
    return name == "minecraft:redstone_wire"


def wooden(name):
    return is_fence(name) and _seg(name) != "nether_brick_fence"


def sturdy(name, props, face: str) -> bool:
    """The block's `face` side (north/south/east/west) is a full sturdy face (isFaceSturdy, SupportType.FULL)."""
    if full(name, props):
        return True
    if is_stairs(name):
        f, sh = props.get("facing", "north"), props.get("shape", "straight")
        if sh == "straight":
            return face == f
        if sh == "inner_left":
            return face in (f, CCW[f])
        if sh == "inner_right":
            return face in (f, CW[f])
    return False


def holds(name, props, fluid: str) -> bool:
    """The cell keeps `fluid` out (T8): the same fluid, a full cube, or a block the fluid cannot enter (for lava, every
    waterloggable block too: SimpleWaterloggedBlock takes water only)."""
    if name == fluid or full(name, props):
        return True
    s = _seg(name)
    if fluid == "minecraft:lava" and "waterlogged" in (props or {}):
        return True
    return any(k in s for k in _HOLDS)


def conductor(name, props) -> bool:
    s = _seg(name)
    return full(name, props) and not any(k in s for k in _NON_CONDUCTOR)


def signal(name) -> bool:
    s = _seg(name)
    return any(s == k or s.endswith(k) for k in _SIGNAL)


class _States:
    """Palette index -> (name, props), read live (the palette grows as states are written)."""

    def __init__(self, pal):
        self.pal = pal
        self.cache = {}

    def __call__(self, i):
        i = int(i)
        if i not in self.cache:
            self.cache[i] = ("", {}) if i == OMIT else self.pal.entry(i)
        return self.cache[i]


def _at(M, x, y, z):
    if 0 <= x < M.shape[0] and 0 <= y < M.shape[1] and 0 <= z < M.shape[2]:
        return int(M[x, y, z])
    return OMIT


def _wall_side(st, M, x, y, z, d):
    """WallBlock.connectsTo for the neighbour on side d."""
    dx, dz = DIRS[d]
    n, p = st(_at(M, x + dx, y, z + dz))
    if not n or n == "minecraft:air":
        return False
    if is_wall(n) or is_pane(n):
        return True
    if is_gate(n):
        return p.get("facing", "north") in (CW[d], CCW[d])
    return not exception(n) and sturdy(n, p, OPP[d])


def _fence_side(st, M, x, y, z, d, me):
    dx, dz = DIRS[d]
    n, p = st(_at(M, x + dx, y, z + dz))
    if not n or n == "minecraft:air":
        return False
    if is_fence(n):
        return wooden(n) == wooden(me)
    if is_gate(n):
        return p.get("facing", "north") in (CW[d], CCW[d])
    return not exception(n) and sturdy(n, p, OPP[d])


def _pane_side(st, M, x, y, z, d):
    dx, dz = DIRS[d]
    n, p = st(_at(M, x + dx, y, z + dz))
    if not n or n == "minecraft:air":
        return False
    if is_pane(n) or is_wall(n):
        return True
    return not exception(n) and sturdy(n, p, OPP[d])


def _wall_state(st, M, x, y, z, props):
    above_n, above_p = st(_at(M, x, y + 1, z))
    sides = {}
    for d in DIRS:
        if not _wall_side(st, M, x, y, z, d):
            sides[d] = "none"
        elif full(above_n, above_p) or (is_wall(above_n) and above_p.get(d) == "tall"):
            sides[d] = "tall"                         # the block above covers this side's tall test shape
        else:
            sides[d] = "low"
    n_, s_, e_, w_ = (sides[k] for k in ("north", "south", "east", "west"))
    if is_wall(above_n) and above_p.get("up") == "true":
        up = True
    elif (n_ == s_ == e_ == w_ == "none") or ((n_ == "none") != (s_ == "none")) or ((e_ == "none") != (w_ == "none")):
        up = True
    elif (n_ == "tall" and s_ == "tall") or (e_ == "tall" and w_ == "tall"):
        up = False
    else:
        a = _seg(above_n)
        override = (any(k in a for k in _POST_OVERRIDE) or (a.endswith("_sign") and "wall_" not in a
                                                            and "hanging" not in a)
                    or (a.endswith("_banner") and "wall_" not in a))
        covers = (full(above_n, above_p) or is_fence(above_n) or is_pane(above_n)            # POST_TEST covered
                  or (a.endswith("chain") and above_p.get("axis") == "y")
                  or (a in ("end_rod", "lightning_rod") and above_p.get("facing") in ("up", "down")))
        up = override or covers
    out = dict(props, **sides, up="true" if up else "false")
    out.setdefault("waterlogged", "false")
    return out


def _stairs_state(st, M, x, y, z, props):
    """StairBlock.getStairsShape: the neighbour in front (the facing side) makes an outer corner, the one behind an
    inner corner, when it is a stair of the same half facing across."""
    f, half = props.get("facing", "north"), props.get("half", "bottom")

    def stair(d):
        dx, dz = DIRS[d]
        n, p = st(_at(M, x + dx, y, z + dz))
        return (p.get("facing", "north"), p.get("half", "bottom")) if is_stairs(n) else None

    def can_take(d):
        s = stair(d)
        return s is None or s[0] != f or s[1] != half
    shape = "straight"
    front = stair(f)
    if front and front[1] == half and front[0] not in (f, OPP[f]) and can_take(OPP[front[0]]):
        shape = "outer_left" if front[0] == CCW[f] else "outer_right"
    else:
        back = stair(OPP[f])
        if back and back[1] == half and back[0] not in (f, OPP[f]) and can_take(back[0]):
            shape = "inner_left" if back[0] == CCW[f] else "inner_right"
    out = dict(props, facing=f, half=half, shape=shape)
    out.setdefault("waterlogged", "false")
    return out


def _wire_state(st, M, x, y, z, props):
    """RedStoneWireBlock.getConnectionState (the dot / line / cross rule included); power is kept."""
    above_n, above_p = st(_at(M, x, y + 1, z))
    up_ok = not conductor(above_n, above_p)
    sides = {}
    for d, (dx, dz) in DIRS.items():
        nx, nz = x + dx, z + dz
        n, p = st(_at(M, nx, y, nz))
        side = "none"
        if up_ok:
            survive = "trapdoor" in n or full(n, p) or n == "minecraft:hopper" or \
                (n.endswith("_slab") and p.get("type") == "top") or (is_stairs(n) and p.get("half") == "top")
            if survive and is_wire(st(_at(M, nx, y + 1, nz))[0]):
                side = "up" if sturdy(n, p, OPP[d]) else "side"
        if side == "none":
            rep = n == "minecraft:repeater" and p.get("facing") in (d, OPP[d])
            obs = n == "minecraft:observer" and p.get("facing") == d
            if is_wire(n) or rep or obs or (signal(n) and n not in ("minecraft:repeater", "minecraft:observer")) or \
                    (n and not conductor(n, p) and is_wire(st(_at(M, nx, y - 1, nz))[0])):
                side = "side"
        sides[d] = side
    was_dot = all(props.get(d, "none") == "none" for d in DIRS)
    if not (was_dot and all(v == "none" for v in sides.values())):
        n_, s_, e_, w_ = (sides[k] != "none" for k in ("north", "south", "east", "west"))
        if not n_ and not s_:
            sides["east"] = sides["east"] if e_ else "side"
            sides["west"] = sides["west"] if w_ else "side"
        if not e_ and not w_:
            sides["north"] = sides["north"] if n_ else "side"
            sides["south"] = sides["south"] if s_ else "side"
    out = dict(props, **sides)
    out.setdefault("power", "0")
    return out


def _want(st, M, x, y, z):
    """The computed state (name, props) of a connectable cell, or None when the cell is not connectable."""
    name, props = st(M[x, y, z])
    if not name:
        return None
    if is_wall(name):
        return name, _wall_state(st, M, x, y, z, props)
    if is_fence(name):
        out = dict(props, **{d: "true" if _fence_side(st, M, x, y, z, d, name) else "false" for d in DIRS})
        out.setdefault("waterlogged", "false")
        return name, out
    if is_pane(name):
        out = dict(props, **{d: "true" if _pane_side(st, M, x, y, z, d) else "false" for d in DIRS})
        out.setdefault("waterlogged", "false")
        return name, out
    if is_stairs(name):
        return name, _stairs_state(st, M, x, y, z, props)
    if is_wire(name):
        return name, _wire_state(st, M, x, y, z, props)
    return None


def _targets(M, pal):
    ids = [i for i in range(2, len(pal)) if (lambda n: is_wall(n) or is_fence(n) or is_pane(n) or is_stairs(n)
                                             or is_wire(n))(pal.entry(i)[0])]
    cells = np.argwhere(np.isin(M, ids)) if ids else np.zeros((0, 3), np.int64)
    return cells[np.argsort(-cells[:, 1], kind="stable")] if len(cells) else cells   # top down: walls read the wall above


def apply(M, pal) -> int:
    """Rewrite every wall, fence, pane, bars, stair and wire cell of M (in place) to its connected state."""
    st = _States(pal)
    changed = 0
    for x, y, z in _targets(M, pal):
        w = _want(st, M, x, y, z)
        if w is None:
            continue
        i = pal.state(w[0], **w[1])
        if i != M[x, y, z]:
            M[x, y, z] = i
            changed += 1
    return changed


def unjoined(M, pal, mask=None):
    """[((x, y, z), have, want)] for every connectable cell (inside mask, when given) whose state is not the computed
    one: the check kit runs on every template it writes (T6)."""
    st = _States(pal)
    out = []
    for x, y, z in _targets(M, pal):
        if mask is not None and not mask[x, y, z]:
            continue
        w = _want(st, M, x, y, z)
        if w is None:
            continue
        have = pal.string(int(M[x, y, z]))
        want = w[0] + ("[" + ",".join(f"{k}={v}" for k, v in sorted(w[1].items())) + "]" if w[1] else "")
        if have != want:
            out.append(((int(x), int(y), int(z)), have, want))
    return out


def context(R, pal, openings=(), round_=False, mode="wall", stand="minecraft:polished_blackstone_bricks"):
    """A room model padded by one cell with its cavity's walls, as the design fixes them (T6): mode "wall" (a room in
    the shell) puts a solid `stand` block outside the volume - above, below and around - except the two cells (y 0, 1)
    outward of each opening, which are AIR; mode "air" (a cap, an add-on, a mob piece) puts AIR outside except below.
    A round slot's cells outside its disk are the tower wall; a square slot's OMIT cells are the shell's AIR cavity.
    Returns (P, inner): P[1:-1, 1:-1, 1:-1] is the room and inner marks its written cells."""
    W, H, D = R.shape
    sn, sp = _split(stand)
    wall = pal.state(sn, **sp)
    P = np.full((W + 2, H + 2, D + 2), wall if mode == "wall" else AIR, np.uint16)
    P[:, 0, :] = wall                                            # the floor under the volume
    inner = np.zeros(P.shape, bool)
    inner[1:-1, 1:-1, 1:-1] = R != OMIT
    body = R.copy()
    if round_:
        rr = W / 2
        xs, zs = np.meshgrid(np.arange(W), np.arange(D), indexing="ij")
        disk = (xs + 0.5 - W / 2) ** 2 + (zs + 0.5 - D / 2) ** 2 <= rr * rr
        body[(body == OMIT) & ~disk[:, None, :]] = wall if mode == "wall" else AIR
    body[body == OMIT] = AIR
    P[1:-1, 1:-1, 1:-1] = body
    for (ox, oz) in openings:
        dx = -1 if ox == 0 else 1 if ox == W - 1 else 0
        dz = -1 if oz == 0 else 1 if oz == D - 1 else 0
        for y in (0, 1):
            P[ox + 1 + dx, y + 1, oz + 1 + dz] = AIR
    return P, inner


def _split(state: str):
    if "[" not in state:
        return state, {}
    name, rest = state.split("[", 1)
    return name, dict(kv.split("=", 1) for kv in rest.rstrip("]").split(",") if kv)
