"""build_check, world_check and block_files: one good build passes, and each rule is shown failing on its own fault."""
import sys
from pathlib import Path

import numpy as np
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import block_files as F  # noqa: E402
import build_check as B  # noqa: E402
import world_check as W  # noqa: E402

nbt = F.nbt
SIZE = (13, 11, 11)


def fill(c, x1, y1, z1, x2, y2, z2, st):
    for x in range(x1, x2 + 1):
        for y in range(y1, y2 + 1):
            for z in range(z1, z2 + 1):
                if st is None:
                    c.pop((x, y, z), None)
                else:
                    c[(x, y, z)] = "minecraft:" + st


def house():
    """two storeys, a door each side, a stair 2 wide with room to step off, furnished, railed by its own walls."""
    c = {}
    fill(c, 0, 0, 0, 12, 0, 10, "stone_bricks")
    fill(c, 1, 1, 1, 11, 9, 9, "stone_bricks")
    fill(c, 2, 1, 2, 10, 4, 8, None)                             # ground floor, 4 high
    fill(c, 2, 6, 2, 10, 8, 8, None)                             # upper floor
    for z, f in ((9, "north"), (1, "south")):
        c[(6, 1, z)] = f"minecraft:oak_door[facing={f},half=lower]"
        c[(6, 2, z)] = f"minecraft:oak_door[facing={f},half=upper]"
    fill(c, 3, 5, 2, 7, 5, 3, None)                              # stairwell
    for i in range(5):                                           # climbs east from x 3 to x 7, along the north wall
        for z in (2, 3):
            c[(3 + i, 1 + i, z)] = "minecraft:oak_stairs[facing=east,half=bottom]"
    fill(c, 3, 6, 4, 7, 6, 4, "oak_fence")                       # the well's railing
    for y in (1, 6):
        for x in range(2, 11, 2):
            c[(x, y, 8)] = "minecraft:barrel"
        for z in range(5, 8):
            c[(10, y, z)] = "minecraft:bookshelf"
            c[(2, y, z)] = "minecraft:bookshelf"
    c.pop((6, 1, 8))                                             # clear of the south door
    return c


def kinds(c, size=SIZE, **kw):
    f, info = B.check(c, size, **kw)
    return {k for k, _, _ in f}, info


def test_good_house_passes_and_says_what_it_skipped():
    k, info = kinds(house())
    assert k == set() and info["ground_y"] == 0 and info["ways_in"] == 2 and len(info["levels"]) == 2
    assert "plain" in info["skipped"] and "banners" in info["skipped"]


def broken(name):
    c = house()
    if name == "entry":
        for z in (1, 9):
            fill(c, 6, 1, z, 6, 2, z, "stone_bricks")
        c[(6, 1, 0)] = c[(6, 2, 0)] = "minecraft:air_marker"
        c.pop((6, 1, 0)), c.pop((6, 2, 0))
    elif name == "stray_door":
        c[(12, 5, 5)] = "minecraft:oak_door[facing=west,half=lower]"
    elif name == "landing":
        fill(c, 8, 6, 2, 8, 7, 3, "stone_bricks")                # the top of the flight runs into a wall
    elif name == "headroom":
        c[(5, 5, 2)] = "minecraft:stone_bricks"
    elif name == "upstairs":
        for i in range(5):
            for z in (2, 3):
                c.pop((3 + i, 1 + i, z))
    elif name == "lantern":
        c[(6, 4, 6)] = "minecraft:iron_chain"
        c[(6, 3, 6)] = "minecraft:lantern[hanging=true]"
    elif name == "tree":
        c[(4, 6, 6)] = "minecraft:oak_log"
        fill(c, 4, 8, 5, 6, 8, 7, "oak_leaves")
        c[(4, 7, 6)] = "minecraft:oak_log"
    elif name == "chair":
        c[(6, 1, 6)] = "minecraft:oak_fence"
        c[(5, 1, 6)] = "minecraft:oak_stairs[facing=east,half=bottom]"
    elif name == "sparse":
        for p in [p for p, s in c.items() if B.nm(s) in ("barrel", "bookshelf") and p[1] == 6]:
            c.pop(p)
        fill(c, 3, 6, 4, 7, 6, 4, "stone_brick_wall")
    elif name == "edge":
        fill(c, 11, 6, 4, 11, 7, 7, None)                        # the upper floor's east wall is open to the drop
    elif name == "blocked":
        c[(6, 1, 8)] = "minecraft:barrel"
    return c


@pytest.mark.parametrize("name", ["entry", "stray_door", "landing", "headroom", "upstairs", "lantern", "tree", "chair",
                                  "sparse", "edge", "blocked"])
def test_each_fault_is_found(name):
    k, _ = kinds(broken(name))
    assert name in k


def test_reach_doors_beds_and_cellars():
    """the three faults an earlier check found that no rule named."""
    c = house()
    c[(9, 6, 6)] = "minecraft:red_bed[facing=east,part=head]"
    assert "reach" not in kinds(c)[0]
    fill(c, 8, 6, 5, 10, 8, 7, "stone_bricks")                   # the bed is walled in
    c[(9, 6, 6)] = "minecraft:red_bed[facing=east,part=head]"
    assert "reach" in kinds(c)[0]
    for name in ("entry", "stray_door", "upstairs"):
        c = broken(name)
        c[(9, 6, 6)] = "minecraft:red_bed[facing=east,part=head]"
        assert "reach" in kinds(c)[0], name
    assert "reach" in kinds(house(), piece=True)[1]["skipped"]


def cellar(ladder):
    """a hut on a street at row 5, a cellar under it with a bed, a ladder down (or none)."""
    c = {}
    fill(c, 0, 0, 0, 8, 5, 8, "stone_bricks")
    fill(c, 1, 1, 1, 7, 3, 7, None)
    fill(c, 1, 6, 1, 7, 9, 7, "stone_bricks")
    fill(c, 2, 6, 2, 6, 8, 6, None)
    c[(4, 6, 1)], c[(4, 7, 1)] = ("minecraft:oak_door[half=lower]", "minecraft:oak_door[half=upper]")
    c[(2, 1, 2)] = "minecraft:red_bed[facing=east,part=head]"
    if ladder:
        fill(c, 6, 1, 6, 6, 5, 6, "ladder[facing=west]")
    return c


def test_a_cellar_is_walked_from_the_street():
    assert "reach" not in kinds(cellar(True), (9, 11, 9), ground_y=5)[0]
    assert "reach" in kinds(cellar(False), (9, 11, 9), ground_y=5)[0]


def test_a_climber_is_not_at_an_open_drop():
    """the air beside a ladder is no walkway's edge; a loft's open side still is."""
    def loft(rail):
        c = {}
        fill(c, 0, 0, 0, 10, 0, 8, "stone_bricks")
        fill(c, 1, 1, 1, 9, 10, 7, "stone_bricks")
        fill(c, 2, 1, 2, 8, 9, 6, None)
        c[(5, 1, 1)], c[(5, 2, 1)] = ("minecraft:oak_door[half=lower]", "minecraft:oak_door[half=upper]")
        fill(c, 2, 5, 2, 4, 5, 6, "oak_planks")
        fill(c, 4, 1, 6, 4, 5, 6, "ladder[facing=north]")
        if rail:
            fill(c, 4, 6, 2, 4, 6, 5, "oak_fence")
            fill(c, 5, 6, 6, 5, 7, 6, "oak_planks")
        return c
    assert "edge" not in kinds(loft(True), (11, 12, 9))[0]
    assert "edge" in kinds(loft(False), (11, 12, 9))[0]


def test_stripped_wood_is_a_floor_and_bark_is_not():
    c = {k: ("minecraft:stripped_oak_wood" if k[1] in (0, 5) and "stone" in s else s) for k, s in house().items()}
    assert not kinds(c)[0] & {"entry", "upstairs", "reach", "stray_door"}


def test_empty_is_not_a_pass():
    assert kinds({(1, 1, 1): "minecraft:stone"}, (3, 3, 3))[0] == {"empty"}
    assert "empty" in kinds({}, (5, 5, 5))[0]


def big(width):
    """a 20 x 14 hall with an upper floor reached by one flight `width` wide."""
    c = {}
    fill(c, 0, 0, 0, 20, 0, 14, "stone_bricks")
    fill(c, 0, 1, 0, 20, 9, 14, "stone_bricks")
    fill(c, 1, 1, 1, 19, 4, 13, None)
    fill(c, 1, 6, 1, 19, 8, 13, None)
    fill(c, 10, 1, 14, 10, 2, 14, None)
    fill(c, 10, 1, 0, 10, 2, 0, None)
    fill(c, 3, 5, 5, 7, 5, 4 + width, None)
    for i in range(5):
        for z in range(5, 5 + width):
            c[(3 + i, 1 + i, z)] = "minecraft:oak_stairs[facing=east,half=bottom]"
    return c


def test_narrow_flight_only_in_a_big_building():
    assert "narrow" in kinds(big(1), (21, 10, 15))[0]
    assert "narrow" not in kinds(big(2), (21, 10, 15))[0]
    one = big(2)
    fill(one, 10, 1, 0, 10, 2, 0, "stone_bricks")
    assert "one_door" in kinds(one, (21, 10, 15))[0]


def test_a_pitched_roof_is_not_a_staircase_and_a_timber_post_is_not_a_tree():
    c = house()
    for i in range(3):
        for x in range(1, 12):
            c[(x, 8 + i, i)] = "minecraft:spruce_stairs[facing=south,half=bottom]"
            c[(x, 8 + i, 10 - i)] = "minecraft:spruce_stairs[facing=north,half=bottom]"
    c[(2, 6, 4)] = c[(2, 7, 4)] = "minecraft:oak_log"
    assert kinds(c)[0] == set()


def test_piece_mode_skips_whole_building_rules():
    c = {}
    fill(c, 0, 0, 0, 6, 0, 6, "stone_bricks")
    fill(c, 0, 4, 0, 6, 4, 6, "stone_bricks")
    for x in range(0, 7, 2):
        c[(x, 1, 0)] = c[(x, 1, 6)] = "minecraft:barrel"
    k, info = kinds(c, (7, 5, 7), piece=True)
    assert k == set() and set(B.WHOLE) <= set(info["skipped"])


def test_waivers_carry_a_count_and_a_reason():
    fails = [("edge", (1, 1, 1), ""), ("edge", (2, 1, 1), "")]
    assert B.judge(fails, B.waivers(["edge:2=the quay is open on purpose"])) == ([], fails)
    assert B.judge(fails, B.waivers(["edge:1=one was agreed"]))[0] == fails          # a new one reopens them all
    for bad in ("edge", "edge=why", "edge:2=", "nosuch:1=why"):
        with pytest.raises(ValueError):
            B.waivers([bad])


# ------------------------------------------------------------------ files
CELLS = {(0, 0, 0): "minecraft:stone", (2, 1, 1): "minecraft:oak_stairs[facing=east,half=bottom]", (1, 2, 0): "minecraft:lantern"}
BOX = (3, 3, 2)


def _names_idx():
    names = ["minecraft:air"] + sorted(set(CELLS.values())) + [f"minecraft:pad_{i}" for i in range(200)]
    idx = [names.index(CELLS.get((x, y, z), "minecraft:air")) for y in range(3) for z in range(2) for x in range(3)]
    return names, idx


def _varint(vals):
    out = bytearray()
    for v in vals:
        while v > 127:
            out.append(v & 127 | 128)
            v >>= 7
        out.append(v)
    return nbt.ByteArray([b - 256 if b > 127 else b for b in out])


def write_schem(path, ver, cells_high=False):
    names, idx = _names_idx()
    if cells_high:                                               # palette numbers over 127 take two bytes
        names, idx = names[::-1], [len(names) - 1 - i for i in idx]
    pal = {n: nbt.Int(i) for i, n in enumerate(names)}
    q = {"Version": nbt.Int(ver), "Width": nbt.Short(3), "Height": nbt.Short(3), "Length": nbt.Short(2)}
    if ver == 2:
        q.update(Offset=nbt.IntArray([10, 60, -5]), Palette=pal, BlockData=_varint(idx))
        nbt.save(str(path), q, "Schematic")
    else:
        q.update(Offset=nbt.IntArray([1, 0, 2]), Blocks={"Palette": pal, "Data": _varint(idx)},
                 Metadata={"WorldEdit": {"Origin": nbt.IntArray([9, 60, -7])}})
        nbt.save(str(path), {"Schematic": q})


@pytest.mark.parametrize("ver", [2, 3])
@pytest.mark.parametrize("high", [False, True])
def test_schem_blocks_and_world_position(tmp_path, ver, high):
    write_schem(tmp_path / "a.schem", ver, high)
    b = F.load(tmp_path / "a.schem")
    assert (b.size, b.cells(), b.origin) == (BOX, CELLS, (10, 60, -5))


def test_structure_nbt(tmp_path):
    pal = [{"Name": "minecraft:stone"}, {"Name": "minecraft:lantern"},
           {"Name": "minecraft:oak_stairs", "Properties": {"half": "bottom", "facing": "east"}}, {"Name": "minecraft:air"}]
    blocks = [{"pos": nbt.List([nbt.Int(v) for v in p], 3), "state": nbt.Int(s)}
              for p, s in (((0, 0, 0), 0), ((1, 2, 0), 1), ((2, 1, 1), 2), ((0, 1, 0), 3))]
    nbt.save(str(tmp_path / "a.nbt"), {"size": nbt.List([nbt.Int(v) for v in BOX], 3), "palette": nbt.List(pal, 10),
                                       "blocks": nbt.List(blocks, 10)})
    b = F.load(tmp_path / "a.nbt")
    assert (b.size, b.cells(), b.origin) == (BOX, CELLS, None)


def _region(pos, size, cells):
    ax, ay, az = (abs(s) for s in size)
    pal = [{"Name": "minecraft:air"}, {"Name": "minecraft:stone"}, {"Name": "minecraft:dirt"}, {"Name": "minecraft:sand"},
           {"Name": "minecraft:clay"}]
    n = ["air", "stone", "dirt", "sand", "clay"]
    total = 0
    for i in range(ax * ay * az):                                # 3 bits a block, so values cross the 64-bit words
        at = (i % ax, i // (ax * az), (i // ax) % az)
        total |= n.index(cells.get(at, "air")) << (3 * i)
    longs = [(total >> (64 * k)) & (1 << 64) - 1 for k in range((ax * ay * az * 3 + 63) // 64)]
    v = {k: {a: nbt.Int(b) for a, b in zip("xyz", t)} for k, t in (("Position", pos), ("Size", size))}
    return {**v, "BlockStatePalette": nbt.List(pal, 10),
            "BlockStates": nbt.LongArray([x - (1 << 64) if x >> 63 else x for x in longs])}


def test_litematic_regions_merge_at_their_positions(tmp_path):
    one = {(0, 0, 0): "stone", (4, 1, 4): "sand", (1, 1, 4): "clay"}
    two = {(0, 0, 0): "dirt"}
    root = {"Regions": {"a": _region((0, 0, 0), (5, 2, 5), one), "b": _region((-1, 0, 0), (-2, 1, 1), two)}}
    nbt.save(str(tmp_path / "a.litematic"), root)
    b = F.load(tmp_path / "a.litematic")
    assert b.size == (7, 2, 5)
    assert b.cells() == {(2, 0, 0): "minecraft:stone", (6, 1, 4): "minecraft:sand", (3, 1, 4): "minecraft:clay",
                         (0, 0, 0): "minecraft:dirt"}


def test_bad_files_exit_2_not_pass(tmp_path, capsys):
    (tmp_path / "zip.litematic").write_bytes(b"PK\x03\x04rest")
    (tmp_path / "junk.schem").write_bytes(b"\x1f\x8bnot gzip")
    names, idx = _names_idx()
    nbt.save(str(tmp_path / "short.schem"), {"Version": nbt.Int(2), "Width": nbt.Short(3), "Height": nbt.Short(3),
             "Length": nbt.Short(2), "Palette": {n: nbt.Int(i) for i, n in enumerate(names)}, "BlockData": _varint(idx[:-2])},
             "Schematic")
    for n in ("zip.litematic", "junk.schem", "short.schem", "missing.nbt"):
        assert B.main([str(tmp_path / n)]) == 2
        assert W.main([str(tmp_path / n), "--origin", "0,0,0"]) == 2
    assert "zip archive" in capsys.readouterr().out


# ------------------------------------------------------------------ world
def sea_box():
    """20 x 14 x 12 (w, h, d) at y 55: seabed at 55-56, sea to 62, a dry quay in the west, a wall along z 0."""
    c = {}
    fill(c, 0, 0, 0, 19, 1, 11, "sand")
    fill(c, 0, 2, 1, 19, 7, 11, "water[level=0]")
    fill(c, 0, 2, 1, 3, 8, 11, "stone_bricks")
    fill(c, 0, 2, 0, 19, 13, 0, "stone_bricks")
    for y in (9, 10):
        c[(1, y, 5)] = "minecraft:oak_fence"
    c[(1, 11, 5)] = "minecraft:lantern[hanging=false]"
    return c


def world(c, **kw):
    size = (20, 14, 12)
    names = ["minecraft:air"] + sorted(set(c.values()))
    idx = np.zeros((size[1], size[2], size[0]), dtype=np.int32)
    for (x, y, z), s in c.items():
        idx[y, z, x] = names.index(s)
    f, looked = W.check(F.Blocks(names, idx), (100, 55, 200), **kw)
    return {k for k, _, _ in f}, f, looked


def test_clean_sea_front_passes_and_skips_are_said():
    k, _, looked = world(sea_box())
    assert k == set() and looked["post"] == "1 posts"
    assert looked["sea"].startswith("SKIPPED") and looked["road"].startswith("SKIPPED")


def test_floating_post_but_not_a_pile_or_a_bracket():
    c = sea_box()
    for x in (8, 12, 16):
        for y in (9, 10):
            c[(x, y, 6)] = "minecraft:dark_oak_fence"
        c[(x, 11, 6)] = "minecraft:lantern"
    fill(c, 12, 2, 6, 12, 8, 6, "dark_oak_fence")                # a pile down to the seabed
    c[(16, 9, 7)] = "minecraft:stone_bricks"                      # held from the side
    k, f, _ = world(c)
    assert k == {"post"} and [at for _, at, _ in f] == [(108, 64, 206)]


def test_slit_through_a_wall_but_not_a_window():
    c = sea_box()
    fill(c, 5, 8, 0, 7, 8, 0, None)
    assert world(c)[0] == set()
    fill(c, 5, 8, 0, 14, 8, 0, None)
    assert world(c)[0] == {"slit"}
    for p in [p for p, s in c.items() if p[2] == 0 and p[1] > 1]:
        c[p] = "minecraft:sandstone"
    assert world(c)[0] == set()                                   # a flat cave in desert sandstone
    fill(c, 5, 9, 0, 14, 9, 0, "cut_red_sandstone")
    assert world(c)[0] == {"slit"}                                # a sea wall: one dressed course is enough


def test_flat_ground_left_over_the_sea():
    c = sea_box()
    fill(c, 5, 10, 2, 14, 11, 10, "dirt")
    assert world(c)[0] == {"sheet"}
    fill(c, 5, 8, 2, 14, 9, 10, "sandstone")                      # filled: nothing hangs any more
    assert world(c)[0] == set()


def test_raised_sea():
    c = sea_box()
    assert world(c, sea=62)[0] == set()
    fill(c, 4, 8, 1, 19, 10, 11, "water[level=0]")
    assert world(c, sea=62)[0] == {"sea"}
    assert "outside the box" in world(c, sea=20)[2]["sea"]


def test_road_end():
    c = sea_box()
    fill(c, 4, 8, 4, 19, 8, 6, "stone_bricks")
    assert world(c, roads=[(103, 63, 205, "east")])[0] == set()
    assert world(c, roads=[(115, 63, 205, "east")])[0] == {"road"}          # the box ends first: not a pass
    fill(c, 8, 8, 4, 19, 8, 6, None)
    assert world(c, roads=[(103, 63, 205, "east")])[0] == {"road"}          # ends over the water


def test_world_check_needs_a_position(tmp_path):
    nbt.save(str(tmp_path / "a.nbt"), {"size": nbt.List([nbt.Int(1)] * 3, 3), "palette": nbt.List([{"Name": "minecraft:stone"}], 10),
             "blocks": nbt.List([{"pos": nbt.List([nbt.Int(0)] * 3, 3), "state": nbt.Int(0)}], 10)})
    assert W.main([str(tmp_path / "a.nbt")]) == 2
    assert W.main([str(tmp_path / "a.nbt"), "--origin", "0,64,0"]) == 0
