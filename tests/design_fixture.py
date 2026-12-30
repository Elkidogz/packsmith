"""A pack and a design record that meet every rule, for the tests to break one thing at a time."""
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "vendor"))
import copy
import io
import json
import shutil
import struct
import tempfile
import unittest
import zipfile
import zlib
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import design_check as fc
import mcjig_nbt

L, I, B = mcjig_nbt.List, mcjig_nbt.Int, mcjig_nbt.Byte
STONES = ["minecraft:stone", "minecraft:granite", "minecraft:diorite", "minecraft:andesite", "minecraft:deepslate"]


def png(w=400, h=400):
    raw = b"".join(b"\x00" + b"\x00\x00\x00" * w for _ in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)  # noqa: E731
    return fc.PNG + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def tpl(tmp, size, blocks: dict, props=None, block_nbt=None, palettes2=None) -> bytes:
    pal = [{"Name": b} for b in sorted(set(blocks.values()))] or [{"Name": "minecraft:air"}]
    idx = {p["Name"]: k for k, p in enumerate(pal)}
    entries = []
    for pos, b in sorted(blocks.items()):
        st = idx[b]
        if props and pos in props:
            pal.append({"Name": b, "Properties": props[pos]})
            st = len(pal) - 1
        e = {"pos": L([I(c) for c in pos]), "state": I(st)}
        if block_nbt and pos in block_nbt:
            e["nbt"] = block_nbt[pos]
        entries.append(e)
    root = {"size": L([I(c) for c in size]), "blocks": L(entries), "entities": L([]), "DataVersion": I(4671)}
    if palettes2:                                          # a second palette: same indices, other blocks
        root["palettes"] = L([L(pal), L([{"Name": palettes2.get(p["Name"], p["Name"])} for p in pal])])
    else:
        root["palette"] = L(pal)
    p = Path(tmp) / "t.nbt"
    mcjig_nbt.save(str(p), root)
    return p.read_bytes()


def column(h, block="minecraft:stone_bricks"):
    return {(0, y, 0): block for y in range(h)}


def room(i, k=0):
    b = {(x, 0, z): STONES[i % len(STONES)] for x in range(5) for z in range(5)}
    for n, pos in enumerate(sorted(b)):
        if n < k:
            b[pos] = "minecraft:dirt"
    return b


def el(loc, proj="rigid", proc="t:weather", liquid="ignore_waterlogging"):
    e = {"element_type": "minecraft:single_pool_element", "location": loc, "projection": proj, "processors": proc}
    if liquid:
        e["override_liquid_settings"] = liquid
    return {"weight": 1, "element": e}


def pool(*els):
    return {"fallback": "minecraft:empty", "elements": list(els)}
DECOR_JIGSAW = {"pool": "t:decor", "name": "t:decor_point", "target": "t:decor_point"}


def design_record(d: Path, verdict="special"):
    """rule 16: the files the dp-design phase leaves in a pack folder."""
    for rel in ("research/refs", "design/sketches", "design/renders"):
        (d / rel).mkdir(parents=True, exist_ok=True)
    for i in range(3):
        (d / "research" / "refs" / f"ref_{i}.png").write_bytes(png(400 + i, 400) + bytes(range(256)) * 5)  # 400 px, 1 KB+
    (d / "research/refs/SOURCES.md").write_text("".join(f"- `ref_{i}.png`: gate - credit {i} - https://example.org/{i}\n"
                                                        for i in range(3)), encoding="utf-8")
    (d / "research/findings.md").write_text("Findings. " * 60, encoding="utf-8")
    (d / "design/SPECIAL.md").write_text(f"# What is special\n\nVerdict: {verdict}\n\nA keep cut into a glacier.\n",
                                         encoding="utf-8")
    (d / "design/PALETTE.md").write_text("Palette and feel. " * 20, encoding="utf-8")
    (d / "design/sketches/plan.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'>"
                                                + "<rect x='0' y='0' width='9' height='9'/>" * 8 + "</svg>", encoding="utf-8")
    (d / "design/renders/keep.png").write_bytes(png(64, 64) + bytes(range(256)) * 5)
    (d / "design/MISSING.md").write_text("What am I missing that I could add? " * 5, encoding="utf-8")
    (d / "design/APPROVAL.md").write_text('Sam, 2026-11-13: "approved"\n', encoding="utf-8")
    # rows 16.palette_json, 16.census (a palette naming every block, 20+ role entries, one wide swatch)
    # and 16.eye (two eye-level views)
    (d / "design/palette.json").write_text(json.dumps({
        "roles": {"everything": ["minecraft:*", "t:*"] + [f"minecraft:filler_{i}" for i in range(18)]},
        "colours": {"any": "#808080"}, "tolerance": 1000}), encoding="utf-8")
    (d / "design/renders/eye").mkdir(parents=True, exist_ok=True)
    for v in ("far_n", "near_n"):
        (d / f"design/renders/eye/{v}.png").write_bytes(png(64, 64) + bytes(range(256)) * 5)


def rule(src, dst, prob=0.2, kind="random_block_match"):
    ip = {"predicate_type": f"minecraft:{kind}", "block": src}
    if kind.startswith("random_"):
        ip["probability"] = prob
    return {"input_predicate": ip, "location_predicate": {"predicate_type": "minecraft:always_true"}, "output_state": {"Name": dst}}
DECL = {"kind": "structure", "exempt": []}
KEY = {"id": "minecraft:trial_key", "count": I(1), "components": {"minecraft:custom_name": "Crypt Key",
                                                                  "minecraft:custom_data": {"t_crypt_key": B(1)}}}


class Pack(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fwcheck_"))
        self.files = {}
        T = self.T
        for h in (10, 14, 20):                           # rule 15: each tower's foot points at the decor pool
            T(f"tower_{h}", [1, h, 1], column(h), block_nbt={(0, 0, 0): DECOR_JIGSAW})
        for c in range(3):
            T(f"cap_{c}", [1, 2 + c, 1], column(2 + c, "minecraft:deepslate_tiles"))
        for i in range(5):
            T(f"room_{i}", [5, 1, 5], room(i), block_nbt={(0, 0, 0): DECOR_JIGSAW})
        T("wall", [3, 2, 1], {(x, y, 0): "minecraft:cobblestone_wall" for x in range(3) for y in range(2)})
        T("vault_room", [1, 1, 1], {(0, 0, 0): "minecraft:vault"},
          block_nbt={(0, 0, 0): {"config": {"loot_table": "t:vault", "key_item": KEY}}})
        self.json = {
            "data/t/worldgen/template_pool/towers.json": pool(*[el(f"t:tower_{h}") for h in (10, 14, 20)]),
            "data/t/worldgen/template_pool/caps.json": pool(*[el(f"t:cap_{c}") for c in range(3)]),
            "data/t/worldgen/template_pool/rooms.json": pool(*[el(f"t:room_{i}") for i in range(5)]),
            "data/t/worldgen/template_pool/walls.json": pool(el("t:wall", proj="terrain_matching")),
            "data/t/worldgen/template_pool/vaults.json": pool(el("t:vault_room")),
            # rule 15: features in and around the structure (a decor pool, the vanilla village way)
            "data/t/worldgen/template_pool/decor.json": pool({"weight": 1, "element": {
                "element_type": "minecraft:feature_pool_element", "feature": "minecraft:pile_hay", "projection": "rigid"}}),
            "data/t/worldgen/processor_list/weather.json": {"processors": [{"processor_type": "minecraft:rule", "rules": [
                rule("minecraft:stone_bricks", "minecraft:cracked_stone_bricks"),
                rule("minecraft:stone_bricks", "minecraft:mossy_stone_bricks")]}]},
            "data/t/worldgen/structure/keep.json": {"type": "minecraft:jigsaw", "start_pool": "t:towers", "size": 3,
                                                    "biomes": "#minecraft:is_overworld", "step": "surface_structures",
                                                    "start_height": {"absolute": 0}, "project_start_to_heightmap": "WORLD_SURFACE_WG",
                                                    "terrain_adaptation": "beard_thin"},
            "data/t/worldgen/structure/crypt.json": {"type": "minecraft:jigsaw", "start_pool": "t:rooms", "size": 2,
                                                     "biomes": "#minecraft:is_overworld", "step": "underground_structures",
                                                     "start_height": {"above_bottom": 20}, "terrain_adaptation": "encapsulate"},
            "data/t/worldgen/structure_set/keeps.json": {"structures": [{"structure": "t:keep", "weight": 1}],
                                                         "placement": {"type": "minecraft:random_spread", "spacing": 400,
                                                                       "separation": 200, "salt": 90210}},
            "data/t/loot_table/cartographer/keep_map.json": {"type": "minecraft:chest", "pools": [{"rolls": 1, "entries": [
                {"type": "minecraft:item", "name": "minecraft:map", "functions": [
                    {"function": "minecraft:exploration_map", "destination": "t:on_keep_maps", "decoration": "target_x"}]}]}]},
            "data/t/loot_table/spawner/key.json": {"type": "minecraft:chest", "pools": [{"rolls": 1, "entries": [
                {"type": "minecraft:item", "name": "minecraft:trial_key", "functions": [
                    {"function": "minecraft:set_components", "components": {"minecraft:custom_data": {"t_crypt_key": 1}}}]}]}]},
            "data/t/trial_spawner/crypt.json": {"spawn_potentials": [], "loot_tables_to_eject": [{"data": "t:spawner/key", "weight": 1}]},
            "data/t/tags/worldgen/structure/on_keep_maps.json": {"values": ["t:keep"]},
            "data/minecraft/tags/function/load.json": {"values": ["t:load"]},
        }
        self.fns = {
            "data/t/function/give_keep_map.mcfunction": "loot give @s loot t:cartographer/keep_map\n",
            "data/t/function/maze/generate.mcfunction": "execute store result score $r t_state run random value 0..3\n"
                                                        "function t:maze/carve\n",
            "data/t/function/maze/carve.mcfunction": "fill ~ ~ ~ ~4 ~2 ~4 minecraft:air\n",
            "data/t/function/load.mcfunction": "scoreboard objectives add t_state dummy\n",
        }
        self.decl = copy.deepcopy(DECL)
        self.packdir = self.tmp / "packdir"
        (self.packdir / "release").mkdir(parents=True)
        for n in ("icon.png", "icon_400.png", "icon_plain_400.png"):
            (self.packdir / "release" / n).write_bytes(png(8, 8))
        design_record(self.packdir)                      # rule 16
        # row 16.census must not depend on this machine having a block colour table
        import palette_census

        class AnyGrey(dict):
            def __contains__(self, k):
                return True

            def __getitem__(self, k):                    # a distinct, stable colour per block: no false patchwork
                h = zlib.crc32(k.encode())
                return (h & 255, (h >> 8) & 255, (h >> 16) & 255)
        orig = palette_census.colour_table
        palette_census.colour_table = lambda explicit=None: (AnyGrey(), None)
        self.addCleanup(setattr, palette_census, "colour_table", orig)

    def T(self, name, size, blocks, **kw):
        self.files[f"data/t/structure/{name}.nbt"] = tpl(self.tmp, size, blocks, **kw)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def build(self, name="p.zip", wiki=True, extra=None):
        z = self.tmp / name
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("pack.mcmeta", json.dumps({"pack": {"description": "t", "min_format": [94, 1], "max_format": [94, 1]}}))
            if wiki:
                zf.writestr("WIKI.md", "# t\n")
            for n, b in {**self.files, **(extra or {})}.items():
                zf.writestr(n, b)
            for n, j in self.json.items():
                zf.writestr(n, json.dumps(j))
            for n, t in self.fns.items():
                zf.writestr(n, t)
        return z

    def fails(self, rows, cid):
        return [r for r in rows if r["id"] == cid and r["verdict"] == "FAIL"]

    # ---------------------------------------------------------------- the CLI and --suggest (both)
    def cli(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            code = fc.main([str(x) for x in argv])
        return code, out.getvalue()
