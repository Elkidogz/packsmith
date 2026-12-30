"""Build the Nether castle datapack (DESIGN section 8): the shell blueprints (castle.py), every room kind (rooms.py),
the 24 maze halves (mazes.py), the 60 puzzles (proc/puzzles.py), the mob pieces and their random_group aliases, the
loot tables and trial configs (assets.py), all through proc/kit.py, which checks everything (T1-T15) before it writes.

    python -I -X utf8 build.py OUT [--only concentric_0 ...] [--name castle]
        -> OUT/<name>.zip, OUT/kit/kit.json (the kit's manifest) and OUT/build_report.json (T20 cost, T10 exclusion)

OUT must lie outside every pack folder (the zip is a staged build, never a shipped pack). The one-blueprint build
(--only) is T22's order: one blueprint end to end before all 8.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parents[1] / "scripts"
for _p in (HERE, SCRIPTS, SCRIPTS / "vendor"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import assets as A  # noqa: E402
import castle  # noqa: E402
import contract as C  # noqa: E402
import mazes  # noqa: E402
import rooms as R  # noqa: E402
import structure_writer as SW  # noqa: E402
from proc import kit  # noqa: E402
from proc import puzzles as P  # noqa: E402

TAG = "[nether_castle.build]"
PUZZLE_ROLE = "guard"            # the F2 puzzle's mob slot guards the gate (elite only in rooms.ELITE_KINDS)
# After underground_decoration, where vanilla's nether_fossil (a structure: it builds bone blocks in each chunk it
# reaches) and the nether ore, fire, glowstone and nether-mushroom features run, so the castle is written over them in
# its own chunks; before vegetal_decoration (huge fungi), which the capture generator measured worse to put under the castle (105 wart
# blocks at top_layer_modification). Verify b: at strongholds a fossil in soul_sand_valley wrote 11 bone blocks into
# the air of a castle whose footprint reached that biome.
STEP = "fluid_springs"


def maze_variants(pal) -> list:
    """The 24 keep_maze halves as kit variants (no mob slot: T15)."""
    return [kit.Variant(r["name"].split("/")[-1], r["B"], be=r["be"], weight=r["weight"]) for r in mazes.variants(pal)]


def puzzle_variants(pal) -> list:
    """The 60 keep_puzzle rooms, weights divided per type. States were settled in the game (T7.1): the kit's
    connect pass reports any difference and never rewrites them."""
    out = []
    for v in P.variants(pal):
        slots = [kit.mob(C.mob_alias(PUZZLE_ROLE), x, z) for x, _, z in v.meta.get("mob_slots", [])]
        out.append(kit.Variant(v.name, v.model, be=v.bes, weight=v.weight, slots=slots, settled=True))
    return out


def mob_variants(pal) -> dict:
    """theme -> role -> [the 1 x 2 x 1 mob piece] (T15); the kit writes their pools and the random_group alias."""
    bes = R._bes()
    return {t: {r: [kit.Variant("piece", (p := A.mob_piece(t, r, pal, bes))["B"], be=p["be"])] for r in C.MOB_ROLES}
            for t in C.MOB_THEMES}


def spec(pal, bps, name="castle"):
    variants = {**R.catalogue(pal), "keep_maze": maze_variants(pal), "keep_puzzle": puzzle_variants(pal)}
    extra = {rel: data for rel, data in A.data_files().items() if rel.startswith("data/")}
    return kit.from_contract(C, pal=pal, blueprints=bps, variants=variants, mobs=mob_variants(pal),
                             extra_slots=R.EXTRA_SLOTS, empty=dict(R.EMPTY), extra=extra, pack=name, step=STEP,
                             wear=kit.DEFAULT_WEAR + castle.MIX_RULES,
                             description="packsmith_nc:castle - procedural Nether castle (staged build)")


def family(fam: str) -> str:
    """kit 'templates' key -> a T20 family: tiles, rooms/<kind>, mobs."""
    if fam.startswith("tiles/"):
        return "tiles"
    if fam.startswith("mobs/"):
        return "mobs"
    return fam


def cost(rep, cells) -> dict:
    """T20: slot kinds, templates per family, zip size, written cells per blueprint (+ shell-only counts)."""
    fams = Counter()
    for k, n in rep["templates"].items():
        fams[family(k)] += n
    per_bp = {}
    for n, b in rep["blueprints"].items():
        kinds = Counter(s["kind"] for s in b["slots"])
        per_bp[n] = {"tiles": b["tiles"], "written": b["written"], "air": b["air"], "fluid": b["fluid"],
                     "rim": b["rim"], "skin": b["skin"], "top_y": b["top_y"], "slots": len(b["slots"]),
                     "slot_kinds": dict(sorted(kinds.items())), "shell_cells": cells.get(n)}
    return {"zip_bytes": rep["zip_bytes"], "sha256": rep["sha256"], "size": rep["size"],
            "templates_total": rep["templates_total"], "templates_per_family": dict(sorted(fams.items())),
            "slot_kinds": rep["slot_kinds"], "blueprints": per_bp, "exclusion": rep["exclusion"],
            "loot_refs": rep["loot_refs"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out")
    ap.add_argument("--only", nargs="*", help="blueprint names (plan_seed), e.g. concentric_0")
    ap.add_argument("--name", default="castle", help="the structure id under packsmith_nc (default castle)")
    a = ap.parse_args(argv)
    out = Path(a.out).resolve()
    if any((p / "pack.mcmeta").is_file() for p in [out, *out.parents]):
        print(f"{TAG} ERROR: {out} is inside a pack folder; stage the build elsewhere", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    pal = SW.Palette()
    t0 = time.time()
    built = castle.blueprints(pal, a.only)
    if not built:
        print(f"{TAG} ERROR: no blueprint matches {a.only} (have {[f'{p}_{s}' for p in castle.PLANS for s in castle.SEEDS]})",
              file=sys.stderr)
        return 2
    bad = []
    cells = {}
    for bp, cs in built:
        errs = castle.validate(cs)
        bad += [f"{cs.name}: {e}" for e in errs]
        st = castle.stats(cs)
        cells[cs.name] = {"written": st["written"], "solid": st["solid"], "air": st["air"]}
    print(f"{TAG} {len(built)} blueprint(s) built in {time.time() - t0:.1f}s: {[cs.name for _, cs in built]}")
    if bad:
        for e in bad:
            print(f"{TAG} FAIL {e}")
        return 1
    zp = out / f"{a.name}.zip"
    rep = kit.build(spec(pal, [bp for bp, _ in built], a.name), out / "kit", zip_path=zp)
    c = cost(rep, cells)
    (out / "build_report.json").write_text(json.dumps(c, indent=1, default=str), encoding="utf-8")
    print(f"{TAG} T20 zip {c['zip_bytes']} bytes, {c['templates_total']} templates: "
          + ", ".join(f"{k} {v}" for k, v in c["templates_per_family"].items()))
    print(f"{TAG} T20 slot kinds {c['slot_kinds']}")
    for n, b in c["blueprints"].items():
        print(f"{TAG} T20 {n}: written {b['written']} (shell grammar {b['shell_cells']['written']}), {b['slots']} slots "
              f"{b['slot_kinds']}, top y {b['top_y']}")
    x = c["exclusion"]
    if x:
        print(f"{TAG} T10 exclusion {x['chunks']} chunks (reach {x['reach']}): free share {x['free_share']} vs "
              f"{x['free_share_r10']} at the capture default of 12: {x['rarer']}x rarer")
    print(f"{TAG} OK: {zp} ({time.time() - t0:.1f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
