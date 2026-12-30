"""dp_test lids judge: a chest owned by a vanilla start (its piece covers the cell, the start is named in the chest
chunk's structures.References) is INFO, not FAIL, unless the pack's template holds a chest there or the template cannot
be read. Signed NBT longs in all four sign quadrants. Synthetic chunks, no server."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import dp_test as T  # noqa: E402


def packed(cx, cz):
    """ChunkPos.asLong as the game writes it: a SIGNED big-endian long, x in the low 32 bits, z in the high 32."""
    v = ((cz & 0xFFFFFFFF) << 32) | (cx & 0xFFFFFFFF)
    return struct.unpack(">q", struct.pack(">Q", v))[0]


class FakeWorld:
    def __init__(self, chunks, raise_at=()):
        self.chunks, self.raise_at = chunks, set(raise_at)

    def raw_chunk(self, cx, cz):
        if (cx, cz) in self.raise_at:
            raise ValueError("torn region read")
        return self.chunks.get((cx, cz))


class FakeBlocks:
    """Only what judge_lids touches: .w and get(); a full block sits above every chest."""

    def __init__(self, world):
        self.w = world

    def get(self, x, y, z):
        return "minecraft:stone"


class StateTpl:
    """Every piece's template holds `state` at every cell (None: no chest)."""

    def __init__(self, state=None):
        self.state = state

    def get(self, loc, default=None):
        class Cells(dict):
            def get(s, key, d=None):
                return self.state
        return Cells()


class NoTpl:
    """The template is not in the zips: get() gives None."""

    def get(self, loc, default=None):
        return None


class ColumnTpl:
    """A terrain_matching template: a dict of local cells (chest at local x 10, z 10, or none)."""

    def __init__(self, chest):
        self.cells = {(10, 0, 10): "minecraft:chest"} if chest else {(10, 0, 10): "minecraft:stone"}

    def get(self, loc, default=None):
        return self.cells


CHEST = {"id": "minecraft:chest", "x": 10, "y": 5, "z": 10}
PIECE = {"BB": [0, 0, 0, 31, 255, 31], "PosX": 0, "PosY": 0, "PosZ": 0, "rotation": "NONE",
         "pool_element": {"location": "ns:a/room", "projection": "rigid"}}
OWN = "packsmith_vt:harbour_town"


def world(start_chunk, refs, vanilla_bb=(10, 5, 10, 10, 5, 10), vanilla_id="minecraft:buried_treasure", raise_at=()):
    """Chest chunk (0,0) holds the chest and the references; the start lives in start_chunk."""
    chest_chunk = {"block_entities": [CHEST], "structures": {"starts": {}, "References": refs}}
    start = {"structures": {"starts": {vanilla_id: {"Children": [{"BB": list(vanilla_bb)}]}}}}
    chunks = {(0, 0): chest_chunk}
    if start_chunk is not None:
        chunks[start_chunk] = start
    return FakeWorld(chunks, raise_at)


def judge(w, tpl=None, own=OWN, pieces=None):
    raw = [w.raw_chunk(0, 0)]
    return T.judge_lids(pieces or [PIECE], FakeBlocks(w), raw, own, tpl if tpl is not None else StateTpl())


QUADRANTS = [(3, 2), (-3, 2), (3, -2), (-3, -2), (-981, -737), (980, 736)]


class LidsVanillaGuard(unittest.TestCase):
    def test_vanilla_owned_chest_is_marked_in_every_sign_quadrant(self):
        for cx, cz in QUADRANTS:
            with self.subTest(chunk=(cx, cz)):
                hits = judge(world((cx, cz), {"minecraft:buried_treasure": [packed(cx, cz)]}))
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0]["vanilla"], "minecraft:buried_treasure")
                self.assertEqual(hits[0]["at"], [10, 5, 10])

    def test_pack_template_chest_inside_vanilla_box_is_overruled_not_skipped(self):
        w = world((-3, -2), {"minecraft:mineshaft": [packed(-3, -2)]}, vanilla_id="minecraft:mineshaft")
        hits = judge(w, tpl=StateTpl("minecraft:chest[facing=north]"))
        self.assertEqual(len(hits), 1)
        self.assertNotIn("vanilla", hits[0])
        self.assertEqual(hits[0]["vanilla_overruled"], "minecraft:mineshaft")

    def test_unreadable_template_cannot_rule_the_pack_out(self):
        w = world((-3, -2), {"minecraft:buried_treasure": [packed(-3, -2)]})
        hits = judge(w, tpl=NoTpl())
        self.assertEqual(len(hits), 1)
        self.assertNotIn("vanilla", hits[0])

    def test_terrain_matching_piece_is_judged_by_its_template_column(self):
        tm = dict(PIECE, pool_element={"location": "ns:a/room", "projection": "terrain_matching"})
        w = world((-3, -2), {"minecraft:buried_treasure": [packed(-3, -2)]})
        self.assertNotIn("vanilla", judge(w, tpl=ColumnTpl(chest=True), pieces=[tm])[0])
        self.assertEqual(judge(w, tpl=ColumnTpl(chest=False), pieces=[tm])[0]["vanilla"], "minecraft:buried_treasure")

    def test_pack_chest_with_no_vanilla_reference_still_fails(self):
        hits = judge(world(None, {}))
        self.assertEqual(len(hits), 1)
        self.assertNotIn("vanilla", hits[0])
        self.assertNotIn("vanilla_unread", hits[0])

    def test_own_structure_reference_does_not_skip(self):
        w = world((-3, -2), {OWN: [packed(-3, -2)]}, vanilla_id=OWN)
        hits = judge(w)
        self.assertEqual(len(hits), 1)
        self.assertNotIn("vanilla", hits[0])

    def test_own_minecraft_namespace_structure_is_not_vanilla(self):
        """The tested structure's own id is excluded whatever its namespace."""
        w = world((-3, -2), {"minecraft:village_plains": [packed(-3, -2)]}, vanilla_id="minecraft:village_plains")
        hits = judge(w, own="minecraft:village_plains")
        self.assertEqual(len(hits), 1)
        self.assertNotIn("vanilla", hits[0])

    def test_non_minecraft_reference_is_not_vanilla(self):
        w = world((-3, -2), {"packsmith_other:ns": [packed(-3, -2)]}, vanilla_id="packsmith_other:ns")
        hits = judge(w)
        self.assertEqual(len(hits), 1)
        self.assertNotIn("vanilla", hits[0])

    def test_vanilla_piece_that_does_not_cover_the_cell_does_not_skip(self):
        w = world((-3, -2), {"minecraft:buried_treasure": [packed(-3, -2)]}, vanilla_bb=(100, 5, 100, 100, 5, 100))
        hits = judge(w)
        self.assertEqual(len(hits), 1)
        self.assertNotIn("vanilla", hits[0])

    def test_unreadable_vanilla_start_chunk_is_recorded_not_skipped(self):
        w = world(None, {"minecraft:buried_treasure": [packed(-3, -2)]})
        hits = judge(w)
        self.assertEqual(len(hits), 1)
        self.assertNotIn("vanilla", hits[0])
        self.assertEqual(hits[0]["vanilla_unread"], [["minecraft:buried_treasure", -3, -2]])

    def test_a_read_that_raises_is_unread_not_a_crash(self):
        w = world((-3, -2), {"minecraft:buried_treasure": [packed(-3, -2)]}, raise_at=[(-3, -2)])
        self.assertEqual(judge(w)[0]["vanilla_unread"], [["minecraft:buried_treasure", -3, -2]])

    def test_an_owner_found_after_an_unreadable_reference_is_not_reported_unread(self):
        refs = {"minecraft:mineshaft": [packed(-9, -9)], "minecraft:buried_treasure": [packed(-3, -2)]}
        w = world((-3, -2), refs)
        hit = judge(w, tpl=StateTpl("minecraft:chest"))[0]
        self.assertEqual(hit["vanilla_overruled"], "minecraft:buried_treasure")
        self.assertNotIn("vanilla_unread", hit)

    def test_chest_without_full_block_above_is_not_a_hit(self):
        class Open(FakeBlocks):
            def get(self, x, y, z):
                return "minecraft:air"
        w = world((-3, -2), {"minecraft:buried_treasure": [packed(-3, -2)]})
        raw = [w.raw_chunk(0, 0)]
        self.assertEqual(T.judge_lids([PIECE], Open(w), raw, OWN, StateTpl()), [])

    def test_chest_outside_the_tested_pieces_is_not_a_hit(self):
        w = world((-3, -2), {"minecraft:buried_treasure": [packed(-3, -2)]})
        far = dict(PIECE, BB=[500, 0, 500, 531, 255, 531])
        self.assertEqual(judge(w, pieces=[far]), [])


class ClaimAndRow(unittest.TestCase):
    def test_a_spot_is_claimed_by_an_owner_or_an_unreadable_reference(self):
        w = world((-3, -2), {"minecraft:buried_treasure": [packed(-3, -2)]})
        ch = w.raw_chunk(0, 0)
        self.assertTrue(T._claimed_by_vanilla(FakeBlocks(w), ch, 10, 5, 10, OWN))
        self.assertFalse(T._claimed_by_vanilla(FakeBlocks(w), ch, 100, 5, 100, OWN))          # not covered
        w2 = world(None, {"minecraft:buried_treasure": [packed(-3, -2)]})
        self.assertTrue(T._claimed_by_vanilla(FakeBlocks(w2), w2.raw_chunk(0, 0), 100, 5, 100, OWN))  # unread

    def test_row_fails_on_pack_chests_and_counts_distinct_unread_chunks(self):
        ref = {"at": [1, 2, 3], "above": "minecraft:stone", "vanilla_unread": [["minecraft:mineshaft", -1, -1]]}
        ref2 = {"at": [4, 5, 6], "above": "minecraft:stone", "vanilla_unread": [["minecraft:mineshaft", -1, -1]]}
        verdict, text = T.lids_row("ns:a", [ref, ref2])
        self.assertEqual(verdict, "FAIL")
        self.assertIn("2 chest(s)", text)
        self.assertIn("1 vanilla start chunk(s) could not be read", text)

    def test_row_is_info_for_vanilla_only_and_pass_for_none(self):
        van = {"at": [1, 2, 3], "above": "minecraft:stone", "vanilla": "minecraft:buried_treasure"}
        van2 = {"at": [4, 5, 6], "above": "minecraft:stone", "vanilla": "minecraft:buried_treasure"}
        verdict, text = T.lids_row("ns:a", [van, van2])
        self.assertEqual(verdict, "INFO")
        self.assertIn("vanilla minecraft:buried_treasure chest at 1 2 3, skipped (+1 more)", text)
        self.assertEqual(T.lids_row("ns:a", [])[0], "PASS")

    def test_row_fails_for_an_overruled_chest(self):
        over = {"at": [1, 2, 3], "above": "minecraft:stone", "vanilla_overruled": "minecraft:mineshaft"}
        self.assertEqual(T.lids_row("ns:a", [over])[0], "FAIL")


if __name__ == "__main__":
    unittest.main(verbosity=2)
