"""palette_census.py: block allow-list, banned, processor outputs, colour swatches, patchwork, exit codes."""
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "vendor"))
import mcjig_nbt  # noqa: E402
import palette_census as pc  # noqa: E402


def template(path: Path, blocks: list, key="Name"):
    """blocks: block ids, one cell each along x."""
    pal = []
    for b in dict.fromkeys(blocks):
        pal.append({key: b})
    idx = {b: i for i, b in enumerate(dict.fromkeys(blocks))}
    root = {"size": [len(blocks), 1, 1], "palette": pal, "entities": [],
            "blocks": [{"pos": [i, 0, 0], "state": idx[b]} for i, b in enumerate(blocks)], "DataVersion": 4700}
    path.parent.mkdir(parents=True, exist_ok=True)
    mcjig_nbt.save(str(path), root)


def colours_file(tmp: Path, cols: dict) -> Path:
    """A minimal block colour table: one geometry per block, six faces of one colour."""
    blocks, geoms = {}, {}
    for i, (b, rgb) in enumerate(cols.items()):
        h = f"{i:012x}"
        blocks[b] = ["v", [[{}, h]]]
        geoms[h] = [[[[0, 0, 0, 16, 16, 16], [list(rgb) + [255]] * 6]], False]
    p = tmp / "blocks-26.3.json"
    p.write_text(json.dumps({"blocks": blocks, "geoms": geoms, "id": "t", "parser": 1, "processor_lists": {}, "tags": {}}))
    return p


@pytest.fixture
def pack(tmp_path):
    root = tmp_path / "pack"
    template(root / "data/ns/structure/a/wall.nbt", ["minecraft:stone_bricks"] * 8 + ["minecraft:chest", "minecraft:air"])
    template(root / "data/ns/structure/b/roof.nbt", ["minecraft:dark_oak_planks"] * 4, key="id")   # 26.3 key form
    proc = root / "data/ns/worldgen/processor_list/wear.json"
    proc.parent.mkdir(parents=True, exist_ok=True)
    proc.write_text(json.dumps({"processors": [{"processor_type": "minecraft:rule", "rules": [
        {"input_predicate": {"predicate_type": "minecraft:always_true"},
         "location_predicate": {"predicate_type": "minecraft:always_true"},
         "output_state": {"Name": "minecraft:cracked_stone_bricks"}}]}]}))
    return root


def write_pal(root: Path, **kw) -> Path:
    d = {"name": "t", "roles": {"wall": ["minecraft:stone_bricks", "minecraft:cracked_stone_bricks"],
                                "roof": ["minecraft:dark_oak_*"]},
         "allowed": ["minecraft:chest"]}
    d.update(kw)
    p = root / "design" / "palette.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d))
    return p


def run(capsys, *argv):
    code = pc.main([str(a) for a in argv])
    return code, capsys.readouterr().out


def test_pass_finds_design_palette(pack, capsys, tmp_path):
    write_pal(pack)
    code, out = run(capsys, "check", pack, "--colours", colours_file(tmp_path, {}))
    assert code == 0, out
    assert "PASS  t: all 4 blocks in 2 templates are in the palette" in out
    assert "WARN  t: 3 role blocks" in out          # under the 20-block faction rule


def test_off_palette_block_fails(pack, capsys, tmp_path):
    template(pack / "data/ns/structure/a/garden.nbt", ["minecraft:azalea", "minecraft:stone_bricks"])
    write_pal(pack)
    code, out = run(capsys, "check", pack, "--colours", colours_file(tmp_path, {}))
    assert code == 1
    assert "FAIL  t: minecraft:azalea not in the palette (1 cells" in out and "ns:a/garden" in out


def test_banned_beats_a_pattern(pack, capsys, tmp_path):
    write_pal(pack, banned=["minecraft:dark_oak_planks"])
    code, out = run(capsys, "check", pack, "--colours", colours_file(tmp_path, {}))
    assert code == 1 and "minecraft:dark_oak_planks banned" in out


def test_processor_output_counts(pack, capsys, tmp_path):
    write_pal(pack, roles={"wall": ["minecraft:stone_bricks"], "roof": ["minecraft:dark_oak_planks"]})
    code, out = run(capsys, "check", pack, "--colours", colours_file(tmp_path, {}))
    assert code == 1 and "minecraft:cracked_stone_bricks not in the palette (from a processor" in out


def test_templates_glob_matching_nothing_fails(pack, capsys, tmp_path):
    write_pal(pack, templates=["other:*"])
    code, out = run(capsys, "check", pack, "--colours", colours_file(tmp_path, {}))
    assert code == 1 and "the census looked at nothing" in out


def test_colour_far_from_swatch_fails_and_near_passes(pack, capsys, tmp_path):
    cols = colours_file(tmp_path, {"minecraft:stone_bricks": (122, 122, 122), "minecraft:dark_oak_planks": (66, 43, 20)})
    write_pal(pack, colours={"grey": "#7a7a7a"}, tolerance=30)
    code, out = run(capsys, "check", pack, "--colours", cols)
    assert code == 1 and "colour: minecraft:dark_oak_planks" in out and "nearest swatch 'grey'" in out
    write_pal(pack, colours={"grey": "#7a7a7a", "timber": "#422b14"}, tolerance=30)
    code, out = run(capsys, "check", pack, "--colours", cols)
    assert code == 0 and "PASS  t: colour: every role block" in out


def test_patchwork_is_four_near_tones_whatever_the_roles(tmp_path, capsys):
    # the plan's rule; grouping the greys into one role must not silence it
    root = tmp_path / "p"
    greys = ["minecraft:stone", "minecraft:andesite", "minecraft:cobblestone", "minecraft:stone_bricks"]
    template(root / "data/ns/structure/x.nbt", [g for g in greys for _ in range(5)])
    cols = colours_file(tmp_path, {g: (120 + i * 3, 120, 120) for i, g in enumerate(greys)})
    for roles in ({"wall": greys}, {"a": greys[:1], "b": greys[1:2], "c": greys[2:]}):
        write_pal(root, roles=roles, colours={"grey": "#787878"})
        _, out = run(capsys, "check", root, "--colours", cols)
        assert "WARN  t: patchwork: 4 near-identical tones" in out
    template(root / "data/ns/structure/x.nbt", [g for g in greys[:3] for _ in range(5)])
    _, out = run(capsys, "check", root, "--colours", cols)
    assert "patchwork:" not in out                  # three tones are not four


def test_no_colour_table_is_skip_not_pass(pack, capsys, tmp_path, monkeypatch):
    write_pal(pack, colours={"grey": "#7a7a7a"})
    monkeypatch.setattr(pc, "colour_table", lambda explicit=None: (None, None))
    _, out = run(capsys, "check", pack)
    assert "SKIP  t: colour" in out and "colour: every role block" not in out
    assert "1 SKIP (not checked)" in out            # the summary counts it


# ---- findings, one test each ---------------------------------------------------------------------

def test_template_no_palette_covers_fails(pack, capsys, tmp_path):
    template(pack / "data/ns/structure/c/garden.nbt", ["minecraft:azalea"])
    write_pal(pack, templates=["ns:a/*", "ns:b/*"])
    code, out = run(capsys, "check", pack, "--colours", colours_file(tmp_path, {}))
    assert code == 1 and "1 template(s) covered by no palette's 'templates', so never checked: ns:c/garden" in out


def test_duplicate_template_ids_are_each_checked(tmp_path, capsys):
    import zipfile
    z = tmp_path / "p.zip"
    for order in (("bad", "good"), ("good", "bad")):
        src = {"bad": ["minecraft:azalea"], "good": ["minecraft:stone_bricks"]}
        with zipfile.ZipFile(z, "w") as zf:
            for k in order:
                f = tmp_path / f"{k}.nbt"
                template(f, src[k])
                zf.write(f, ("" if k == "bad" else "overlay_1/") + "data/ns/structure/a/x.nbt")
        write_pal(tmp_path, roles={"wall": ["minecraft:stone_bricks"]})
        code, out = run(capsys, "check", z, "--palette", tmp_path / "design/palette.json", "--colours", colours_file(tmp_path, {}))
        assert code == 1 and "minecraft:azalea not in the palette" in out and "ns:a/x@" in out, order


def test_inline_pool_processor_and_block_display_are_read(pack, capsys, tmp_path):
    pool = pack / "data/ns/worldgen/template_pool/p.json"
    pool.parent.mkdir(parents=True, exist_ok=True)
    pool.write_text(json.dumps({"elements": [{"element": {"processors": {"processors": [{"rules": [
        {"output_state": {"Name": "minecraft:flowering_azalea"}}]}]}}}]}))
    root = {"size": [1, 1, 1], "palette": [{"Name": "minecraft:stone_bricks"}], "DataVersion": 4700,
            "blocks": [{"pos": [0, 0, 0], "state": 0}],
            "entities": [{"pos": [0.5, 0.5, 0.5], "blockPos": [0, 0, 0],
                          "nbt": {"id": "minecraft:block_display", "block_state": {"Name": "minecraft:moss_block"}}}]}
    mcjig_nbt.save(str(pack / "data/ns/structure/a/disp.nbt"), root)
    write_pal(pack)
    code, out = run(capsys, "check", pack, "--colours", colours_file(tmp_path, {}))
    assert code == 1 and "minecraft:flowering_azalea not in the palette" in out
    assert "minecraft:moss_block not in the palette (1 cells" in out


def test_flat_staging_nbt_is_read(tmp_path, capsys):
    template(tmp_path / "stage/room_01.nbt", ["minecraft:stone_bricks", "minecraft:azalea"])
    write_pal(tmp_path / "stage", roles={"wall": ["minecraft:stone_bricks"]})
    code, out = run(capsys, "check", tmp_path / "stage", "--colours", colours_file(tmp_path, {}))
    assert code == 1 and "e.g. staged:room_01" in out


def test_role_block_with_no_colour_warns(pack, capsys, tmp_path):
    write_pal(pack, colours={"grey": "#7a7a7a"})
    _, out = run(capsys, "check", pack, "--colours", colours_file(tmp_path, {"minecraft:chest": (1, 1, 1)}))
    assert "role block(s) of 1%+ have no known colour, unchecked" in out
    assert "with a known colour sits" in out


def test_loader_edges(pack, capsys, tmp_path):
    assert run(capsys, "check", pack, "--colours", tmp_path / "nope.json")[0] == 2      # explicit table unreadable
    p = write_pal(pack)
    p.write_text("﻿" + p.read_text(), encoding="utf-8")                             # PowerShell BOM
    assert run(capsys, "check", pack, "--colours", colours_file(tmp_path, {}))[0] == 0
    for bad in (None, "abc", -1, True):
        write_pal(pack, tolerance=bad)
        assert run(capsys, "check", pack)[0] == 2, bad
    write_pal(pack)
    (pack / "design/old").mkdir()
    (pack / "design/old/palette.json").write_text(json.dumps({"roles": {"x": ["minecraft:dirt"]}}))
    (pack / "design/velk").mkdir()
    (pack / "design/velk/palette.json").write_text(json.dumps({"roles": {"x": ["minecraft:dirt"]}}))
    assert [f.parent.name for f in pc.find_palettes(pack)] == ["design", "velk"]


def test_exit_codes(pack, capsys, tmp_path):
    code, out = run(capsys, "check", pack)
    assert code == 1 and "no palette.json" in out
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not a zip")
    assert run(capsys, "check", bad)[0] == 2
    p = write_pal(pack)
    p.write_text('{"roles": {}}')
    assert run(capsys, "check", pack)[0] == 2
    p.write_text('{"roles": {"wall": "minecraft:stone"}}')
    assert run(capsys, "check", pack)[0] == 2


def test_init_seeds_a_declaration(pack, capsys, tmp_path):
    out = tmp_path / "palette.json"
    code, _ = run(capsys, "init", pack, "--out", out, "--colours", colours_file(tmp_path, {"minecraft:stone_bricks": (1, 2, 3)}))
    d = json.loads(out.read_text())
    assert code == 0 and d["allowed"] == ["minecraft:chest"]
    assert set(next(iter(d["roles"].values()))) == {"minecraft:stone_bricks", "minecraft:dark_oak_planks", "minecraft:cracked_stone_bricks"}
    assert d["colours"] == {"stone_bricks": "#010203"}
    write_pal(pack, **{k: d[k] for k in ("roles", "allowed")})
    assert run(capsys, "check", pack, "--colours", tmp_path / "blocks-26.3.json")[0] == 0   # init's own output passes


