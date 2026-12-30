"""Build a NEW singleplayer preview world of the Nether castle for the user (DESIGN section 8): the built zip on a
26.3 server with a fixed seed, one copy of each of 6 blueprints (all four plan types first) placed side by side along
a line in the Nether, on the stretch of lava sea the search found best, chunks saved, cheats on, and copies.txt in the
world folder listing every copy's blueprint, box, rotation, mob theme, puzzle and a teleport command.

    python -I -X utf8 preview.py --zip OUT/castle.zip [--dest DIR] [--work DIR] [--seed S] [--copies 6]

It REFUSES when --dest exists (nothing is ever overwritten) and when the 26.3 test server is busy.

How the copies are placed: the world gets the zip plus a few preview-only structures (packsmith_nc:preview/<blueprint>,
the castle's own structure json with a start pool holding that one blueprint's root tile, no structure set, so they
never generate by themselves), so each copy is a chosen blueprint; rooms, mazes, puzzles, mobs and wear stay random.
/place runs every block's own updates while a piece is still half placed (a read-back in game: a lit
torch beside an unpowered wire left a puzzle door open), which natural generation never does; so after placing, every
redstone cell that differs from its template is set back to the template state and the air beside every redstone cell
is poked (set and cleared), and the copy is judged again by capture_readback (before / after in the work log).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parents[1] / "scripts"
for _p in (HERE, SCRIPTS, SCRIPTS / "vendor"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import capture_readback as CR  # noqa: E402
import contract as C  # noqa: E402
import test_server  # noqa: E402
import _config  # noqa: E402
from anvil import nbt  # noqa: E402

TAG = "[nether_castle.preview]"
DEST = (_config.path("saves") or HERE) / "Nether Castle Generated Preview"      # the saves setting
NAME = "Nether Castle Generated Preview"
DIM = CR.NETHER_DIM
SID = f"{C.NS}:castle"
GAP = 16                          # at least this much lava between two copies' boxes, whatever their turns
LINES = (0, 480, -480, 960, -960, 1440, -1440)   # candidate rows (z) for the line of copies
SAMPLE = (-40, 0, 40)             # lava probes per copy: a 3 x 3 grid round its centre, at the sea surface (y 31)
SEA_Y = 31


class Opts:
    """What CR.judge_copy reads from its command-line options."""
    may_overwrite = ""
    key_loot = C.KEY_LOOT
    threshold = 0.95


def roots(z):
    """{blueprint: (start-pool element, root tile (a, c))} from the castle's start pool."""
    pool = json.loads(z.read(f"data/{C.NS}/worldgen/template_pool/castle/start.json"))
    out = {}
    for el in pool["elements"]:
        loc = el["element"]["location"]
        m = re.search(r"castle/([^/]+)/tile_(\d+)_(\d+)$", loc)
        out[m.group(1)] = (el, (int(m.group(2)), int(m.group(3))))
    return out


def pick(names, n):
    """n blueprints, every plan type before any second seed (plan_seed names)."""
    by = {}
    for b in sorted(names):
        by.setdefault(b.rsplit("_", 1)[0], []).append(b)
    out, k = [], 0
    while len(out) < min(n, len(names)):
        for plan in sorted(by):
            if k < len(by[plan]) and len(out) < n:
                out.append(by[plan][k])
        k += 1
    return out


def preview_zip(src: Path, dst: Path, chosen) -> dict:
    """src + one preview structure and start pool per chosen blueprint. Returns {blueprint: structure id}."""
    with zipfile.ZipFile(src) as zin:
        rt = roots(zin)
        st = json.loads(zin.read(f"data/{C.NS}/worldgen/structure/castle.json"))
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
            for n in zin.namelist():
                zout.writestr(n, zin.read(n))
            out = {}
            for b in chosen:
                el, _ = rt[b]
                sid = f"{C.NS}:preview/{b}"
                pool = f"{C.NS}:preview/{b}/start"
                zout.writestr(f"data/{C.NS}/worldgen/template_pool/preview/{b}/start.json",
                              json.dumps({"fallback": "minecraft:empty", "elements": [dict(el, weight=1)]}, indent=1))
                zout.writestr(f"data/{C.NS}/worldgen/structure/preview/{b}.json",
                              json.dumps(dict(st, start_pool=pool), indent=1))
                out[b] = sid
    return out


def half_extent(rt, chosen) -> int:
    """Blocks from the start chunk's corner to the far side of a copy, whatever its turn (root tile (a, c) of 4)."""
    return max(max(a, c, C.GRID - a, C.GRID - c) for _, (a, c) in (rt[b] for b in chosen)) * C.TILE


def loaded_test(srv, x, y, z, block):
    """execute if block, once its chunk is loaded (forceloaded by the caller): True / False."""
    t0 = time.time()
    while True:
        r = srv.rcon(f"execute in {DIM} if block {x} {y} {z} {block}")
        if "passed" in r:
            return True
        if "failed" in r:
            return False
        if time.time() - t0 > 90:
            raise RuntimeError(f"chunk at {x} {z} never loaded: {r.strip()[:200]}")
        time.sleep(1)


def find_line(srv, n, step, log):
    """The row and start x whose n copy centres sit on the most lava sea (y 31), from LINES x a few x offsets."""
    best = None
    for z in LINES:
        for x0 in (0, step // 2 // 16 * 16):
            pts = [(x0 + i * step + dx, z + dz) for i in range(n) for dx in SAMPLE for dz in SAMPLE]
            for cx, cz in {(px >> 4, pz >> 4) for px, pz in pts}:
                srv.rcon(f"execute in {DIM} run forceload add {cx * 16} {cz * 16}")
            lava = sum(loaded_test(srv, px, SEA_Y, pz, "minecraft:lava") for px, pz in pts)
            srv.rcon(f"execute in {DIM} run forceload remove all")
            share = lava / len(pts)
            log(f"line z {z} from x {x0}: lava at y {SEA_Y} under {lava} of {len(pts)} probes ({share:.0%})")
            if best is None or share > best[0]:
                best = (share, x0, z)
            if share >= 0.95:
                return best
    return best


def composite_of(pack, sid, nd, x, z):
    cp = CR.placed_copy(pack, sid, nd, (x, z))
    res, fails = CR.judge_copy(pack, sid, cp, nd, Opts())
    return cp, res, fails


def repair(srv, pack, res, nd):
    """Every redstone cell set back to its template state where the world differs, then the air beside every
    redstone cell poked. Returns (cells set, air cells poked)."""
    ex, exp, b0 = res["_ex"], res["_exp"], res["_box0"]
    hi = [b0[k] + exp.shape[k] for k in range(3)]
    W, names = CR.read_box(nd, b0[0], hi[0], b0[1], hi[1], b0[2], hi[2])
    pre = f"execute in {DIM} run "
    red = {}
    for x, y, z in zip(*((exp >= 0).nonzero())):
        base = ex.base[int(exp[x, y, z])]
        if CR.is_redstone(base):
            red[(int(x), int(y), int(z))] = base
    lower_first = sorted(red, key=lambda c: (c[1], c[0], c[2]))      # a door's lower half before its upper half
    set_n = 0
    for c in lower_first:
        w = names[W[c]]
        if w not in ex.sets[int(exp[c])]:
            srv.rcon(f"{pre}setblock {c[0] + b0[0]} {c[1] + b0[1]} {c[2] + b0[2]} {red[c]}")
            set_n += 1
    air = set()
    for (x, y, z) in red:
        for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
            q = (x + d[0], y + d[1], z + d[2])
            if all(0 <= q[i] < W.shape[i] for i in range(3)) and names[W[q]].split("[")[0] in CR.AIRS \
                    and q not in red:
                air.add(q)
    for q in sorted(air):
        a = names[W[q]].split("[")[0]
        p = f"{q[0] + b0[0]} {q[1] + b0[1]} {q[2] + b0[2]}"
        srv.rcon(f"{pre}setblock {p} minecraft:stone")
        srv.rcon(f"{pre}setblock {p} {a}")
    return set_n, len(air)


def describe(res):
    """Theme, puzzle and the box of a judged copy."""
    th = [g for t in res["themes"].values() for g in t["groups"]]
    puzzle = [p[0].rsplit("/", 1)[-1] for p in res["piece_list"] if "/keep_puzzle/" in p[0]]
    return {"theme": C.MOB_THEMES[th[0]] if len(th) == 1 else f"groups {th}", "puzzle": puzzle}


def level_dat(world: Path):
    """Cheats on and the preview's name, in the world's level.dat (the server wrote it)."""
    f = world / "level.dat"
    name, root = nbt.load(f.read_bytes())
    data = root[1]["Data"][1]
    data["allowCommands"] = (1, 1)
    data["LevelName"] = (8, NAME)
    f.write_bytes(nbt.dump(name, root))
    old = world / "level.dat_old"
    if old.exists():
        old.unlink()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--zip", required=True, help="the built castle zip (build.py)")
    ap.add_argument("--dest", default=str(DEST), help="the NEW world folder (refused if it exists)")
    ap.add_argument("--work", default=None, help="where the preview zip and the log go (default: next to the zip)")
    ap.add_argument("--seed", default=test_server.SEED)
    ap.add_argument("--copies", type=int, default=6)
    a = ap.parse_args(argv)
    dest, src = Path(a.dest), Path(a.zip)
    if dest.exists():
        print(f"{TAG} REFUSED: {dest} exists; the preview never overwrites a world", file=sys.stderr)
        return 2
    if not dest.parent.is_dir():
        print(f"{TAG} REFUSED: {dest.parent} is not a folder (is the profile path right?)", file=sys.stderr)
        return 2
    if not src.is_file():
        print(f"{TAG} REFUSED: no zip at {src}", file=sys.stderr)
        return 2
    work = Path(a.work) if a.work else src.parent / "preview"
    work.mkdir(parents=True, exist_ok=True)
    lines = []

    def log(s):
        lines.append(s)
        print(f"{TAG} {s}", flush=True)

    with zipfile.ZipFile(src) as z:
        rt = roots(z)
    chosen = pick(rt, a.copies)
    pz = work / "nether_castle_preview.zip"
    sids = preview_zip(src, pz, chosen)
    h = half_extent(rt, chosen)
    step = 16 * -(-(2 * h + GAP) // 16)
    e = min(h + 16, CR.FORCELOAD_MAX)
    log(f"{len(chosen)} blueprints {chosen}; seed {a.seed!r}; a copy reaches {h} blocks from its start chunk, so the "
        f"starts are {step} apart")
    test_server.SEED = a.seed
    pack = CR.Pack(pz)
    nd = CR.world_dim(test_server.RUN / "world", DIM)
    copies = []
    with test_server.boot(pz, timeout=600, structures=True) as srv:
        share, x0, zl = find_line(srv, len(chosen), step, log)
        log(f"chosen line z {zl} from x {x0} ({share:.0%} lava at the probes)")
        for i, b in enumerate(chosen):
            x = x0 + i * step
            ns, path = sids[b].split(":", 1)
            r = CR.place(srv, ns, path, x, zl, e, dim=DIM)
            srv.rcon(f"execute in {DIM} run forceload remove {x - e} {zl - e} {x + e} {zl + e}")
            log(f"copy {i + 1}: {b} placed at {x} {zl}: {r.strip()[:80]}")
            copies.append({"n": i + 1, "blueprint": b, "start": [x, zl]})
        srv.rcon("save-all flush")
        time.sleep(10)
        for c in copies:
            x, zl = c["start"]
            sid = sids[c["blueprint"]]
            _, res, fails = composite_of(pack, sid, nd, x, zl)
            c["before"] = {"matched": f"{res['matched']}/{res['cells']}", "fails": len(fails),
                           "top_misses": res["top_misses"][:4]}
            srv.rcon(f"execute in {DIM} run forceload add {x - e} {zl - e} {x + e} {zl + e}")
            loaded_test(srv, x, SEA_Y, zl, "minecraft:air")                # waits for the chunks to load
            set_n, poked = repair(srv, pack, res, nd)
            time.sleep(5)
            srv.rcon(f"execute in {DIM} run kill @e[type=minecraft:item,x={x - e},y=0,z={zl - e},dx={2 * e},dy=128,"
                     f"dz={2 * e}]")
            srv.rcon(f"execute in {DIM} run forceload remove {x - e} {zl - e} {x + e} {zl + e}")
            c["repair"] = {"redstone_set": set_n, "air_poked": poked}
            c.update(rotation=res["rotation_deg"], **describe(res))
            log(f"copy {c['n']} {c['blueprint']}: before {c['before']['matched']} ({c['before']['fails']} failure "
                f"kinds), set {set_n} redstone cells, poked {poked} air cells")
        srv.rcon("save-all flush")
        time.sleep(10)
        for c in copies:
            x, zl = c["start"]
            cp, res, fails = composite_of(pack, sids[c["blueprint"]], nd, x, zl)
            bbs = [p["bb"] for p in cp["pieces"]]
            lo = [min(b[k] for b in bbs) for k in range(3)]
            hi = [max(b[k + 3] for b in bbs) for k in range(3)]
            c["box"] = lo + hi
            c["after"] = {"matched": f"{res['matched']}/{res['cells']}", "world_intruded": res.get("world_intruded"),
                          "verdict": res["verdict"][:600]}
            log(f"copy {c['n']} {c['blueprint']} rot {c['rotation']}: after {c['after']['matched']}, world intrusion "
                f"{res.get('world_intruded')}; {res['verdict'][:300]}")
        errs = test_server.load_errors(srv.log())
        log(f"latest.log: {len(errs)} ERROR/WARN line(s) beyond the benign list" + (f": {errs[:3]}" if errs else ""))
    world = test_server.RUN / "world"
    level_dat(world)
    if dest.exists():                                                  # someone made it while the server ran
        print(f"{TAG} REFUSED: {dest} appeared during the run; nothing copied (the world is in {world})",
              file=sys.stderr)
        return 2
    shutil.copytree(world, dest, ignore=shutil.ignore_patterns("session.lock"))
    txt = [f"{NAME} - procedural Nether castle (packsmith_nc:castle), built {time.strftime('%Y-%m-%d')}",
           f"Seed {a.seed!r}. All copies are in the Nether, on the line z = {zl}. Cheats are on.",
           "Go there: /execute in minecraft:the_nether run tp @s X Y Z  (try /gamemode spectator first).", ""]
    for c in copies:
        lo, hi = c["box"][:3], c["box"][3:]
        cx, cz = (lo[0] + hi[0]) // 2, (lo[2] + hi[2]) // 2
        txt += [f"Copy {c['n']}: {c['blueprint']} (turned {c['rotation']} degrees), mob theme {c['theme']}, "
                f"puzzle {', '.join(c['puzzle']) or '-'}",
                f"   box x {lo[0]}..{hi[0]}, y {lo[1]}..{hi[1]}, z {lo[2]}..{hi[2]}; centre {cx} {cz}",
                f"   /execute in minecraft:the_nether run tp @s {lo[0] - 12} 45 {cz} -90 10"]
    (dest / "copies.txt").write_text("\n".join(txt) + "\n", encoding="utf-8")
    (dest / "copies.json").write_text(json.dumps(copies, indent=1, default=str), encoding="utf-8")
    (work / "preview_log.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (work / "copies.json").write_text(json.dumps(copies, indent=1, default=str), encoding="utf-8")
    log(f"OK: world written to {dest} ({len(copies)} copies; copies.txt inside)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
