"""Block and colour census of a pack against its declared palette.

Every block a pack's structures place - each template's palettes, each jigsaw's final_state, each block_display
entity's block_state, and every processor output_state in the pack's worldgen JSON (processor lists and processors
inline in template pools) - is checked against the pack's design/palette.json. A block the palette does not name has
no business in the build and FAILs. Not read: blocks a function places (setblock, fill, place) and worldgen features; check those by hand.
Every template must be covered by some palette's `templates` glob; one no palette covers FAILs. A template id
that appears twice (an overlay, structure/ beside structures/) is checked in every copy.

    palette_census.py check PACK [--palette FILE ...] [--colours TABLE]   exit 1: a FAIL
    palette_census.py init PACK [--out design/palette.json]               a starting declaration from what is built
    palette_census.py show PACK                                           every block and its share, no palette

PACK is a pack folder or zip (the folder's newest dist/*.zip is NOT guessed: give the zip). Exit 2: unreadable input
or palette, never a pass. Stdlib plus the vendored mcjig_nbt.

design/palette.json, or one per faction or structure set at design/<name>/palette.json (one level down; a folder
named old, archive or starting with _ is skipped):

    {"name": "northfolk",
     "templates": ["mypack:northfolk/*"],        # fnmatch on ns:path ids; default every template
     "processors": ["mypack:northfolk*"],        # which processor lists' outputs count here; default all
     "roles": {"primary wall": ["minecraft:spruce_wood", "minecraft:stripped_spruce_wood"], "trim": [...], ...},
     "allowed": ["minecraft:chest", "minecraft:*_door"],   # utility blocks: no role, no colour check
     "banned": ["minecraft:azalea"],                 # refused even if a pattern above would let it in
     "colours": {"tarred timber": "#3b2a1c", "bone": "#e8e3d0", "lichen": "#8f9a86"},
     "tolerance": 60}                                # RGB distance a role block may sit from its nearest swatch

Checks: off-palette or banned block (FAIL); a palette with fewer than 20 role blocks (WARN, the faction-palettes
rule); a role block of 1%+ of the solid cells whose colour is farther than `tolerance` from every swatch (FAIL);
a role block of 1%+ that the colour table does not know (WARN: unchecked); a patchwork of 4+ different blocks of
near-identical tone, each 2%+ (WARN, five stone greys, say: a weathering family can trip it too, which is
a prompt to look, not a verdict). Block colours come from a table you supply (--colours, or the
block_colours setting: the mean of each block's face colours); without it the colour rows say SKIP, which is not a pass, and the
summary counts them. An explicit --colours that cannot be read is exit 2.

In a staging FOLDER, a .nbt outside data/<ns>/structure/ is still read, as `staged:<path without .nbt>`.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import math
import sys
import zipfile
from pathlib import Path

TAG = "[palette_census]"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _config  # noqa: E402
ALWAYS = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air", "minecraft:structure_void", "minecraft:jigsaw"}
MIN_ROLE_BLOCKS = 20          # 20+ blocks with roles per faction
COLOUR_SHARE = 0.01           # a role block this share of solids or more must sit near a swatch
PATCH_SHARE, PATCH_DIST, PATCH_COUNT = 0.02, 18.0, 4
SKIP_DIRS = {"old", "archive"}
# init: what goes to "allowed" rather than a role
UTILITY = ["*:chest", "*:trapped_chest", "*:barrel", "*:ender_chest", "*:*torch", "*:*lantern", "*:ladder", "*:*_door",
           "*:*_trapdoor", "*:*_button", "*:lever", "*:*_pressure_plate", "*:spawner", "*:trial_spawner", "*:vault",
           "*:*_bed", "*:*sign", "*:*banner", "*:water", "*:lava", "*:light", "*:redstone_wire", "*:*_rail", "*:rail",
           "*:tripwire*", "*:*campfire", "*:*candle*", "*:bell", "*:*_head", "*:*_skull", "*:flower_pot", "*:potted_*",
           "*:decorated_pot", "*:*shulker_box", "*:crafting_table", "*:*furnace", "*:smoker", "*:lectern", "*:barrier"]


def _nbt():
    sys.path.insert(0, str(HERE / "vendor"))
    import mcjig_nbt
    return mcjig_nbt


def _res_id(path: str):
    """'data/ns/structure/a/b.nbt' -> 'ns:a/b' (also the old plural folder); None if not a template."""
    parts = path.replace("\\", "/").split("/")
    try:
        i = parts.index("data")
    except ValueError:
        return None
    if len(parts) < i + 4 or parts[i + 2] not in ("structure", "structures") or not parts[-1].endswith(".nbt"):
        return None
    return f"{parts[i + 1]}:{'/'.join(parts[i + 3:])[:-4]}"


def _proc_id(path: str):
    """'data/ns/worldgen/processor_list/x.json' -> 'ns:x'; a template pool (inline processors) -> 'ns:pool/<path>'."""
    parts = path.replace("\\", "/").split("/")
    try:
        i = parts.index("data")
    except ValueError:
        return None
    if len(parts) < i + 5 or parts[i + 2] != "worldgen" or not parts[-1].endswith(".json"):
        return None
    rest = "/".join(parts[i + 4:])[:-5]
    if parts[i + 3] == "processor_list":
        return f"{parts[i + 1]}:{rest}"
    return f"{parts[i + 1]}:pool/{rest}" if parts[i + 3] == "template_pool" else None


def tid_of(key: str) -> str:
    """A template key's id: a duplicate id is keyed 'id@path' so every copy is checked."""
    return key.split("@", 1)[0]


def read_pack(src: Path):
    """{template key: {block: count}}, {processor id: {block}}. Raises on an unreadable input."""
    files = []
    if src.is_file():
        with zipfile.ZipFile(src) as zf:
            files = [(n, zf.read(n)) for n in zf.namelist() if n.endswith((".nbt", ".json"))]
    elif src.is_dir():
        for p in sorted(src.rglob("*")):
            if p.suffix in (".nbt", ".json") and p.is_file() and ".git" not in p.parts:
                files.append((p.relative_to(src).as_posix(), p.read_bytes()))
    else:
        raise FileNotFoundError(src)
    nbt = _nbt()
    found, procs = [], {}
    for name, data in files:
        tid = _res_id(name) or (f"staged:{name[:-4]}" if src.is_dir() and name.endswith(".nbt") else None)
        if tid:
            root, _, _ = nbt.load(data)
            pals = [root["palette"]] if root.get("palette") else list(root.get("palettes") or [[]])
            counts = {}
            pal = pals[0] if pals else []
            for b in root.get("blocks") or []:
                st = b.get("state")
                if isinstance(st, int) and st < len(pal):
                    n = _bname(pal[st])
                    counts[n] = counts.get(n, 0) + 1
                    fs = (b.get("nbt") or {}).get("final_state") if n == "minecraft:jigsaw" else None
                    if isinstance(fs, str) and fs:
                        f = fs.split("[")[0].split("{")[0]
                        f = f if ":" in f else "minecraft:" + f
                        counts[f] = counts.get(f, 0) + 1
            for other in pals[1:]:          # alternate palettes: present, counted once each
                for e in other:
                    counts.setdefault(_bname(e), 1)
            for ent in root.get("entities") or []:  # block_display and falling blocks carry a block_state
                bs = (ent.get("nbt") or {}).get("block_state") or (ent.get("nbt") or {}).get("BlockState")
                if isinstance(bs, dict) and _bname(bs):
                    counts[_bname(bs)] = counts.get(_bname(bs), 0) + 1
            found.append((tid, name, counts))
            continue
        pid = _proc_id(name)
        if pid:
            outs = set()
            _outputs(json.loads(data.decode("utf-8-sig")), outs)
            if outs:
                procs[pid] = procs.get(pid, set()) | outs
    ids = [t for t, _, _ in found]
    # a duplicate id (an overlay, structure/ beside structures/) is keyed by its path, so no copy hides another
    temps = {(f"{t}@{n}" if ids.count(t) > 1 else t): c for t, n, c in found}
    return temps, procs


def _bname(e) -> str:
    """A palette entry's block: 'Name' before 26.3, 'id' from 26.3 (structure_writer keys)."""
    n = (e.get("Name") or e.get("id") or "") if isinstance(e, dict) else ""
    return n if not n or ":" in n else "minecraft:" + n


def _outputs(o, outs: set):
    if isinstance(o, dict):
        st = o.get("output_state")
        if isinstance(st, dict) and _bname(st):
            outs.add(_bname(st))
        for v in o.values():
            _outputs(v, outs)
    elif isinstance(o, list):
        for v in o:
            _outputs(v, outs)


# ---- colours, from the block colour table --------------------------------------------------------------------------

def colour_table(explicit=None):
    """{block: (r, g, b)} or None. Looks at --colours, then the block_colours setting. An explicit
    table that cannot be read raises: silently falling back to another table would check against the wrong one."""
    if explicit:
        c = Path(explicit)
        c = c / "blocks-26.3.json" if c.is_dir() else c
        return _block_colours(json.loads(c.read_text(encoding="utf-8"))), c
    cands = [_config.path("block_colours")] if _config.path("block_colours") else []
    for c in cands:
        if c.is_dir():
            c = c / "blocks-26.3.json"
        if c.is_file():
            try:
                d = json.loads(c.read_text(encoding="utf-8"))
                return _block_colours(d), c
            except (OSError, ValueError, KeyError, TypeError):
                continue
    return None, None


def _hashes(o, out: list):
    if isinstance(o, str) and len(o) == 12 and all(ch in "0123456789abcdef" for ch in o):
        out.append(o)
    elif isinstance(o, (list, dict)):
        for v in (o.values() if isinstance(o, dict) else o):
            _hashes(v, out)


def _block_colours(d) -> dict:
    geoms, out = d["geoms"], {}
    for name, spec in d["blocks"].items():
        hs = []
        _hashes(spec, hs)
        for h in hs:                      # the first variant that draws anything
            px = []
            for box in (geoms.get(h) or [[]])[0] or []:
                for face in box[1] if len(box) > 1 else []:
                    if isinstance(face, list) and len(face) == 4 and face[3] > 0:
                        px.append(face[:3])
            if px:
                out[name] = tuple(sum(p[i] for p in px) / len(px) for i in range(3))
                break
    return out


def _hex(h: str):
    h = h.lstrip("#")
    if len(h) != 6:
        raise ValueError(f"colour {h!r} is not #rrggbb")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _dist(a, b) -> float:
    return math.dist(a, b)


# ---- the palette --------------------------------------------------------------------------------------------------

def load_palette(p: Path) -> dict:
    d = json.loads(p.read_text(encoding="utf-8-sig"))     # a BOM from PowerShell is still a palette
    if not isinstance(d, dict) or not isinstance(d.get("roles"), dict) or not d["roles"]:
        raise ValueError(f"{p}: needs a non-empty 'roles' object")
    for role, ids in d["roles"].items():
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise ValueError(f"{p}: role {role!r} must be a list of block ids")
    for k in ("allowed", "banned", "templates", "processors"):
        if k in d and not (isinstance(d[k], list) and all(isinstance(i, str) for i in d[k])):
            raise ValueError(f"{p}: '{k}' must be a list of strings")
    tol = d.get("tolerance", 60)
    if isinstance(tol, bool) or not isinstance(tol, (int, float)) or tol < 0:
        raise ValueError(f"{p}: 'tolerance' must be a number 0 or more, not {tol!r}")
    d["_swatches"] = {n: _hex(h) for n, h in (d.get("colours") or {}).items()}
    d["_path"] = p
    return d


def _norm(i: str) -> str:
    return i if ":" in i else "minecraft:" + i


def _match(block: str, pats) -> bool:
    return any(fnmatch.fnmatchcase(block, _norm(p)) for p in pats)


def find_palettes(src: Path) -> list:
    """design/palette.json and design/<name>/palette.json; never a copy parked in old/, archive/ or _x/."""
    d = (src.parent if src.is_file() else src) / "design"
    if not d.is_dir():
        return []
    subs = [s / "palette.json" for s in sorted(d.iterdir())
            if s.is_dir() and s.name.lower() not in SKIP_DIRS and not s.name.startswith((".", "_"))]
    return [f for f in [d / "palette.json"] + subs if f.is_file()]


def covers(pal: dict, key: str) -> bool:
    return any(fnmatch.fnmatchcase(tid_of(key), g) for g in pal.get("templates") or ["*"])


def uncovered(temps: dict, pals: list) -> list:
    """Templates no palette's `templates` glob covers: they would otherwise go unchecked."""
    return sorted(k for k in temps if not any(covers(p, k) for p in pals))


def census(temps: dict, procs: dict, pal: dict) -> dict:
    """{block: cells} over the templates (and processor outputs) this palette covers."""
    pg = pal.get("processors") or ["*"]
    counts, covered = {}, 0
    for tid, c in temps.items():
        if covers(pal, tid):
            covered += 1
            for b, n in c.items():
                counts[b] = counts.get(b, 0) + n
    for pid, outs in procs.items():
        if any(fnmatch.fnmatchcase(pid, g) for g in pg):
            for b in outs:
                counts.setdefault(b, 0)         # 0 cells: it appears only when the processor runs
    return counts, covered


def check(temps, procs, pal, colours) -> list:
    rows = []
    name = pal.get("name") or pal["_path"].parent.name
    counts, covered = census(temps, procs, pal)
    if not covered:
        return [("FAIL", f"{name}: no template matches {pal.get('templates')}: the census looked at nothing")]
    role_pats = [p for ids in pal["roles"].values() for p in ids]
    allowed, banned = pal.get("allowed") or [], pal.get("banned") or []
    solid = sum(n for b, n in counts.items() if b not in ALWAYS) or 1
    bad = []
    for b in sorted(counts):
        if b in ALWAYS:
            continue
        if _match(b, banned):
            bad.append((b, "banned"))
        elif not (_match(b, role_pats) or _match(b, allowed)):
            bad.append((b, "not in the palette"))
    for b, why in bad:
        n = counts[b]
        where = f"{n} cells, {n / solid:.1%}" if n else "from a processor"
        tl = sorted(t for t, c in temps.items() if b in c and covers(pal, t))[:3]
        rows.append(("FAIL", f"{name}: {b} {why} ({where}; e.g. {', '.join(tl) or 'processor output'})"))
    if not bad:
        rows.append(("PASS", f"{name}: all {len(counts) - len(ALWAYS & set(counts))} blocks in {covered} templates are in the palette"))
    nrole = len(set(role_pats))
    rows.append(("WARN" if nrole < MIN_ROLE_BLOCKS else "PASS",
                 f"{name}: {nrole} role blocks in {len(pal['roles'])} roles" + (f" (under {MIN_ROLE_BLOCKS})" if nrole < MIN_ROLE_BLOCKS else "")))
    unused = [p for p in role_pats if not any(fnmatch.fnmatchcase(b, _norm(p)) for b in counts)]
    if unused:
        rows.append(("INFO", f"{name}: declared but not built: {', '.join(unused[:8])}{' ...' if len(unused) > 8 else ''}"))
    rows += colour_rows(name, counts, solid, pal, role_pats, colours)
    return rows


def colour_rows(name, counts, solid, pal, role_pats, colours) -> list:
    sw = pal["_swatches"]
    if colours is None:
        return [("SKIP", f"{name}: colour: no block colour table (--colours or the block_colours setting)")]
    roled = [(b, n) for b, n in counts.items() if n and b not in ALWAYS and _match(b, role_pats)]
    used = [(b, n) for b, n in roled if b in colours]
    rows = []
    blind = [(b, n) for b, n in roled if b not in colours and n / solid >= COLOUR_SHARE]
    if blind:
        rows.append(("WARN", f"{name}: colour: {len(blind)} role block(s) of {COLOUR_SHARE:.0%}+ have no known colour, "
                             f"unchecked ({sum(n for _, n in blind) / solid:.0%} of solids): "
                             + ", ".join(b for b, _ in sorted(blind, key=lambda t: -t[1])[:5])))
    if not sw:
        rows.append(("WARN", f"{name}: colour: the palette declares no 'colours' swatches"))
    else:
        tol = float(pal.get("tolerance", 60))
        share = {s: 0 for s in sw}
        for b, n in used:
            s, d = min(((s, _dist(colours[b], c)) for s, c in sw.items()), key=lambda t: t[1])
            if d <= tol:
                share[s] += n
            elif n / solid >= COLOUR_SHARE:
                rows.append(("FAIL", f"{name}: colour: {b} ({n / solid:.1%}) is {d:.0f} from the nearest swatch '{s}', over {tol:.0f}"))
        mix = ", ".join(f"{s} {v / solid:.0%}" for s, v in sorted(share.items(), key=lambda t: -t[1]))
        rows.append(("INFO", f"{name}: colour mix (share of solids): {mix}"))
        if not any(r[0] == "FAIL" for r in rows):
            rows.append(("PASS", f"{name}: colour: every role block of {COLOUR_SHARE:.0%}+ with a known colour sits "
                                 f"within {tol:.0f} of a swatch"))
    # 4+ different blocks of near-identical tone, each a real share of the build
    big = [(b, n) for b, n in used if n / solid >= PATCH_SHARE]
    best = []
    for b, _ in big:
        near = [o for o, _ in big if _dist(colours[b], colours[o]) <= PATCH_DIST]
        if len(near) > len(best):
            best = near
    if len(best) >= PATCH_COUNT:
        rows.append(("WARN", f"{name}: patchwork: {len(best)} near-identical tones each {PATCH_SHARE:.0%}+ (look at them "
                             f"from eye level): {', '.join(sorted(best))}"))
    return rows


def check_all(temps, procs, pals, colours) -> list:
    """Every palette's rows, plus a FAIL for templates no palette covers (main and framework_check row 16.census)."""
    rows = [r for pal in pals for r in check(temps, procs, pal, colours)]
    left = uncovered(temps, pals)
    if left:
        rows.append(("FAIL", f"{len(left)} template(s) covered by no palette's 'templates', so never checked: "
                             f"{', '.join(left[:5])}{' ...' if len(left) > 5 else ''}"))
    return rows


def init(temps, procs, colours) -> dict:
    counts = {}
    for c in temps.values():
        for b, n in c.items():
            counts[b] = counts.get(b, 0) + n
    for outs in procs.values():
        for b in outs:
            counts.setdefault(b, 0)
    blocks = sorted((b for b in counts if b not in ALWAYS), key=lambda b: -counts[b])
    allowed = [b for b in blocks if _match(b, UTILITY)]
    roles = [b for b in blocks if b not in allowed]
    out = {"name": "", "templates": ["*"],
           "roles": {"UNSORTED - split into roles (primary wall, trim, roof, accent, detail, light, ground, weathering)": roles},
           "allowed": allowed, "banned": [], "colours": {}, "tolerance": 60}
    if colours:
        for b in [b for b in roles if b in colours][:8]:
            out["colours"][b.split(":")[-1]] = "#%02x%02x%02x" % tuple(int(round(v)) for v in colours[b])
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="palette_census.py", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("check", "init", "show"):
        p = sub.add_parser(n)
        p.add_argument("pack", type=Path)
        p.add_argument("--colours", help="block colour table, blocks-<version>.json")
        if n == "check":
            p.add_argument("--palette", type=Path, action="append",
                           help="palette.json (repeatable); default every design/**/palette.json beside the pack")
        if n == "init":
            p.add_argument("--out", type=Path, help="write here instead of printing")
    a = ap.parse_args(argv)
    try:
        temps, procs = read_pack(a.pack)
    except Exception as e:  # noqa: BLE001 - any unreadable input is exit 2, never a pass
        print(f"{TAG} ERROR: cannot read {a.pack}: {e}")
        return 2
    if not temps:
        print(f"{TAG} ERROR: no templates (data/*/structure/*.nbt, or any .nbt in a folder) in {a.pack}")
        return 2
    try:
        colours, ctab = colour_table(a.colours)
    except Exception as e:  # noqa: BLE001 - an explicit table that cannot be read is never a silent fallback
        print(f"{TAG} ERROR: cannot read colour table {a.colours}: {e}")
        return 2
    if a.cmd == "show":
        counts = {}
        for c in temps.values():
            for b, n in c.items():
                counts[b] = counts.get(b, 0) + n
        tot = sum(n for b, n in counts.items() if b not in ALWAYS) or 1
        for b in sorted(counts, key=lambda b: -counts[b]):
            if b not in ALWAYS:
                print(f"{counts[b]:>8} {counts[b] / tot:6.1%}  {b}")
        return 0
    if a.cmd == "init":
        text = json.dumps(init(temps, procs, colours), indent=2) + "\n"
        if a.out:
            a.out.parent.mkdir(parents=True, exist_ok=True)
            a.out.write_text(text, encoding="utf-8")
            print(f"{TAG} wrote {a.out}: sort the UNSORTED role into real roles before it means anything")
        else:
            print(text, end="")
        return 0
    paths = a.palette or find_palettes(a.pack)
    if not paths:
        print(f"{TAG} FAIL: no palette.json (give --palette, or write design/palette.json; 'init' starts one)")
        return 1
    pals = []
    for p in paths:
        try:
            pals.append(load_palette(p))
        except Exception as e:  # noqa: BLE001
            print(f"{TAG} ERROR: palette {p}: {e}")
            return 2
    rows = check_all(temps, procs, pals, colours)
    print(f"{TAG} {a.pack.name}: {len(temps)} templates, {len(paths)} palette(s), colours from {ctab or 'nowhere'}")
    for st, msg in rows:
        print(f"{st:5} {msg}")
    n = {s: sum(1 for st, _ in rows if st == s) for s in ("FAIL", "WARN", "SKIP")}
    print(f"{TAG} {'FAIL' if n['FAIL'] else 'PASS'}: {n['FAIL']} FAIL, {n['WARN']} WARN, {n['SKIP']} SKIP (not checked)")
    return 1 if n["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
