"""Dimension worldgen rules, checked against a pack's own dimensions.

    python -I -X utf8 worldgen_rules.py PACK_DIR_OR_ZIP [--dim ns:id]

The dp-worldgen skill explains each rule. Every rule is a row: PASS, FAIL, N/A (does not apply to this
dimension, with why) or LOOK (cannot be read from JSON: look at the map). The summary gives the denominator. Exit 1
when any rule of weight >= 9 FAILs (a weighted 85% could hide one), 2 when there is no pack dimension, 3 when the pack
or the jar cannot be read, else 0. A FAIL below weight 9 still exits 0: read the rows, and fix every FAIL.
"""
import argparse
import json
import pathlib
import re
import sys
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import vanilla_data  # noqa: E402

RULES = [  # id, weight, name
    ("TERRAIN_01", 10, "Baseline horizon anchor"), ("TERRAIN_02", 9, "Dual-frequency noise layering"),
    ("TERRAIN_03", 9, "Playable elevation shelves"), ("TERRAIN_04", 8, "Floor and ceiling clamping"),
    ("BIOME_01", 9, "Multi-parameter climate zoning"), ("BIOME_02", 8, "Buffer biome transitions"),
    ("BIOME_03", 7, "Traversal-scaled biome footprint"), ("SURF_01", 10, "Three-layer surface"),
    ("SURF_02", 9, "Steep slope exposure"), ("SURF_03", 7, "Waterline and altitude banding"),
    ("FEAT_01", 10, "Generation step ordering"), ("FEAT_02", 9, "Structure heightmap safety"),
    ("FEAT_03", 7, "Ground cover before trees"), ("ATMOS_01", 8, "Fog, sky and light"),
    ("ATMOS_02", 8, "Explicit gameplay mechanics")]
AXES = ("temperature", "humidity", "continentalness", "erosion", "weirdness", "depth")
COLOUR = re.compile(r"#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?")
EARLY_TYPES = {"minecraft:geode", "minecraft:block_blob", "minecraft:forest_rock", "minecraft:lake", "minecraft:disk"}
TREE_TYPES = {"minecraft:tree", "minecraft:random_selector", "minecraft:huge_brown_mushroom", "minecraft:huge_red_mushroom"}
COVER_TYPES = {"minecraft:random_patch", "minecraft:flower", "minecraft:simple_block", "minecraft:vegetation_patch",
               "minecraft:simple_random_selector", "minecraft:block_column"}
# glow lichen (multiface_growth) is in 56 of 58 vanilla 11-step biomes, cave walls not ground: not cover


class Pack:
    def __init__(self, path):
        p = pathlib.Path(path)
        self.files = {}
        if p.is_dir():
            for f in p.rglob("*.json"):
                self.files[f.relative_to(p).as_posix()] = f.read_bytes()
        else:
            with zipfile.ZipFile(p) as z:
                self.files = {n: z.read(n) for n in z.namelist() if n.endswith(".json")}
        self.v = vanilla_data.Vanilla()

    def get(self, reg, rid):
        ns, path = rid.split(":", 1) if ":" in rid else ("minecraft", rid)
        b = self.files.get(f"data/{ns}/{reg}/{path}.json")
        if b is not None:
            return json.loads(b)
        if ns == "minecraft":
            try:
                return self.v.get(reg, path)
            except KeyError:
                return None
        return None

    def dims(self):
        out = {}
        for n in self.files:
            m = re.fullmatch(r"data/([^/]+)/dimension/(.+)\.json", n)
            if m and m.group(1) != "minecraft":
                out[f"{m.group(1)}:{m.group(2)}"] = json.loads(self.files[n])
        return out


def walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk(v)


def expand(pack, obj, regs, seen=(), memo=None):
    """obj with every string naming a PACK (non-minecraft) entry of one of regs replaced by that entry, recursively.
    Vanilla references stay strings: a pack's rules are judged on what the pack wrote. Each id is expanded once
    (a shared 22-level DAG took 54 s); a cycle stops at the repeated id."""
    memo = {} if memo is None else memo
    if isinstance(obj, str) and ":" in obj and not obj.startswith(("minecraft:", "#")) and obj not in seen:
        if obj in memo:
            return memo[obj]
        for reg in regs:
            j = pack.get(reg, obj)
            if j is not None:
                memo[obj] = expand(pack, j, regs, seen + (obj,), memo)
                return memo[obj]
        return obj
    if isinstance(obj, dict):
        # biome_is holds biome ids, never rule references, even when a rule shares the name
        return {k: (v if k == "biome_is" else expand(pack, v, regs, seen, memo)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [expand(pack, v, regs, seen, memo) for v in obj]
    return obj


def biome_set(pack, ref, seen=()):
    """Biome ids a structure's `biomes` names: an id, a list, or a #tag (nested tags followed; pack tags only)."""
    if isinstance(ref, list):
        return set().union(*(biome_set(pack, r, seen) for r in ref)) if ref else set()
    if isinstance(ref, dict):                       # {"id": ..., "required": ...} tag entry form
        return biome_set(pack, ref.get("id"), seen)
    if not isinstance(ref, str):
        return set()
    if not ref.startswith("#"):
        return {ref}
    if ref in seen or ":" not in ref:
        return set()
    tns, tpath = ref[1:].split(":", 1)
    raw = pack.files.get(f"data/{tns}/tags/worldgen/biome/{tpath}.json")
    vals = json.loads(raw).get("values", []) if raw else []
    return biome_set(pack, vals, seen + (ref,))


def feature_type(pack, pid):
    if not isinstance(pid, str):
        return None
    pf = pack.get("worldgen/placed_feature", pid)
    f = pf.get("feature") if pf else None
    f = pack.get("worldgen/feature", f) if isinstance(f, str) else f
    return f.get("type") if isinstance(f, dict) else None


def check(pack, did, dim):
    rows = {}
    gen = dim.get("generator", {})
    src = gen.get("biome_source", {})
    # every vanilla biome source, and only a noise generator has terrain or surface rules
    stype = src.get("type")
    points = src.get("biomes", []) if stype == "minecraft:multi_noise" and isinstance(src.get("biomes"), list) else []
    if stype == "minecraft:multi_noise":
        biomes = sorted({p["biome"] for p in points})          # a "preset" source lists vanilla's biomes only
    elif stype == "minecraft:checkerboard":
        biomes = sorted(biome_set(pack, src.get("biomes")))
    elif stype == "minecraft:fixed":
        biomes = sorted(biome_set(pack, src.get("biome")))
    elif gen.get("type") == "minecraft:flat":                    # a flat world names its one biome in its settings
        stype = "minecraft:fixed"
        biomes = sorted(biome_set(pack, (gen.get("settings") or {}).get("biome")))
    else:
        biomes = []
    own = [b for b in biomes if not b.startswith("minecraft:")]
    noise_gen = gen.get("type") == "minecraft:noise"
    ns_id = gen.get("settings") if noise_gen else None
    ns = pack.get("worldgen/noise_settings", ns_id) if isinstance(ns_id, str) else ns_id
    ns = ns or {}
    fd = (ns.get("noise_router") or {}).get("final_density")
    vanilla_router = isinstance(fd, str) and fd.startswith("minecraft:")
    fd = expand(pack, fd, ("worldgen/density_function",))
    # terrain
    if not noise_gen:
        for r in ("TERRAIN_01", "TERRAIN_02", "TERRAIN_03", "TERRAIN_04"):
            rows[r] = ("N/A", f"generator {gen.get('type')} has no noise terrain")
    elif vanilla_router:
        why = f"final_density is vanilla's {fd}: satisfied by construction"
        for r in ("TERRAIN_01", "TERRAIN_02", "TERRAIN_03", "TERRAIN_04"):
            rows[r] = ("N/A", why)
    else:
        # sea_level is required by the codec, so its presence proves nothing about the anchor
        rows["TERRAIN_01"] = ("LOOK", f"sea_level {ns.get('sea_level')}: check final_density's water splines meet it")
        nodes = list(walk(fd))
        noises = [n for n in nodes if n.get("type") in ("minecraft:noise", "minecraft:shifted_noise")]
        lo = [n for n in noises if n.get("xz_scale", 1) <= 0.25]
        hi = [n for n in noises if n.get("xz_scale", 1) >= 1.0]
        refs = sum(1 for n in nodes for v in n.values() if isinstance(v, str) and ":" in v)
        if lo and hi:
            rows["TERRAIN_02"] = ("PASS", f"{len(lo)} low- and {len(hi)} high-frequency noise nodes")
        elif refs:
            rows["TERRAIN_02"] = ("LOOK", "final_density references density functions; read them for the two frequencies")
        else:
            rows["TERRAIN_02"] = ("FAIL", "no low- plus high-frequency pair in final_density")
        rows["TERRAIN_03"] = ("LOOK", "flat shelves show in a terrain render, not the JSON")
        clamp = any(n.get("type") == "minecraft:y_clamped_gradient" for n in nodes)
        rows["TERRAIN_04"] = ("PASS", "y_clamped_gradient present") if clamp else ("LOOK", "no inline y_clamped_gradient; check the referenced functions")
    # biome layout
    if len(points) < 2:
        rows["BIOME_01"] = ("N/A", f"{len(points)} multi_noise point(s)")
        rows["BIOME_02"] = ("N/A", "fewer than two biomes")
    else:
        varied = [a for a in AXES if len({json.dumps(p["parameters"].get(a)) for p in points}) > 1]
        boxes = [json.dumps({a: p["parameters"].get(a) for a in AXES}, sort_keys=True) for p in points]
        dup = len(boxes) - len(set(boxes))
        ok = len(varied) >= 3 and not dup
        rows["BIOME_01"] = ("PASS" if ok else "FAIL", f"axes that vary: {', '.join(varied) or 'none'}; identical boxes: {dup}")

        def centre(v):
            return sum(v) / 2 if isinstance(v, list) else float(v)
        t = {p["biome"]: centre(p["parameters"].get("temperature", 0)) for p in points}
        cold, hot = [b for b, x in t.items() if x <= -0.6], [b for b, x in t.items() if x >= 0.6]
        mid = [b for b, x in t.items() if -0.4 < x < 0.4]
        if cold and hot:
            rows["BIOME_02"] = ("PASS", f"mid-temperature buffer: {mid[0]}") if mid else ("FAIL", f"{cold[0]} and {hot[0]} meet with no mid-range biome")
        else:
            rows["BIOME_02"] = ("N/A", "no extreme climate pair")
    rows["BIOME_03"] = ("LOOK", "biome width is measured on a top-down map (locate biome distances)")
    # surface
    mr_id = ns.get("material_rule")
    mr = pack.get("worldgen/material_rule", mr_id) if isinstance(mr_id, str) else mr_id
    mr = expand(pack, mr or {}, ("worldgen/material_rule", "worldgen/material_condition"))
    nodes = list(walk(mr))
    # SURF_*: judged inside each pack biome's own branch (the rule under a biome_is condition naming it)
    floor_words = ("minecraft:on_floor", '"surface_type": "floor"')
    missing, no_steep, no_band = [], [], []
    for b in own:
        guards = [n for n in nodes if n.get("type") == "minecraft:condition" and isinstance(n.get("if_true"), dict)
                  and n["if_true"].get("type") == "minecraft:biome"
                  and b in ([n["if_true"]["biome_is"]] if isinstance(n["if_true"]["biome_is"], str) else n["if_true"].get("biome_is", []))]
        text = json.dumps(guards)
        stone_depth_tiers = len({json.dumps({k: n.get(k) for k in ("offset", "add_surface_depth", "secondary_depth_range")})
                                 for n in walk(guards) if n.get("type") == "minecraft:stone_depth"})
        tiers = ("minecraft:under_floor" in text and any(w in text for w in floor_words)) or stone_depth_tiers >= 2
        if not (tiers and "minecraft:block" in text):
            missing.append(b)
        if '"minecraft:steep"' not in text:
            no_steep.append(b)
        if not any(k in text for k in ("minecraft:not_underwater", '"minecraft:water"', "minecraft:y_above")):
            no_band.append(b)
    if not own or not noise_gen:
        for r in ("SURF_01", "SURF_02", "SURF_03"):
            rows[r] = ("N/A", "no pack biomes" if noise_gen else f"generator {gen.get('type')} has no material rules")
    else:
        rows["SURF_01"] = ("FAIL", f"no top and filler rule for: {', '.join(missing)}") if missing else ("PASS", f"{len(own)} biome(s) with top + filler")
        rows["SURF_02"] = ("FAIL", f"no minecraft:steep guard for: {', '.join(no_steep)}") if no_steep else ("PASS", "every pack biome guards steep slopes")
        rows["SURF_03"] = ("FAIL", f"no water or y_above banding for: {', '.join(no_band)}") if no_band else ("PASS", "every pack biome bands by water or height")
    # features
    bad1, bad3, steps_bad = [], [], []
    for b in own:
        bj = pack.get("worldgen/biome", b) or {}
        feats = bj.get("features", [])
        if len(feats) > 11:     # fewer is legal (vanilla crimson_forest has 10)
            steps_bad.append(f"{b} has {len(feats)} steps")
        for i, step in enumerate(feats):
            for f in step if isinstance(step, list) else []:
                ty = feature_type(pack, f)
                if i >= 9 and ty in EARLY_TYPES:
                    bad1.append(f"{b}: {f} ({ty}) in step {i}")
        # FEAT_03 as three tiers present. The "ground cover before trees" ORDER is not vanilla's convention (26.3
        # swamp and mangrove_swamp place their trees first, plains and forest after some cover), so order is not judged.
        veg = feats[9] if len(feats) > 9 and isinstance(feats[9], list) else []
        types = [feature_type(pack, f) for f in veg]
        under = bool(bj.get("carvers")) or bool(len(feats) > 6 and feats[6])
        tiers = {"subterranean (carvers or ores)": under,
                 "ground cover": any(x in COVER_TYPES for x in types),
                 "trees or canopy": any(x in TREE_TYPES for x in types)}
        lack = [k for k, have in tiers.items() if not have]
        if lack:
            bad3.append(f"{b}: no {', '.join(lack)}")
    rows["FEAT_01"] = ("FAIL", "; ".join(steps_bad + bad1)[:300]) if (steps_bad or bad1) else (("PASS", f"{len(own)} biome(s), no rock/geode late") if own else ("N/A", "no pack biomes"))
    rows["FEAT_03"] = ("FAIL", "; ".join(bad3)[:300]) if bad3 else (("PASS", "subterranean, ground cover and tree tiers in every biome") if own else ("N/A", "no pack biomes"))
    surface = []
    tag_biomes = set(own)
    for n, raw in pack.files.items():
        if re.fullmatch(r"data/[^/]+/worldgen/structure/.+\.json", n):
            s = json.loads(raw)
            if s.get("type") == "minecraft:jigsaw" and s.get("step") == "surface_structures":
                surface.append((n, s))
    mine = []
    for n, s in surface:
        # a bare id, a list, a tag, and tags inside tags
        tagged = biome_set(pack, s.get("biomes"))
        if tag_biomes & tagged:
            mine.append((n, s))
    if not mine:
        rows["FEAT_02"] = ("N/A", "no surface jigsaw structure in this dimension's biomes")
    else:
        off = [n for n, s in mine if s.get("project_start_to_heightmap") != "WORLD_SURFACE_WG"]
        rows["FEAT_02"] = ("FAIL", "not projected to WORLD_SURFACE_WG: " + ", ".join(off)) if off else ("PASS", f"{len(mine)} surface structure(s) projected to WORLD_SURFACE_WG")
    # atmosphere
    dt_id = dim.get("type")
    dt = pack.get("dimension_type", dt_id) if isinstance(dt_id, str) else dt_id
    dt = dt or {}
    probs = []
    al = dt.get("ambient_light")
    if not isinstance(al, (int, float)) or not 0 <= al <= 1:
        probs.append(f"ambient_light {al!r}")
    dattr = dt.get("attributes", {})
    for b in own:
        bj = pack.get("worldgen/biome", b) or {}
        wc = bj.get("effects", {}).get("water_color")
        if not (isinstance(wc, str) and COLOUR.fullmatch(wc)):
            probs.append(f"{b} effects.water_color {wc!r}")
        battr = bj.get("attributes", {})
        for key in ("minecraft:visual/fog_color", "minecraft:visual/sky_color", "minecraft:visual/water_fog_color"):
            val = battr.get(key, dattr.get(key))
            if not (isinstance(val, str) and COLOUR.fullmatch(val)):
                probs.append(f"{b} {key.split('/')[-1]} {val!r} (biome or dimension type)")
    rows["ATMOS_01"] = ("FAIL", "; ".join(probs)[:300]) if probs else ("PASS", "light in range; water, fog, sky and water-fog colours set")
    p2 = []
    for k in ("min_y", "height"):
        if not isinstance(dt.get(k), int) or dt[k] % 16:
            p2.append(f"{k} {dt.get(k)!r} not a multiple of 16")
    if isinstance(dt.get("logical_height"), int) and isinstance(dt.get("height"), int) and dt["logical_height"] > dt["height"]:
        p2.append("logical_height > height")
    for k in ("has_skylight", "has_ceiling", "coordinate_scale"):
        if k not in dt:
            p2.append(f"no {k}")
    for k in ("minecraft:gameplay/bed_rule", "minecraft:gameplay/respawn_anchor_works"):
        if k not in dattr:
            p2.append(f"no attribute {k}")
    rows["ATMOS_02"] = ("FAIL", "; ".join(p2)) if p2 else ("PASS", "heights, skylight, ceiling, scale, bed and anchor rules explicit")
    if stype not in ("minecraft:multi_noise", "minecraft:checkerboard", "minecraft:fixed"):
        for r in ("BIOME_01", "BIOME_02", "SURF_01", "SURF_02", "SURF_03", "FEAT_01", "FEAT_02", "FEAT_03", "ATMOS_01"):
            rows[r] = ("LOOK", f"biome source {stype!r} is not read by this checker")
    return rows


def report(did, rows):
    print(f"== {did}")
    for rid, w, name in RULES:
        st, why = rows[rid]
        print(f"  {st:5s} {rid:11s} w{w:<3d} {name}: {why}")
    judged = [(rid, w) for rid, w, _ in RULES if rows[rid][0] in ("PASS", "FAIL")]
    passed = [rid for rid, _ in judged if rows[rid][0] == "PASS"]
    hard = [rid for rid, w in judged if rows[rid][0] == "FAIL" and w >= 9]
    look = [rid for rid, _, _ in RULES if rows[rid][0] == "LOOK"]
    print(f"  {len(passed)} of {len(judged)} checked rules pass; {len(look)} to look at ({', '.join(look) or 'none'}); "
          f"{len(RULES) - len(judged) - len(look)} not applicable")
    if hard:
        print(f"  FAIL (weight >= 9): {', '.join(hard)}")
    return not hard


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pack")
    ap.add_argument("--dim", help="one dimension id; default every pack dimension")
    a = ap.parse_args(argv)
    try:
        pack = Pack(a.pack)
    except (FileNotFoundError, OSError, zipfile.BadZipFile) as e:   # not a rule FAIL
        print(f"cannot read: {e}", file=sys.stderr)
        return 3
    try:
        dims = pack.dims()
    except ValueError as e:
        print(f"cannot parse a dimension file: {e}", file=sys.stderr)
        return 3
    if a.dim:
        dims = {k: v for k, v in dims.items() if k == a.dim}
    if not dims:
        print("no pack dimension found" + (f" named {a.dim}" if a.dim else ""), file=sys.stderr)
        return 2
    try:
        ok = all([report(did, check(pack, did, d)) for did, d in sorted(dims.items())])
    except ValueError as e:              # a malformed JSON file is not a rule FAIL
        print(f"cannot parse a pack file: {e}", file=sys.stderr)
        return 3
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
