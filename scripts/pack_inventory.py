"""What a pack zip provides, so a release can be checked against the last published one.

An update must be surgical: it may change and add, but it must not silently drop what players already had. This lists a zip's functionality as plain text items, compares two zips with Minecraft's
own folder renames folded away, and checks that a world preset carries its dimension's biomes.

    pack_inventory.py compare OLD.zip NEW.zip [--approved dp_test.json]   exit 1: something was lost, unapproved
    pack_inventory.py check ZIP                                          exit 1: a world preset lacks its dimension's biomes
    pack_inventory.py list ZIP                                           every item, one per line

Exit 2 means a zip could not be read, which is never a pass. Stdlib only.

What it can see: every data resource by registry and id; tag entries; the biomes of each dimension and world preset;
the features, carvers and spawns of each biome; the structures of each structure set; the elements of each template
pool; the entries of each loot table; advancement criteria; sounds.json events; en_us lang keys; asset files.
Minecraft's own renames (folders, value renames, 26.3 spawn attributes) are folded away, and a
resource whose bytes reappear under a new id is a rename. `compare` also WARNs (never FAILs) where a file that keeps
its name shrank: a JSON list got shorter or lost keys, a function lost a quarter of its commands, a template lost
blocks, block entities, jigsaws or entities. What it cannot see: a changed number or a reworded command.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

TAG = "[pack_inventory]"
QUOTE = re.compile(r"[^\W\d_][^\n,]{0,40}, ?\d{4}-\d{2}-\d{2}: ?.*\S")   # <name>, YYYY-MM-DD: "..."

# Minecraft's own renames: an item under the old name and the same item under the new one are one item.
RENAMES = {
    # 1.21: plural registry folders became singular
    "functions": "function", "loot_tables": "loot_table", "recipes": "recipe", "advancements": "advancement",
    "predicates": "predicate", "item_modifiers": "item_modifier", "structures": "structure",
    "tags/functions": "tags/function", "tags/blocks": "tags/block", "tags/items": "tags/item",
    "tags/entity_types": "tags/entity_type", "tags/fluids": "tags/fluid", "tags/game_events": "tags/game_event",
    # 26.3: configured features and carvers moved (measured on a released pack)
    "worldgen/configured_feature": "worldgen/feature", "worldgen/configured_carver": "worldgen/carver",
    "tags/worldgen/configured_feature": "tags/worldgen/feature",
    "tags/worldgen/configured_carver": "tags/worldgen/carver",
}
# Value and id renames (26.2 -> 26.3). Keys without the leading '#'.
VALUES = {
    "minecraft:on_jungle_explorer_maps": "minecraft:on_jungle_pyramid_maps",
    "minecraft:on_ocean_explorer_maps": "minecraft:on_ocean_monument_maps",
    "minecraft:on_swamp_explorer_maps": "minecraft:on_swamp_hut_maps",
    "minecraft:on_trial_chambers_maps": "minecraft:on_buried_trial_chambers_maps",
    "minecraft:on_woodland_explorer_maps": "minecraft:on_woodland_mansion_maps",
    "minecraft:convertable_to_mud": "minecraft:convertible_to_mud",
    "minecraft:chain": "minecraft:iron_chain",
}
_VAL = re.compile(r"(?<![\w:./-])(#?)(" + "|".join(re.escape(k) for k in VALUES) + r")(?![\w/.:-])")


def norm(item: str) -> str:
    return _VAL.sub(lambda m: m.group(1) + VALUES[m.group(2)], item)


TWO_PART = ("worldgen", "tags")                 # worldgen/<registry>/..., tags/<registry>/... (tags/worldgen/<r>/...)
INERT = re.compile(r"^(pack\.mcmeta|pack\.png|[^/]+\.(md|txt|png|jpe?g)|LICENSE[^/]*|\.mcddd/.*)$", re.I)
EXT = re.compile(r"\.(json|mcfunction|nbt|mcmeta)$")
KINDS = {"res", "tag-entry", "dimension-biome", "preset-biome", "biome-feature", "biome-carver", "biome-spawn",
         "set-structure", "pool-element", "loot-entry", "sound", "lang", "asset", "unreadable", "advancement-criterion"}


class Unreadable(Exception):
    pass


def split_resource(path: str):
    """'data/ns/worldgen/configured_feature/a/b.json' -> ('worldgen/feature', 'ns:a/b'), or None."""
    parts = path.split("/")
    if len(parts) < 4 or parts[0] != "data":
        return None
    ns, rest = parts[1], parts[2:]
    n = 1
    if rest[0] in TWO_PART:
        n = 2
        if rest[0] == "tags" and len(rest) > 2 and rest[1] == "worldgen":
            n = 3
    if len(rest) <= n:
        return None
    reg = "/".join(rest[:n])
    reg = RENAMES.get(reg, reg)
    rid = EXT.sub("", "/".join(rest[n:]))
    return reg, f"{ns}:{rid}"


def strip_overlay(name: str, overlays: set) -> str:
    first = name.split("/", 1)[0]
    if first in overlays and "/" in name:
        return name.split("/", 1)[1]
    return name


def _load(zf: zipfile.ZipFile, n: str):
    try:
        return json.loads(zf.read(n).decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError):
        return None


def _biomes_of(source) -> list:
    """Every biome a biome_source names: multi_noise lists, fixed, checkerboard. A named preset is kept as is."""
    out = []
    if isinstance(source, dict):
        if isinstance(source.get("preset"), str):
            out.append("preset=" + source["preset"])
        for k, v in source.items():
            if k == "biome" and isinstance(v, str):
                out.append(v)
            elif k == "biomes" and isinstance(v, (list, str)):
                out.extend([v] if isinstance(v, str) else [b if isinstance(b, str) else (b or {}).get("biome") for b in v])
            elif isinstance(v, (dict, list)):
                out.extend(_biomes_of(v))
    elif isinstance(source, list):
        for x in source:
            out.extend(_biomes_of(x))
    return [b for b in out if isinstance(b, str)]


def _pool_locations(el) -> list:
    if not isinstance(el, dict):
        return []
    t = str(el.get("element_type", "")).replace("minecraft:", "")
    if t == "list_pool_element":
        return [x for e in el.get("elements") or [] for x in _pool_locations(e)]
    if t == "feature_pool_element":
        f = el.get("feature")
        return ["feature=" + f] if isinstance(f, str) else ["feature=(inline)"]
    if t == "empty_pool_element":
        return ["empty"]
    loc = el.get("location")
    return [loc if isinstance(loc, str) else "(inline)"]


def _loot_names(o) -> list:
    out = []
    if isinstance(o, dict):
        if o.get("type", "").replace("minecraft:", "") in ("item", "loot_table", "tag", "dynamic") \
                and isinstance(o.get("name") or o.get("value"), str):
            out.append(o.get("name") or o.get("value"))
        for v in o.values():
            out.extend(_loot_names(v))
    elif isinstance(o, list):
        for v in o:
            out.extend(_loot_names(v))
    return out


def inventory(zpath) -> set:
    """Every functionality item the zip provides, as text."""
    items = set()
    try:
        zf = zipfile.ZipFile(zpath)
    except (OSError, zipfile.BadZipFile) as e:
        raise Unreadable(f"{zpath}: {e}") from e
    with zf:
        names = [n for n in zf.namelist() if not n.endswith("/")]
        meta = _load(zf, "pack.mcmeta") if "pack.mcmeta" in names else None
        overlays = {e.get("directory") for e in ((meta or {}).get("overlays") or {}).get("entries", [])
                    if isinstance(e, dict)} - {None}
        for raw in names:
            n = strip_overlay(raw, overlays)
            if INERT.match(n):
                continue
            if n.startswith("assets/"):
                if n.endswith("/sounds.json"):
                    for ev in (_load(zf, raw) or {}):
                        items.add(f"sound {n.split('/')[1]}:{ev}")
                elif re.match(r"assets/[^/]+/lang/en_us\.json$", n):
                    for k in (_load(zf, raw) or {}):
                        items.add(f"lang {k}")
                else:
                    items.add(f"asset {n}")
                continue
            sr = split_resource(n)
            if not sr:
                continue
            reg, rid = sr
            items.add(f"res {reg} {rid}")
            if not n.endswith(".json"):
                continue
            j = _load(zf, raw)
            if not isinstance(j, dict):                 # a list root, a string, broken JSON
                items.add(f"unreadable {reg} {rid}")
                continue
            try:
                _items_of(j, reg, rid, items)
            except (AttributeError, TypeError, RecursionError, ValueError):
                items.add(f"unreadable {reg} {rid}")
    return {norm(i) for i in items}


def _items_of(j: dict, reg: str, rid: str, items: set) -> None:
    if reg.startswith("tags/"):
        for v in j.get("values", []) if isinstance(j, dict) else []:
            v = v.get("id") if isinstance(v, dict) else v
            items.add(f"tag-entry {reg} {rid} -> {v}")
    elif reg == "dimension":
        for b in _biomes_of(((j.get("generator") or {}).get("biome_source")) or {}):
            items.add(f"dimension-biome {rid} -> {b}")
    elif reg == "worldgen/world_preset":
        for dk, dv in (j.get("dimensions") or {}).items():
            for b in _biomes_of(((dv or {}).get("generator") or {}).get("biome_source") or {}):
                items.add(f"preset-biome {rid} {dk} -> {b}")
    elif reg == "worldgen/biome":
        for step in j.get("features") or []:
            for f in [step] if isinstance(step, str) else step or []:
                items.add(f"biome-feature {rid} -> {f}")
        carv = j.get("carvers")
        for c in (carv if isinstance(carv, list) else [carv] if isinstance(carv, str) else
                  [x for v in (carv or {}).values() for x in (v if isinstance(v, list) else [v])]):
            items.add(f"biome-carver {rid} -> {c}")
        # 26.3 moved spawners into attributes (natural_mob_spawns, by category)
        nms = ((j.get("attributes") or {}).get("minecraft:gameplay/natural_mob_spawns") or {})
        cats = dict(j.get("spawners") or {})
        for cat, lst in (((nms.get("argument") or {}) if isinstance(nms, dict) else {})
                         .get("spawns_by_category") or {}).items():
            cats[cat] = list(cats.get(cat) or []) + list(lst or [])
        for cat, lst in cats.items():
            for s in lst or []:
                items.add(f"biome-spawn {rid} {cat} -> {(s or {}).get('type')}")
    elif reg == "worldgen/structure_set":
        for s in j.get("structures") or []:
            items.add(f"set-structure {rid} -> {(s or {}).get('structure')}")
    elif reg == "worldgen/template_pool":
        for e in j.get("elements") or []:
            for loc in _pool_locations((e or {}).get("element")):
                items.add(f"pool-element {rid} -> {loc}")
    elif reg == "loot_table":
        for nm in _loot_names(j.get("pools") or []):
            items.add(f"loot-entry {rid} -> {nm}")
    elif reg == "advancement":                  # a criterion list is a list like a preset's
        for crit in (j.get("criteria") or {}):
            items.add(f"advancement-criterion {rid} -> {crit}")


def res_hashes(zpath) -> dict:
    """'res <registry> <id>' -> sha256 of the file, for rename detection."""
    out = {}
    with zipfile.ZipFile(zpath) as zf:
        for n in zf.namelist():
            sr = split_resource(n)
            if sr and not n.endswith("/"):
                out[norm(f"res {sr[0]} {sr[1]}")] = hashlib.sha256(zf.read(n)).hexdigest()
    return out


def pack_format(zpath):
    try:
        with zipfile.ZipFile(zpath) as zf:
            m = json.loads(zf.read("pack.mcmeta").decode("utf-8-sig")).get("pack") or {}
    except (KeyError, ValueError, OSError, zipfile.BadZipFile):
        return None
    return json.dumps(m.get("min_format", m.get("pack_format")))


def _json_shape(o, path, out):
    if isinstance(o, dict):
        for k, v in o.items():
            _json_shape(v, f"{path}.{k}", out)
        out[path] = ("keys", set(o))
    elif isinstance(o, list):
        out[path] = ("len", len(o))
        for k, v in enumerate(o):
            if isinstance(v, (dict, list)):
                _json_shape(v, f"{path}[{k}]", out)


def _nbt_counts(data: bytes) -> dict:
    sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))
    import mcjig_nbt
    root, _, _ = mcjig_nbt.load(data)
    blocks = [b for b in root.get("blocks") or [] if isinstance(b, dict)]
    pal = root.get("palette") or (root.get("palettes") or [[]])[0]
    name = lambda b: (pal[b["state"]].get("Name") if isinstance(b.get("state"), int) and b["state"] < len(pal)  # noqa: E731
                      and isinstance(pal[b["state"]], dict) else "")
    return {"blocks": sum(1 for b in blocks if name(b) not in ("minecraft:air", "minecraft:structure_void")),
            "block entities": sum(1 for b in blocks if isinstance(b.get("nbt"), dict)),
            "jigsaws": sum(1 for b in blocks if name(b) == "minecraft:jigsaw"),
            "entities": len(root.get("entities") or [])}


# keys Minecraft itself moved (26.3: biome spawners -> attributes), so their absence is not a shrink
MOVED = {("worldgen/biome", ""): {"spawners", "spawn_costs", "creature_spawn_probability"}}


def shrinkage(old, new) -> list:
    """Lists that got shorter and keys that went away inside JSON files that keep their name, functions that lost a
    quarter or more of their commands, and templates that lost blocks, block entities, jigsaws or entities (
    what the item inventory cannot see). A WARN for a person to read, not a FAIL."""
    out = []
    with zipfile.ZipFile(old) as a, zipfile.ZipFile(new) as b:
        na = {split_resource(n): n for n in a.namelist() if split_resource(n)}
        nb = {split_resource(n): n for n in b.namelist() if split_resource(n)}
        for key in sorted(set(na) & set(nb)):
            x, y = na[key], nb[key]
            da, db = a.read(x), b.read(y)
            if da == db:
                continue
            label = f"{key[0]} {key[1]}"
            if x.endswith(".json"):
                try:
                    sa, sb = {}, {}
                    _json_shape(json.loads(da.decode("utf-8-sig")), "", sa)
                    _json_shape(json.loads(db.decode("utf-8-sig")), "", sb)
                except (ValueError, UnicodeDecodeError):
                    continue
                for path, (kind, va) in sorted(sa.items()):
                    kb, vb = sb.get(path, (None, None))
                    if kind == "len" and kb == "len" and vb < va:
                        out.append(f"{label}{path or ' (root)'}: list {va} -> {vb}")
                    elif kind == "keys" and kb == "keys" and va - vb - MOVED.get((key[0], path), set()):
                        gone = sorted(va - vb - MOVED.get((key[0], path), set()))
                        out.append(f"{label}{path or ' (root)'}: key(s) gone {', '.join(gone[:4])}")
            elif x.endswith(".mcfunction"):
                cmd = lambda d: sum(1 for ln in d.decode("utf-8", "replace").splitlines()  # noqa: E731
                                    if ln.strip() and not ln.lstrip().startswith("#"))
                ca, cb = cmd(da), cmd(db)
                if (ca >= 4 and cb <= ca * 0.75) or (ca and not cb):     # emptied
                    out.append(f"{label}: commands {ca} -> {cb}")
            elif x.endswith(".nbt"):
                try:
                    ca, cb = _nbt_counts(da), _nbt_counts(db)
                except Exception:                       # noqa: BLE001  an unreadable template is MCDDD's to report
                    continue
                for k in ca:
                    if cb[k] < ca[k]:
                        out.append(f"{label}: {k} {ca[k]} -> {cb[k]}")
    return out


def approvals(path) -> list:
    """removals_approved from a dp_test.json (or a bare list): [{item, quote, changelog}], each quote naming who approved it and
    a date; changelog is the line of the release's CHANGELOG.md that tells players (dp_test checks it at release)."""
    if not path:
        return []
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    return approvals_list(data.get("removals_approved", []) if isinstance(data, dict) else data)


def approvals_list(lst) -> list:
    if not isinstance(lst, list):
        raise ValueError("removals_approved must be a list of {item, quote}")
    out = []
    for a in lst:
        if not (isinstance(a, dict) and isinstance(a.get("item"), str) and isinstance(a.get("quote"), str)):
            raise ValueError(f"an approved removal needs item and quote: {a!r}")
        if set(a) - {"item", "quote", "changelog", "previous_zip_sha1"} or \
                not all(isinstance(a.get(k, ""), str) for k in ("changelog", "previous_zip_sha1")):
            raise ValueError(f"an approved removal holds item, quote, changelog (the CHANGELOG.md words) and "
                             f"previous_zip_sha1 (the published zip it removes from): {a!r}")
        kind = a["item"].split(" ", 1)[0]
        if kind not in KINDS or " " not in a["item"] or not a["item"].split(" ", 1)[1].strip():
            raise ValueError(f"an approved removal names one kind and what it removes ({', '.join(sorted(KINDS))} "
                             f"...): {a['item']!r}")
        if re.search(r"[*?\[\]]", a["item"]):          # 'res *:*' approved everything
            raise ValueError(f"an approved removal is one exact item as compare prints it, never a pattern: {a['item']!r}")
        if not QUOTE.search(a["quote"]):
            raise ValueError(f"an approved removal must be a dated quote (<name>, YYYY-MM-DD: ...): {a['quote']!r}")
        out.append(a)
    return out


# registries whose ids live outside the pack: advancement progress, calls from the bot, saved worlds
KEYED = {"advancement", "function", "dimension", "worldgen/world_preset", "worldgen/biome"}


def compare(old, new, approved=()) -> dict:
    a, b = inventory(old), inventory(new)
    lost = sorted(a - b)
    # a resource whose bytes reappear under another id of the same registry was renamed, not lost;
    # the items that named it are checked under the new id
    ha, hb = res_hashes(old), res_hashes(new)
    by_hash = {}
    for item in sorted(b - a):
        if item in hb:
            by_hash.setdefault((item.split(" ")[1], hb[item]), item)
    renamed, keyed = {}, []                         # (registry, old id) -> new id
    for item in lost:
        if item in ha and (item.split(" ")[1], ha[item]) in by_hash:
            reg = item.split(" ")[1]
            renamed[(reg, item.split(" ", 2)[2])] = by_hash[(reg, ha[item])].split(" ", 2)[2]
            if reg in KEYED:
                keyed.append(item.split(" ", 2)[2])
    lost_ids = {}
    for item in lost:
        if item.startswith("res "):
            lost_ids.setdefault(item.split(" ", 2)[2], set()).add(item.split(" ")[1])
    still = []
    for item in lost:
        moved = item
        if item.startswith("res "):
            reg, rid = item.split(" ")[1], item.split(" ", 2)[2]
            if (reg, rid) in renamed:
                moved = f"res {reg} {renamed[(reg, rid)]}"
        else:
            for (reg, o), nw in renamed.items():
                if lost_ids.get(o, set()) - {reg}:      # the same id lost in another registry: ambiguous, keep it
                    continue
                moved = re.sub(rf"(?<![\w:/]){re.escape(o)}(?![\w/])", nw, moved)
        if moved == item or moved not in b:
            still.append(item)
    exact = {ap["item"]: k for k, ap in enumerate(approved)}
    left = [x for x in still if x not in exact]
    used = {exact[x] for x in still if x in exact}
    return {"old": len(a), "new": len(b), "lost": left, "approved": [x for x in still if x in exact],
            "renamed": sorted((o, n) for (_, o), n in renamed.items()), "renamed_keyed": sorted(keyed),
            "added": len(b - a),
            "unused_approvals": [approved[k]["item"] for k in range(len(approved)) if k not in used],
            "cross_version": pack_format(old) != pack_format(new)}


def presets_report(zpath) -> tuple[list, list]:
    """(short, unpaired). A world preset's dimension entry is paired with the pack dimension whose generator uses the
    same noise settings - the link the game follows; when several
    share them, the one with the preset's own id. short: pairs where the preset lacks biomes its dimension has.
    unpaired: preset entries with an explicit biome list and no pack dimension to compare with (reported, so a
    renamed file cannot slip past silently)."""
    try:
        zf = zipfile.ZipFile(zpath)
    except (OSError, zipfile.BadZipFile) as e:
        raise Unreadable(f"{zpath}: {e}") from e
    dims, presets = {}, []
    with zf:
        for n in zf.namelist():
            sr = split_resource(n)
            if not sr or not n.endswith(".json") or sr[0] not in ("dimension", "worldgen/world_preset"):
                continue
            j = _load(zf, n)
            if not isinstance(j, dict):
                continue
            if sr[0] == "dimension":
                g = j.get("generator") or {}
                dims[sr[1]] = (set(_biomes_of(g.get("biome_source") or {})), g.get("settings"))
            else:
                for dk, dv in (j.get("dimensions") or {}).items():
                    g = (dv or {}).get("generator") or {}
                    presets.append((sr[1], dk, set(_biomes_of(g.get("biome_source") or {})), g.get("settings")))
    short, unpaired = [], []
    for pid, dk, have, settings in sorted(presets, key=lambda x: (x[0], x[1])):
        if not have or any(b.startswith("preset=") for b in have):
            continue                                    # a named vanilla preset: nothing to compare
        same = [d for d, (bs, s) in sorted(dims.items()) if isinstance(s, str) and s == settings
                and (d == pid or bs & have)]            # an unrelated dimension is no pair
        pair = same[0] if len(same) == 1 else (pid if pid in same else None)   # settings, not file name
        if pair is None:
            unpaired.append({"preset": pid, "dimension": dk, "preset_count": len(have)})
            continue
        want = dims[pair][0]
        if any(b.startswith("preset=") for b in want):
            continue
        missing = sorted(want - have)
        if missing:
            short.append({"preset": pid, "dimension": dk, "paired_with": pair, "missing": missing,
                          "preset_count": len(have), "dimension_count": len(want), "extra": sorted(have - want)})
    return short, unpaired


def consistency(zpath) -> list:
    return presets_report(zpath)[0]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("compare")
    c.add_argument("old")
    c.add_argument("new")
    c.add_argument("--approved", help="dp_test.json (its removals_approved) or a JSON list of {item, quote}")
    k = sub.add_parser("check")
    k.add_argument("zip")
    ls = sub.add_parser("list")
    ls.add_argument("zip")
    a = p.parse_args(argv)
    try:
        if a.cmd == "list":
            print("\n".join(sorted(inventory(a.zip))))
            return 0
        if a.cmd == "check":
            bad, unpaired = presets_report(a.zip)
            for x in unpaired:
                print(f"INFO world preset {x['preset']} {x['dimension']}: {x['preset_count']} biomes and no pack "
                      "dimension to compare with (same id, or the same non-vanilla noise settings)")
            for x in bad:
                print(f"FAIL world preset {x['preset']} {x['dimension']}: {x['preset_count']} biomes, its dimension has "
                      f"{x['dimension_count']}; missing {len(x['missing'])}: {', '.join(x['missing'][:8])}"
                      + (" ..." if len(x["missing"]) > 8 else ""))
            print(f"{TAG} {Path(a.zip).name}: {'presets match their dimensions' if not bad else f'{len(bad)} preset(s) short'}")
            return 1 if bad else 0
        r = compare(a.old, a.new, approvals(a.approved))
    except Exception as e:                              # noqa: BLE001  never exit 1 on a crash
        print(f"{TAG} ERROR {type(e).__name__}: {e}")
        return 2
    for item in r["lost"]:
        print(f"LOST {item}")
    for item in r["approved"]:
        print(f"approved removal {item}")
    for item in r["unused_approvals"]:
        print(f"WARN approval matches nothing lost: {item}")
    for o, nw in r["renamed"]:
        print(f"renamed {o} -> {nw} (same bytes)")
    for s in shrinkage(a.old, a.new):
        print(f"WARN shrank {s}")
    if r["cross_version"]:
        print("NOTE the two zips have different pack formats: a cross-version base; read each LOST line with that in mind")
    print(f"{TAG} {Path(a.old).name} -> {Path(a.new).name}: {r['old']} -> {r['new']} items, {r['added']} added, "
          f"{len(r['lost'])} lost, {len(r['approved'])} approved removal(s)")
    return 1 if r["lost"] else 0


if __name__ == "__main__":
    sys.exit(main())
