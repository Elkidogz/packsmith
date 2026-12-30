"""Every mob a pack's structures can hold, and where each one comes from. Read-only.

    python -I -X utf8 mob_census.py PACK.zip|PACK_DIR [--expect MOBS.json] [--json OUT.json]

Sources read (counted by mob id, with the files that produce it):
  spawn_override   worldgen/structure/*.json spawn_overrides (what spawns naturally inside the structure's box)
  biome            the pack's own worldgen/biome/*.json spawners (a pack that owns a biome)
  trial_config     trial_spawner/*.json spawn_potentials (the 26.3 registry)
  spawner_nbt      trial_spawner and mob spawner block entities in .nbt templates (inline configs, SpawnData,
                   SpawnPotentials; a config named by id is followed into the registry, a vanilla one is listed as
                   unresolved)
  baked_nbt        entities saved in .nbt templates (passengers included)
  summon           summon commands in .mcfunction files (a macro summon whose id is $(...) is listed as unresolved)

Why: a premise check that listed a structure's mobs by hand missed two (a spider and a shulker). A loot,
difficulty or despawn rule that "covers every mob" needs the list from the pack, not from memory.

--expect FILE: a JSON list of mob ids the pack is meant to hold. FAIL on a mob the census finds that is not listed, and
on a listed mob nothing produces. Exit 0 pass (or no --expect), 1 FAIL, 2 unreadable input.
"""
from __future__ import annotations

import argparse
import collections
import io
import json
import os
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))
import mcjig_nbt  # noqa: E402

# the registry is one folder, or worldgen/<one folder>; a lazy split read
# worldgen/structure as "worldgen", so spawn_overrides and biomes were never read. Dots in a file name are allowed.
RES = re.compile(r"^data/([^/]+)/(worldgen/[^/]+|[^/]+)/(.+)\.(json|nbt|mcfunction)$")
# a command, not a word in a tellraw: at the start of the line (a macro line's "$" stripped) or after "run"
SUMMON = re.compile(r"(?:^|\brun\s+)summon\s+(\S+)", re.I)
MOB_ID = re.compile(r"^(?:[a-z0-9_.-]+:)?[a-z0-9_./-]+$")
# inline NBT on a command line: summon passengers, and a setblock/fill of a spawner's SpawnData entity
INLINE = re.compile(r"""(?:Passengers:\s*\[\s*\{\s*|entity:\s*\{\s*)id:\s*["']?([a-z0-9_.:/-]+)""", re.I)
# entities that are not mobs: listed apart, never counted as what a structure "holds"
NOT_MOBS = {"minecraft:" + s for s in (
    "marker", "armor_stand", "item_frame", "glow_item_frame", "painting", "item_display", "block_display",
    "text_display", "interaction", "area_effect_cloud", "lightning_bolt", "wind_charge", "breeze_wind_charge",
    "item", "experience_orb", "falling_block", "tnt", "arrow", "spectral_arrow", "trident", "fireball",
    "small_fireball", "dragon_fireball", "wither_skull", "snowball", "egg", "ender_pearl", "potion",
    "experience_bottle", "firework_rocket", "leash_knot", "evoker_fangs", "eye_of_ender", "shulker_bullet",
    "llama_spit", "end_crystal", "fishing_bobber", "ominous_item_spawner", "minecart", "chest_minecart",
    "furnace_minecart", "hopper_minecart", "tnt_minecart", "spawner_minecart", "command_block_minecart")}
MOB_KEYS = ("SpawnData", "spawn_data", "SpawnPotentials", "spawn_potentials", "normal_config", "ominous_config")


def _id(v) -> str:
    s = str(v or "").strip()
    return s if ":" in s or not s else "minecraft:" + s


class Source:
    def __init__(self, path: str):
        self.path = Path(path)
        self.zip = zipfile.ZipFile(self.path) if self.path.is_file() else None
        if self.zip is None and not self.path.is_dir():
            raise ValueError(f"not a zip or folder: {path}")

    def names(self) -> list[str]:
        if self.zip:
            return [n for n in self.zip.namelist() if not n.endswith("/")]
        return sorted(str(p.relative_to(self.path)).replace(os.sep, "/") for p in self.path.rglob("*") if p.is_file())

    def read(self, n: str) -> bytes:
        return self.zip.read(n) if self.zip else (self.path / n).read_bytes()


def entity_ids(o, out: list):
    """Every entity id under a spawner-shaped value: {"entity": {"id": ...}} wherever it sits, passengers too."""
    if isinstance(o, dict):
        ent = o.get("entity")
        if isinstance(ent, dict) and ent.get("id"):
            out.append(_id(ent["id"]))
            for p in ent.get("Passengers") or ent.get("passengers") or []:
                if isinstance(p, dict) and p.get("id"):
                    out.append(_id(p["id"]))
        for v in o.values():
            entity_ids(v, out)
    elif isinstance(o, list):
        for v in o:
            entity_ids(v, out)


def baked(ent: dict, out: list):
    if isinstance(ent, dict) and ent.get("id"):
        out.append(_id(ent["id"]))
        for p in ent.get("Passengers") or []:
            baked(p, out)


def census(src: Source) -> tuple[dict, list]:
    found = collections.defaultdict(lambda: collections.defaultdict(set))   # mob -> source -> {files}
    notes = []
    names = src.names()
    trial_reg = {}
    for n in names:
        m = RES.match(n)
        if m and m.group(2) == "trial_spawner" and m.group(4) == "json":
            trial_reg[f"{m.group(1)}:{m.group(3)}"] = n

    def add(mobs, kind, n):
        for mob in mobs:
            found[mob][kind].add(n)

    def follow(cfg, n):
        """A trial config is inline (a dict) or named by id."""
        if isinstance(cfg, str):
            rid = _id(cfg)
            if rid in trial_reg:
                ids = []
                entity_ids(json.loads(src.read(trial_reg[rid]).decode("utf-8-sig")), ids)
                add(ids, "spawner_nbt", f"{n} -> {trial_reg[rid]}")
            else:
                notes.append(f"unresolved trial config {rid} named in {n} (not in this pack: a vanilla or another pack's)")
        elif isinstance(cfg, dict):
            ids = []
            entity_ids(cfg, ids)
            add(ids, "spawner_nbt", n)

    for n in names:
        m = RES.match(n)
        if not m:
            continue
        reg, ext = m.group(2), m.group(4)
        try:
            if ext == "json" and reg == "worldgen/structure":
                j = json.loads(src.read(n).decode("utf-8-sig"))
                for cat, ov in (j.get("spawn_overrides") or {}).items():
                    add([_id(s.get("type")) for s in (ov or {}).get("spawns") or [] if isinstance(s, dict)],
                        "spawn_override", f"{n} [{cat}]")
            elif ext == "json" and reg == "worldgen/biome":
                j = json.loads(src.read(n).decode("utf-8-sig"))
                for cat, lst in (j.get("spawners") or {}).items():
                    add([_id(s.get("type")) for s in lst or [] if isinstance(s, dict)], "biome", f"{n} [{cat}]")
            elif ext == "json" and reg == "trial_spawner":
                ids = []
                entity_ids(json.loads(src.read(n).decode("utf-8-sig")), ids)
                add(ids, "trial_config", n)
            elif ext == "nbt":
                root, _, _ = mcjig_nbt.load(src.read(n))
                ids = []
                for e in root.get("entities") or []:
                    baked((e or {}).get("nbt"), ids)
                add(ids, "baked_nbt", n)
                for b in root.get("blocks") or []:
                    be = b.get("nbt") if isinstance(b, dict) else None
                    if not isinstance(be, dict) or not any(k in be for k in MOB_KEYS):
                        continue
                    for k in ("normal_config", "ominous_config"):
                        if k in be:
                            follow(be[k], n)
                    rest = {k: v for k, v in be.items() if k not in ("normal_config", "ominous_config")}
                    ids = []
                    entity_ids(rest, ids)
                    add(ids, "spawner_nbt", n)
            elif ext == "mcfunction":
                for ln_no, line in enumerate(src.read(n).decode("utf-8", "replace").splitlines(), 1):
                    s = line.strip().lstrip("$")
                    if s.startswith("#"):
                        continue
                    for tok in SUMMON.findall(s):
                        mob = tok.split("{", 1)[0]
                        if "$(" in mob:      # whole or partial macro id: minecraft:$(mob), fx:boss_$(n)
                            notes.append(f"macro summon {mob} at {n}:{ln_no} (id decided at run time)")
                        elif MOB_ID.match(mob):
                            add([_id(mob)], "summon", f"{n}:{ln_no}")
                    if ("summon" in s or "spawner" in s) and "{" in s:
                        for mob in INLINE.findall(s.split("{", 1)[1]):
                            if "$(" not in mob:
                                add([_id(mob)], "command_nbt", f"{n}:{ln_no}")
        except Exception as e:   # one unreadable file must not hide the rest: it is reported and fails the run
            notes.append(f"UNREAD {n}: {type(e).__name__}: {e}")
    return found, notes


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pack")
    ap.add_argument("--expect", type=Path, help="JSON list of mob ids the pack should hold")
    ap.add_argument("--json", type=Path, help="write the census here")
    a = ap.parse_args(argv)
    try:
        src = Source(a.pack)
        found, notes = census(src)
    except (ValueError, zipfile.BadZipFile, OSError) as e:
        print(f"ERROR: {e}")
        return 2
    scanned = collections.Counter()
    for n in src.names():
        m = RES.match(n)
        if m and (m.group(4) in ("nbt", "mcfunction") or m.group(2) in ("worldgen/structure", "worldgen/biome", "trial_spawner")):
            scanned[m.group(4) if m.group(4) != "json" else m.group(2)] += 1
    mobs = sorted(k for k in found if k not in NOT_MOBS)
    print(f"mob census of {Path(a.pack).name}: {len(mobs)} mob type(s), {len(found) - len(mobs)} other entity type(s); "
          "read " + (", ".join(f"{v} {k}" for k, v in sorted(scanned.items())) or "NOTHING (no structure, biome, "
                     "trial config, template or function in this pack)"))
    for mob in mobs + ["--"] + sorted(k for k in found if k in NOT_MOBS):
        if mob == "--":
            if len(found) > len(mobs):
                print("  not mobs (markers, displays, projectiles, effects):")
            continue
        srcs = found[mob]
        parts = []
        for kind in sorted(srcs):
            files = sorted(srcs[kind])
            parts.append(f"{kind} x{len(files)} (e.g. {files[0]})")
        print(f"  {mob:36} " + "; ".join(parts))
    for n in notes:
        print("  note: " + n)
    if a.json:
        a.json.write_text(json.dumps({m: {k: sorted(v) for k, v in s.items()} for m, s in sorted(found.items())},
                                     indent=2) + "\n", encoding="utf-8")
    unread = [n for n in notes if n.startswith("UNREAD")]
    rc = 2 if unread else 0
    if not scanned:      # a zip wrapped in a folder reads nothing; that is not a pass
        print("ERROR: no structure, biome, trial config, template or function was read (is the zip wrapped in a folder?)")
        return 2
    if a.expect:
        exp = {_id(x) for x in json.loads(a.expect.read_text(encoding="utf-8"))}
        extra, absent = sorted(set(mobs) - exp), sorted(exp - set(found))
        for m in extra:
            print(f"FAIL unexpected: {m} ({', '.join(sorted(found[m]))}) is not in {a.expect.name}")
        for m in absent:
            print(f"FAIL absent: {m} is listed in {a.expect.name} but nothing in the pack produces it")
        if extra or absent:
            rc = max(rc, 1)
        else:
            unres = [n for n in notes if n.startswith(("macro summon", "unresolved"))]
            print(f"PASS: the census matches {a.expect.name} ({len(exp)} mobs)"
                  + (f", with {len(unres)} unresolved source(s) above that it cannot see into" if unres else ""))
    return rc


if __name__ == "__main__":
    sys.exit(main())
