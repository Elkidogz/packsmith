"""Seeded mazes for a jigsaw room slot.

A maze is carved on a cell grid with a 2-block pitch: corridors 1 wide, walls 1 thick, so a W x D cell maze is
(2W+1) x (2D+1) blocks. Openings are fixed by the shell (where the stairs and doorways are), so ANY variant fits
any copy; `solvable()` proves every opening reaches every other one, and `build()` refuses a variant that fails.

    grid = carve(8, 11, seed=3, openings=[("w", 2), ("e", 9)], braid=0.1)
    B, info = to_model(grid, pal, height=3, wall="minecraft:polished_blackstone_bricks")

T17 (labyrinth vs this file): the ice castle's labyrinth.tile_maze (vendor/ice/labyrinth.py) FITS fixed openings: it
grows a spanning tree over every cell, so a border opening on any cell is joined to all the others. It is the
proven carver and adds a straight-run bias, so `carve_labyrinth()` uses it. This file keeps what tile_maze lacks: the
block grid, the border openings, `dead_ends`, the model-level BFS (`walk_check`) and the refusal. `carve()` (a plain
backtracker) stays for callers without the vendor copy.
"""
from __future__ import annotations

import importlib.util
import random
from collections import deque
from pathlib import Path

import numpy as np

OMIT, AIR = 0, 1
SIDES = ("n", "s", "w", "e")
_LABYRINTH = Path(__file__).resolve().parents[1] / "vendor" / "ice" / "labyrinth.py"


def _opening_block(side, i, W, D):
    """The wall block (bx, bz) on the maze border for an opening at cell index i of that side."""
    if side == "n":
        return 2 * i + 1, 0
    if side == "s":
        return 2 * i + 1, 2 * D
    if side == "w":
        return 0, 2 * i + 1
    if side == "e":
        return 2 * W, 2 * i + 1
    raise ValueError(f"opening side {side!r} is not one of {SIDES}")


def carve(W: int, D: int, seed: int, openings, braid: float = 0.0) -> np.ndarray:
    """A perfect maze by iterative recursive backtracking, then `braid` x dead ends opened into a neighbour (loops).
    Returns a bool grid [bx, bz], True = open. openings: [(side, cell index)]."""
    if W < 2 or D < 2:
        raise ValueError("a maze needs at least 2 x 2 cells")
    rng = random.Random(seed)
    g = np.zeros((2 * W + 1, 2 * D + 1), bool)
    seen = np.zeros((W, D), bool)
    stack = [(rng.randrange(W), rng.randrange(D))]
    seen[stack[0]] = True
    g[2 * stack[0][0] + 1, 2 * stack[0][1] + 1] = True
    while stack:
        cx, cz = stack[-1]
        nbrs = [(cx + dx, cz + dz) for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1))
                if 0 <= cx + dx < W and 0 <= cz + dz < D and not seen[cx + dx, cz + dz]]
        if not nbrs:
            stack.pop()
            continue
        nx, nz = rng.choice(nbrs)
        seen[nx, nz] = True
        g[2 * nx + 1, 2 * nz + 1] = True
        g[cx + nx + 1, cz + nz + 1] = True          # the wall between the two cells
        stack.append((nx, nz))
    if braid > 0:
        for (cx, cz) in dead_ends(g):
            if rng.random() >= braid:
                continue
            bx, bz = 2 * cx + 1, 2 * cz + 1
            walls = [(bx + dx, bz + dz) for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1))
                     if 0 < bx + dx < 2 * W and 0 < bz + dz < 2 * D and not g[bx + dx, bz + dz]]
            if walls:
                g[rng.choice(walls)] = True
    for side, i in openings:
        lim = W if side in "ns" else D
        if not 0 <= i < lim:
            raise ValueError(f"opening ({side}, {i}) is outside a {W} x {D} maze")
        g[_opening_block(side, i, W, D)] = True
    return g


def _tile_maze():
    """vendor/ice/labyrinth.tile_maze, loaded by path (the vendor folder is not a package)."""
    spec = importlib.util.spec_from_file_location("packsmith_ice_labyrinth", _LABYRINTH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.tile_maze


def from_walls(W: int, D: int, opened, openings=()) -> np.ndarray:
    """A labyrinth wall set ({frozenset({c1, c2})} of cell pairs) as carve()'s bool block grid, plus border openings."""
    g = np.zeros((2 * W + 1, 2 * D + 1), bool)
    g[1:2 * W:2, 1:2 * D:2] = True
    for w in opened:
        (ax, az), (bx, bz) = sorted(w)
        if abs(ax - bx) + abs(az - bz) != 1:
            raise ValueError(f"wall {sorted(w)} does not join two neighbouring cells")
        g[ax + bx + 1, az + bz + 1] = True
    for side, i in openings:
        lim = W if side in "ns" else D
        if not 0 <= i < lim:
            raise ValueError(f"opening ({side}, {i}) is outside a {W} x {D} maze")
        g[_opening_block(side, i, W, D)] = True
    return g


def carve_labyrinth(W: int, D: int, seed: int, openings, braid: float = 0.1, straight: float = 0.45) -> np.ndarray:
    """carve()'s grid, carved by the ice castle's tile_maze (straight-run bias, braiding). See the module note (T17)."""
    if W < 2 or D < 2:
        raise ValueError("a maze needs at least 2 x 2 cells")
    cells = {(a, b) for a in range(W) for b in range(D)}
    return from_walls(W, D, _tile_maze()(cells, [], seed, straight=straight, braid=braid), openings)


def openings_from_cells(size, cells):
    """Contract openings ((x, z) on a W x D volume's edge) as (side, cell index) for a 2-cell-pitch maze that fills the
    volume. Refuses a volume that is not 2n+1 on both axes and an opening on a wall post (an even coordinate)."""
    W, _, D = size
    if W % 2 == 0 or D % 2 == 0:
        raise ValueError(f"a {W} x {D} volume is not a 2-cell-pitch maze (both sides must be odd)")
    out = []
    for x, z in cells:
        if z in (0, D - 1) and 0 < x < W - 1 and x % 2:
            out.append(("n" if z == 0 else "s", (x - 1) // 2))
        elif x in (0, W - 1) and 0 < z < D - 1 and z % 2:
            out.append(("w" if x == 0 else "e", (z - 1) // 2))
        else:
            raise ValueError(f"opening {(x, z)} is not on a cell of the {W} x {D} maze's edge")
    return out


def walk_check(B: np.ndarray, openings, passable=(AIR,)):
    """The BFS on the ROOM MODEL (T17): a cell (x, z) is walkable when y 0 and y 1 are both passable (AIR only by
    default, so every chest, decor block and add-on footprint counts as solid). Returns (ok, unreached openings):
    ok when every opening (x, z) is walkable and all of them are joined."""
    walk = np.isin(B[:, 0, :], passable) & np.isin(B[:, 1, :], passable)
    pts = [tuple(p) for p in openings]
    bad = [p for p in pts if not walk[p]]
    if bad or len(pts) < 2:
        return not bad, bad
    seen = {pts[0]}
    q = deque([pts[0]])
    while q:
        x, z = q.popleft()
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            a, b = x + dx, z + dz
            if 0 <= a < walk.shape[0] and 0 <= b < walk.shape[1] and walk[a, b] and (a, b) not in seen:
                seen.add((a, b))
                q.append((a, b))
    missing = [p for p in pts if p not in seen]
    return not missing, missing


def dead_ends(g: np.ndarray):
    """Cells (cx, cz) with exactly one open side (border openings count as open)."""
    out = []
    for bx in range(1, g.shape[0], 2):
        for bz in range(1, g.shape[1], 2):
            n = sum(g[bx + dx, bz + dz] for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)))
            if n == 1:
                out.append(((bx - 1) // 2, (bz - 1) // 2))
    return out


def solvable(g: np.ndarray, openings) -> bool:
    """True when every opening reaches every other one through open blocks (4-connected)."""
    W, D = (g.shape[0] - 1) // 2, (g.shape[1] - 1) // 2
    pts = [_opening_block(s, i, W, D) for s, i in openings]
    if len(pts) < 2:
        return True
    seen = {pts[0]}
    q = deque([pts[0]])
    while q:
        x, z = q.popleft()
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            a, b = x + dx, z + dz
            if 0 <= a < g.shape[0] and 0 <= b < g.shape[1] and g[a, b] and (a, b) not in seen:
                seen.add((a, b))
                q.append((a, b))
    return all(p in seen for p in pts)


def build(W, D, seed, openings, braid=0.1):
    """carve() + the solvability proof; raises when a variant would strand an opening."""
    g = carve(W, D, seed, openings, braid)
    if not solvable(g, openings):
        raise ValueError(f"maze seed {seed} does not connect its openings {openings}")
    return g


def to_model(g: np.ndarray, pal, height: int = 3, wall: str = "minecraft:polished_blackstone_bricks",
             wall_mix=(), seed: int = 0):
    """The maze as a room model [x, y, z] (y 0 = the first air layer above the shell floor). wall_mix: [(state, p)]
    accents drawn per wall column. Returns (B uint16, info {dead_ends: [(bx, bz)], openings_air: n})."""
    rng = random.Random(seed)
    X, Z = g.shape
    B = np.full((X, height, Z), AIR, np.uint16)
    base = st(pal, wall)
    mix = [(st(pal, s), p) for s, p in wall_mix]
    for bx in range(X):
        for bz in range(Z):
            if g[bx, bz]:
                continue
            for y in range(height):
                v = base
                for sid, p in mix:
                    if rng.random() < p:
                        v = sid
                        break
                B[bx, y, bz] = v
    info = {"dead_ends": [(2 * cx + 1, 2 * cz + 1) for cx, cz in dead_ends(g)], "size": [X, height, Z]}
    return B, info


def st(pal, state: str) -> int:
    """A palette index for a full state string."""
    name, props = _split(state)
    return pal.state(name, **props)


def _split(state: str):
    """'ns:block[a=b,c=d]' -> ('ns:block', {a: b, c: d}) as Palette.state() arguments."""
    if "[" not in state:
        return state, {}
    name, rest = state.split("[", 1)
    props = dict(kv.split("=", 1) for kv in rest.rstrip("]").split(",") if kv)
    return name, props
