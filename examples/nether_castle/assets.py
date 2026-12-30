"""Mobs, loot and the trial keys of the Nether castle (DESIGN sections 5 and 7; T15, T16, the T17 deviation).

One source for every asset the shell and the rooms point at:
- loot: the LOOT tiers (adapted from earlier demo tables: same items, namespace packsmith_nc, 26.3 'modifier' shape),
  the elite set, KEY_LOOT (the maze-exit key chest, which the SHELL holds on the east turret's F1 landing), the vault
  rewards, the trial spawners' ejects and the mobs' equipment tables;
- trials: ONE scaffold_trial spec (TRIAL_SPEC): a guard and an elite trial spawner per theme, two keys, two vaults;
- mobs: per (theme, role) a 1 x 2 x 1 PIECE (contract: jigsaw at y 0 -> PEDESTAL_TOP, spawner at y 1), one pool per
  piece, the three alias pools, and POOL_ALIASES (random_group: one theme per copy) + SPAWN_OVERRIDES for the
  structure json.

    python assets.py write            regenerate data/ (checked in; test_maze fails when it is stale)
    python assets.py stage OUT        stage pack.mcmeta + data/ + mob pieces + maze rooms OUTSIDE git, run the offline
                                      gates (trial_readback R0/R5 offline, keys, T15, aliases); exit 1 on any FAIL

Item and key names are placeholders: lore names are the user's to give (DESIGN), so no flavour text is written here.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parents[1] / "scripts"
for _p in (HERE, SCRIPTS, SCRIPTS / "vendor"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import contract as C  # noqa: E402
import scaffold_trial  # noqa: E402
import structure_writer as SW  # noqa: E402
from _staging import record, staging_dir  # noqa: E402
from _versions import target  # noqa: E402

NS = C.NS
DATA = HERE / "data"
SPEC_ID = "castle"                       # scaffold_trial ids: packsmith_nc:castle/...
TAG = "[nether_castle.assets]"
MC = "26.3"
AIR = SW.AIR

# ---------------------------------------------------------------- loot helpers (26.3 shape from _versions, never typed)
_T = target(MC)
FN = _T.loot_fns_key()                   # "modifier" in 26.3


def item(name, weight=None, *mods):
    e = {"type": "minecraft:item", "name": name}
    if weight is not None:
        e["weight"] = weight
    mods = [m for m in mods if m]
    if mods:
        e[FN] = mods[0] if len(mods) == 1 else mods
    return e


def nested(ref, weight=None):
    e = {"type": "minecraft:loot_table", "value": ref}   # type then value: trial_readback's nested-ref scan reads this order
    if weight is not None:
        e["weight"] = weight
    return e


def empty(weight):
    return {"type": "minecraft:empty", "weight": weight}


def count(lo, hi=None):
    return _T.loot_fn("set_count", count=lo if hi is None else {"type": "minecraft:uniform", "min": lo, "max": hi})


def ench(**e):
    """Enchantments in the shape vanilla 26.3's own tables use (equipment/trial_chamber_ranged). The demo wrote them as
    a set_components component, a shape MCDDD cannot check and no 26.3 run here has loaded; on an enchanted book the
    same modifier writes stored_enchantments."""
    return _T.loot_fn("set_enchantments", enchantments={f"minecraft:{k}": v for k, v in e.items()})


book = ench


def potion(pid):
    return _T.loot_fn("set_potion", id=f"minecraft:{pid}")


def pool(rolls, *entries):
    return {"rolls": rolls if not isinstance(rolls, tuple) else {"type": "minecraft:uniform", "min": rolls[0], "max": rolls[1]},
            "entries": list(entries)}


def table(kind, *pools):
    return {"type": f"minecraft:{kind}", "pools": list(pools)}


def lid(path):
    return f"{NS}:{path}"


# ---------------------------------------------------------------- the tiers (DESIGN 7), adapted from %TEMP%/nether_demo/loot
ELITE = lid("sets/elite")


def _elite_set():
    """Four leather pieces in the user's build reds (the demo's 0x2B2B2B / 0xC8341E), enchanted, attuned by custom_data, one
    unique attribute_modifiers id per slot (loot-builder rules). Names are placeholders (no lore prose)."""
    pieces = (("head", "leather_helmet", 2829099, "Elite Helm", 2, {"fire_protection": 4, "respiration": 3}),
              ("chest", "leather_chestplate", 13120030, "Elite Chestguard", 5, {"fire_protection": 4, "thorns": 3}),
              ("legs", "leather_leggings", 2829099, "Elite Leggings", 4, {"fire_protection": 4, "swift_sneak": 3}),
              ("feet", "leather_boots", 13120030, "Elite Boots", 2, {"fire_protection": 4, "soul_speed": 3}))
    out = []
    for slot, it, colour, name, armor, en in pieces:
        out.append(item(f"minecraft:{it}", 1, ench(**en), _T.loot_fn("set_components", components={
            "minecraft:custom_data": {"packsmith_set": "nc_elite", "slot": slot},
            "minecraft:dyed_color": colour,
            "minecraft:custom_name": {"text": name, "italic": False, "color": "gold"},
            "minecraft:lore": [{"text": "Elite set", "italic": False, "color": "dark_red"}],
            "minecraft:attribute_modifiers": [
                {"type": "minecraft:armor", "amount": armor, "slot": slot, "operation": "add_value",
                 "id": f"{NS}:nc_elite/{slot}_armor"},
                {"type": "minecraft:armor_toughness", "amount": 1, "slot": slot, "operation": "add_value",
                 "id": f"{NS}:nc_elite/{slot}_toughness"}]})))
    return table("generic", pool(1, *out))


def loot_tables() -> dict:
    """{loot id: table} for every table this file owns (the scaffold adds the key tables)."""
    common = table("chest", pool((3, 6),
        item("minecraft:gold_nugget", 10, count(3, 9)), item("minecraft:quartz", 8, count(2, 6)),
        item("minecraft:magma_cream", 5, count(1, 3)), item("minecraft:blaze_powder", 6, count(1, 4)),
        item("minecraft:crimson_planks", 6, count(4, 12)), item("minecraft:warped_planks", 6, count(4, 12)),
        item("minecraft:crimson_stem", 3, count(2, 5)), item("minecraft:warped_stem", 3, count(2, 5)),
        item("minecraft:soul_torch", 7, count(4, 12)), item("minecraft:arrow", 7, count(6, 16)),
        item("minecraft:cooked_porkchop", 6, count(2, 5)), item("minecraft:cooked_beef", 5, count(2, 4)),
        item("minecraft:bread", 4, count(1, 3))))
    armory = table("chest", pool((3, 5),
        item("minecraft:iron_sword", 6, ench(sharpness=2, unbreaking=1)),
        item("minecraft:golden_sword", 4, ench(fire_aspect=1, unbreaking=2)),
        item("minecraft:iron_axe", 4, ench(sharpness=2, efficiency=1)),
        item("minecraft:bow", 5, ench(power=2, flame=1)),
        item("minecraft:crossbow", 3, ench(quick_charge=1, unbreaking=1)),
        item("minecraft:iron_helmet", 4, ench(fire_protection=2, unbreaking=1)),
        item("minecraft:iron_chestplate", 4, ench(fire_protection=2, protection=1)),
        item("minecraft:iron_leggings", 4, ench(fire_protection=2, unbreaking=1)),
        item("minecraft:iron_boots", 4, ench(fire_protection=2, feather_falling=1)),
        item("minecraft:golden_helmet", 3, ench(fire_protection=1, unbreaking=2)),
        item("minecraft:golden_chestplate", 3, ench(fire_protection=1, unbreaking=2)),
        item("minecraft:golden_leggings", 3, ench(fire_protection=1, unbreaking=2)),
        item("minecraft:golden_boots", 3, ench(fire_protection=1, unbreaking=2)),
        item("minecraft:shield", 3, ench(unbreaking=2)),
        item("minecraft:arrow", 6, count(8, 20)), item("minecraft:gold_ingot", 4, count(1, 3))),
        pool(1, nested(ELITE, 1), empty(8)))
    treasury = table("chest", pool((2, 4),
        item("minecraft:gold_block", 14, count(1, 4)), item("minecraft:gold_ingot", 12, count(4, 10)),
        item("minecraft:diamond", 3, count(1, 2)), item("minecraft:emerald", 5, count(2, 5)),
        item("minecraft:enchanted_golden_apple", 1), item("minecraft:golden_apple", 5, count(1, 2))),
        pool((1, 2), item("minecraft:enchanted_book", 5, book(fire_protection=3)),
             item("minecraft:enchanted_book", 4, book(looting=2)), item("minecraft:enchanted_book", 4, book(unbreaking=3)),
             item("minecraft:enchanted_book", 3, book(sharpness=4)), item("minecraft:enchanted_book", 3, book(protection=3)),
             item("minecraft:enchanted_book", 2, book(mending=1))),
        pool(1, item("minecraft:ancient_debris", 1, count(1, 2)), empty(5)),
        pool(1, item("minecraft:netherite_scrap", 1, count(1, 2)), empty(7)),
        pool(1, item("minecraft:netherite_upgrade_smithing_template", 1), empty(9)),
        pool(1, item("minecraft:rib_armor_trim_smithing_template", 1), empty(5)),
        pool(1, nested(ELITE, 1)))
    castle_key, elite_key = key_loot_id("castle_key"), key_loot_id("elite_key")
    return {
        C.LOOT["common"]: common, C.LOOT["armory"]: armory, C.LOOT["treasury"]: treasury, ELITE: _elite_set(),
        # the maze-exit chest (shell): two castle keys, from the KEY's own table so its components are the vault's (T16)
        C.KEY_LOOT: table("chest", pool(2, nested(castle_key)), pool((2, 4), item("minecraft:gold_nugget", 1, count(2, 6)))),
        lid("vaults/treasury"): table("chest", pool(1, nested(C.LOOT["treasury"])),
                                      pool((1, 2), item("minecraft:gold_block", 3, count(1, 2)), item("minecraft:diamond", 1, count(1, 2)),
                                           item("minecraft:netherite_scrap", 1))),
        lid("vaults/elite"): table("chest", pool(2, nested(ELITE)), pool(1, nested(C.LOOT["treasury"])),
                                   pool(1, item("minecraft:netherite_upgrade_smithing_template", 1), empty(2))),
        # what the trial spawners eject (one table per player, drawn by weight) and drop when ominous
        lid("spawners/guard"): table("chest", pool((1, 3),
            item("minecraft:gold_nugget", 5, count(3, 9)), item("minecraft:quartz", 4, count(2, 5)),
            item("minecraft:cooked_porkchop", 3, count(1, 3)), item("minecraft:arrow", 3, count(4, 10)),
            item("minecraft:fire_charge", 2, count(1, 2)), item("minecraft:potion", 1, potion("fire_resistance")))),
        lid("spawners/elite"): table("chest", pool(2,
            item("minecraft:gold_ingot", 4, count(2, 5)), item("minecraft:golden_apple", 2),
            item("minecraft:blaze_rod", 2, count(1, 3)), item("minecraft:potion", 2, potion("fire_resistance"))),
            pool(1, nested(C.LOOT["armory"], 1), empty(2))),
        # ominous waves drop these from above: both are projectile items, so they fall as fireballs and arrows
        lid("spawners/ominous"): table("chest", pool(1, item("minecraft:fire_charge", 3), item("minecraft:arrow", 2))),
        # mob gear (T15: gear comes from equipment tables, never entity NBT; vanilla's equipment/* shape)
        lid("equipment/piglin_crossbow"): table("equipment", pool(1, item("minecraft:crossbow", 3),
                                                                  item("minecraft:crossbow", 1, ench(quick_charge=1)))),
        lid("equipment/soul_archer"): table("equipment", pool(1, item("minecraft:bow", 2, ench(flame=1)),
                                                              item("minecraft:bow", 1))),
        lid("equipment/elite_melee"): table("equipment", pool(1, item("minecraft:iron_sword", 1, ench(sharpness=1))),
                                            pool(1, item("minecraft:golden_helmet", 1, ench(fire_protection=1)))),
        lid("equipment/elite_brute"): table("equipment", pool(1, item("minecraft:golden_helmet", 1, ench(protection=1))),
                                            pool(1, item("minecraft:golden_chestplate", 1, ench(protection=1)))),
    }


def loot_rel(lt: str) -> str:
    ns, path = lt.split(":", 1)
    return f"data/{ns}/loot_table/{path}.json"


# ---------------------------------------------------------------- mobs (DESIGN 7, T15)
EQ_CROSSBOW, EQ_ARCHER = lid("equipment/piglin_crossbow"), lid("equipment/soul_archer")
EQ_MELEE, EQ_BRUTE = lid("equipment/elite_melee"), lid("equipment/elite_brute")
# MOBS[theme][role] = [(entity id, weight, equipment loot table or None)]. Entity tags are {id} only.
MOBS = {
    "garrison": {"guard": [("minecraft:wither_skeleton", 3, None), ("minecraft:blaze", 2, None)],
                 "elite": [("minecraft:wither_skeleton", 3, EQ_MELEE), ("minecraft:blaze", 1, None)],
                 "patrol": [("minecraft:wither_skeleton", 1, None), ("minecraft:blaze", 1, None)]},
    "warband": {"guard": [("minecraft:piglin", 3, EQ_CROSSBOW), ("minecraft:piglin_brute", 1, None)],
                "elite": [("minecraft:piglin_brute", 2, EQ_BRUTE), ("minecraft:piglin", 1, EQ_CROSSBOW)],
                "patrol": [("minecraft:piglin", 2, EQ_CROSSBOW), ("minecraft:piglin_brute", 1, None)]},
    "brood": {"guard": [("minecraft:magma_cube", 3, None), ("minecraft:blaze", 1, None)],
              "elite": [("minecraft:blaze", 2, None), ("minecraft:magma_cube", 2, None)],
              "patrol": [("minecraft:magma_cube", 2, None), ("minecraft:blaze", 1, None)]},
    # soulbound's soul fire: the skeletons' bows carry flame (the rooms add soul-fire decor)
    "soulbound": {"guard": [("minecraft:skeleton", 3, EQ_ARCHER), ("minecraft:wither_skeleton", 1, None)],
                  "elite": [("minecraft:wither_skeleton", 2, EQ_MELEE), ("minecraft:skeleton", 2, EQ_ARCHER)],
                  "patrol": [("minecraft:skeleton", 2, EQ_ARCHER), ("minecraft:wither_skeleton", 1, None)]},
    # item 8, each measured on a trial spawner in r15_d8/bench_F.txt.
    # Never a breeze: its wind charges flipped puzzle levers and opened the door in 6.0 s. Pillagers in patrol only: a
    # trial spawner in block light above 8 sticks on one and stays active (a patrol's custom_spawn_rules carry it).
    "bonewalk": {"guard": [("minecraft:bogged", 3, None), ("minecraft:stray", 2, None), ("minecraft:parched", 1, None)],
                 "elite": [("minecraft:stray", 2, None), ("minecraft:bogged", 2, None)],
                 "patrol": [("minecraft:stray", 1, None), ("minecraft:bogged", 1, None), ("minecraft:parched", 1, None)]},
    "rotkin": {"guard": [("minecraft:zombie", 3, None), ("minecraft:husk", 2, None)],
               "elite": [("minecraft:husk", 2, EQ_MELEE), ("minecraft:zombie", 1, EQ_MELEE)],
               "patrol": [("minecraft:zombie", 2, None), ("minecraft:husk", 1, None)]},
    "webbed": {"guard": [("minecraft:cave_spider", 3, None), ("minecraft:spider", 1, None)],
               "elite": [("minecraft:spider", 2, None), ("minecraft:cave_spider", 2, None)],
               "patrol": [("minecraft:cave_spider", 2, None), ("minecraft:spider", 1, None)]},
    "raiders": {"guard": [("minecraft:vindicator", 3, None), ("minecraft:witch", 1, None)],
                "elite": [("minecraft:vindicator", 2, None), ("minecraft:witch", 2, None)],
                "patrol": [("minecraft:pillager", 2, None), ("minecraft:vindicator", 1, None)]},
}
assert set(MOBS) == set(C.MOB_THEMES) and all(set(r) == set(C.MOB_ROLES) for r in MOBS.values())
ANY_LIGHT = {"min_inclusive": 0, "max_inclusive": 15}   # T15 / Nether light 7 would idle a spawner at 15
MOB_TARGET = C.room_name("mob")          # the mob piece's jigsaw name; a room's mob slot targets it
TRIAL_STATE = "minecraft:trial_spawner[ominous=false,trial_spawner_state=inactive]"
SPAWNER_STATE = "minecraft:spawner"


def _potentials(theme, role, rules=None):
    out = []
    for ent, w, eq in MOBS[theme][role]:
        d = {"entity": {"id": ent}}
        if eq:
            d["equipment"] = {"loot_table": eq, "slot_drop_chances": 0.0}
        if rules:
            d["custom_spawn_rules"] = rules
        out.append({"data": d, "weight": w})
    return out


def key_loot_id(key: str) -> str:
    return f"{NS}:{SPEC_ID}/keys/{key}"          # where scaffold_trial writes a key's table


def _trial_config(theme, role, ominous):
    guard = role == "guard"
    c = {"spawn_range": 3,
         "total_mobs": (9.0 if ominous else 6.0) if guard else (12.0 if ominous else 8.0),
         "simultaneous_mobs": (3.0 if ominous else 2.0) if guard else (4.0 if ominous else 3.0),
         "total_mobs_added_per_player": 2.0, "simultaneous_mobs_added_per_player": 1.0,
         "ticks_between_spawn": 30 if ominous else 40,
         "spawn_potentials": _potentials(theme, role)}
    # guards hand out castle keys as vanilla's spawners hand out trial keys (3 in 10); elites the elite key
    key, kw = ("castle_key", 3) if guard else ("elite_key", 5 if ominous else 2)
    c["loot_tables_to_eject"] = [{"data": key_loot_id(key), "weight": kw},
                                 {"data": lid(f"spawners/{role}"), "weight": 10 - kw}]
    if ominous:
        c["items_to_drop_when_ominous"] = lid("spawners/ominous")
    return c


TRIAL_SPEC = {
    "ns": NS, "id": SPEC_ID,
    "keys": [{"id": "castle_key", "base": "minecraft:trial_key", "name": "Castle Key", "color": "gold",
              "source": "external"},                                   # the maze-exit chest (KEY_LOOT), and guard ejects
             {"id": "elite_key", "base": "minecraft:ominous_trial_key", "name": "Elite Key", "color": "red",
              "source": f"spawner:elite_{C.MOB_THEMES[0]}"}],          # every elite spawner ejects it
    "spawners": [{"id": f"{role}_{theme}", "required_player_range": 12,
                  "normal": _trial_config(theme, role, False), "ominous": _trial_config(theme, role, True)}
                 for theme in C.MOB_THEMES for role in ("guard", "elite")],
    "vaults": [{"id": "treasury", "key": "castle_key", "loot_table": lid("vaults/treasury")},
               {"id": "elite", "key": "elite_key", "ominous": True, "loot_table": lid("vaults/elite")}],
}


def trial_build():
    """(scaffold files {rel: text} without pack.mcmeta, block entities {name: {block, state, nbt}}). Refuses (SystemExit)
    on any scaffold_trial validation error, so a bad spec never reaches data/."""
    errs = scaffold_trial.validate(TRIAL_SPEC, MC, scaffold_trial.Vanilla(MC), set(loot_tables()))
    if errs:
        raise SystemExit(f"{TAG} TRIAL_SPEC refused by scaffold_trial:\n  " + "\n  ".join(errs))
    files, bes = scaffold_trial.build(TRIAL_SPEC, _T)
    files.pop("pack.mcmeta")
    return files, bes


def patrol_be(theme: str) -> dict:
    """The monster spawner of a patrol slot (T15): every entity tag is exactly {id}, custom_spawn_rules lets it run in
    any block light, gear comes from equipment tables. Delay/counts stay at the game's defaults (they are shorts, and
    structure_writer writes ints)."""
    pots = _potentials(theme, "patrol", {"block_light_limit": dict(ANY_LIGHT)})
    # the block is minecraft:spawner, its block entity type minecraft:mob_spawner (a read-back in game)
    return {"id": "minecraft:mob_spawner", "SpawnData": json.loads(json.dumps(pots[0]["data"])), "SpawnPotentials": pots}


def trial_be(role: str, theme: str, bes=None) -> dict:
    b = (bes or trial_build()[1])[f"spawner_{role}_{theme}"]
    return {"id": "minecraft:trial_spawner", **b["nbt"]}


def vault(name: str, facing: str = "north", bes=None):
    """(block state, block entity) of a scaffolded vault, for the treasury room. Vaults are per player: each player
    opens each vault once with one key."""
    b = (bes or trial_build()[1])[f"vault_{name}"]
    return (f"minecraft:vault[facing={facing},ominous={b['state']['ominous']},vault_state=inactive]",
            {"id": "minecraft:vault", **b["nbt"]})


def chest_be(tier: str) -> dict:
    """A container's block entity for a LOOT tier (contract rule 5)."""
    return {"id": "minecraft:chest", "LootTable": C.LOOT[tier]}


def key_chest_be() -> dict:
    """The maze-exit key chest the SHELL places on the east turret's F1 landing (T17 deviation; T4 counts it)."""
    return {"id": "minecraft:chest", "LootTable": C.KEY_LOOT}


def mob_slot(role: str, front: str = "north"):
    """(orientation, jigsaw nbt) for a room's mob slot at room-local (x, 0, z). The room writes PEDESTAL in that cell
    and keeps (x, 1, z) and (x, 2, z) AIR inside its cavity: the piece fills them (T2). Never in the maze or the
    plate-path room (T15)."""
    if role not in C.MOB_ROLES:
        raise ValueError(f"role {role!r} is not one of {C.MOB_ROLES}")
    return (f"up_{front}", dict(name=C.slot_name("mob"), target=MOB_TARGET, pool=C.mob_alias(role), joint="aligned",
                                final_state=C.PEDESTAL))


MOB_FOOTPRINT = ((0, 0, 0), (0, 1, 0), (0, 2, 0))   # from the slot cell: pedestal, piece y 0, piece y 1


def mob_piece(theme: str, role: str, pal, bes=None) -> dict:
    """The 1 x 2 x 1 mob piece (contract): jigsaw at y 0 facing down (final_state PEDESTAL_TOP), spawner at y 1."""
    B = np.full((1, 2, 1), AIR, np.uint16)
    B[0, 0, 0] = state_id(pal, C.PEDESTAL_TOP)
    if role == "patrol":
        B[0, 1, 0], be = state_id(pal, SPAWNER_STATE), patrol_be(theme)
    else:
        B[0, 1, 0], be = state_id(pal, TRIAL_STATE), trial_be(role, theme, bes)
    jig = {(0, 0, 0): ("down_north", dict(name=MOB_TARGET, target="minecraft:empty", pool="minecraft:empty",
                                          joint="aligned", final_state=C.PEDESTAL_TOP))}
    return {"name": f"mobs/{theme}/{role}", "B": B, "be": {(0, 1, 0): be}, "jig": jig}


def state_id(pal, state: str) -> int:
    """A palette index for a full state string 'ns:block[a=b,...]'."""
    name, props = (state.split("[", 1) + [""])[:2]
    return pal.state(name, **dict(kv.split("=", 1) for kv in props.rstrip("]").split(",") if kv))


POOL_ALIASES = [{"type": "minecraft:random_group", "groups": [
    {"weight": C.MOB_THEME_WEIGHT[theme],
     "data": [{"type": "minecraft:direct", "alias": C.mob_alias(role), "target": f"{NS}:mobs/{theme}/{role}"}
              for role in C.MOB_ROLES]} for theme in C.MOB_THEMES]}]
SPAWN_OVERRIDES = {"monster": {"bounding_box": "piece", "spawns": []}}   # T15: no natural spawns dilute the theme


def _pool(locs):
    return {"fallback": "minecraft:empty", "elements": [
        {"weight": 1, "element": {"element_type": "minecraft:single_pool_element", "location": f"{NS}:{loc}",
                                  "projection": "rigid", "processors": "minecraft:empty"}} for loc in locs]}


def mob_files(tgt=None, bes=None) -> dict:
    """{rel: bytes}: the mob templates (theme x role), their pools, and the 3 alias pools. An alias pool holds the first theme, so a
    placement without the structure's aliases (a bare /place jigsaw) still gets a valid mob ."""
    tgt = tgt or _T
    bes = bes or trial_build()[1]
    out = {}
    for theme in C.MOB_THEMES:
        for role in C.MOB_ROLES:
            pal = SW.Palette()
            p = mob_piece(theme, role, pal, bes)
            data, _ = SW.pack_template(p["B"], pal, (0, 0), lambda x, y, z, j=p["jig"]: j.get((x, y, z)), p["be"], 2,
                                       tgt.data_version, keys=tgt.palette_keys)
            out[f"data/{NS}/structure/{p['name']}.nbt"] = data
            out[f"data/{NS}/worldgen/template_pool/{p['name']}.json"] = _json(_pool([p["name"]]))
    for role in C.MOB_ROLES:
        out[f"data/{NS}/worldgen/template_pool/mobs/{role}.json"] = _json(_pool([f"mobs/{C.MOB_THEMES[0]}/{role}"]))
    return out


def _json(v) -> bytes:
    return (json.dumps(v, indent=2) + "\n").encode("utf-8")


def data_files() -> dict:
    """{rel under the example: bytes} for everything data/ holds: this file's loot tables and the scaffold's output
    (trial_spawner configs, key tables, place/give functions)."""
    out = {loot_rel(k): _json(v) for k, v in loot_tables().items()}
    files, _ = trial_build()
    for rel, text in files.items():
        if rel in out:
            raise SystemExit(f"{TAG} {rel} is written twice (loot_tables and the scaffold)")
        out[rel] = text.encode("utf-8")
    return out


# ---------------------------------------------------------------- offline gates
def _walk(v, path=""):
    if isinstance(v, dict):
        yield path, v
        for k, x in v.items():
            yield from _walk(x, f"{path}.{k}")
    elif isinstance(v, list):
        for i, x in enumerate(v):
            yield from _walk(x, f"{path}[{i}]")


def loot_shape_errors(rel: str, t: dict) -> list:
    """26.2 shapes in a 26.3 table (loot-builder rule): 'functions'/'function'/'conditions' anywhere."""
    errs = []
    for path, d in _walk(t):
        for old in ("functions", "function", "conditions"):
            if old in d:
                errs.append(f"{rel}{path}: '{old}' is the 26.2 shape")
        for m in ([d[FN]] if isinstance(d.get(FN), dict) else d.get(FN) or []) if FN in d else []:
            if not isinstance(m, dict) or "type" not in m:
                errs.append(f"{rel}{path}.{FN}: a modifier without 'type'")
    return errs


def loot_refs(v, where) -> list:
    """(where, loot id) for every loot reference inside a JSON/NBT value, at any depth."""
    out = []
    for path, d in _walk(v):
        if d.get("type") == "minecraft:loot_table" and isinstance(d.get("value"), str):
            out.append((f"{where}{path}", d["value"]))
        for k in ("LootTable", "loot_table", "items_to_drop_when_ominous"):
            if isinstance(d.get(k), str):
                out.append((f"{where}{path}.{k}", d[k]))
        if isinstance(d.get("loot_tables_to_eject"), list):
            out += [(f"{where}{path}.loot_tables_to_eject", e.get("data")) for e in d["loot_tables_to_eject"] if isinstance(e, dict)]
    return out


def patrol_errors(be: dict, have_loot: set) -> list:
    """T15 on one patrol spawner block entity."""
    errs = []
    datas = [("SpawnData", be.get("SpawnData"))] + [(f"SpawnPotentials[{i}].data", p.get("data") if isinstance(p, dict) else None)
                                                    for i, p in enumerate(be.get("SpawnPotentials") or [])]
    if not be.get("SpawnPotentials"):
        errs.append("SpawnPotentials is empty")
    for where, d in datas:
        if not isinstance(d, dict):
            errs.append(f"{where}: not a compound")
            continue
        for extra in set(d) - scaffold_trial.FIELDS[MC]["spawn_data"]:
            errs.append(f"{where}: '{extra}' is not a spawn data field (dropped silently)")
        ent = d.get("entity") if isinstance(d.get("entity"), dict) else {}
        if set(ent) != {"id"}:
            errs.append(f"{where}.entity: keys {sorted(ent)}; must be exactly ['id'] (any other key skips finalizeSpawn)")
        rules = d.get("custom_spawn_rules") or {}
        if rules.get("block_light_limit") != ANY_LIGHT:
            errs.append(f"{where}.custom_spawn_rules.block_light_limit {rules.get('block_light_limit')!r}; want {ANY_LIGHT}")
        eq = (d.get("equipment") or {}).get("loot_table")
        if eq is not None and eq not in have_loot:
            errs.append(f"{where}.equipment.loot_table {eq} does not exist")
    return errs


def offline_checks(stage: Path, mfiles: dict, bes: dict) -> list:
    """[(id, what, ok, detail)]: what can be proven here without the shared server (trial_readback's R0/R5 run offline
    on the staged folder, plus this area's own rules). The in-game parts are trial_readback/proc_readback's."""
    sys.path.insert(0, str(SCRIPTS))
    import trial_readback as TR
    res = []
    van = scaffold_trial.Vanilla(MC)
    staged = {p.relative_to(stage).as_posix(): p for p in stage.rglob("*") if p.is_file()}
    have = van.loot | TR.loot_ids(staged)
    tables = {rel: json.loads(p.read_text(encoding="utf-8")) for rel, p in staged.items()
              if rel.startswith("data/") and "/loot_table/" in rel}
    shape = [e for rel, t in tables.items() for e in loot_shape_errors(rel, t)]
    res.append(("L1", f"{len(tables)} loot tables are 26.3 'modifier' shape", not shape, "; ".join(shape)[:300]))
    for tier, lt in list(C.LOOT.items()) + [("key", C.KEY_LOOT)]:
        res.append(("L2", f"contract table {tier} = {lt} exists", lt in have, ""))
    regs = sorted(stage.glob("data/*/trial_spawner/**/*.json"))
    bad = [e for f in regs for e in scaffold_trial.validate_registry_file(f, MC)]
    res.append(("R0", f"{len(regs)} trial_spawner configs pass the closed field lists (trial_readback R0)", bool(regs) and not bad,
                "; ".join(bad)[:300]))
    places = {f.stem.replace("place_", "", 1) for f in stage.glob("data/*/function/*/place_*.mcfunction")}
    res.append(("R0", f"{len(places)} place functions == {len(bes)} block entities", places == set(bes), ""))
    refs = TR.referenced_loot(stage, bes)
    # every reference at every depth, in tables, configs and the mob pieces' block entities (trial_readback's R5 reads
    # nested references with a text pattern; this walks the JSON as well)
    for rel, t in tables.items():
        refs += loot_refs(t, rel)
    for f in regs:
        refs += loot_refs(json.loads(f.read_text(encoding="utf-8")), f.name)
    piece_bes = {}
    for theme in C.MOB_THEMES:
        for role in C.MOB_ROLES:
            p = mob_piece(theme, role, SW.Palette(), bes)
            piece_bes[(theme, role)] = p["be"][(0, 1, 0)]
            refs += loot_refs(p["be"][(0, 1, 0)], f"mobs/{theme}/{role}")
    for name, be in (("key chest", key_chest_be()), *((f"{t} chest", chest_be(t)) for t in C.LOOT)):
        refs += loot_refs(be, name)
    missing = sorted({f"{w}: {i}" for w, i in refs if i not in have})
    res.append(("R5", f"{len(refs)} loot references resolve (vanilla {MC} or the staged pack)", not missing, "; ".join(missing)[:400]))
    # keys (offline R3): the key chest yields the key from the key's own table, whose components ARE the vault's key_item
    kt = tables.get(loot_rel(key_loot_id("castle_key")), {})
    kcomp = next((m.get("components") for _, d in _walk(kt) for m in [d.get(FN)] if isinstance(m, dict)), None)
    vcomp = bes["vault_treasury"]["nbt"]["config"]["key_item"]["components"]
    kchest = [i for _, i in loot_refs(tables.get(loot_rel(C.KEY_LOOT), {}), "")]
    res.append(("K1", "KEY_LOOT draws the castle key from its own table", key_loot_id("castle_key") in kchest, str(kchest)))
    res.append(("K1", "castle key's loot components == treasury vault key_item", kcomp == vcomp, f"{kcomp} vs {vcomp}"[:200]))
    ejects = {s["id"]: {e["data"] for st in ("normal", "ominous") for e in s[st]["loot_tables_to_eject"]} for s in TRIAL_SPEC["spawners"]}
    no_key = [s for s, e in ejects.items() if s.startswith("elite_") and key_loot_id("elite_key") not in e]
    res.append(("K2", "every elite spawner ejects the elite key", not no_key, str(no_key)))
    # T15
    pe = [f"{t}: {e}" for (t, r), be in piece_bes.items() if r == "patrol" for e in patrol_errors(be, have)]
    res.append(("M1", "patrol spawners: entity {id} only, block_light 0-15, gear tables exist (T15)", not pe, "; ".join(pe)[:300]))
    cfg_ent = [f"{f.name}: {sorted(p['data']['entity'])}" for f in regs for p in json.loads(f.read_text(encoding="utf-8"))["spawn_potentials"]
               if set(p["data"]["entity"]) != {"id"}]
    res.append(("M1", "trial spawner potentials: entity {id} only", not cfg_ent, "; ".join(cfg_ent)[:300]))
    crossbow = [(t, r) for t in C.MOB_THEMES for r in C.MOB_ROLES for ent, _, eq in MOBS[t][r]
                if ent == "minecraft:piglin" and eq != EQ_CROSSBOW]
    res.append(("M1", "every piglin carries the crossbow equipment table (T15)", not crossbow, str(crossbow)))
    # pieces and pools (contract)
    pb = []
    for theme in C.MOB_THEMES:
        for role in C.MOB_ROLES:
            pal = SW.Palette()
            p = mob_piece(theme, role, pal, bes)
            o, j = p["jig"].get((0, 0, 0), (None, {}))
            if p["B"].shape != (1, 2, 1) or o != "down_north" or j.get("final_state") != C.PEDESTAL_TOP or j.get("name") != MOB_TARGET:
                pb.append(f"{p['name']}: jigsaw {o} {j}")
            if pal.name(int(p["B"][0, 1, 0])) not in ("minecraft:spawner", "minecraft:trial_spawner") or set(p["be"]) != {(0, 1, 0)}:
                pb.append(f"{p['name']}: no spawner with its block entity at y 1")
            for rel in (f"data/{NS}/structure/{p['name']}.nbt", f"data/{NS}/worldgen/template_pool/{p['name']}.json"):
                if rel not in staged:
                    pb.append(f"missing {rel}")
    res.append(("P1", f"{len(C.MOB_THEMES) * len(C.MOB_ROLES)} mob pieces: 1x2x1, jigsaw y0 down -> PEDESTAL_TOP, spawner + BE at y1, template + pool staged", not pb,
                "; ".join(pb)[:300]))
    groups = POOL_ALIASES[0]["groups"]
    targets = [d["target"] for g in groups for d in g["data"]]
    al = [t for t in targets if f"data/{t.split(':')[0]}/worldgen/template_pool/{t.split(':')[1]}.json" not in staged]
    al += [f"group {i} maps {sorted(d['alias'] for d in g['data'])}" for i, g in enumerate(groups)
           if sorted(d["alias"] for d in g["data"]) != sorted(C.mob_alias(r) for r in C.MOB_ROLES)]
    al += [] if len(groups) == len(C.MOB_THEMES) else [f"{len(groups)} groups for {len(C.MOB_THEMES)} themes"]
    al += [f"alias pool {C.mob_alias(r)} not staged" for r in C.MOB_ROLES
           if f"data/{NS}/worldgen/template_pool/mobs/{r}.json" not in staged]
    res.append(("P2", "pool_aliases: one random_group, one group per theme, every role aliased to a staged pool", not al,
                "; ".join(al)[:300]))
    return res


def stage(out: Path, tgt=None) -> tuple[Path, list]:
    """Write the gated set into a staging folder outside git and run offline_checks. Returns (folder, results)."""
    import mazes
    tgt = tgt or _T
    files, bes = trial_build()
    d = data_files()
    m = mob_files(tgt, bes)
    z = mazes.files(tgt)
    out = staging_dir(out, "nether_castle_assets")
    allf = {**{k: v for k, v in d.items()}, **m, **z,
            "pack.mcmeta": _json({"pack": {"description": f"{NS} castle assets",
                                           "min_format": tgt.pack_format, "max_format": tgt.pack_format}}),
            "block_entities.json": _json(bes), "trial_packs.json": b"[]\n"}
    for rel, data in allf.items():
        f = out / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    record(out, "nether_castle_assets", list(allf))
    return out, offline_checks(out, m, bes)


def write_data() -> tuple[list, list]:
    """Regenerate data/ in place. Returns (written, stale): stale = files under data/ this generator no longer makes
    (reported, never deleted: data/ may hold another builder's adopted files)."""
    files = data_files()
    written = []
    for rel, data in sorted(files.items()):
        f = HERE / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        if not f.exists() or f.read_bytes() != data:
            f.write_bytes(data)
            written.append(rel)
    stale = sorted(p.relative_to(HERE).as_posix() for p in DATA.rglob("*") if p.is_file()
                   and p.relative_to(HERE).as_posix() not in files)
    return written, stale


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["write"]:
        written, stale = write_data()
        print(f"{TAG} data/: {len(data_files())} files, {len(written)} rewritten; stale: {stale or 'none'}")
        return 0
    if argv[:1] == ["stage"] and len(argv) == 2:
        out, res = stage(Path(argv[1]))
        for cid, what, ok, detail in res:
            print(f"{cid:<3} {'PASS' if ok else 'FAIL'} {what}" + (f"  [{detail}]" if detail and not ok else ""))
        print(f"{TAG} staged {out}: {sum(r[2] for r in res)}/{len(res)} offline checks passed")
        return 0 if all(r[2] for r in res) else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
