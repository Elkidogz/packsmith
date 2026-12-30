"""Keep F1, the maze floor (DESIGN section 5; T13, T15, T17): 24 half-maze room variants for contract slot keep_maze.

Each copy draws one variant per half (24 x 24 = 576 pairings), so every variant must connect EVERY opening the shell
gives it: the two seam doors (3, 0), (17, 0) and its turret door (9, 16), taken from contract.SLOTS (T13). A variant is
a 10 x 8 cell maze at a 2-block pitch (21 x 3 x 17, corridors 1 wide and 3 high), carved by the ice castle's
labyrinth.tile_maze through proc/maze.carve_labyrinth (T17: it fits fixed openings), braided 10%.

What a variant holds, and why
- walls: polished blackstone bricks, 12% cracked; nothing with connection states (walls, fences, panes, bars, stairs),
  so the T6 connection pass has nothing to bake here (checked);
- soul lanterns, sparse: 3 per half, each in a niche cut into an INTERIOR wall at y 1 (stands on the wall's y 0,
  wall above), so the light reaches both corridors and nothing hangs from the shell's ceiling;
- dead ends LEFT AFTER BRAIDING (T17): 1-3 common-tier chests (air above each, facing the corridor) and decor; every
  other cell of the path stays clear. NO mob slots (T15: magma cubes suffocate in 1-wide corridors);
- the room connector at the slot's anchor (10, 0, 8), a wall post in every variant (even, even), so its final_state is
  that post's own block.
`check()` refuses a variant that breaks any of it, with the BFS run on the finished model (every non-air cell solid).
The trial key chest is NOT here: the shell holds it on the east turret's F1 landing (T17 deviation, T4 counts it).

    python mazes.py OUTDIR      ASCII plans of all 24 variants + their stats (evidence)
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
from collections import deque
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parents[1] / "scripts"
for _p in (HERE, SCRIPTS, SCRIPTS / "vendor"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import contract as C  # noqa: E402
import structure_writer as SW  # noqa: E402
from proc import maze  # noqa: E402

KIND = "keep_maze"
SLOT = C.SLOTS[KIND]
W, H, D = SLOT.size
CW, CD = (W - 1) // 2, (D - 1) // 2               # 10 x 8 cells
OPENINGS = tuple(SLOT.openings)                    # (x, z) cells on the volume's edge (contract, T13)
CELL_OPENINGS = maze.openings_from_cells(SLOT.size, OPENINGS)
N_VARIANTS = 24
SEED = 0x4E431200                                  # "NC" an earlier version: variant i carves with SEED + i
BRAID = 0.10
CRACK_P = 0.12
N_LANTERNS, LANTERN_GAP = 3, 6                     # sparse: 3 per half, at least 6 apart (Chebyshev)
DECOR_P = 0.6                                      # share of the non-chest dead ends that get decor

WALL = "minecraft:polished_blackstone_bricks"
CRACKED = "minecraft:cracked_polished_blackstone_bricks"
LANTERN = "minecraft:soul_lantern[hanging=false,waterlogged=false]"
CHEST = "minecraft:chest[facing={f},type=single,waterlogged=false]"
# decor per dead end: {local y: state}; {axis}/{rot} filled per placement. All are full or free-standing blocks with no
# connection states; soul fire stands on soul soil (its own base), so it never spreads or goes out.
DECOR = {
    "lantern_post": {0: "minecraft:chiseled_polished_blackstone", 1: LANTERN},
    "remains": {0: "minecraft:bone_block[axis={axis}]", 1: "minecraft:skeleton_skull[powered=false,rotation={rot}]"},
    "webs": {1: "minecraft:cobweb", 2: "minecraft:cobweb"},
    "brazier": {0: "minecraft:soul_soil", 1: "minecraft:soul_fire"},
}
FACING = {(0, -1): "north", (0, 1): "south", (-1, 0): "west", (1, 0): "east"}
ROTATION = {"south": 0, "west": 4, "north": 8, "east": 12}       # standing skull faces the corridor
# refused anywhere in a maze room: base_stone_nether (ancient debris replaces it, T11), fluids (T8), spawners (T15),
# and blocks whose connection states jigsaw never recomputes (T6)
FORBIDDEN = ("minecraft:netherrack", "minecraft:basalt", "minecraft:blackstone", "minecraft:lava", "minecraft:water",
             "minecraft:spawner", "minecraft:trial_spawner", "minecraft:vault", "minecraft:jigsaw")
CONNECTING = ("_wall", "_fence", "_pane", "iron_bars", "_stairs", "redstone_wire", "_fence_gate")


def inside_cell(x, z):
    """The cell just inside an opening (contract rule 2: it stays walkable too)."""
    return (x, 1) if z == 0 else (x, D - 2) if z == D - 1 else (1, z) if x == 0 else (W - 2, z)


def _st(pal, state):
    return maze.st(pal, state)


def _open_side(g, bx, bz):
    """The one open neighbour direction of a dead-end cell, or None when it opens onto the border (an opening)."""
    sides = [(dx, dz) for dx, dz in FACING if g[bx + dx, bz + dz]]
    if len(sides) != 1:
        return None
    dx, dz = sides[0]
    if not (0 < bx + 2 * dx < W and 0 < bz + 2 * dz < D):
        return None
    return sides[0]


def variant(i: int, pal) -> dict:
    """Variant i as a room: {name, B [W, H, D] uint16 in pal, be {(x, y, z): nbt}, jig {(x, y, z): (orientation, nbt)},
    weight, grid, info}. Refused (ValueError) when check() fails."""
    rng = random.Random(SEED * 31 + i)
    straight = round(0.30 + 0.30 * rng.random(), 3)          # corridor character differs per variant
    g = maze.carve_labyrinth(CW, CD, SEED + i, CELL_OPENINGS, braid=BRAID, straight=straight)
    B, _ = maze.to_model(g, pal, height=H, wall=WALL, wall_mix=[(CRACKED, CRACK_P)], seed=SEED + i)
    be, jig, placed = {}, {}, {}
    margin = {inside_cell(x, z) for x, z in OPENINGS} | set(OPENINGS)
    ends = [(2 * cx + 1, 2 * cz + 1) for cx, cz in maze.dead_ends(g)]      # AFTER braiding (carve braids first)
    ends = [e for e in ends if e not in margin and _open_side(g, *e)]
    rng.shuffle(ends)
    n_chest = rng.randint(1, min(3, len(ends))) if ends else 0
    for k, (bx, bz) in enumerate(ends):
        face = FACING[_open_side(g, bx, bz)]
        if k < n_chest:
            B[bx, 0, bz] = _st(pal, CHEST.format(f=face))
            be[(bx, 0, bz)] = {"id": "minecraft:chest", "LootTable": C.LOOT["common"]}
            placed[(bx, bz)] = "chest"
        elif rng.random() < DECOR_P:
            kind = rng.choice(sorted(DECOR))
            for y, state in DECOR[kind].items():
                B[bx, y, bz] = _st(pal, state.format(axis=rng.choice("xz"), rot=ROTATION[face]))
            placed[(bx, bz)] = kind
    # lantern niches in interior wall segments (one coordinate odd): light both corridors, no ceiling needed
    segs = [(x, z) for x in range(1, W - 1) for z in range(1, D - 1) if (x + z) % 2 and not g[x, z]]
    rng.shuffle(segs)
    lanterns = []
    for x, z in segs:
        if len(lanterns) == N_LANTERNS:
            break
        if all(max(abs(x - a), abs(z - b)) >= LANTERN_GAP for a, b in lanterns):
            B[x, 1, z] = _st(pal, LANTERN)
            lanterns.append((x, z))
    ax, ay, az = SLOT.anchor
    jig[(ax, ay, az)] = ("down_north", dict(name=C.room_name(KIND), target="minecraft:empty", pool="minecraft:empty",
                                            joint="aligned", final_state=pal.string(int(B[ax, ay, az]))))
    room = {"name": f"rooms/{KIND}/v{i:02d}", "B": B, "be": be, "jig": jig, "weight": 1, "grid": g,
            "info": {"seed": SEED + i, "straight": straight, "dead_ends": len(maze.dead_ends(g)), "chests": n_chest,
                     "decor": sorted(v for v in placed.values() if v != "chest"), "lanterns": lanterns}}
    errs = check(room, pal)
    if errs:
        raise ValueError(f"maze variant {i} refused: " + "; ".join(errs))
    room["info"]["path"] = path_lengths(B)
    return room


def check(room: dict, pal) -> list:
    """Every reason this room may not ship (empty = OK). Contract rules 1, 2, 5; T6, T8, T11, T15, T17."""
    B, errs = room["B"], []
    if B.shape != (W, H, D):
        return [f"size {B.shape} != slot {SLOT.size}"]
    if (B == SW.OMIT).any():
        errs.append("OMIT cells: a room writes its whole volume (it clears its own space)")
    for x, z in OPENINGS:
        for cx, cz in ((x, z), inside_cell(x, z)):
            if B[cx, 0, cz] != SW.AIR or B[cx, 1, cz] != SW.AIR:
                errs.append(f"opening {(x, z)}: cell {(cx, cz)} is not walkable (contract rule 2)")
    ok, unreached = maze.walk_check(B, OPENINGS)
    if not ok:
        errs.append(f"BFS with every non-air cell solid does not join all openings: {unreached} cut off (T17)")
    ends = {(2 * cx + 1, 2 * cz + 1) for cx, cz in maze.dead_ends(room["grid"])}
    for x in range(1, W, 2):
        for z in range(1, D, 2):
            if (B[x, :, z] != SW.AIR).any() and (x, z) not in ends:
                errs.append(f"cell {(x, z)} holds a block but is not a dead end left after braiding (T17)")
    for (x, y, z), nbt in room["be"].items():
        name = pal.name(int(B[x, y, z]))
        if name == "minecraft:chest":
            if y != 0 or B[x, 1, z] != SW.AIR:
                errs.append(f"chest {(x, y, z)}: needs the floor layer and air above it (T17)")
            if (x, z) not in ends:
                errs.append(f"chest {(x, y, z)}: not in a dead end left after braiding (T17)")
            if nbt.get("LootTable") not in C.LOOT.values():
                errs.append(f"chest {(x, y, z)}: LootTable {nbt.get('LootTable')!r} is not a LOOT tier (contract rule 5)")
        else:
            errs.append(f"block entity {name} at {(x, y, z)}: only chests belong in a maze room")
    for (x, y, z), (o, j) in room["jig"].items():
        if (x, y, z) != tuple(SLOT.anchor) or j.get("name") != C.room_name(KIND) or o != "down_north":
            errs.append(f"jigsaw {(x, y, z)} {o} {j.get('name')}: the only jigsaw is the connector at {SLOT.anchor} "
                        f"(no mob slots in the maze, T15)")
        elif B[x, y, z] == SW.AIR:
            errs.append(f"connector {(x, y, z)} sits in a corridor; its final_state would block the path")
    if len(room["jig"]) != 1:
        errs.append(f"{len(room['jig'])} jigsaws; want exactly the connector")
    for idx in np.unique(B):
        s = pal.string(int(idx))
        name = pal.name(int(idx))
        if name in FORBIDDEN or "waterlogged=true" in s or any(name.endswith(c) for c in CONNECTING):
            errs.append(f"state {s} is not allowed in a maze room (T6/T8/T11/T15)")
    return errs


def path_lengths(B) -> dict:
    """Shortest walk (blocks) from each seam door to the turret door, on the finished model: how long a half is."""
    walk = (B[:, 0, :] == SW.AIR) & (B[:, 1, :] == SW.AIR)

    def dist(a):
        seen, q = {a: 0}, deque([a])
        while q:
            x, z = q.popleft()
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (x + dx, z + dz)
                if 0 <= n[0] < W and 0 <= n[1] < D and walk[n] and n not in seen:
                    seen[n] = seen[(x, z)] + 1
                    q.append(n)
        return seen
    turret = tuple(C.TURRET_DOORS[0])
    return {f"{tuple(s)}->{turret}": dist(tuple(s)).get(turret) for s in C.SEAM_DOORS}


def variants(pal) -> list:
    return [variant(i, pal) for i in range(N_VARIANTS)]


def pool_json(rooms) -> dict:
    """The keep_maze room pool (contract SLOTS pool): equal weights, no processors (T5: rooms get none)."""
    return {"fallback": "minecraft:empty", "elements": [
        {"weight": r["weight"], "element": {"element_type": "minecraft:single_pool_element", "location": f"{C.NS}:{r['name']}",
                                            "projection": "rigid", "processors": "minecraft:empty"}} for r in rooms]}


def files(tgt, pal=None) -> dict:
    """{rel: bytes}: the 24 templates and the pool at contract SLOTS['keep_maze'].pool."""
    pal = pal or SW.Palette()
    rooms = variants(pal)
    out = {}
    for r in rooms:
        data, _ = SW.pack_template(r["B"], pal, (0, 0), lambda x, y, z, j=r["jig"]: j.get((x, y, z)), r["be"], H,
                                   tgt.data_version, keys=tgt.palette_keys)
        out[f"data/{C.NS}/structure/{r['name']}.nbt"] = data
    ns, path = SLOT.pool.split(":", 1)
    out[f"data/{ns}/worldgen/template_pool/{path}.json"] = (json.dumps(pool_json(rooms), indent=2) + "\n").encode("utf-8")
    return out


def render(room, pal) -> str:
    """Top-down plan (local x across, z down): # wall, + cracked, . corridor, C chest, L lantern niche, d decor,
    J connector, o opening."""
    B, rows = room["B"], []
    for z in range(D):
        row = ""
        for x in range(W):
            n0, n1 = pal.name(int(B[x, 0, z])), pal.name(int(B[x, 1, z]))
            if (x, 0, z) in room["jig"]:
                c = "J"
            elif (x, z) in OPENINGS:
                c = "o"
            elif n0 == "minecraft:chest":
                c = "C"
            elif n1 == "minecraft:soul_lantern" and n0 in (WALL, CRACKED):
                c = "L"
            elif B[x, 0, z] == SW.AIR and B[x, 1, z] == SW.AIR and B[x, 2, z] == SW.AIR:
                c = "."
            elif n0 in (WALL, CRACKED) and n1 in (WALL, CRACKED):
                c = "+" if n0 == CRACKED else "#"
            else:
                c = "d"
            row += c
        rows.append(row)
    return "\n".join(rows)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__)
        return 2
    out = Path(argv[0])
    out.mkdir(parents=True, exist_ok=True)
    pal = SW.Palette()
    rooms = variants(pal)
    plans, stats = [], []
    for r in rooms:
        plans.append(f"== {r['name']}  seed {r['info']['seed']}  straight {r['info']['straight']}  dead ends "
                     f"{r['info']['dead_ends']}  chests {r['info']['chests']}  decor {r['info']['decor']}  "
                     f"paths {r['info']['path']}\n{render(r, pal)}\n")
        stats.append({"name": r["name"], **{k: v for k, v in r["info"].items() if k != "lanterns"},
                      "sha": hashlib.sha256(r["B"].tobytes()).hexdigest()[:12]})
    (out / "maze_plans.txt").write_text("\n".join(plans), encoding="utf-8")
    (out / "maze_stats.json").write_text(json.dumps(stats, indent=1), encoding="utf-8")
    distinct = len({s["sha"] for s in stats})
    lens = [v for s in stats for v in s["path"].values()]
    print(f"[mazes] {len(rooms)} variants, {distinct} distinct; every one passed check(); "
          f"chests {sum(s['chests'] for s in stats)}; decor {sum(len(s['decor']) for s in stats)}; "
          f"seam->turret walk {min(lens)}..{max(lens)} blocks; plans in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
