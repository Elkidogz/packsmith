"""Prove a scaffold_trial output in the game: run every generated setblock on a fresh 26.3 server and read back
every field.

Why (reproduced on a 26.3 server): the game drops a misspelled or misplaced field while setblock
reports success, a vault with a bad range loses its WHOLE config and reverts to vanilla, and the load test passes
all of it. So this checks what the game KEPT, leaf by leaf, and fails on any WARN or ERROR in latest.log.

  python trial_readback.py STAGING [--pack FOLDER]...
      STAGING is the folder scaffold_trial.py wrote; pass the SAME --pack folders the scaffold was given, so the loot
      tables it references are on the test server too. Exit 0 only if every check passes.

Checks:
  R0 every staged trial_spawner registry config passes the closed field lists again (the game drops a bad
     registry field with no log line, and no read-back can see inside a registry entry);
  R1 the server starts with the pack, and the pack is enabled. A loot table referenced from INSIDE another loot table
     is resolved at load, and a missing one stops the server loading ANY datapack on 26.3: that is an R1 FAIL with the
     server's error lines. Any other start-up failure (a busy port, a bad or missing jar) is an ERROR, exit 2;
  R2 each place_* function succeeds, and every leaf of its block entity (block_entities.json) reads back equal;
  R3 each key, spawned from its loot table, carries exactly the components the vault's key_item expects
     (the vault matches with isSameItemSameComponents);
  R4 latest.log has no ERROR or WARN lines beyond the known-benign ones (a missing trial_spawner config id is only a
     WARN);
  R5 every loot table the build names exists in vanilla 26.3 or in the merged test pack. A vault's loot_table and a
     spawner's eject, ominous-drop and equipment tables are resolved only when USED, so neither the load nor R1-R4 can
     see them missing (reproduced: 12/12 with the vault's reward absent).
NOT checked (no player on a headless server): a key opening its vault, a spawner activating and ejecting.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))
import test_server  # noqa: E402
import scaffold_trial  # noqa: E402

TAG = "[trial_readback]"
Y = -60          # superflat: grass at -61
SAFE_KEY = re.compile(r"^[A-Za-z0-9_+-]+$")
# The 26.3 codecs omit a field equal to its default when they write the block entity back (measured:
# a spawner at 14/36000 and a vault at 4.0/4.5 read back with those fields absent). So a missing leaf passes ONLY
# when the expected value is exactly this default; any other missing leaf was dropped.
DEFAULTS = {"required_player_range": "14", "target_cooldown_length": "36000",
            "config.activation_range": "4.0d", "config.deactivation_range": "4.5d",
            # reproduced: a vault on vanilla's default reward table reads back with no loot_table
            "config.loot_table": '"minecraft:chests/trial_chambers/reward"'}


def leaves(v, path=""):
    """(nbt path, expected printed value) for every leaf of a JSON-ish compound."""
    if isinstance(v, dict):
        for k, x in v.items():
            seg = k if SAFE_KEY.match(k) else json.dumps(k)
            yield from leaves(x, f"{path}.{seg}" if path else seg)
    elif isinstance(v, list):
        for i, x in enumerate(v):
            yield from leaves(x, f"{path}[{i}]")
    elif isinstance(v, bool):
        yield path, "1b" if v else "0b"
    elif isinstance(v, int):
        yield path, str(v)
    elif isinstance(v, float):
        yield path, repr(v) + "d"
    else:
        yield path, json.dumps(v, ensure_ascii=False)


def printed(reply: str) -> str:
    """The value part of 'x, y, z has the following block data: VALUE' (or the entity form)."""
    return reply.split("data: ", 1)[1].strip() if "data: " in reply else "<" + reply.strip() + ">"


class Conflict(Exception):
    pass


def _formats(mcmeta: Path):
    """(min, max) data pack format as [major, minor] lists, or None when the file declares none (unknown, not a mismatch).
    An int means [int, 0]; a bare pack_format is both ends (compare ranges, not JSON text)."""
    try:
        p = json.loads(mcmeta.read_text(encoding="utf-8")).get("pack", {})
    except (OSError, ValueError, AttributeError):
        return None

    def norm(v):
        return [v, 0] if isinstance(v, int) and not isinstance(v, bool) else (list(v) + [0])[:2] if isinstance(v, list) and v else None
    lo, hi = norm(p.get("min_format")), norm(p.get("max_format"))
    if lo is None and hi is None:
        pf = norm(p.get("pack_format"))
        return None if pf is None else (pf, pf)
    return (lo or hi, hi or lo)


def make_zip(staging: Path, packs=()):
    """(zip path, {rel: file}): the staging pack plus ONLY the loot tables of every --pack folder (
    shipping a whole pack would drag in its functions and tags). Limit: a --pack loot table that uses
    that folder's own item modifiers, predicates or enchantments does not bring them; copy those into the staging pack. A loot table two folders provide must be
    byte-identical, or the merge is refused; a --pack declaring another pack format is refused."""
    files = {"pack.mcmeta": staging / "pack.mcmeta"}
    mine = _formats(staging / "pack.mcmeta")
    for root in packs:
        theirs = _formats(Path(root) / "pack.mcmeta")
        if theirs is not None and mine is not None and not (theirs[0] <= mine[0] and mine[1] <= theirs[1]):
            raise Conflict(f"{root} supports pack formats {theirs[0]}..{theirs[1]}, not the staging pack's {mine[0]}..{mine[1]}")
    sources = [(staging, "*")] + [(Path(r), "*/loot_table/**/*.json") for r in packs]
    for root, pattern in sources:
        for f in sorted((Path(root) / "data").glob(pattern) if pattern != "*" else (Path(root) / "data").rglob("*")):
            if not f.is_file():
                continue
            rel = f.relative_to(root).as_posix()
            if rel in files and files[rel].read_bytes() != f.read_bytes():
                raise Conflict(f"{rel} differs between {files[rel].parent} and {f.parent}")
            files.setdefault(rel, f)
    z = Path(tempfile.gettempdir()) / f"packsmith_trial_readback_{staging.name}.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in sorted(files):
            zf.write(files[rel], rel)
    return z, files


def loot_ids(files) -> set:
    out = set()
    for rel in files:
        parts = rel.split("/")
        if len(parts) > 3 and parts[0] == "data" and parts[2] == "loot_table" and rel.endswith(".json"):
            out.add(f"{parts[1]}:" + "/".join(parts[3:])[:-5])
    return out


def referenced_loot(staging: Path, bes: dict) -> list:
    """(where, id) for every loot table the build names, at every layer."""
    refs = []
    for name, b in bes.items():
        cfg = b.get("nbt", {}).get("config", {})
        for k in ("loot_table", "override_loot_table_to_display"):
            if cfg.get(k):
                refs.append((f"{name}.config.{k}", cfg[k]))
    for f in sorted(staging.glob("data/*/trial_spawner/**/*.json")):
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue                     # not JSON: R0 already FAILed it
        if not isinstance(c, dict):
            continue
        for e in c.get("loot_tables_to_eject") or []:
            if isinstance(e, dict):
                refs.append((f"{f.name} eject", e.get("data")))
        if c.get("items_to_drop_when_ominous"):
            refs.append((f"{f.name} items_to_drop_when_ominous", c["items_to_drop_when_ominous"]))
        for p in c.get("spawn_potentials") or []:
            if not isinstance(p, dict) or not isinstance(p.get("data"), dict):
                continue
            lt = (p["data"].get("equipment") or {}).get("loot_table") if isinstance(p["data"].get("equipment"), dict) else None
            if lt:
                refs.append((f"{f.name} equipment", lt))
    for f in sorted(staging.glob("data/*/loot_table/**/*.json")):
        for m in re.finditer(r'"type":\s*"minecraft:loot_table",\s*"value":\s*"([^"]+)"', f.read_text(encoding="utf-8")):
            refs.append((f"{f.name} nested", m.group(1)))
    return refs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Prove a scaffold_trial output on a 26.3 server")
    ap.add_argument("--mc", default="26.4", help="the version the server_jar setting points at (default 26.4)")
    ap.add_argument("staging")
    ap.add_argument("--pack", action="append", default=[], help="a folder the scaffold's --pack named (repeatable)")
    a = ap.parse_args(sys.argv[1:] if argv is None else argv)
    staging = Path(a.staging).resolve()
    packs = [Path(x).resolve() for x in a.pack]
    for pk in packs:
        if not (pk / "data").is_dir():
            print(f"{TAG} ERROR: --pack {pk} has no data/ folder", file=sys.stderr)
            return 1
    bes_f = staging / "block_entities.json"
    if not bes_f.exists() or not (staging / "pack.mcmeta").exists():
        print(f"{TAG} ERROR: {staging} is not a scaffold_trial output (no block_entities.json / pack.mcmeta)", file=sys.stderr)
        return 1
    bes = json.loads(bes_f.read_text(encoding="utf-8"))
    places = sorted(staging.glob("data/*/function/*/place_*.mcfunction"))
    keys = sorted(staging.glob("data/*/loot_table/*/keys/*.json"))
    if not places:
        print(f"{TAG} ERROR: no place_* functions under {staging}", file=sys.stderr)
        return 1
    recorded = staging / "trial_packs.json"   # the --pack set the scaffold was given
    if recorded.exists():
        want = sorted(json.loads(recorded.read_text(encoding="utf-8")))
        if want != sorted(str(p) for p in packs):
            print(f"{TAG} ERROR: the scaffold was given --pack {want}; this read-back got {sorted(str(p) for p in packs)}. "
                  f"Pass the same folders.", file=sys.stderr)
            return 1
    try:
        z, merged = make_zip(staging, packs)
    except Conflict as e:
        print(f"{TAG} ERROR: cannot merge the --pack folders: {e}", file=sys.stderr)
        return 1
    results = []

    def check(cid, what, ok, detail=""):
        results.append(ok)
        print(f"{cid:<3} {'PASS' if ok else 'FAIL'} {what:<64} {detail}")

    regs = sorted(staging.glob("data/*/trial_spawner/**/*.json"))
    bad = [e for f in regs for e in scaffold_trial.validate_registry_file(f, a.mc)]
    has_spawner = any(b["block"] == "minecraft:trial_spawner" for b in bes.values())
    check("R0", f"{len(regs)} registry configs pass the closed field lists",
          not bad and (bool(regs) or not has_spawner), "; ".join(bad)[:300])
    have = scaffold_trial.Vanilla(a.mc).loot | loot_ids(merged)
    missing = [f"{w}: {i}" for w, i in referenced_loot(staging, bes) if i not in have]
    check("R5", "every loot table the build names exists (vanilla or the merged pack)", not missing, "; ".join(missing)[:400])
    names = {f.stem.replace("place_", "", 1) for f in places}
    check("R0", f"{len(places)} place functions == {len(bes)} block entities", names == set(bes),
          f"only functions: {sorted(names - set(bes))}; only entities: {sorted(set(bes) - names)}")

    booted = False
    try:
        with test_server.boot(z) as s:
            booted = True
            enabled = s.rcon("datapack list enabled")
            check("R1", f"pack {z.name} enabled", f"file/{z.name}" in enabled, enabled.strip()[:80])
            s.rcon("forceload add -32 -32 64 64")
            for i, f in enumerate(places):
                rel = f.relative_to(staging / "data")
                ns, sid, name = rel.parts[0], rel.parts[2], f.stem
                be_name = name.replace("place_", "", 1)
                x = i * 3
                reply = s.rcon(f"execute positioned {x} {Y} 0 run function {ns}:{sid}/{name}")
                want = bes.get(be_name)
                if want is None:
                    check("R2", f"{name}: has a block_entities.json entry", False, be_name)
                    continue
                state = ",".join(f"{k}={v}" for k, v in want.get("state", {}).items())
                block = s.rcon(f"execute if block {x} {Y} 0 {want['block']}[{state}]")
                check("R2", f"{name}: placed {want['block']}[{state}]", "passed" in block.lower(), (block.strip() or reply.strip())[:60])
                bad = []
                for path, exp in leaves(want["nbt"]):
                    got = printed(s.rcon(f"data get block {x} {Y} 0 {path}"))
                    if got.startswith("<Found no elements") and DEFAULTS.get(path) == exp:
                        continue  # equal to the codec default, so not written back
                    if got != exp:
                        bad.append(f"{path}: want {exp} got {got}")
                check("R2", f"{name}: {len(list(leaves(want['nbt'])))} fields kept", not bad, "; ".join(bad)[:300])
            for k in keys:
                rel = k.relative_to(staging / "data")
                ns, sid, kid = rel.parts[0], rel.parts[2], k.stem
                s.rcon("kill @e[type=minecraft:item]")
                s.rcon(f"execute positioned 0 {Y} 20 run loot spawn ~ ~ ~ loot {ns}:{sid}/keys/{kid}")
                time.sleep(0.3)
                item = "@e[type=minecraft:item,limit=1,sort=nearest,x=0,y=%d,z=20,distance=..4]" % Y
                vault = next((v for v in bes.values() if v["block"] == "minecraft:vault"
                              and v["nbt"]["config"]["key_item"]["components"].get("minecraft:custom_data", {}).get("packsmith_key") == kid), None)
                if vault is None:
                    check("R3", f"key {kid}: opens no vault here (skipped)", True)
                    continue
                ki = vault["nbt"]["config"]["key_item"]
                bad = []
                got_id = printed(s.rcon(f"data get entity {item} Item.id"))
                if got_id != json.dumps(ki["id"]):
                    bad.append(f"id: want {ki['id']} got {got_id}")
                for path, exp in leaves(ki["components"]):
                    got = printed(s.rcon(f"data get entity {item} Item.components.{path}"))
                    if got != exp:
                        bad.append(f"{path}: want {exp} got {got}")
                n_got = printed(s.rcon(f"data get entity {item} Item.components"))
                n_keys = len(re.findall(r'"minecraft:[a-z_]+":', n_got))
                if n_keys != len(ki["components"]):
                    bad.append(f"the dropped key has {n_keys} components, the vault expects {len(ki['components'])}")
                check("R3", f"key {kid}: loot drop == vault key_item", not bad, "; ".join(bad)[:300])
            s.rcon("save-all flush")
            time.sleep(1)
            errs = test_server.load_errors(s.log())
            check("R4", "latest.log: no ERROR/WARN beyond the known-benign", not errs, " | ".join(errs)[:400])
    except (RuntimeError, TimeoutError, FileNotFoundError) as e:
        if booted:
            raise
        log = str(e)
        if "Failed to load datapacks" not in log and "Unbound values" not in log:
            # not the pack: a busy port, a bad or missing jar, a bind failure. Say so, with the log's own cause lines.
            cause = test_server.load_errors(log) or log.splitlines()[-12:]
            print(f"{TAG} ERROR: the test server did not start for a reason outside the pack:\n  " + "\n  ".join(cause[-12:]),
                  file=sys.stderr)
            return 2
        why = [ln.strip() for ln in log.splitlines() if "Unbound values" in ln or "Caused by" in ln]
        why += [ln.strip() for ln in test_server.load_errors(log)]
        check("R1", "the server started with the pack", False, " | ".join(why)[:600])
    passed = sum(results)
    print(f"{TAG} {passed}/{len(results)} checks passed. Not checked without a player: a key opening its vault, "
          f"a spawner activating and ejecting.")
    return 0 if results and all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
