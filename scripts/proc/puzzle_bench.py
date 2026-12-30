"""The puzzle bench (design review T7): every variant of proc/puzzles.py proved in a 26.3 world.

  M  measure (the brief asked first): does RCON `setblock <lever>[powered=true]` power a torch behind the lever's
     block (a player's use does)? and does `place template ... strict` place without updates? The bench uses the
     lever method the measurement shows working (re-placing the lever's block after the setblock) and fails if none.
  S  settle (T7.1): each variant's RAW form (wires as dots, torches lit) placed WITH updates in a shell like the
     castle's, >= 40 ticks, saved, read back (vendor/anvil read_box; block entities from the region NBT) and compared
     cell for cell with the template; the captured templates go to <out>/captured.zip
  N  natural (T7.2): the template placed as natural generation places it (strict: no updates, measured in M), read
     back; then a neighbour update forced next to every redstone part and fluid cell, >= 40 ticks: nothing may change
  V  solve (T7.2): lever lock: the correct set opens, each of the 6 one-lever neighbours and the wrong set do not;
     hidden lever: the real lever opens, the decoys do not; plate path: an armor stand walked along the safe path fires
     nothing, a wrong plate fires its side's bank and only it; lava parkour: strict reach and the pillar-less bypass
     re-run on the blocks read back from the world
  P  pair (T7.3): two copies across one shared seam wall, B turned 180 degrees as the keep's halves are; operating
     each leaves the other as it was, and both read back equal to the template (B rotated) at the end
  X  negatives: a raw (unsettled) template placed naturally, a parkour with one kerb block missing, and a plate path
     with a wire under a safe plate must each be caught
  The server's log must hold no ERROR or WARN beyond test_server's benign list.

    python -I -X utf8 puzzle_bench.py [--out DIR] [--only lever_lock ...] > bench.txt
Exit 0 only when every check passes. Boots the shared test server (vendor/test_server.py): one run at a time.
"""
from __future__ import annotations

import argparse
import io
import json
import socket
import struct
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent
for p in (SCRIPTS, SCRIPTS / "vendor"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import _versions  # noqa: E402
import structure_writer as sw  # noqa: E402
import test_server as ts  # noqa: E402
from anvil import region, states as cst  # noqa: E402
from anvil.read_box import read_box, rotate_state  # noqa: E402
from capture_build import to_json, typed_chunk  # noqa: E402
from jigsaw_capture import be_value  # noqa: E402
from proc import puzzles as P  # noqa: E402

TAG = "[puzzle_bench]"
NS = "packsmith_puzzle_bench"
OUT = SCRIPTS.parents[1] / "docs" / "TC" / "evidence" / "" / "r12_build" / "puzzles"
Y0 = -59                         # local y 0 (superflat grass at -61; the bench shell's floor at -60)
SHELL = "minecraft:deepslate_tiles"
COL, ROW = 32, 160
TICKS = 60                       # >= 40 (T7)
T = _versions.target()


# ------------------------------------------------------------------ RCON (one connection for the whole run)
class Rcon:
    def __init__(self):
        self.s = socket.create_connection(("127.0.0.1", ts.RPORT), timeout=120)
        self.i = 0
        self._send(3, ts.PW)
        if self._recv()[0] == -1:
            raise RuntimeError("RCON auth failed")
        self.n = 0

    def _send(self, typ, body):
        self.i += 1
        p = struct.pack("<ii", self.i, typ) + body.encode("utf-8") + b"\x00\x00"
        self.s.sendall(struct.pack("<i", len(p)) + p)

    def _read(self, n):
        b = b""
        while len(b) < n:
            c = self.s.recv(n - len(b))
            if not c:
                raise ConnectionError("RCON closed")
            b += c
        return b

    def _recv(self):
        n = struct.unpack("<i", self._read(4))[0]
        d = self._read(n)
        rid, _ = struct.unpack("<ii", d[:8])
        return rid, d[8:-2].decode("utf-8", "replace")

    def __call__(self, cmd):
        self._send(2, cmd)
        self.n += 1
        return self._recv()[1]


def gametime(r):
    return int(r("time query gametime").split("is ")[1].split(" ")[0])


def wait_ticks(r, n):
    t0 = gametime(r)
    while gametime(r) - t0 < n:
        time.sleep(0.05)
    return gametime(r) - t0


def passed(reply):
    return "Test passed" in reply


# ------------------------------------------------------------------ templates
def to_model(a):
    pal = sw.Palette()
    M = np.zeros(a.shape, np.uint16)
    for c in np.ndindex(a.shape):
        n, pr = P.split(a[c])
        M[c] = pal.state(n, **pr)
    return M, pal


def template(a, bes):
    M, pal = to_model(a)
    data, _ = sw.pack_template(M, pal, (0, 0), lambda x, y, z: None, bes, a.shape[1], T.data_version,
                               keys=T.palette_keys)
    return data


def probe_states():
    """The M2 probe: lava open to air, a lit torch on a powered block, a lone
    wire line at power 15, an open door with no power. Strict placement must keep all four; default must not."""
    a = np.full((8, 4, 8), P.A, object)
    a[:, 0, :] = P.WALL
    a[1, 1, 1] = P.LAVA
    a[0, 1, 1] = a[1, 1, 0] = a[1, 1, 2] = P.WALL
    a[4, 1, 1] = P.WALL
    a[4, 1, 2] = P.lever("south", True)
    a[4, 1, 0] = P.wtorch("north", True)
    a[6, 1, 1] = P.WIRE_N + "[east=none,north=side,power=15,south=side,west=none]"
    a[6, 1, 4] = P.door("lower", "south", opened=True)
    a[6, 2, 4] = P.door("upper", "south", opened=True)
    return a


# ------------------------------------------------------------------ copies: where each one sits, and its frame
class Copy:
    """One placed copy: origin (local 0, 0, 0 for rot 0; the placement pos for rot 2 = 180 degrees)."""

    def __init__(self, v, kind, pos, rot=0):
        self.v, self.kind, self.pos, self.rot = v, kind, pos, rot

    def w(self, c):
        x, y, z = c
        px, py, pz = self.pos
        return (px + x, py + y, pz + z) if self.rot == 0 else (px - x, py + y, pz - z)

    def st(self, s):
        return cst.canonical_str(s) if self.rot == 0 else rotate_state(s, 2)

    def box(self):
        px, py, pz = self.pos
        W, H, D = self.v.model.shape
        if self.rot == 0:
            return px, px + W, py, py + H, pz, pz + D
        return px - W + 1, px + 1, py, py + H, pz - D + 1, pz + 1

    def place_cmd(self, tpl, strict):
        rot = "none" if self.rot == 0 else "180"
        x, y, z = self.pos
        return f"place template {NS}:{tpl}/{self.v.name} {x} {y} {z}" + (f" {rot} none 1 0 strict" if strict else
                                                                          (f" {rot}" if self.rot else ""))


def layout(vs):
    """Per variant k: settle copy, natural copy, and the pair (A, and B turned 180 across A's seam wall)."""
    out = []
    for k, v in enumerate(vs):
        bx, bz = (k % 10) * COL, (k // 10) * ROW
        out.append({"S": Copy(v, "settle", (bx, Y0, bz)), "N": Copy(v, "natural", (bx, Y0, bz + 32)),
                    "A": Copy(v, "pairA", (bx, Y0, bz + 96)), "B": Copy(v, "pairB", (bx + 20, Y0, bz + 94), rot=2)})
    return out


def shell(r, c, seam_open=(3,)):
    """The castle-like shell round a copy: floor, walls, ceiling of SHELL; the exit's and the turret's doorways open,
    (17, -1) walled as on F2. A pair's shared wall gets both seam doorways."""
    x0, x1, y0, y1, z0, z1 = c.box()
    r(f"fill {x0 - 1} {y0 - 1} {z0 - 1} {x1} {y1} {z1} {SHELL} hollow")
    doors = [(9, 17)] + [(sx, -1) for sx in seam_open]
    for lx, lz in doors:
        wx, _, wz = c.w((lx, 0, lz))
        r(f"fill {wx} {Y0} {wz} {wx} {Y0 + 1} {wz} minecraft:air")


# ------------------------------------------------------------------ reading back
def read_copy(world, c, with_be=True):
    """(local canonical states [x, y, z], {local cell: typed nbt without x/y/z/keepPacked}) in the template's frame."""
    x0, x1, y0, y1, z0, z1 = c.box()
    ids, names = read_box(world, x0, x1, y0, y1, z0, z1)
    W, H, D = c.v.model.shape
    a = np.empty((W, H, D), object)
    for x in range(W):
        for y in range(H):
            for z in range(D):
                wx, wy, wz = c.w((x, y, z))
                s = names[ids[wx - x0, wy - y0, wz - z0]]
                a[x, y, z] = s if c.rot == 0 else rotate_state(s, 2)
    bes = {}
    if with_be:
        w = region.World(world)
        for cx in range(x0 >> 4, ((x1 - 1) >> 4) + 1):
            for cz in range(z0 >> 4, ((z1 - 1) >> 4) + 1):
                ch = typed_chunk(w, cx, cz)
                if ch is None:
                    continue
                for be in ch[1].get("block_entities", (9, (10, [])))[1][1]:
                    p = (be["x"][1], be["y"][1], be["z"][1])
                    if not (x0 <= p[0] < x1 and y0 <= p[1] < y1 and z0 <= p[2] < z1):
                        continue
                    lx, lz = (p[0] - c.pos[0], p[2] - c.pos[2]) if c.rot == 0 else (c.pos[0] - p[0], c.pos[2] - p[2])
                    t = {k: x for k, x in be.items() if k not in ("x", "y", "z", "keepPacked")}
                    bes[(lx, p[1] - c.pos[1], lz)] = to_json((10, t))[1]
    return a, bes


def typed(v):
    """structure_writer value -> capture_build's typed JSON ([type, value])."""
    if isinstance(v, sw.Byte) or isinstance(v, bool):
        return [1, int(v)]
    if isinstance(v, int):
        return [3, v]
    if isinstance(v, str):
        return [8, v]
    if isinstance(v, dict):
        return [10, {k: typed(x) for k, x in v.items()}]
    if isinstance(v, list):
        et = typed(v[0])[0] if v else 0
        return [9, [et, [typed(x)[1] for x in v]]]
    raise TypeError(type(v))


def want_states(v):
    return np.vectorize(cst.canonical_str, otypes=[object])(v.states)


def diff(want, got):
    return [(tuple(int(t) for t in c), want[tuple(c)], got[tuple(c)]) for c in np.argwhere(want != got)]


def writable(nbt):
    """A captured block entity as structure_writer can write it: tags it cannot (a long) are dropped and named. The
    game saves a chest's LootTableSeed as a long (0 = roll at open, the same as no seed)."""
    dropped = []

    def walk(t, path):
        tid, val = t
        if tid == 10:
            keep = {}
            for k, x in val.items():
                y = walk(x, f"{path}.{k}")
                if y is not None:
                    keep[k] = y
            return [10, keep]
        if tid == 9:
            et, items = val
            if et not in (0, 1, 3, 8, 9, 10):
                dropped.append(f"{path}[] type {et}")
                return None
            return [9, [et, [walk([et, x], path)[1] for x in items]]]
        if tid not in (1, 3, 8):
            dropped.append(f"{path} (type {tid})")
            return None
        return [tid, val]

    return walk([10, nbt], "")[1], dropped


def be_diff(v, got):
    out = []
    for c, nbt in v.bes.items():
        g = got.get(tuple(c))
        if g is None:
            out.append(f"{c}: missing")
            continue
        w = typed(nbt)[1]
        for k, val in w.items():
            if g.get(k) != val:
                out.append(f"{c}.{k}: want {val} got {g.get(k)}")
    for c in got:
        if c not in v.bes:
            out.append(f"{c}: unexpected {got[c].get('id')}")
    return out


# ------------------------------------------------------------------ forced updates (T7.2)
PLAIN = {P.WALL, P.TRIM, P.CHIS, P.CRACK, P.GILD, P.SHROOM, P.SBAS}


def update_cells(v):
    """One neighbour per redstone part and fluid cell (shared where it can be): air -> set structure_void then air;
    a plain full block -> swap to another full conductor and back. Either sends neighbour and shape updates."""
    a = v.states
    W, H, D = a.shape
    chosen, plan = set(), []
    parts = [tuple(c) for c in v.meta["redstone"]] + [tuple(c) for c in v.meta["fluids"]]
    for p in parts:
        nbrs = [(p[0] + d[0], p[1] + d[1], p[2] + d[2]) for d in P.SIX]
        nbrs = [q for q in nbrs if 0 <= q[0] < W and 0 <= q[1] < H and 0 <= q[2] < D and q not in v.bes]
        if any(q in chosen for q in nbrs):
            continue
        q = next((q for q in nbrs if a[q] == P.A), None) or next((q for q in nbrs if a[q] in PLAIN), None)
        if q is None:
            plan.append((p, None))
            continue
        chosen.add(q)
        plan.append((p, q))
    return plan


def force(r, c, plan):
    n = 0
    for _, q in plan:
        if q is None:
            continue
        s = c.v.states[q]
        wx, wy, wz = c.w(q)
        if s == P.A:
            r(f"setblock {wx} {wy} {wz} minecraft:structure_void")
            r(f"setblock {wx} {wy} {wz} minecraft:air")
        else:
            r(f"setblock {wx} {wy} {wz} {P.TRIM if s != P.TRIM else P.WALL}")
            r(f"setblock {wx} {wy} {wz} {s}")
        n += 1
    return n


# ------------------------------------------------------------------ inputs
def set_lever(r, c, cell, on):
    """Method B (measured in M): setblock the lever, then re-place the block it hangs on so ITS neighbours (the torch
    or wire behind it) are updated, as a player's use updates them."""
    s = c.v.states[cell]
    n, pr = P.split(s)
    pr["powered"] = "true" if on else "false"
    wx, wy, wz = c.w(cell)
    r(f"setblock {wx} {wy} {wz} {c.st(P.join(n, pr))}")
    dx, dz = P.DIRS[pr["facing"]]
    att = (cell[0] - dx, cell[1], cell[2] - dz)
    b = c.v.states[att]
    ax, ay, az = c.w(att)
    r(f"setblock {ax} {ay} {az} {P.TRIM if b != P.TRIM else P.WALL}")
    r(f"setblock {ax} {ay} {az} {b}")


def door_open(r, c):
    x, y, z = c.w(tuple(c.v.meta["gate"]["cells"][0]))
    return passed(r(f"execute if block {x} {y} {z} minecraft:iron_door[open=true]"))


def charges(r, c, cell):
    x, y, z = c.w(tuple(cell))
    rep = r(f"data get block {x} {y} {z} Items[0].count")
    try:
        return int(rep.rsplit(":", 1)[1].strip())
    except (IndexError, ValueError):
        return 0


def bank(r, c, side):
    return [charges(r, c, d) for d in c.v.meta["dispensers"][side]]


def stand(r, c, cell):
    x, y, z = c.w(tuple(cell))
    r(f'summon minecraft:armor_stand {x + 0.5} {y} {z + 0.5} {{Tags:["pb"],Invisible:1b}}')


def clear_stands(r):
    r("kill @e[type=minecraft:armor_stand,tag=pb]")
    r("kill @e[type=minecraft:small_fireball]")


# ------------------------------------------------------------------ the run
class Report:
    def __init__(self):
        self.lines, self.fails = [], []

    def say(self, s=""):
        print(s, flush=True)
        self.lines.append(s)

    def check(self, what, ok, detail=""):
        self.say(f"  {'PASS' if ok else 'FAIL'} {what}" + (f": {detail}" if detail else ""))
        if not ok:
            self.fails.append(what)
        return ok


def measure(r, rep):
    """M: the lever methods and strict vs default placement, at x -200 (outside the grid)."""
    X, Z = -200, -200
    r(f"forceload add {X - 16} {Z - 16} {X + 64} {Z + 32}")
    wait_ticks(r, 20)
    rigs = {"a plain setblock": X, "b setblock + re-place the lever's block": X + 4, "c redstone block": X + 8}
    for x in rigs.values():
        r(f"fill {x} {Y0 - 1} {Z - 1} {x} {Y0 - 1} {Z + 2} {P.WALL}")
        r(f"setblock {x} {Y0} {Z + 1} {P.WALL}")
        r(f"setblock {x} {Y0} {Z + 2} {P.lever('south')}")
        r(f"setblock {x} {Y0} {Z} {P.wtorch('north')}")
    wait_ticks(r, 10)
    lit0 = [passed(r(f"execute if block {x} {Y0} {Z} {P.WTORCH_N}[lit=true]")) for x in rigs.values()]
    xa, xb, xc = rigs.values()
    r(f"setblock {xa} {Y0} {Z + 2} {P.lever('south', True)}")
    r(f"setblock {xb} {Y0} {Z + 2} {P.lever('south', True)}")
    r(f"setblock {xb} {Y0} {Z + 1} {P.TRIM}")
    r(f"setblock {xb} {Y0} {Z + 1} {P.WALL}")
    r(f"setblock {xc} {Y0} {Z + 1} minecraft:redstone_block")
    wait_ticks(r, 10)
    off = {k: passed(r(f"execute if block {x} {Y0} {Z} {P.WTORCH_N}[lit=false]")) for k, x in rigs.items()}
    rep.say(f"M1 lever -> torch behind the lever's block (torches lit before: {lit0})")
    for k, v in off.items():
        rep.say(f"  {k}: torch turned off = {v}")
    rep.check("M1 a plain setblock does NOT reach the torch (so the bench must not rely on it)",
              not off["a plain setblock"])
    rep.check("M1 b re-placing the lever's block after the setblock does (the bench's method)",
              off["b setblock + re-place the lever's block"])
    # M2 strict vs default
    for k, (x, strict) in {"strict": (X + 16, True), "default": (X + 32, False)}.items():
        r(f"place template {NS}:probe/unsettled {x} {Y0} {Z}" + (" none none 1 0 strict" if strict else ""))
    wait_ticks(r, TICKS)
    res = {}
    for k, x in (("strict", X + 16), ("default", X + 32)):
        res[k] = {"lava stayed": passed(r(f"execute if block {x + 2} {Y0 + 1} {Z + 1} minecraft:air")),
                  "torch stayed lit": passed(r(f"execute if block {x + 4} {Y0 + 1} {Z} {P.WTORCH_N}[lit=true]")),
                  "wire kept power 15": passed(r(f"execute if block {x + 6} {Y0 + 1} {Z + 1} {P.WIRE_N}[power=15]")),
                  "door stayed open": passed(r(f"execute if block {x + 6} {Y0 + 1} {Z + 4} {P.DOOR_N}[open=true]"))}
        rep.say(f"M2 place template {k}: {res[k]}")
    rep.check("M2 strict placement runs no updates (all four stay as written: natural generation's behaviour)",
              all(res["strict"].values()))
    rep.check("M2 default placement settles all four (the with-updates placement of S)",
              not any(res["default"].values()))
    # M3 an armor stand presses a stone plate
    r(f"setblock {X + 48} {Y0} {Z} {P.WALL}")
    r(f"setblock {X + 48} {Y0 + 1} {Z} {P.PLATE0}")
    r(f'summon minecraft:armor_stand {X + 48.5} {Y0 + 1} {Z + 0.5} {{Tags:["pb"]}}')
    wait_ticks(r, 5)
    on = passed(r(f"execute if block {X + 48} {Y0 + 1} {Z} {P.PLATE_N}[powered=true]"))
    clear_stands(r)
    wait_ticks(r, 30)
    rel = passed(r(f"execute if block {X + 48} {Y0 + 1} {Z} {P.PLATE_N}[powered=false]"))
    rep.check("M3 an armor stand presses a polished blackstone plate and releases it when killed", on and rel)
    return off["b setblock + re-place the lever's block"]


def main(argv=None):
    ap = argparse.ArgumentParser(description="puzzle bench (T7)")
    ap.add_argument("--out", required=True, help="a NEW scratch or evidence folder (no default)")
    ap.add_argument("--only", nargs="*", default=None, help="puzzle types (default: all four)")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rep = Report()
    t_start = time.time()
    vs = [v for v in P.variants() if not a.only or v.type in a.only]
    rep.say(f"{TAG} {len(vs)} variants: " + ", ".join(f"{t} {sum(v.type == t for v in vs)}" for t in P.TYPES))
    off = [(v.name, P.check(v)) for v in vs]
    rep.check("offline check() clean on every variant", not any(p for _, p in off),
              "; ".join(f"{n}: {p[:2]}" for n, p in off if p)[:600])
    # negatives (X), built from real variants
    by = {v.name: v for v in vs}
    negs = {}
    if "lever_lock_00" in by:
        v = by["lever_lock_00"]
        negs["raw_lever_lock"] = P.Variant(**{**v.__dict__, "name": "neg_raw_lever_lock", "states": v.raw})
    if "lava_parkour_00" in by:
        v = by["lava_parkour_00"]
        s = v.states.copy()
        s[10, 1, P.KERB_Z] = P.A                                # a hole in the kerb beside the lava
        negs["leaky_parkour"] = P.Variant(**{**v.__dict__, "name": "neg_leaky_parkour", "states": s})
    if "plate_path_00" in by:
        v = by["plate_path_00"]
        s = v.states.copy()
        sx, _, sz = v.meta["solution"]["safe"][2]
        s[sx, 1, sz] = P.WIRE0                                  # a wire under a safe plate
        s, _ = P.settle(s)
        negs["wired_safe_plate"] = P.Variant(**{**v.__dict__, "name": "neg_wired_safe_plate", "states": s})
    files = {"pack.mcmeta": json.dumps({"pack": {"description": "puzzle bench",
                                                 "min_format": T.pack_format, "max_format": T.pack_format}}),
             f"data/{NS}/structure/probe/unsettled.nbt": template(probe_states(), {})}
    for v in vs:
        files[f"data/{NS}/structure/raw/{v.name}.nbt"] = template(v.raw, v.bes)
        files[f"data/{NS}/structure/final/{v.name}.nbt"] = template(v.states, v.bes)
    for v in negs.values():
        files[f"data/{NS}/structure/final/{v.name}.nbt"] = template(v.states, v.bes)
    zp = Path(tempfile.gettempdir()) / "packsmith_puzzle_bench.zip"
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for k in sorted(files):
            z.writestr(zipfile.ZipInfo(k, (2026, 10, 29, 0, 0, 0)), files[k])
    rep.say(f"{TAG} bench pack {zp.name}: {len(files)} files, {zp.stat().st_size} bytes")
    for t in P.TYPES:                                          # T20: what each family costs, as built
        tv = [v for v in vs if v.type == t]
        if tv:
            nb = [len(files[f"data/{NS}/structure/final/{v.name}.nbt"]) for v in tv]
            solid = [int((v.states != P.A).sum()) for v in tv]
            rep.say(f"  {t}: {len(tv)} templates, {sum(nb)} bytes gzipped ({min(nb)}..{max(nb)} each), "
                    f"{min(solid)}..{max(solid)} non-air cells of {tv[0].states.size}, block entities "
                    f"{sorted({len(v.bes) for v in tv})}, weight {tv[0].weight} each")
    L = layout(vs)
    world = ts.RUN / "world"
    results = {v.name: {} for v in vs}
    with ts.boot(zp, timeout=400) as srv:
        r = Rcon()
        rep.say("\n== M measure")
        lever_ok = measure(r, rep)
        if not lever_ok:
            rep.check("a lever method that propagates exists", False)
            return finish(rep, out, srv, t_start)
        rep.say("\n== grid")
        rows = (len(vs) + 9) // 10
        for k in range(rows):
            rep.say("  " + r(f"forceload add -16 {k * ROW - 32} {10 * COL} {k * ROW + 120}"))
        neg_cop = {}
        for j, (key, v) in enumerate(negs.items()):
            neg_cop[key] = Copy(v, "neg", (-400 + 32 * j, Y0, -400))
        r("forceload add -416 -416 -280 -360")
        t = time.time()
        while not (all(passed(r(f"execute if loaded {c['S'].pos[0]} {Y0} {c['A'].pos[2]}")) and
                       passed(r(f"execute if loaded {c['B'].pos[0]} {Y0} {c['S'].pos[2]}")) for c in L[::7] + L[-1:])
                   and passed(r(f"execute if loaded -400 {Y0} -400"))):
            if time.time() - t > 300:
                rep.check("grid chunks loaded", False)
                return finish(rep, out, srv, t_start)
            time.sleep(1)
        wait_ticks(r, 20)
        for c in L:
            shell(r, c["S"])
            shell(r, c["N"])
            shell(r, c["B"], seam_open=(3, 17))
            shell(r, c["A"], seam_open=(3, 17))
        for c in neg_cop.values():
            shell(r, c)
        rep.say(f"  shells built for {4 * len(L) + len(neg_cop)} copies ({r.n} commands so far)")
        bad_place = []
        for c in L:
            for key, tpl, strict in (("S", "raw", False), ("N", "final", True), ("A", "final", True),
                                     ("B", "final", True)):
                reply = r(c[key].place_cmd(tpl, strict))
                if "Loaded template" not in reply:
                    bad_place.append(f"{c[key].v.name} {key}: {reply}")
        for c in neg_cop.values():
            reply = r(c.place_cmd("final", True))
            if "Loaded template" not in reply:
                bad_place.append(f"{c.v.name}: {reply}")
        rep.check("every copy placed (S with updates, N/A/B strict)", not bad_place, "; ".join(bad_place)[:400])
        el = wait_ticks(r, TICKS)
        rep.say(f"  ticked {el} game ticks after placing")
        r("save-all flush")
        time.sleep(2)

        rep.say("\n== S settle with updates -> capture == template (T7.1)")
        cap = io.BytesIO()
        extra = {}
        with zipfile.ZipFile(cap, "w", zipfile.ZIP_DEFLATED) as cz:
            for c in L:
                v = c["S"].v
                got, gbe = read_copy(world, c["S"])
                d, bd = diff(want_states(v), got), be_diff(v, gbe)
                results[v.name]["S"] = len(d)
                rep.check(f"{v.name} S: settled capture == template ({got.size} cells, {len(gbe)} block entities)",
                          not d and not bd, "; ".join(f"{p} want {w} got {g}" for p, w, g in d[:3]) + " " +
                          "; ".join(bd[:3]))
                bes = {}
                for p, n in gbe.items():
                    keep, dropped = writable(n)
                    bes[p] = be_value([10, keep])
                    for d in dropped:
                        k = f"{n.get('id', [0, '?'])[1]}{d}"
                        extra[k] = extra.get(k, 0) + 1
                cz.writestr(zipfile.ZipInfo(f"{v.name}.nbt", (2026, 10, 29, 0, 0, 0)), template(got, bes))
        (out / "captured.zip").write_bytes(cap.getvalue())
        rep.say(f"  captured templates -> {out / 'captured.zip'}; tags the writer cannot carry, dropped from the "
                f"captured copies only: {extra or 'none'} (the game rolls a chest's LootTableSeed when it places a "
                f"template; the templates carry none, so every copy rolls its own)")

        rep.say("\n== N natural (strict) placement, then forced neighbour updates (T7.2)")
        for c in L:
            for key in ("N", "A", "B"):
                v = c[key].v
                got, gbe = read_copy(world, c[key])
                d, bd = diff(want_states(v), got), be_diff(v, gbe)
                results[v.name][f"N0{key}"] = len(d)
                if d or bd:
                    rep.check(f"{v.name} {key}: as placed == template", False,
                              "; ".join(f"{p} {w} -> {g}" for p, w, g in d[:3]) + " " + "; ".join(bd[:3]))
        rep.check("every N, A, B copy reads back equal to its template as placed (B rotated 180)",
                  all(results[v.name][f"N0{k}"] == 0 for v in vs for k in "NAB"))
        nup = 0
        for c in L:
            plan = update_cells(c["N"].v)
            miss = [p for p, q in plan if q is None]
            if miss:
                rep.check(f"{c['N'].v.name}: a neighbour to update for every part", False, str(miss[:4]))
            for key in ("N", "A", "B"):
                nup += force(r, c[key], plan)
            results[c["N"].v.name]["updates"] = sum(q is not None for _, q in plan)
        neg_plan = {}
        for key, c in neg_cop.items():
            neg_plan[key] = update_cells(c.v)
            force(r, c, neg_plan[key])
        el = wait_ticks(r, TICKS)
        r("save-all flush")
        time.sleep(2)
        rep.say(f"  {nup} forced updates over {3 * len(L)} copies, then {el} ticks")
        for c in L:
            for key in ("N", "A", "B"):
                v = c[key].v
                got, _ = read_copy(world, c[key], with_be=False)
                d = diff(want_states(v), got)
                results[v.name][f"N1{key}"] = len(d)
                if d:
                    rep.check(f"{v.name} {key}: no change after forced updates", False,
                              "; ".join(f"{p} {w} -> {g}" for p, w, g in d[:3]))
        rep.check(f"no cell changed after the forced updates in any of {3 * len(L)} copies",
                  all(results[v.name][f"N1{k}"] == 0 for v in vs for k in "NAB"))

        rep.say("\n== X negatives (each must be caught)")
        for key, c in neg_cop.items():
            if key == "wired_safe_plate":
                continue
            got, _ = read_copy(world, c, with_be=False)
            d = diff(want_states(c.v), got)
            rep.check(f"X {key}: the forced updates changed it ({len(d)} cells, e.g. {d[0] if d else None})", bool(d))

        rep.say("\n== V solve and wrong inputs (T7.2)")
        nat = [c["N"] for c in L]
        solve_levers(r, rep, [c for c in nat if c.v.type == "lever_lock"], results)
        solve_hidden(r, rep, [c for c in nat if c.v.type == "hidden_lever"], results)
        solve_plates(r, rep, [c for c in nat if c.v.type == "plate_path"], results)
        if "wired_safe_plate" in neg_cop:
            c = neg_cop["wired_safe_plate"]
            before = bank(r, c, "west") + bank(r, c, "east")
            stand(r, c, c.v.meta["solution"]["safe"][2])
            wait_ticks(r, 20)
            after = bank(r, c, "west") + bank(r, c, "east")
            clear_stands(r)
            rep.check(f"X wired_safe_plate: the bench sees the safe plate fire ({sum(before) - sum(after)} charges)",
                      sum(after) < sum(before))
        for c in [c for c in nat if c.v.type == "lava_parkour"]:
            got, _ = read_copy(world, c, with_be=False)
            v = c.v
            arr, ext = [tuple(v.meta["arrival"])], [tuple(v.meta["exit"])]
            mob = [(x, y, z) for x, _, z in v.meta["mob_slots"] for y in (1, 2)]
            reach = P._walk(got, arr, ext, jumps=3, rise_gap=3, no_magma=True, solid=mob)
            bare = got.copy()
            for x, z in v.meta["pillars"]:
                for y in range(1, 7):
                    bare[x, y, z] = P.LAVA if y == 1 else P.A
            byp = P._walk(bare, arr, ext, jumps=4, rise_gap=4, diag=True)
            results[v.name]["V"] = bool(reach and not byp)
            rep.check(f"{v.name} V: strict route reaches the exit on the world's blocks; none without the pillars",
                      reach and not byp, f"reach {reach}, bypass {byp}")

        rep.say("\n== P pairs: two copies across a shared seam wall, B turned 180 (T7.3)")
        pairs(r, rep, L, results)
        el = wait_ticks(r, TICKS)
        r("save-all flush")
        time.sleep(2)
        fire = []
        for c in L:
            for key in ("N", "A", "B"):
                v = c[key].v
                got, _ = read_copy(world, c[key], with_be=False)
                d = diff(want_states(v), got)
                if d and all(w == "minecraft:air" and g.startswith("minecraft:fire[") for _, w, g in d):
                    fire.append((c[key], [p for p, _, _ in d]))
                    continue
                results[v.name][f"F{key}"] = len(d)
                if d:
                    rep.check(f"{v.name} {key}: back to the template after the tests", False,
                              "; ".join(f"{p} {w} -> {g}" for p, w, g in d[:3]))
        if fire:
            rep.say(f"  fire from the traps' fire charges in {len(fire)} copies: "
                    + "; ".join(f"{c.v.name} {c.kind} {cells}" for c, cells in fire)
                    + " - waiting for it to burn out (stone, no flammable neighbour)")
            # measured: fire only ticks within fire_spread_radius_around_player of a player (age 0 after
            # 600 ticks here, with none); in play the player who set off the trap is there, so lift the radius
            rep.say("  gamerule fire_spread_radius_around_player -1 (no player on the bench): "
                    + r("gamerule fire_spread_radius_around_player -1"))
            el2 = 0                                            # fire ages at random: poll its cells, up to 3000
            while el2 < 3000 and any(passed(r("execute if block %d %d %d minecraft:fire" % c.w(p)))
                                     for c, cells in fire for p in cells):
                el2 += wait_ticks(r, 100)
            r("save-all flush")
            time.sleep(2)
            for c, cells in fire:
                got, _ = read_copy(world, c, with_be=False)
                d = diff(want_states(c.v), got)
                results[c.v.name][f"F{'N' if c.kind == 'natural' else c.kind[-1]}"] = len(d)
                rep.check(f"{c.v.name} {c.kind}: the fire burnt out within {el2} ticks and the copy is back to its "
                          f"template", not d, "; ".join(f"{p} {w} -> {g}" for p, w, g in d[:3]))
        rep.check(f"every N, A, B copy is back to its template's block states after solving ({el} ticks later)",
                  all(results[v.name][f"F{k}"] == 0 for v in vs for k in "NAB"))
        rep.say(f"\n{TAG} {r.n} RCON commands")
        return finish(rep, out, srv, t_start, results)


def solve_levers(r, rep, cs, results):
    if not cs:
        return
    tests = []
    for c in cs:
        s = c.v.meta["solution"]
        tests.append([("solution", s["correct"], True)] + [("neighbour", n, False) for n in s["one_lever_neighbours"]] +
                     [("wrong set", s["wrong_set"], False)])
    ok = {c.v.name: [] for c in cs}
    for step in range(len(tests[0])):
        for c, ts_ in zip(cs, tests):
            for k in ts_[step][1]:
                set_lever(r, c, tuple(c.v.meta["solution"]["levers"][k]), True)
        wait_ticks(r, 30)
        for c, ts_ in zip(cs, tests):
            name, combo, want = ts_[step]
            got = door_open(r, c)
            ok[c.v.name].append((name, combo, want, got))
        for c, ts_ in zip(cs, tests):
            for k in ts_[step][1]:
                set_lever(r, c, tuple(c.v.meta["solution"]["levers"][k]), False)
        wait_ticks(r, 30)
        for c in cs:
            if door_open(r, c):
                ok[c.v.name].append(("reset", [], False, True))
    for c in cs:
        bad = [t for t in ok[c.v.name] if t[2] != t[3]]
        results[c.v.name]["V"] = not bad
        rep.check(f"{c.v.name} V: {c.v.meta['solution']['correct']} opens; 6 one-lever neighbours and "
                  f"{c.v.meta['solution']['wrong_set']} stay shut", not bad, str(bad[:3]))


def solve_hidden(r, rep, cs, results):
    if not cs:
        return
    ok = {c.v.name: [] for c in cs}
    for name, pick, want in (("real", "r", True), ("decoys", "d", False), ("real+decoys", "rd", True)):
        for c in cs:
            for cell in _hl_cells(c.v, pick):
                set_lever(r, c, cell, True)
        wait_ticks(r, 30)
        for c in cs:
            ok[c.v.name].append((name, want, door_open(r, c)))
        for c in cs:
            for cell in _hl_cells(c.v, pick):
                set_lever(r, c, cell, False)
        wait_ticks(r, 30)
        for c in cs:
            if door_open(r, c):
                ok[c.v.name].append(("reset", False, True))
    for c in cs:
        bad = [t for t in ok[c.v.name] if t[1] != t[2]]
        results[c.v.name]["V"] = not bad
        rep.check(f"{c.v.name} V: the real lever {c.v.meta['solution']['real']} opens; "
                  f"{len(c.v.meta['solution']['decoys'])} decoys do not", not bad, str(bad))


def _hl_cells(v, pick):
    s = v.meta["solution"]
    return ([tuple(s["real"])] if "r" in pick else []) + ([tuple(d) for d in s["decoys"]] if "d" in pick else [])


def solve_plates(r, rep, cs, results):
    if not cs:
        return
    full = {c.v.name: (bank(r, c, "west"), bank(r, c, "east")) for c in cs}
    steps = max(len(c.v.meta["solution"]["safe"]) for c in cs)
    for k in range(steps):
        for c in cs:
            safe = c.v.meta["solution"]["safe"]
            if k < len(safe):
                stand(r, c, safe[k])
        wait_ticks(r, 8)
        clear_stands(r)
    wait_ticks(r, 30)
    walked = {c.v.name: (bank(r, c, "west"), bank(r, c, "east")) for c in cs}
    fb = r("execute if entity @e[type=minecraft:small_fireball]")
    rep.check("no small fireball anywhere after the safe walks", not passed(fb), fb)
    res = {}
    for side in ("west", "east"):
        for c in cs:
            ww = c.v.meta["plates"][f"wrong_{side}"]
            spur_z = P.TOWER_Z[side]
            far = max(ww, key=lambda p: abs(p[2] - spur_z) + (p[0] if side == "west" else 20 - p[0]))
            stand(r, c, far)
        wait_ticks(r, 20)
        for c in cs:
            res[(c.v.name, side)] = (bank(r, c, "west"), bank(r, c, "east"))
        clear_stands(r)
        wait_ticks(r, 40)
    for c in cs:
        n = c.v.name
        w0, e0 = full[n]
        ok_walk = walked[n] == full[n]
        wW, eW = res[(n, "west")]
        wE, eE = res[(n, "east")]
        ok_w = all(x == y - 1 for x, y in zip(wW, w0)) and eW == e0
        ok_e = wE == wW and all(x == y - 1 for x, y in zip(eE, e0))
        results[n]["V"] = ok_walk and ok_w and ok_e
        rep.check(f"{n} V: safe walk of {len(c.v.meta['solution']['safe'])} plates fires nothing; a west wrong plate "
                  f"fires the 6 west dispensers only; an east one the 6 east only",
                  ok_walk and ok_w and ok_e, f"full {full[n]} walked {walked[n]} west {res[(n, 'west')]} "
                                             f"east {res[(n, 'east')]}")


def pairs(r, rep, L, results):
    lev = [c for c in L if c["A"].v.type in ("lever_lock", "hidden_lever")]
    plates = [c for c in L if c["A"].v.type == "plate_path"]
    for first, second in (("A", "B"), ("B", "A")):
        for c in lev:
            for cell in _opening_set(c[first].v):
                set_lever(r, c[first], cell, True)
        wait_ticks(r, 30)
        for c in lev:
            results[c["A"].v.name][f"P{first}"] = (door_open(r, c[first]), door_open(r, c[second]))
        for c in lev:
            for cell in _opening_set(c[first].v):
                set_lever(r, c[first], cell, False)
        wait_ticks(r, 30)
        before = {c["A"].v.name: bank(r, c[second], "west") + bank(r, c[second], "east") for c in plates}
        own0 = {c["A"].v.name: bank(r, c[first], "west") for c in plates}
        for c in plates:
            stand(r, c[first], c[first].v.meta["plates"]["wrong_west"][0])
        wait_ticks(r, 20)
        for c in plates:
            n = c["A"].v.name
            own = bank(r, c[first], "west")
            other = bank(r, c[second], "west") + bank(r, c[second], "east")
            results[n][f"P{first}"] = (all(x == y - 1 for x, y in zip(own, own0[n])), other == before[n])
        clear_stands(r)
        wait_ticks(r, 40)
    for c in lev + plates:
        n = c["A"].v.name
        ok = results[n]["PA"] == (True, False) if c in lev else results[n]["PA"] == (True, True)
        ok = ok and (results[n]["PB"] == (True, False) if c in lev else results[n]["PB"] == (True, True))
        what = "opens only its own door" if c in lev else "fires only its own bank"
        rep.check(f"{n} P: operating A {what}, then B the same", ok, f"A {results[n]['PA']} B {results[n]['PB']}")
    for c in L:
        if c["A"].v.type == "lava_parkour":
            results[c["A"].v.name]["PA"] = results[c["A"].v.name]["PB"] = "no input"
    rep.say("  lava parkour pairs have no input; their read-backs after the forced updates and at the end cover them")


def _opening_set(v):
    s = v.meta["solution"]
    if v.type == "lever_lock":
        return [tuple(s["levers"][k]) for k in s["correct"]]
    return [tuple(s["real"])]


def finish(rep, out, srv, t_start, results=None):
    errs = ts.load_errors(srv.log())
    rep.check("latest.log has no ERROR or WARN beyond the benign list", not errs, "; ".join(errs[:5]))
    rep.say(f"\n{TAG} {'PASS' if not rep.fails else 'FAIL'}: {len(rep.fails)} failed check(s) "
            f"in {time.time() - t_start:.0f} s")
    for f in rep.fails[:20]:
        rep.say(f"  FAILED {f}")
    (out / "bench.json").write_text(json.dumps({"fails": rep.fails, "results": results or {}}, indent=1, default=str),
                                    encoding="utf-8")
    return 0 if not rep.fails else 1


if __name__ == "__main__":
    sys.exit(main())
