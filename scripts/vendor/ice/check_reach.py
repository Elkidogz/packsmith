"""Can a player actually get everywhere? Flood-fill standing positions from outside the castle.

A standing position is (x, z, h): h is the walk surface in half blocks (a bottom slab at y gives
2y+1, a wall, fence or closed fence gate 2y+3 - anything else that supports at y gives 2y+2) with two
passable cells of head room. An open fence gate has no collision and is walked through. A player
moves to a 4-neighbour standing position up to one block higher (a slab step or a jump) or up to
four blocks lower - and only if the body fits the whole way: the destination column must be clear
from the lower of the two heights to the head of the higher, and a jump needs head room above the
start (a drop through a floor); on a ladder they may climb straight up or down, but only through a contiguous run
of ladder cells (never through a solid floor). The flood starts on
the open plinth outside the walls.

Regions are named probe sets written by gen.py (inside model.npz): every region must have at least
one reachable probe. check_sealed proves rooms are air-connected; this proves they are WALKABLE.

    python scripts/tooling/check_reach.py <model.npz>
"""
import collections
import json
import pathlib
import sys

import numpy as np

# Lanterns, chains and pointed dripstone are NOT here: in 26.2 none is noCollision and none overrides
# getCollisionShape (read from the 26.2 jar), so they block a player - who can still stand on them,
# which is how every non-PASS block is treated - at full height, except the low tops below.
# Ladders and powder snow are walked/sunk through.
PASS = ("", "minecraft:air", "minecraft:ladder", "minecraft:powder_snow")


def low_top(p):
    """Blocks whose collision top is at or under half height+ (26.2: lantern 9/16, hanging lantern
    10/16, upward dripstone tip 11/16): stood on at slab height, so a jump from them cannot reach a
    full block one higher."""
    return ("_slab" in p and "type=bottom" in p) or p.startswith("minecraft:soul_lantern") or \
        (p.startswith(("minecraft:pointed_dripstone", "minecraft:icicle")) and "thickness=tip," in p
         and "vertical_direction=up" in p)                         # the 26.4 icicle
    # ("thickness=tip," - state strings sort properties, and tip_merge is full height)


def tall_top(p):
    """— see docs/TC/records//tc_record.html
    Walls, fences and fence gates collide at 1.5 high: stood on at 2y + 3, so no step up onto one from the floor."""
    return p.split("[")[0].endswith(("_wall", "_fence", "_fence_gate"))


def check(B, pal, G, start_mask, regions, seen_out=None):
    """seen_out: a set to receive every reachable standing position (ix, iz, h) - ."""
    R = B.shape[0] // 2
    base = [p.split("[")[0] for p in pal]
    passable = np.array([b in PASS or (b.endswith("_fence_gate") and "open=true" in p)   # an open gate
                         or (b == "minecraft:snow" and "layers=1" in p)       # one snow layer, no collision
                         for b, p in zip(base, pal)])[B]
    passable[:, :G, :] &= B[:, :G, :] != 0          # untouched cells below ground are ground
    bottom_slab = np.array([low_top(p) for p in pal])
    tall = np.array([tall_top(p) for p in pal])
    ladder = np.array([b == "minecraft:ladder" for b in base])[B]
    NX, NY, NZ = B.shape
    surf = collections.defaultdict(list)
    for y in range(NY - 3):
        head = passable[:, y + 1, :] & passable[:, y + 2, :]
        ok = (~passable[:, y, :] | ladder[:, y, :]) & head
        if y == G - 1:
            ok |= (B[:, y, :] == 0) & head          # open ground outside the castle
        for ix, iz in zip(*np.nonzero(ok)):
            h = 2 * y + (1 if bottom_slab[B[ix, y, iz]] else 3 if tall[B[ix, y, iz]] else 2)
            surf[(ix, iz)].append(h)
    start = [(ix, iz, 2 * G) for (ix, iz), hs in surf.items() if 2 * G in hs and start_mask[ix, iz]]
    seen = set(start)
    dq = collections.deque(start)
    while dq:
        ix, iz, h = dq.popleft()
        nxt = []
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            for h2 in surf.get((ix + dx, iz + dz), ()):
                if not -8 <= h2 - h <= 2:
                    continue
                # body path in the destination column: from the cell above its support (a bottom
                # slab's own cell is stood IN, not through) to the head at the higher of the two
                lo, hi = (h2 - 1) // 2 + 1, (max(h, h2) + 3) // 2
                if not passable[ix + dx, lo:hi + 1, iz + dz].all():
                    continue                                 # a floor or furniture in the way
                if h2 > h and not passable[ix, (h - 1) // 2 + 1:(h2 + 3) // 2 + 1, iz].all():
                    continue                                 # no head room to rise
                nxt.append((ix + dx, iz + dz, h2))
        y = (h - 1) // 2
        for h2 in surf.get((ix, iz), ()):                                    # climb a ladder
            if h2 == h:
                continue
            y2 = (h2 - 1) // 2
            lo, hi = min(y, y2) + 1, max(y, y2) + 1
            if lo < hi and ladder[ix, lo:hi, iz].all():
                nxt.append((ix, iz, h2))
        for n in nxt:
            if n not in seen:
                seen.add(n)
                dq.append(n)
    if seen_out is not None:
        seen_out |= seen
    standing = {(ix, iz, h) for (ix, iz), hs in surf.items() for h in hs}
    results = []
    for name, probes in regions.items():
        keys = [(x + R, z + R, hh) for x, z, hh in probes]
        got = sum(k in seen for k in keys)
        stand = sum(k in standing for k in keys)       # probes that are standing spots in THIS model
        results.append((name, got, len(probes), stand))
    return results, len(start), len(seen), sum(map(len, surf.values()))


def variant_models(d):
    """The base model and one model per interior variant, as gen.py floods them."""
    B = d["B"]
    out = [("base", B)]
    V = d["VARS"] if "VARS" in d.files else np.zeros((0, 7), np.int32)
    for v in sorted({int(r[2]) for r in V}):
        M = B.copy()
        for r in V[V[:, 2] == v]:
            M[r[3], r[4], r[5]] = r[6]
        out.append((f"variant {v}", M))
    return out


def main():
    d = np.load(sys.argv[1])
    pal = [str(p) for p in d["pal"]]
    regions = json.loads(str(d["regions"]))
    bad = 0
    for label, M in variant_models(d):
        res, ns, nseen, npos = check(M, pal, int(d["G"]), d["PLINTH_OUT"], regions)
        fails = [r for r in res if r[1] == 0]
        bad += len(fails) + (0 if res else 1)
        print(f"check_reach [{label}]: {npos} standing positions, {ns} start, {nseen} reachable; "
              f"{len(res)} regions, {len(fails)} unreachable")
        for name, got, tot, _ in fails:
            print(f"  FAIL {name}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
