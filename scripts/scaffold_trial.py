"""Scaffold trial spawners, vaults and their keys from a JSON spec.

Writes into a STAGING datapack (outside any git tree; see _staging.py):
  data/<ns>/trial_spawner/<id>/<spawner>/{normal,ominous}.json    registry configs
  data/<ns>/function/<id>/place_spawner_<spawner>.mcfunction       ONE-line setblock naming the configs by id
  data/<ns>/function/<id>/place_vault_<vault>.mcfunction           ONE-line setblock with the vault config
  data/<ns>/loot_table/<id>/keys/<key>.json                        the key, from the SAME components as the vault
  data/<ns>/function/<id>/give_key_<key>.mcfunction                the key as a give
  block_entities.json                                              the same compounds for vendor/structure_writer `be`

Why each rule exists (both reproduced on a 26.3 server or read from the jar):
  - The game DROPS a misspelled or misplaced field while `setblock` reports success, sometimes with no log line,
    and the 26.3 load test passes it. So every field is checked against a CLOSED list for its layer (the 26.3 mcdoc
    structs TrialSpawnerConfig, block::spawner::TrialSpawner and block::vault::Config).
  - A spawn_potentials entity with any key besides `id` skips finalizeSpawn, so the mob loses its default gear
   . Gear goes in data.equipment.loot_table, as vanilla does. Vanilla itself uses only IsBaby and Size.
  - The vault reads its config leniently: a bad value silently becomes TRIAL_KEY / TRIAL_CHAMBERS_REWARD, and
    activation_range > deactivation_range drops the whole config. So key_item and loot_table are always written,
    and the ranges are checked.
  - The vault matches its key with isSameItemSameComponents. So ONE components dict makes the vault's key_item,
    the key's loot entry and its give (item_name, never custom_name).
  - Omitting loot_tables_to_eject / items_to_drop_when_ominous makes the spawner use vanilla's. Both are required.
  - Every reference (loot tables, configs, keys) must resolve in vanilla 26.3, in a --pack folder, or in this output.
  - A vault must not give its own key, and every key must have a source outside the vaults it opens.
The in-game proof is trial_readback.py: it runs every generated setblock on a 26.3 server and reads the block back.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _staging import inside, record, staging_dir  # noqa: E402
from _versions import target  # noqa: E402
from scaffold_boss import CHAT_COLORS  # noqa: E402

TAG = "[scaffold_trial]"
import _config  # noqa: E402
ID = re.compile(r"^[a-z0-9_]+$")
RES = re.compile(r"^[a-z0-9_.-]+:[a-z0-9_./-]+$")

# Closed field lists per version, from the 26.3 mcdoc structs, which match the
# 26.3 jar's VaultConfig and TrialSpawner codecs.
FIELDS = {
    "26.3": {
        "config": {"spawn_range", "total_mobs", "total_mobs_added_per_player", "simultaneous_mobs",
                   "simultaneous_mobs_added_per_player", "ticks_between_spawn", "spawn_potentials",
                   "loot_tables_to_eject", "items_to_drop_when_ominous"},
        "spawn_data": {"entity", "equipment", "custom_spawn_rules"},
        "weighted": {"data", "weight"},              # a spawn_potentials or loot_tables_to_eject entry
        # Any entity key besides id skips finalizeSpawn, so the mob loses its default gear. Vanilla 26.3 uses
        # exactly these pairs (its trial_spawner configs, read), where no default gear is lost.
        "entity_extra": {("minecraft:zombie", "IsBaby"), ("minecraft:slime", "Size")},
        "equipment": {"loot_table", "slot_drop_chances"},
        "custom_spawn_rules": {"block_light_limit", "sky_light_limit"},
        "spawner_be": {"required_player_range", "target_cooldown_length"},   # + normal_config/ominous_config (ours)
        "vault": {"key_item", "loot_table", "override_loot_table_to_display", "activation_range",
                  "deactivation_range"},
    },
}
FIELDS["26.4"] = FIELDS["26.3"]     # read back field by field on a 26.4 server


# Value ranges from the 26.3 mcdoc (valueRange); outside them the game refuses the WHOLE datapack set and the server
# will not start (spawn_range 200 -> "Failed to load datapacks, can't proceed with server load").
RANGES = {"spawn_range": (1, 128), "required_player_range": (1, 128)}


def snbt(v) -> str:
    """JSON-ish value -> SNBT. Strings JSON-quoted; keys bare when safe; floats as doubles; bools as true/false."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return repr(v) + "d"
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ",".join(snbt(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ",".join((k if re.fullmatch(r"[A-Za-z0-9_.+-]+", k) else json.dumps(k)) + ":" + snbt(x)
                              for k, x in v.items()) + "}"
    raise TypeError(f"cannot write {type(v).__name__} as SNBT")


class Vanilla:
    """What vanilla 26.3 has: entity types, items, loot tables (the vanilla_reports setting)."""

    def __init__(self, mc: str):
        root = _config.require("vanilla_reports", mc)
        reg = root / "reports" / "registries.json"
        if not reg.exists():
            raise SystemExit(f"{TAG} ERROR: no vanilla data for {mc} at {root} (make the server's data reports for {mc}: see the README)")
        r = json.loads(reg.read_text(encoding="utf-8"))
        self.entities = set(r["minecraft:entity_type"]["entries"])
        self.items = set(r["minecraft:item"]["entries"])
        self.loot = {"minecraft:" + p.relative_to(root / "data/minecraft/loot_table").with_suffix("").as_posix()
                     for p in (root / "data/minecraft/loot_table").rglob("*.json")}


def pack_loot(dirs) -> set:
    out = set()
    for d in dirs:
        for p in Path(d).glob("data/*/loot_table/**/*.json"):
            ns = p.relative_to(d).parts[1]
            out.add(f"{ns}:" + p.relative_to(Path(d) / "data" / ns / "loot_table").with_suffix("").as_posix())
    return out


def key_components(k: dict) -> dict:
    """The ONE components dict for a key: vault key_item, loot entry and give all use it."""
    c = {"minecraft:item_name": {"text": k["name"], "color": k.get("color", "aqua")},
         "minecraft:custom_data": {"packsmith_key": k["id"]}}
    if k.get("lore"):
        c["minecraft:lore"] = [{"text": t, "color": "gray", "italic": False} for t in k["lore"]]
    return c


def validate(spec: dict, mc: str, vanilla: Vanilla, packs: set) -> list:
    """Every problem with the spec (empty = OK). Closed lists at EVERY layer."""
    errs = []
    if mc not in FIELDS:
        return [f"no closed field table for {mc} (known: {sorted(FIELDS)}); add one from that version's data"]
    if not isinstance(spec, dict):
        return ["the spec must be a JSON object"]
    F = FIELDS[mc]

    def walk(v, path):
        if isinstance(v, str) and ("\n" in v or "\r" in v):
            errs.append(f"{path}: newlines are not allowed")
        elif isinstance(v, dict):
            for k, x in v.items():
                walk(x, f"{path}.{k}")
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(x, f"{path}[{i}]")
    walk(spec, "spec")
    for f in ("ns", "id"):
        if not ID.match(str(spec.get(f, ""))):
            errs.append(f"{f} must be [a-z0-9_]+")
    if spec.get("ns") == "minecraft":
        errs.append("ns 'minecraft' would overwrite vanilla's own files; use the pack's namespace")
    ns, sid = spec.get("ns", "x"), spec.get("id", "x")
    lists = {}
    for kind in ("keys", "spawners", "vaults"):
        items = spec.get(kind, [])
        if not isinstance(items, list) or not all(isinstance(x, dict) for x in items):
            errs.append(f"{kind} must be a list of objects")
            items = [x for x in items if isinstance(x, dict)] if isinstance(items, list) else []
        ids = [x.get("id") for x in items]
        for d in sorted({i for i in ids if ids.count(i) > 1}, key=str):
            errs.append(f"{kind}: id {d!r} is used more than once (the later one would silently replace the first)")
        lists[kind] = items
    keys = {k.get("id"): k for k in lists["keys"]}
    own_loot = {f"{ns}:{sid}/keys/{k}" for k in keys} | {f"{ns}:{sid}/vaults/{v.get('id')}"
                                                          for v in lists["vaults"] if v.get("gives_keys")}
    known_loot = vanilla.loot | packs | own_loot

    def loot_ref(ref, where):
        if not isinstance(ref, str) or not RES.match(ref):
            errs.append(f"{where}: {ref!r} is not a resource id")
        elif ref not in known_loot:
            errs.append(f"{where}: loot table {ref} does not exist in vanilla {mc}, a --pack folder, or this output")

    def number(v, where, lo=None, hi=None, integer=False):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or (integer and not isinstance(v, int)):
            errs.append(f"{where} must be {'an integer' if integer else 'a number'}")
        elif hi is not None and (v < lo or v > hi):
            errs.append(f"{where} must be {lo}..{hi} (the game refuses the WHOLE datapack outside it)")
        elif lo is not None and v < lo:
            errs.append(f"{where} must be at least {lo}")

    def light(v, where):
        if isinstance(v, dict):
            for extra in set(v) - {"min_inclusive", "max_inclusive"}:
                errs.append(f"{where}: '{extra}' is not a light range field")
            for k in ("min_inclusive", "max_inclusive"):
                number(v.get(k), f"{where}.{k}", 0, 15, integer=True)
        else:
            number(v, where, 0, 15, integer=True)

    for kid, k in keys.items():
        if not ID.match(str(kid)):
            errs.append(f"keys: id {kid!r} must be [a-z0-9_]+")
        for extra in set(k) - {"id", "base", "name", "color", "lore", "source"}:
            errs.append(f"keys.{kid}: '{extra}' is not a key field")
        base = k.get("base", "minecraft:trial_key")
        if base not in vanilla.items:
            errs.append(f"keys.{kid}: base item {base} does not exist in {mc}")
        if not k.get("name"):
            errs.append(f"keys.{kid}: name is required")
        # pink, purple and orange are not chat colours; on 26.3 the give function then fails
        # to load and the vault silently loses its key_item (premise check, measured)
        c = k.get("color")
        if "color" in k and not (isinstance(c, str) and (c in CHAT_COLORS or re.fullmatch(r"#[0-9A-Fa-f]{6}", c))):
            errs.append(f"keys.{kid}: color {c!r} is not a chat colour ({', '.join(sorted(CHAT_COLORS))}) or #RRGGBB")
        if not k.get("source"):
            errs.append(f"keys.{kid}: source is required ('external', 'spawner:<id>' or 'vault:<id>')")
    sids = set()
    for i, s in enumerate(lists["spawners"]):
        w = f"spawners[{i}]"
        if not ID.match(str(s.get("id", ""))):
            errs.append(f"{w}.id must be [a-z0-9_]+")
        sids.add(s.get("id"))
        for extra in set(s) - {"id", "normal", "ominous"} - F["spawner_be"]:
            errs.append(f"{w}: '{extra}' is not a trial spawner field in {mc} (allowed: {sorted(F['spawner_be'])})")
        for f, (lo, hi) in RANGES.items():
            if f in s:
                number(s[f], f"{w}.{f}", lo, hi, integer=True)
        if "target_cooldown_length" in s:
            number(s["target_cooldown_length"], f"{w}.target_cooldown_length", 1, None, integer=True)
        for state in ("normal", "ominous"):
            c = s.get(state)
            if not isinstance(c, dict):
                errs.append(f"{w}.{state}: config is required")
                continue
            for extra in set(c) - F["config"]:
                errs.append(f"{w}.{state}: '{extra}' is not a TrialSpawnerConfig field in {mc} (it would be dropped silently)")
            if "loot_tables_to_eject" not in c:
                errs.append(f"{w}.{state}: loot_tables_to_eject is required (else vanilla keys and consumables eject)")
            if state == "ominous" and "items_to_drop_when_ominous" not in c:
                errs.append(f"{w}.ominous: items_to_drop_when_ominous is required (else vanilla's drop)")
            for n in ("total_mobs", "simultaneous_mobs", "ticks_between_spawn"):
                if n in c:
                    number(c[n], f"{w}.{state}.{n}", 1, None, integer=(n == "ticks_between_spawn"))
            for n in ("total_mobs_added_per_player", "simultaneous_mobs_added_per_player"):
                if n in c:
                    number(c[n], f"{w}.{state}.{n}", 0, None)
            if "spawn_range" in c:
                number(c["spawn_range"], f"{w}.{state}.spawn_range", *RANGES["spawn_range"], integer=True)
            pots = c.get("spawn_potentials")
            if not isinstance(pots, list) or not pots:
                errs.append(f"{w}.{state}.spawn_potentials must be a non-empty list")
                pots = []
            for j, p in enumerate(pots):
                pw = f"{w}.{state}.spawn_potentials[{j}]"
                if not isinstance(p, dict):
                    errs.append(f"{pw} must be an object")
                    continue
                for extra in set(p) - F["weighted"]:
                    errs.append(f"{pw}: '{extra}' is not a weighted-entry field")
                d = p.get("data") if isinstance(p.get("data"), dict) else {}
                for extra in set(d) - F["spawn_data"]:
                    errs.append(f"{pw}.data: '{extra}' is not a spawn data field")
                ent = d.get("entity") if isinstance(d.get("entity"), dict) else {}
                for extra in set(ent) - {"id"}:
                    if (ent.get("id"), extra) not in F["entity_extra"]:
                        errs.append(f"{pw}.data.entity: '{extra}' on {ent.get('id')} skips finalizeSpawn so the mob loses its "
                                    f"default gear; vanilla pairs only {sorted(F['entity_extra'])}")
                if ent.get("id") not in vanilla.entities:
                    errs.append(f"{pw}: entity id {ent.get('id')!r} does not exist in {mc}")
                eq = d.get("equipment")
                if eq is not None:
                    if not isinstance(eq, dict):
                        errs.append(f"{pw}.data.equipment must be an object")
                    else:
                        for extra in set(eq) - F["equipment"]:
                            errs.append(f"{pw}.data.equipment: '{extra}' is not an equipment field")
                        loot_ref(eq.get("loot_table"), f"{pw}.data.equipment.loot_table")
                rules = d.get("custom_spawn_rules")
                if rules is not None:
                    if not isinstance(rules, dict):
                        errs.append(f"{pw}.data.custom_spawn_rules must be an object")
                    else:
                        for extra in set(rules) - F["custom_spawn_rules"]:
                            errs.append(f"{pw}.data.custom_spawn_rules: '{extra}' is not a field (it would be dropped silently)")
                        for k2 in F["custom_spawn_rules"] & set(rules):
                            light(rules[k2], f"{pw}.data.custom_spawn_rules.{k2}")
                if not isinstance(p.get("weight"), int) or isinstance(p.get("weight"), bool) or p.get("weight", 0) < 1:
                    errs.append(f"{pw}.weight must be an integer >= 1")
            ej = c.get("loot_tables_to_eject", [])
            for j, e in enumerate(ej if isinstance(ej, list) else []):
                ew = f"{w}.{state}.loot_tables_to_eject[{j}]"
                if not isinstance(e, dict):
                    errs.append(f"{ew} must be an object")
                    continue
                for extra in set(e) - F["weighted"]:
                    errs.append(f"{ew}: '{extra}' is not a weighted-entry field")
                number(e.get("weight"), f"{ew}.weight", 1, 2**31 - 1, integer=True)
                loot_ref(e.get("data"), ew)
            if "items_to_drop_when_ominous" in c:
                loot_ref(c["items_to_drop_when_ominous"], f"{w}.{state}.items_to_drop_when_ominous")
    vids = {}
    for i, v in enumerate(lists["vaults"]):
        w = f"vaults[{i}]"
        if not ID.match(str(v.get("id", ""))):
            errs.append(f"{w}.id must be [a-z0-9_]+")
        vids[v.get("id")] = v
        allowed = (F["vault"] - {"key_item"}) | {"id", "key", "ominous", "gives_keys"}
        for extra in set(v) - allowed:
            errs.append(f"{w}: '{extra}' is not a vault config field in {mc} (allowed: {sorted(F['vault'] - {'key_item'})})")
        if "ominous" in v and not isinstance(v["ominous"], bool):
            errs.append(f"{w}.ominous must be true or false (got {v['ominous']!r})")
        if v.get("key") not in keys:
            errs.append(f"{w}.key {v.get('key')!r} is not one of the spec's keys")
        if v.get("gives_keys") and v.get("loot_table") == f"{ns}:{sid}/vaults/{v.get('id')}":
            errs.append(f"{w}.loot_table is the vault's own generated reward table (it would include itself)")
        loot_ref(v.get("loot_table"), f"{w}.loot_table")
        if "override_loot_table_to_display" in v:
            loot_ref(v["override_loot_table_to_display"], f"{w}.override_loot_table_to_display")
        a, d = v.get("activation_range", 4.0), v.get("deactivation_range", 4.5)
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0 for x in (a, d)) or a > d:
            errs.append(f"{w}: need 0 < activation_range <= deactivation_range (got {a}, {d}); "
                        f"otherwise the game drops the WHOLE config and the vault reverts to vanilla")
        gk = v.get("gives_keys", [])
        if not isinstance(gk, list):
            errs.append(f"{w}.gives_keys must be a list")
            gk = []
        for g in gk:
            if g not in keys:
                errs.append(f"{w}.gives_keys: {g!r} is not one of the spec's keys")
        if v.get("key") in gk:
            errs.append(f"{w}: gives its own key {v.get('key')}; every player would get the next one free")
    # key graph: every key reachable from a source outside the vaults it opens
    reach = {k for k, x in keys.items() if x.get("source") == "external"
             or (str(x.get("source", "")).startswith("spawner:") and x["source"][8:] in sids)}
    for k, x in keys.items():
        src = str(x.get("source", ""))
        if src.startswith("spawner:") and src[8:] not in sids:
            errs.append(f"keys.{k}: source {src} names no spawner in this spec")
        elif src.startswith("spawner:"):
            sp = next(s for s in lists["spawners"] if s.get("id") == src[8:])
            ejected = {e.get("data") for st in ("normal", "ominous") for e in ((sp.get(st) or {}).get("loot_tables_to_eject") or [])
                       if isinstance(e, dict)}
            if f"{ns}:{sid}/keys/{k}" not in ejected:
                errs.append(f"keys.{k}: source {src}, but that spawner ejects no {ns}:{sid}/keys/{k}; the key never drops")
        if src.startswith("vault:") and src[6:] not in vids:
            errs.append(f"keys.{k}: source {src} names no vault in this spec")
        if src.startswith("vault:") and k not in (vids.get(src[6:], {}).get("gives_keys") or []):
            errs.append(f"keys.{k}: source {src}, but that vault's gives_keys does not list {k}")
    changed = True
    while changed:
        changed = False
        for vid, v in vids.items():
            if v.get("key") in reach:
                for g in v.get("gives_keys") or []:
                    if g not in reach:
                        reach.add(g)
                        changed = True
    for k in keys:
        if k not in reach:
            errs.append(f"keys.{k}: no way to obtain it from outside its own chain (a loop, or an unreached source)")
    return errs


def validate_registry_file(path: Path, mc: str) -> list:
    """Re-check one STAGED trial_spawner registry JSON against the closed lists (trial_readback runs this on what is
    actually in the folder, because the game drops bad registry fields with no log line)."""
    F = FIELDS[mc]
    errs = []
    try:
        c = json.loads(Path(path).read_text(encoding="utf-8"))
    except ValueError as e:
        return [f"{path.name}: not JSON ({e})"]
    if not isinstance(c, dict):
        return [f"{path.name}: a registry config must be a JSON object"]
    pots = c.get("spawn_potentials")
    if isinstance(pots, list) and not all(isinstance(p, dict) and isinstance(p.get("data", {}), dict) for p in pots):
        return [f"{path.name}: every spawn_potentials entry must be an object with an object 'data'"]
    for extra in set(c) - F["config"]:
        errs.append(f"{path.name}: '{extra}' is not a TrialSpawnerConfig field")
    for p in c.get("spawn_potentials", []) if isinstance(c.get("spawn_potentials"), list) else []:
        d = (p or {}).get("data", {}) if isinstance(p, dict) else {}
        for extra in set(p) - F["weighted"] if isinstance(p, dict) else []:
            errs.append(f"{path.name}: spawn_potentials entry field '{extra}'")
        for extra in set(d) - F["spawn_data"]:
            errs.append(f"{path.name}: spawn data field '{extra}'")
        ent = d.get("entity", {}) if isinstance(d.get("entity"), dict) else {}
        for extra in set(ent) - {"id"}:
            if (ent.get("id"), extra) not in F["entity_extra"]:
                errs.append(f"{path.name}: entity key '{extra}' on {ent.get('id')}")
        for extra in set(d.get("custom_spawn_rules") or {}) - F["custom_spawn_rules"]:
            errs.append(f"{path.name}: custom_spawn_rules field '{extra}'")
        for extra in set(d.get("equipment") or {}) - F["equipment"]:
            errs.append(f"{path.name}: equipment field '{extra}'")
    for e in c.get("loot_tables_to_eject", []) if isinstance(c.get("loot_tables_to_eject"), list) else []:
        for extra in set(e) - F["weighted"] if isinstance(e, dict) else []:
            errs.append(f"{path.name}: loot_tables_to_eject entry field '{extra}'")
        w = e.get("weight") if isinstance(e, dict) else None
        if isinstance(w, bool) or not isinstance(w, int) or not 1 <= w <= 2**31 - 1:
            errs.append(f"{path.name}: loot_tables_to_eject entry weight {w!r} (the server refuses every datapack)")
    return errs


def build(spec: dict, tgt) -> tuple[dict, dict]:
    """(files {rel: text}, block entities {name: compound}) for a validated spec."""
    ns, sid = spec["ns"], spec["id"]
    files, bes = {}, {}
    head = f"# Made by packsmith scaffold_trial.py from the '{sid}' spec. One command per line.\n"
    keys = {k["id"]: k for k in spec.get("keys", [])}
    for kid, k in keys.items():
        comps = key_components(k)
        base = k.get("base", "minecraft:trial_key")
        entry = {"type": "minecraft:item", "name": base, tgt.loot_fns_key(): tgt.loot_fn("set_components", components=comps)}
        files[f"data/{ns}/loot_table/{sid}/keys/{kid}.json"] = json.dumps(
            {"type": "minecraft:chest", "pools": [{"rolls": 1, "entries": [entry]}]}, indent=2) + "\n"
        comp_args = ",".join(f"{c}={snbt(v)}" for c, v in comps.items())
        files[f"data/{ns}/function/{sid}/give_key_{kid}.mcfunction"] = head + f"give @s {base}[{comp_args}] 1\n"
    for s in spec.get("spawners", []):
        be = {"normal_config": f"{ns}:{sid}/{s['id']}/normal", "ominous_config": f"{ns}:{sid}/{s['id']}/ominous"}
        for f in ("required_player_range", "target_cooldown_length"):
            if f in s:
                be[f] = s[f]
        for state in ("normal", "ominous"):
            files[f"data/{ns}/trial_spawner/{sid}/{s['id']}/{state}.json"] = json.dumps(s[state], indent=2) + "\n"
        bes[f"spawner_{s['id']}"] = {"block": "minecraft:trial_spawner", "state": {"ominous": "false"}, "nbt": be}
        files[f"data/{ns}/function/{sid}/place_spawner_{s['id']}.mcfunction"] = (
            head + f"setblock ~ ~ ~ minecraft:trial_spawner[ominous=false]{snbt(be)} replace\n")
    for v in spec.get("vaults", []):
        k = keys[v["key"]]
        reward = v["loot_table"]
        if v.get("gives_keys"):  # the vault's own reward table: its base table plus one pool per key it gives
            reward = f"{ns}:{sid}/vaults/{v['id']}"
            pools = [{"rolls": 1, "entries": [{"type": "minecraft:loot_table", "value": v["loot_table"]}]}]
            pools += [{"rolls": 1, "entries": [{"type": "minecraft:loot_table", "value": f"{ns}:{sid}/keys/{g}"}]}
                      for g in v["gives_keys"]]
            files[f"data/{ns}/loot_table/{sid}/vaults/{v['id']}.json"] = json.dumps(
                {"type": "minecraft:vault", "pools": pools}, indent=2) + "\n"
        cfg = {"key_item": {"id": k.get("base", "minecraft:trial_key"), "count": 1, "components": key_components(k)},
               "loot_table": reward,
               "activation_range": float(v.get("activation_range", 4.0)),
               "deactivation_range": float(v.get("deactivation_range", 4.5))}
        if "override_loot_table_to_display" in v:
            cfg["override_loot_table_to_display"] = v["override_loot_table_to_display"]
        om = "true" if v.get("ominous") else "false"
        bes[f"vault_{v['id']}"] = {"block": "minecraft:vault", "state": {"ominous": om}, "nbt": {"config": cfg}}
        files[f"data/{ns}/function/{sid}/place_vault_{v['id']}.mcfunction"] = (
            head + f"setblock ~ ~ ~ minecraft:vault[ominous={om}]{snbt({'config': cfg})} replace\n")
    files["pack.mcmeta"] = json.dumps({"pack": {"description": f"{ns}:{sid} trial scaffold ({tgt.id})",
                                                "min_format": tgt.pack_format, "max_format": tgt.pack_format}}, indent=1)
    return files, bes


def main(argv=None) -> int:
    """Validate the spec, write the configs, functions and keys."""
    ap = argparse.ArgumentParser(description="Scaffold trial spawners, vaults and keys into a staging datapack")
    ap.add_argument("spec", type=Path)
    ap.add_argument("--out", required=True, help="staging folder outside any git tree")
    ap.add_argument("--pack", action="append", default=[], help="a datapack folder whose loot tables count as existing (repeatable)")
    ap.add_argument("--mc", default=None, help="version (default 26.4)")
    a = ap.parse_args(argv)
    if not a.spec.exists():
        print(f"{TAG} ERROR: missing spec {a.spec}", file=sys.stderr)
        return 1
    try:
        spec = json.loads(a.spec.read_text(encoding="utf-8"))
    except ValueError as e:
        print(f"{TAG} ERROR: spec is not JSON: {e}", file=sys.stderr)
        return 1
    tgt = target(a.mc)
    if tgt.id not in FIELDS:
        print(f"{TAG} ERROR: no closed field table for {tgt.id} (known: {sorted(FIELDS)})", file=sys.stderr)
        return 1
    errs = validate(spec, tgt.id, Vanilla(tgt.id), pack_loot(a.pack))
    if errs:
        for e in errs:
            print(f"{TAG} ERROR: {e}", file=sys.stderr)
        return 1
    files, bes = build(spec, tgt)
    out = staging_dir(a.out, "scaffold_trial")
    for rel, text in files.items():
        f = inside(out, rel)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    (out / "block_entities.json").write_text(json.dumps(bes, indent=2) + "\n", encoding="utf-8")
    # the --pack set, so trial_readback can refuse a read-back that forgot it
    (out / "trial_packs.json").write_text(json.dumps(sorted(str(Path(x).resolve()) for x in a.pack)) + "\n", encoding="utf-8")
    (out / "README_ADOPT.md").write_text(
        f"# {spec['ns']}:{spec['id']} trial spawners and vaults ({tgt.id})\n\n"
        f"Made by packsmith scaffold_trial.py. Adopt `data/{spec['ns']}/` into the pack under its own TC.\n"
        f"For jigsaw rooms, `block_entities.json` holds the same compounds for vendor/structure_writer `be`.\n\n"
        f"Prove it with `trial_readback.py <this folder>` on a 26.3 server: it re-checks the registry configs against the\n"
        f"closed lists, places every block and reads each field back, and compares each key's drop with its vault.\n"
        f"Never provable without a player: a key opening its vault, a spawner activating and ejecting.\n"
        + (f"\nThis output may reference loot tables in other folders. Adopt them TOGETHER with this one, and pass the same\n"
           f"folders to trial_readback.py --pack (its R5 checks every reference; a vault's reward that is missing is not\n"
           f"an error until a player opens it):\n"
           + "".join(f"- {Path(x).resolve()}\n" for x in a.pack) if a.pack else ""),
        encoding="utf-8")
    record(out, "scaffold_trial", [*files, "block_entities.json", "trial_packs.json", "README_ADOPT.md"])
    print(f"{TAG} wrote {len(files) + 3} files for {spec['ns']}:{spec['id']} ({tgt.id}): "
          f"{len(spec.get('spawners', []))} spawner(s), {len(spec.get('vaults', []))} vault(s), "
          f"{len(spec.get('keys', []))} key(s) into {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
