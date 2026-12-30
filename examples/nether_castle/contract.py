"""The contract between the castle SHELL (castle.py) and the ROOMS (rooms.py, the maze, the puzzles): every number
both sides must agree on lives here and nowhere else (design review ).

Frames
- Model: [x, y, z] cells, uint16 Palette indices (vendor/structure_writer.py), OMIT 0, AIR 1. Model y 0 lands at
  world y START_Y - 1 (a single pool element's ground-level delta is 1).
- Room-local: a room template's box IS its slot volume. Local y 0 is the first AIR layer above the shell floor.
  Local north (z = 0) is the room's FRONT. The room's connector is at local ANCHOR(slot) facing "down_north"; the
  shell's slot jigsaw is the floor cell directly below it, facing "up_<front>" where <front> is the world direction
  of the room's local north. With an aligned joint the room then turns with the tile (spike + rooms
  share their tile's rotation).

Rules every room obeys (rooms.py, maze.py, puzzles.py; kit.py checks the first three)
1. It writes only inside its volume (its template size == the slot size), and nothing outside a round slot's disk.
2. Every OPENING cell and the cell inside it stay walkable: AIR at local y 0 and y 1 (2 high). An opening may be
   walled by the shell on a given floor; the room never relies on that.
3. No structure_void skin, no seal processor and no wear processor: rooms are whole and exact.
4. A fluid in a room is held by the room's own solid cells at y 0 and never touches an opening's 2-cell margin.
5. Containers carry a LootTable from LOOT; spawners come only through MOB slots (alias pools).
The shell writes every slot volume as AIR, so a refused or empty room leaves an empty, sealed room.
"""
from __future__ import annotations

from dataclasses import dataclass, field

NS = "packsmith_nc"
TILE, GRID = 32, 4                   # 4 x 4 tiles = 128 x 128 (the model must stay 4 x 4)
SIDE = TILE * GRID
MARGIN = 1                           # the outermost ring stays OMIT so containment growth cannot widen the model
START_Y = 24
Y0 = START_Y - 1                     # world y of model y 0 (= 23)
NETHER_TOP = 122                     # highest world y for a block (jigsaw_new.py NETHER_TOP)
MODEL_H = NETHER_TOP - Y0 + 1        # 100: model y 0..99
LAVA_TOP = 31 - Y0                   # model y 8: the Nether's lava sea surface (world y 31)
LAVA_DEPTH = 3                       # skirt lava at model y 6..8 over a solid basin
WARD_FLOOR = 35 - Y0                 # model y 12: the ward's floor blocks; walking air starts at 13

# Room connector names (one per family keeps a room out of the wrong slot)
def slot_name(kind: str) -> str:
    return f"{NS}:slot/{kind}"


def room_name(kind: str) -> str:
    return f"{NS}:room/{kind}"


@dataclass(frozen=True)
class Slot:
    """A slot type: the volume every room of this kind fills, and the cells it must keep walkable."""
    kind: str
    size: tuple                      # (W local x, H local y, D local z)
    openings: tuple                  # ((x, z), ...) local cells on the volume's edge that are doorways (y 0..1)
    round: bool = False              # True: the room writes only inside the inscribed disk
    pool: str = ""                   # the template pool of room variants (kit.py fills NS prefix)
    notes: str = ""
    open_air: bool = False           # True: air, not the shell's wall, stands round the volume (a cap, kit T6)

    @property
    def anchor(self):
        """Local cell of the room's connector: the middle of the volume's floor layer."""
        W, _, D = self.size
        return (W // 2, 0, D // 2)

    def disk(self):
        """Cells (x, z) of the inscribed disk of a round slot (same rule as vox.disk)."""
        W, _, D = self.size
        r = W / 2
        return {(x, z) for x in range(W) for z in range(D)
                if (x + 0.5 - W / 2) ** 2 + (z + 0.5 - D / 2) ** 2 <= r * r}


# --- the keep: always 2 x 1 tiles straddling one seam; each floor holds two HALVES (one per tile).
# Half volume: 21 along the seam (local x) by 17 away from it (local z); local north (z 0) is the SEAM side.
# The two halves use the same templates; the east half is turned 180 degrees in the world, which in the seam frame
# is the mirror x -> 20 - x (z is each half's distance from the seam). Seam doorways must therefore be a mirror-
# symmetric set ({3, 17}); each half's turret door is its own (local 9; the shell puts each turret where its half's
# local 9 lands).
KEEP_W, KEEP_D = 21, 17
SEAM_DOORS = ((3, 0), (17, 0))
TURRET_DOORS = ((9, KEEP_D - 1),)
HALL_DOOR = ((0, 8), (KEEP_W - 1, 8))          # ward entrance on the keep's long wall (both halves, mirrored)
# The drum over the keep stands on the same seam, so each storey is two HALVES as well: 8 along the seam by 5
# away from it, local north on the seam, nothing built between them; the seam openings are the mirror-symmetric pair
# (3, 0), (4, 0). The drum's stair turret stands west, so only the west half's far door (4, 4) is cut; the east half's
# is walled by the shell (rule 2 allows it).
DRUM_W, DRUM_H, DRUM_D = 8, 5, 5
DRUM_DOORS = ((3, 0), (4, 0), (4, DRUM_D - 1))
# A cap's one opening is the local middle of the edge toward the stair turret: the head of the tower's last flight.
# Local north is the turret side, so the door turns with the tower. The room keeps more than rule 2's two cells: the
# whole head of the flight and a lane to the tower's axis (rooms.CAP_EXIT).
CAP_DOOR = {15: ((7, 0),), 17: ((8, 0),), 19: ((9, 0),)}
# item 3: a wing has doors on both long sides. Each stands in a wall bay (vox.repeat_split): z 7 is wing_s's middle
# bay, and wing_l's middle is a pier (z 10), so its doors stand in the bay at z 8. A room keeps a 3-wide cross aisle on
# that row. The shell cuts a side door only where the ground outside is free ward (rule 2 allows it to wall one).
WING_SIDE_Z = {"wing_s": 7, "wing_l": 8}

SLOTS = {s.kind: s for s in (
    Slot("keep_hall", (KEEP_W, 12, KEEP_D), SEAM_DOORS + ((10, 0),) + TURRET_DOORS + HALL_DOOR,
         notes="F0 great hall; the seam is an arcade (doorways 3, 10, 17)"),
    Slot("keep_maze", (KEEP_W, 3, KEEP_D), SEAM_DOORS + TURRET_DOORS,
         notes="F1 maze half: 10 x 8 cells at a 2-cell pitch; every opening must reach every other (maze.solvable)"),
    Slot("keep_puzzle", (KEEP_W, 7, KEEP_D), SEAM_DOORS + TURRET_DOORS,
         notes="F2: the east half is the puzzle; arrival = turret door, exit = seam door (3, 0) behind the gate"),
    Slot("keep_ante", (KEEP_W, 7, KEEP_D), SEAM_DOORS + TURRET_DOORS,
         notes="F2 west half: antechamber; the F2->F3 stair is in the west turret"),
    Slot("keep_upper", (KEEP_W, 8, KEEP_D), SEAM_DOORS + TURRET_DOORS,
         notes="F3: treasury (vaults) and chapel"),
    Slot("keep_crypt", (KEEP_W, 5, KEEP_D), SEAM_DOORS + TURRET_DOORS,
         notes="under the ward floor, sealed from the lava by the plinth"),
    Slot("tower7", (7, 5, 7), ((3, 0),), round=True, notes="tower floor, outer diameter 11"),
    Slot("tower9", (9, 5, 9), ((4, 0),), round=True, notes="tower floor, outer diameter 13"),
    Slot("tower11", (11, 5, 11), ((5, 0),), round=True, notes="tower floor, outer diameter 15"),
    Slot("drum_room", (DRUM_W, DRUM_H, DRUM_D), DRUM_DOORS, notes="a keep drum storey, one half"),
    Slot("drum_lookout", (DRUM_W, DRUM_H, DRUM_D), DRUM_DOORS, notes="the drum's top storey, windows all round"),
    Slot("wing_s", (9, 6, 15), ((4, 0), (0, WING_SIDE_Z["wing_s"]), (8, WING_SIDE_Z["wing_s"])),
         notes="ward building, small: the front door, then the two side doors"),
    Slot("wing_l", (11, 7, 21), ((5, 0), (0, WING_SIDE_Z["wing_l"]), (10, WING_SIDE_Z["wing_l"])),
         notes="ward building, large: the front door, then the two side doors"),
    Slot("guardroom", (9, 5, 7), ((4, 0),), notes="gatehouse room over the murder holes"),
    # tower caps: the box starts on the tower's top floor + 1 and may replace the parapet; height 2 x outer d
    Slot("cap11", (15, 22, 15), CAP_DOOR[15], round=True, open_air=True, notes="cap for an outer-11 tower"),
    Slot("cap13", (17, 26, 17), CAP_DOOR[17], round=True, open_air=True, notes="cap for an outer-13 tower"),
    Slot("cap15", (19, 30, 19), CAP_DOOR[19], round=True, open_air=True, notes="cap for an outer-15 tower"),
)}
for _k, _s in SLOTS.items():
    object.__setattr__(_s, "pool", f"{NS}:rooms/{_k}")

# Mob slots inside rooms: the room's jigsaw sits on its floor (local y 0) facing up, final_state PEDESTAL; the mob
# piece is 1 x 2 x 1: its jigsaw (final_state PEDESTAL_TOP) at room y 1, the spawner at room y 2.
PEDESTAL = "minecraft:polished_blackstone"
PEDESTAL_TOP = "minecraft:chiseled_polished_blackstone"
MOB_ROLES = ("guard", "elite", "patrol")
# item 8: the four Nether themes weigh 2 each and the four non-Nether ones 1 each, so a third of castles are
# non-Nether. Theme names are working names.
MOB_THEMES = ("garrison", "warband", "brood", "soulbound", "bonewalk", "rotkin", "webbed", "raiders")
MOB_THEME_WEIGHT = {"garrison": 2, "warband": 2, "brood": 2, "soulbound": 2, "bonewalk": 1, "rotkin": 1, "webbed": 1,
                    "raiders": 1}


def mob_alias(role: str) -> str:
    return f"{NS}:mobs/{role}"


LOOT = {t: f"{NS}:chests/{t}" for t in ("common", "armory", "treasury")}
KEY_LOOT = f"{NS}:keys/trial_key"    # the maze-exit chest (the key's own table)
