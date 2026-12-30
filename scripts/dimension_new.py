"""Scaffold a pack-owned dimension and its biomes into a STAGING folder, built from the vanilla server jar.

    python -I -X utf8 dimension_new.py --ns mypack --dim mire/world --out STAGING \
        --biome violet_swamp=swamp,top=mud,under=mud,water=#4c2a6b,grass=#5b3f7a,foliage=#4a2f66,fog=#6a4c8c \
        --biome cyan_mangrove=mangrove_swamp,top=moss_block,under=mud,shore=mud,cliff=tuff,water=#2bb3b3

Every biome needs top= (the crust) and under= (the filler); shore= (the floor under water, default under=) and
cliff= (bare steep slopes, default stone) are optional. These meet rules SURF_01-03; check the result with
worldgen_rules.py.

Writes (every id under <ns>:<dim>):
  data/<ns>/dimension_type/<dim>.json           vanilla overworld type; --fog/--sky/--light change it
  data/<ns>/worldgen/noise_settings/<dim>.json  vanilla overworld terrain; material_rule -> <ns>:<dim>
  data/<ns>/worldgen/material_rule/<dim>.json   the pack's surface per biome, then vanilla overworld rules
  data/<ns>/worldgen/biome/<dim>/<b>.json       each biome from a vanilla base biome; colours overlaid, features kept
  data/<ns>/dimension/<dim>.json                multi_noise source listing EVERY biome (a point each on temperature,
                                                humidity and erosion; list neighbours are climate neighbours)
  data/<ns>/tags/worldgen/biome/has_structure/<dim>.json   every biome: point a structure's "biomes" here
  data/<ns>/function/<dim>/enter.mcfunction, leave.mcfunction
  pack.mcmeta                                   the default version's pack format
then prints the gates to run. It refuses to overwrite a staging file unless --force, a minecraft namespace, a
duplicate biome, an unknown base biome and an unknown block. The terrain is vanilla's until the pack changes
noise_settings or its density functions; the biomes are where the place starts being its own (dp-design).
"""
import argparse
import copy
import json
import math
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import vanilla_data  # noqa: E402
from _versions import target  # noqa: E402

PACK_FORMAT = target().pack_format
ID = re.compile(r"[a-z0-9_-][a-z0-9_.-]*(/[a-z0-9_-][a-z0-9_.-]*)*")   # no '.' or '..' segment
COLOUR = re.compile(r"#[0-9a-fA-F]{6}")
BLOCK_KEYS = ("top", "under", "shore", "cliff")
EFFECTS = {"water": "water_color", "grass": "grass_color", "foliage": "foliage_color"}
ATTRS = {"fog": "minecraft:visual/fog_color", "sky": "minecraft:visual/sky_color",
         "water_fog": "minecraft:visual/water_fog_color"}


class Refused(Exception):
    pass


def parse_biome(spec):
    """'name=base,top=mud,water=#112233' -> dict."""
    head, *rest = spec.split(",")
    if "=" not in head:
        raise Refused(f"--biome {spec!r}: start with NAME=VANILLA_BASE")
    name, base = head.split("=", 1)
    b = {"name": name.strip(), "base": base.strip().removeprefix("minecraft:"), "opts": {}}
    for kv in rest:
        if "=" not in kv:
            raise Refused(f"--biome {spec!r}: {kv!r} is not KEY=VALUE")
        k, v = kv.split("=", 1)
        if k not in (*BLOCK_KEYS, *EFFECTS, *ATTRS):
            raise Refused(f"--biome {spec!r}: unknown key {k!r}")
        if k not in BLOCK_KEYS and not COLOUR.fullmatch(v):
            raise Refused(f"--biome {spec!r}: {k} wants #rrggbb, got {v!r}")
        b["opts"][k] = v
    if not ID.fullmatch(b["name"]):
        raise Refused(f"biome name {b['name']!r} is not a resource path")
    if not ("top" in b["opts"] and "under" in b["opts"]):        # SURF_01: a top block and a filler per biome
        raise Refused(f"--biome {spec!r}: give top=BLOCK and under=BLOCK (rule SURF_01)")
    return b


def _block(v, blocks, what):
    bid = v if ":" in v else "minecraft:" + v
    if blocks is not None and bid not in blocks:
        raise Refused(f"{what}: {bid} is not a 26.3 block")
    return bid


def build(ns, dim, biomes, vanilla, blocks=None, fog=None, sky=None, light=None):
    """{relative path: json-able or str} for the whole scaffold."""
    if ns == "minecraft":
        raise Refused("the pack's own namespace, never minecraft (rule: never override vanilla dimensions)")
    if not ID.fullmatch(ns) or "/" in ns or not ID.fullmatch(dim):
        raise Refused(f"bad namespace or dimension id: {ns}:{dim}")
    if not biomes:
        raise Refused("a dimension needs at least one biome (--biome)")
    names = [b["name"] for b in biomes]
    if len(set(names)) != len(names):
        raise Refused(f"duplicate biome names: {names}")
    known = set(vanilla.ids("worldgen/biome"))
    out = {}
    did = f"{ns}:{dim}"

    dt = copy.deepcopy(vanilla.get("dimension_type", "overworld"))
    for key, val in (("minecraft:visual/fog_color", fog), ("minecraft:visual/sky_color", sky)):
        if val:
            if not COLOUR.fullmatch(val):
                raise Refused(f"{key} wants #rrggbb, got {val!r}")
            dt.setdefault("attributes", {})[key] = val
    if light is not None:
        if not (isinstance(light, (int, float)) and math.isfinite(light) and 0 <= light <= 1):
            raise Refused(f"--light wants 0..1, got {light!r}")      # nan wrote invalid JSON
        dt["ambient_light"] = float(light)
    out[f"data/{ns}/dimension_type/{dim}.json"] = dt

    ns_json = copy.deepcopy(vanilla.get("worldgen/noise_settings", "overworld"))
    if "material_rule" not in ns_json:
        raise Refused("vanilla overworld noise_settings has no material_rule: this jar is not 26.3")
    ns_json["material_rule"] = did
    out[f"data/{ns}/worldgen/noise_settings/{dim}.json"] = ns_json

    surface = []
    for b in biomes:
        bid = f"{ns}:{dim}/{b['name']}"
        if b["base"] not in known:
            raise Refused(f"biome {b['name']}: base {b['base']!r} is not a 26.3 vanilla biome")
        bj = copy.deepcopy(vanilla.get("worldgen/biome", b["base"]))
        # a biome's own sky/fog attributes win over the dimension type's (57 of 67 vanilla
        # bases carry sky_color), so --fog/--sky go onto every biome that does not set its own
        if fog:
            b["opts"].setdefault("fog", fog)
        if sky:
            b["opts"].setdefault("sky", sky)
        for k, field in EFFECTS.items():
            if k in b["opts"]:
                bj.setdefault("effects", {})[field] = b["opts"][k]
        for k, field in ATTRS.items():
            if k in b["opts"]:
                bj.setdefault("attributes", {})[field] = b["opts"][k]
        # ATMOS_01: water-fog explicit on every biome (vanilla plains and others leave it to the default)
        attrs = bj.setdefault("attributes", {})
        if "minecraft:visual/water_fog_color" not in attrs:
            wc = bj.get("effects", {}).get("water_color")
            if isinstance(wc, str) and COLOUR.fullmatch(wc):
                attrs["minecraft:visual/water_fog_color"] = wc
        out[f"data/{ns}/worldgen/biome/{dim}/{b['name']}.json"] = bj
        o = b["opts"]
        blk = {k: _block(o.get(k, dflt), blocks, f"{b['name']} {k}") for k, dflt in
               (("top", None), ("under", None), ("shore", o["under"]), ("cliff", "stone"))}

        def put(state):
            return {"type": "minecraft:block", "result_state": state}
        # SURF_01-03: crust on the floor (bare cliff where steep, shore block under water), filler beneath
        floor = {"type": "minecraft:sequence", "sequence": [
            {"type": "minecraft:condition", "if_true": {"type": "minecraft:steep"}, "then_run": put(blk["cliff"])},
            {"type": "minecraft:condition", "if_true": "minecraft:not_underwater", "then_run": put(blk["top"])},
            put(blk["shore"])]}
        surface.append({"type": "minecraft:condition", "if_true": {"type": "minecraft:biome", "biome_is": bid},
                        "then_run": {"type": "minecraft:sequence", "sequence": [
                            {"type": "minecraft:condition", "if_true": "minecraft:on_floor", "then_run": floor},
                            {"type": "minecraft:condition", "if_true": "minecraft:under_floor",
                             "then_run": put(blk["under"])}]}})
    # vanilla overworld's own order (bedrock, ore veins, surface above the preliminary surface, underground), with the
    # pack's biome surfaces tried before vanilla's surface rules
    out[f"data/{ns}/worldgen/material_rule/{dim}.json"] = {"type": "minecraft:sequence", "sequence": [
        "minecraft:bedrock_floor", "minecraft:overworld/copper_ore_vein", "minecraft:overworld/iron_ore_vein",
        {"type": "minecraft:condition", "if_true": {"type": "minecraft:above_preliminary_surface"},
         "then_run": {"type": "minecraft:sequence", "sequence": surface + ["minecraft:overworld/surface"]}},
        "minecraft:overworld/underground"]}

    # BIOME_01: each biome a distinct point on three climate axes (temperature, humidity, erosion); multi_noise
    # picks the nearest point, so each gets a region. Temperature runs in biome order (list neighbours as climate
    # neighbours: BIOME_02); humidity is the same slots under a stride, erosion in reverse order. From three biomes up the
    # three orders differ; with two there are only two orders, so erosion repeats humidity's.
    n = len(biomes)
    full = [-1.0, 1.0]
    slot = [round(-1 + (2 * k + 1) / n, 4) for k in range(n)]

    def stride(s):
        while n > 1 and math.gcd(s, n) != 1:
            s += 1
        return s
    sh = stride(max(1, n // 2 + 1))
    points = []
    for i, b in enumerate(biomes):
        points.append({"biome": f"{ns}:{dim}/{b['name']}", "parameters": {
            "temperature": slot[i], "humidity": slot[(i * sh + 1) % n], "erosion": slot[n - 1 - i],
            "continentalness": full, "weirdness": full, "depth": 0.0, "offset": 0.0}})
    out[f"data/{ns}/dimension/{dim}.json"] = {"type": did, "generator": {
        "type": "minecraft:noise", "settings": did, "biome_source": {"type": "minecraft:multi_noise", "biomes": points}}}

    out[f"data/{ns}/tags/worldgen/biome/has_structure/{dim}.json"] = {
        "values": [f"{ns}:{dim}/{b['name']}" for b in biomes]}
    out[f"data/{ns}/function/{dim}/enter.mcfunction"] = (
        f"# Enter {did}: arrive high with slow falling, where the terrain is.\n"
        f"effect give @s minecraft:slow_falling 20 0 true\n"
        f"execute in {did} run tp @s ~ 200 ~\n")
    out[f"data/{ns}/function/{dim}/leave.mcfunction"] = (
        f"# Leave {did} for the overworld, high with slow falling.\n"
        f"effect give @s minecraft:slow_falling 20 0 true\n"
        f"execute in minecraft:overworld run tp @s ~ 200 ~\n")
    return out


def blocks_of(vanilla):
    """26.3 block ids: the data generator's reports/blocks.json beside the jar when present (every block), else the
    jar's loot_table/blocks (blocks that drop something), else None (no check)."""
    rep = pathlib.Path(vanilla.jar).parent / f"reports-{vanilla.version}" / "reports" / "blocks.json"
    if rep.is_file():
        return set(json.loads(rep.read_text(encoding="utf-8")))
    ids = {"minecraft:" + n for n in vanilla.ids("loot_table/blocks")}
    return ids or None


def write(out, dest, desc, force=False):
    dest = pathlib.Path(dest)
    files = dict(out)
    root = dest.resolve()
    for rel in files:                                          # never outside --out
        if root not in (dest / rel).resolve().parents:
            raise Refused(f"{rel} would be written outside {dest}")
    # a staging folder's existing pack.mcmeta is kept (a second dimension, a hand edit)
    if not (dest / "pack.mcmeta").exists():
        files["pack.mcmeta"] = {"pack": {"description": desc, "min_format": PACK_FORMAT, "max_format": PACK_FORMAT}}
    clash = [p for p in files if (dest / p).exists()]
    if clash and not force:
        raise Refused(f"{len(clash)} file(s) already in {dest} (first: {clash[0]}); --force to overwrite")
    for rel, body in files.items():
        p = dest / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body if isinstance(body, str) else json.dumps(body, indent=2) + "\n", encoding="utf-8")
    return sorted(files)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ns", required=True)
    ap.add_argument("--dim", required=True, help="dimension path, e.g. mire/world")
    ap.add_argument("--biome", action="append", default=[], help="NAME=VANILLA_BASE[,top=..,under=..,water=#..,...]")
    ap.add_argument("--out", required=True, help="staging folder (outside every git tree)")
    ap.add_argument("--fog"); ap.add_argument("--sky"); ap.add_argument("--light", type=float)
    ap.add_argument("--desc", default=None)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--jar", default=str(vanilla_data.JAR))
    a = ap.parse_args(argv)
    try:
        v = vanilla_data.Vanilla(a.jar)
        biomes = [parse_biome(s) for s in a.biome]
        out = build(a.ns, a.dim, biomes, v, blocks_of(v), a.fog, a.sky, a.light)
        files = write(out, a.out, a.desc or f"{a.ns}:{a.dim} - MC 26.3", a.force)
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    print(f"wrote {len(files)} files to {a.out}")
    for f in files:
        print("  " + f)
    print("next: zip; pack_inventory.py check; dp_test (static check and server load); then on a throwaway"
          f" server: execute in {a.ns}:{a.dim} run locate biome {a.ns}:{a.dim}/<biome> for every biome")
    return 0


if __name__ == "__main__":
    sys.exit(main())
