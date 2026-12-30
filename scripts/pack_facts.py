"""Read a pack zip: its structures, and what its functions summon and give. dp_test init drafts a test file
from it."""
from __future__ import annotations

import hashlib
import json
import re
import zipfile
from collections import defaultdict
from pathlib import Path



# ---------------------------------------------------------------------------------------------------------- SNBT
class SnbtError(ValueError):
    pass
ESC = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "s": " ", "\\": "\\", "'": "'", '"': '"'}
KEY = re.compile(r"[A-Za-z0-9_\-.+]+")          # a bare key never holds ':'
VAL = re.compile(r"[A-Za-z0-9_\-.+:]+")         # a bare value may (minecraft:stone)


def snbt(text: str, i: int = 0):
    """Parse one SNBT value starting at text[i]. Returns (value, end). Numbers keep their value; suffixes dropped."""
    def ws(j):
        while j < len(text) and text[j] in " \t\r\n":
            j += 1
        return j

    def value(j):
        j = ws(j)
        if j >= len(text):
            raise SnbtError("unexpected end")
        c = text[j]
        if c == "{":
            out, j = {}, ws(j + 1)
            if j < len(text) and text[j] == "}":
                return out, j + 1
            while True:
                j = ws(j)
                key, j = (quoted(j) if text[j] in "\"'" else bare(j, KEY))
                j = ws(j)
                if text[j] != ":":
                    raise SnbtError(f"':' expected at {j}")
                out[key], j = value(j + 1)
                j = ws(j)
                if text[j] == ",":
                    j += 1
                    continue
                if text[j] == "}":
                    return out, j + 1
                raise SnbtError(f"',' or '}}' expected at {j}")
        if c == "[":
            j = ws(j + 1)
            if re.match(r"[BIL];", text[j:j + 2]):
                j += 2
            out = []
            j = ws(j)
            if text[j] == "]":
                return out, j + 1
            while True:
                v, j = value(j)
                out.append(v)
                j = ws(j)
                if text[j] == ",":
                    j += 1
                    continue
                if text[j] == "]":
                    return out, j + 1
                raise SnbtError(f"',' or ']' expected at {j}")
        if c in "\"'":
            return quoted(j)
        tok, j = bare(j)
        return number(tok), j

    def quoted(j):
        q, j, out = text[j], j + 1, []
        while j < len(text):
            c = text[j]
            if c == "\\" and j + 1 < len(text):              # SNBT escapes (\n read as 'n')
                e = text[j + 1]
                if e in ESC:
                    out.append(ESC[e])
                    j += 2
                elif e in "xuU":
                    n = {"x": 2, "u": 4, "U": 8}[e]
                    hexd = text[j + 2:j + 2 + n]
                    if re.fullmatch(r"[0-9A-Fa-f]{%d}" % n, hexd):
                        out.append(chr(int(hexd, 16)))
                        j += 2 + n
                    else:
                        out.append(e)
                        j += 2
                else:
                    out.append(e)
                    j += 2
                continue
            if c == q:
                return "".join(out), j + 1
            out.append(c)
            j += 1
        raise SnbtError("unterminated string")

    def bare(j, pat=None):
        m = (pat or VAL).match(text, j)
        if not m:
            raise SnbtError(f"token expected at {j}: {text[j:j + 20]!r}")
        return m.group(0), m.end()

    def number(tok):
        if tok in ("true", "false"):
            return tok == "true"
        h = re.fullmatch(r"([+-]?)0[xX]([0-9A-Fa-f_]+)(?:[us]?[bBsSiIlL])?", tok)       # 26.x hex literals
        if h:
            return int(h.group(1) + h.group(2).replace("_", ""), 16)
        m = re.fullmatch(r"([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)([bBsSlLfFdD]?)", tok)
        if not m:
            return tok
        v = float(m.group(1))
        suffix = m.group(2)
        return int(v) if v.is_integer() and "." not in m.group(1) and "e" not in m.group(1).lower() and suffix not in ("f", "F", "d", "D") else v

    return value(i)


def snbt_after(line: str, start: int):
    """The first SNBT compound at or after `start` in a command line, or None."""
    j = line.find("{", start)
    if j < 0:
        return None
    try:
        return snbt(line, j)[0]
    except (SnbtError, IndexError):
        return None


# ---------------------------------------------------------------------------------------------------------- text
def plain(comp) -> str:
    """Plain text of a text component (string, list, {text|translate|extra}); a JSON string is parsed first."""
    if comp is None:
        return ""
    if isinstance(comp, str):
        s = comp.strip()
        if s[:1] in "{[\"":
            try:
                return plain(json.loads(s))
            except ValueError:
                pass
        return comp
    if isinstance(comp, list):
        return "".join(plain(c) for c in comp)
    if isinstance(comp, dict):
        # a translate key shows its fallback when the game has no such key
        out = str(comp.get("text", comp.get("fallback", comp.get("translate", comp.get("raw", "")))))
        if isinstance(comp.get("raw"), (dict, list)):
            out = plain(comp["raw"])
        return out + "".join(plain(c) for c in comp.get("extra", []))
    return str(comp)


def short(rid: str) -> str:
    return rid.split(":", 1)[-1] if isinstance(rid, str) else str(rid)


def nice(rid: str) -> str:
    """minecraft:netherite_scrap -> Netherite Scrap (vanilla ids); a pack id keeps its namespace."""
    if not isinstance(rid, str):
        return str(rid)
    ns, _, p = rid.partition(":") if ":" in rid else ("minecraft", "", rid)
    name = p.split("/")[-1].replace("_", " ").title()
    return name if ns == "minecraft" else f"{name} ({ns})"


def _n(v):
    return str(int(v)) if isinstance(v, (int, float)) and float(v).is_integer() else str(v)


# ------------------------------------------------------------------------------------------------- conditions
def as_list(x):
    return [] if x is None else (x if isinstance(x, list) else [x])
# ------------------------------------------------------------------------------------------------- modifiers
ATTR = re.compile(r"minecraft:(?:generic\.)?")


# ------------------------------------------------------------------------------------------------- the pack
def content_digest(path, skip=()) -> str:
    """MCDDD certify.content_digest: sha256 over sorted 'name NUL sha256(member)' lines, every member except .mcddd/
    and directories - so rezipping does not change it and editing any file does."""
    entries = []
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            name = info.filename.replace("\\", "/")
            if info.is_dir() or name.startswith(".mcddd/") or name in skip:
                continue
            entries.append((name, hashlib.sha256(z.read(info)).hexdigest()))
    d = hashlib.sha256()
    for name, member in sorted(entries):
        d.update(f"{name}\0{member}\n".encode("utf-8"))
    return d.hexdigest()


class Pack:
    def __init__(self, zips: list):
        self.files: dict = {}
        self.sources = []
        for z in zips:
            raw = Path(z).read_bytes()
            self.sources.append({"zip": Path(z).name, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
                                 # MCDDD's own content digest (certify.content_digest), with and without WIKI.md, so a
                                 # certificate can be matched to this build by content, not by name
                                 "content_sha256": content_digest(z),
                                 "content_sha256_without_wiki": content_digest(z, skip=("WIKI.md",))})
            with zipfile.ZipFile(z) as zf:
                for n in zf.namelist():
                    if not n.endswith("/"):
                        self.files.setdefault(n, zf.read(n))
        self.json_cache = {}

    def names(self, registry: str):
        """{id: path} for data/<ns>/<registry>/<path>.json (or .nbt / .mcfunction)."""
        out = {}
        for n in sorted(self.files):
            p = n.split("/")
            if len(p) < 4 or p[0] != "data":
                continue
            reg = registry.split("/")
            if p[2:2 + len(reg)] != reg:
                continue
            rest = "/".join(p[2 + len(reg):])
            stem = rest.rsplit(".", 1)[0]
            out[f"{p[1]}:{stem}"] = n
        return out

    def json(self, name: str):
        if name not in self.json_cache:
            self.json_cache[name] = json.loads(self.files[name].decode("utf-8"))
        return self.json_cache[name]

    def tag(self, registry: str, tid: str, seen=None) -> list:
        """Values of a pack tag, nested pack tags resolved; a vanilla tag stays as '#minecraft:...'."""
        tid = tid.lstrip("#")
        seen = seen or set()
        if tid in seen:
            return []
        seen.add(tid)
        ns, _, p = tid.partition(":")
        n = f"data/{ns}/tags/{registry}/{p}.json"
        if n not in self.files:
            return ["#" + tid]
        out = []
        for v in self.json(n).get("values", []):
            v = v.get("id") if isinstance(v, dict) else v
            out += self.tag(registry, v, seen) if v.startswith("#") else [v]
        return sorted(set(out))
# ------------------------------------------------------------------------------------------------- users
LOOT_CMD = re.compile(r"\bloot\s+(?:give|spawn|insert|replace)\b.*?\bloot\s+([a-z0-9_.-]+:[a-z0-9_/.-]+)")
DLT = re.compile(r"""DeathLootTable(?:\s*:\s*|\s+set\s+value\s+)["']?([a-z0-9_.-]+:[a-z0-9_/.-]+)""")
SUMMON = re.compile(r"\bsummon\s+([a-z0-9_.-]+:[a-z0-9_/.-]+|[a-z_]+)")
TYPE_SEL = re.compile(r"type=([a-z0-9_.:-]+)")


def functions(pack: Pack) -> dict:
    return {fid: logical(pack.files[n].decode("utf-8", "replace").splitlines()) for fid, n in pack.names("function").items()}


def logical(lines: list) -> list:
    """mcfunction joins a line ending in a backslash to the next (leading spaces of the next dropped). The joined command
    stands at its FIRST line's number and the lines it swallowed become blank, so every line number still points at the
    source (one pack's 12 boss summons span 75 continued lines)."""
    # The game joins BEFORE it looks for '#', so a comment line ending in a backslash swallows the next line too, and a
    # function whose last line ends in one does not load at all (CommandFunction.fromLines).
    out, i = [], 0
    while i < len(lines):
        k = i
        while lines[k].rstrip().endswith("\\") and k + 1 < len(lines):
            k += 1
        if lines[k].rstrip().endswith("\\"):                    # the last line continues into nothing
            out.append("# (the game refuses this function: its last line ends in a backslash)")
            out += [""] * (len(lines) - i - 1)
            return out
        if k > i:
            joined = lines[i].rstrip()[:-1]
            for j in range(i + 1, k + 1):
                nxt = lines[j].strip()
                joined += nxt[:-1] if (j < k and nxt.endswith("\\")) else nxt
            out.append(joined)
            out += [""] * (k - i)
            i = k + 1
            continue
        out.append(lines[i])
        i += 1
    return out


def scan_functions(pack: Pack, fns: dict) -> dict:
    """Per function: loot commands, DeathLootTable lines, bossbars, named summons with attributes/gear/effects, spoken
    lines, effects given and villager offers."""
    out = {}
    for fid, lines in sorted(fns.items()):
        info = defaultdict(list)
        slots, added = {}, None                          # loot put in a hand slot; the offer last added here
        for ln_no, ln in enumerate(lines, 1):
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            where = f"{fid}:{ln_no}"
            for m in LOOT_CMD.finditer(s):
                info["loot"].append({"table": m.group(1), "at": where})
            for m in DLT.finditer(s):
                ent = None
                sm = SUMMON.search(s)
                if sm and sm.start() < m.start():
                    ent = sm.group(1) if ":" in sm.group(1) else "minecraft:" + sm.group(1)
                else:
                    # the entity the command runs on is the LAST type= before it, not the first: in
                    # `execute as @e[type=marker] ... as @e[type=evoker] run data modify ...` it is the evoker
                    ts = TYPE_SEL.findall(s[:m.start()])
                    ent = ts[-1] if ts else None
                info["death_loot"].append({"table": m.group(1), "entity": ent, "at": where})
            # loot placed in a block by a command: `setblock`/`fill` with a LootTable or a vault's config.loot_table,
            # `data merge|modify block ... LootTable`
            # Only the command that RUNS counts (after the last ` run `), not an `execute if block ...{LootTable:...}` test,
            # nor a `fill ... replace <filter>` filter, nor text; a spawner's DeathLootTable is not a block's loot.
            cmd = s.rsplit(" run ", 1)[-1].lstrip("$").strip()
            if re.match(r"(?:setblock|fill|data\s+(?:merge|modify)\s+block)\b", cmd):
                if cmd.startswith("fill") and " replace " in cmd:
                    cmd = cmd.split(" replace ", 1)[0]
                blk = re.match(r"(?:setblock|fill)\s+(?:\S+\s+){3,6}?([a-z0-9_.-]+:[a-z0-9_/.-]+)", cmd)
                tables = [m.group(1) for m in re.finditer(
                    r"""(?<![A-Za-z])(?:LootTable|loot_table)["']?\s*(?::|\s+set\s+value)\s*["']?([a-z0-9_.-]+:[a-z0-9_/.-]+)""", cmd)]
                tables += [m.group(1) for m in re.finditer(
                    r"""loot_tables_to_eject\s*:\s*\[\s*\{[^\]]*?data\s*:\s*["']?([a-z0-9_.-]+:[a-z0-9_/.-]+)""", cmd)]
                key = None
                km = re.search(r"key_item\s*:\s*(\{)", cmd)
                if km:
                    kv = snbt_after(cmd, km.start(1))
                    key = (_stack(kv) or {}).get("name") or (_stack(kv) or {}).get("item")
                for t_ in tables:
                    info["block_loot"].append({"table": t_, "block": blk.group(1) if blk else None, "at": where,
                                               **({"key": key} if key else {})})
            m = re.search(r"\bbossbar\s+add\s+(\S+)\s+(.+)$", s)
            if m:
                info["bossbar"].append({"id": m.group(1), "name": plain(_val(m.group(2))), "at": where})
            m = re.search(r"\bbossbar\s+set\s+(\S+)\s+(color|max|style|name)\s+(.+)$", s)
            if m:
                v = m.group(3)
                info["bossbar_set"].append({"id": m.group(1), m.group(2): plain(_val(v)) if m.group(2) == "name" else v, "at": where})
            sm = SUMMON.search(s)
            if sm:
                nb = snbt_after(s, sm.end())
                ent = {"entity": sm.group(1) if ":" in sm.group(1) else "minecraft:" + sm.group(1), "at": where}
                if isinstance(nb, dict):
                    ent.update(entity_facts(nb))
                if len(ent) > 2 or not ent["entity"].endswith(("marker", "item_display", "block_display", "text_display",
                                                                 "interaction", "area_effect_cloud")):
                    info["summon"].append(ent)
            m = re.search(r"\battribute\s+(\S+)\s+([a-z0-9_.:-]+)\s+base\s+set\s+(\S+)", s)
            if m:
                info["attribute"].append({"target": m.group(1), "attribute": ATTR.sub("", m.group(2)), "value": m.group(3), "at": where})
            m = re.search(r"\beffect\s+give\s+(\S+)\s+([a-z0-9_.:-]+)(?:\s+(\S+))?(?:\s+(\d+))?", s)
            if m:
                info["effect"].append({"target": m.group(1), "effect": nice(m.group(2)), "seconds": m.group(3),
                                       "amplifier": m.group(4), "at": where})
            m = re.search(r"\b(tellraw|title)\s+(\S+)\s+(?:(title|subtitle|actionbar)\s+)?([\[{\"].*)$", s)
            if m:
                txt = plain(_val(m.group(4))).strip()
                if txt:
                    info["says"].append({"how": m.group(1) + (" " + m.group(3) if m.group(3) else ""), "text": txt, "at": where})
            k = s.find("Offers")
            if k >= 0:
                # `summon ... {Offers:{Recipes:[...]}}` and `data modify entity @s Offers set value {Recipes:[...]}` alike:
                # the first compound after the word is the Offers value
                am = OFFER_ADD.search(s)
                mf = OFFER_FROM.search(s)
                nb = None if (am or mf) else snbt_after(s, k)
                if isinstance(nb, dict) and "Recipes" in nb:
                    info["offers"] += [dict(o, at=where) for o in offers_of(nb)]
                elif am:
                    # `data modify entity ... Offers.Recipes append|prepend|insert N value
                    # {recipe}` adds one recipe; anchored on the verb and an entity target, so a check, a remove or a
                    # storage write that names a recipe is not an offer. A macro's recipe is a template: not read.
                    try:
                        v = None if "$(" in s[am.end():] else snbt(s[am.end():])[0]
                    except (SnbtError, IndexError):
                        v = None
                    if isinstance(v, dict):
                        o = dict(offers_of({"Recipes": [v]})[0], at=where)
                        info["offers"].append(o)
                        added = o
                    else:
                        info["offers_unread"].append(where)
                elif mf and added is not None and mf.group(3) in slots:
                    # the added recipe's stack is a placeholder that this line replaces with the
                    # item the function looted into that hand slot
                    st = added.get(mf.group(2)) or {}
                    added[mf.group(2)] = {"item": st.get("item"), "count": st.get("count", 1), "from_table": slots[mf.group(3)]}
            lr = LOOT_HAND.search(s)
            if lr:
                slots[lr.group(1)] = lr.group(2)
        if info:
            if ADMIN.search(fid):
                info["admin"] = True                     # an operator's tool, not something a player meets
            out[fid] = dict(info)
    return out
ADMIN = re.compile(r"(?:^|[:/])(?:admin|debug|dev|test|tests|tools?)(?:/|$)")
#: a recipe added to an entity's offers; a stack later replaced from a hand slot; the
# loot put in that slot
_ENT = r"data\s+modify\s+entity\s+(?:@[a-z](?:\[[^\]]*\])?|[0-9a-f-]{36}|[A-Za-z0-9_]{1,16})\s+"
OFFER_ADD = re.compile(_ENT + r"Offers\.Recipes\s+(?:append|prepend|insert\s+-?\d+)\s+value\s+")
OFFER_FROM = re.compile(_ENT + r"Offers\.Recipes\[(-?\d+)\]\.(sell|buy|buyB)\s+(?:merge|set)\s+from\s+entity\s+@s\s+"
                        r"equipment\.(mainhand|offhand)\b")
LOOT_HAND = re.compile(r"\bloot\s+replace\s+entity\s+@s\s+weapon\.(mainhand|offhand)\s+loot\s+([a-z0-9_.-]+:[a-z0-9_./-]+)")


def _val(text: str):
    text = text.strip()
    try:
        return json.loads(text)
    except ValueError:
        try:
            return snbt(text)[0]
        except (SnbtError, IndexError):
            return text


def _stack(s):
    if not isinstance(s, dict):
        return None
    comps = s.get("components") or {}
    name = None
    for k in ("minecraft:item_name", "minecraft:custom_name", "item_name", "custom_name"):
        if k in comps:
            name = plain(comps[k])
    return {"item": s.get("id"), "count": s.get("count", s.get("Count", 1)), **({"name": name} if name else {})}


def entity_facts(nb: dict) -> dict:
    """What a player would care about in a summon's NBT. A 26.3 command's HandItems/ArmorItems are ignored by the game,
    so they are not gear; they are kept as `legacy_ignored` for a warning (7)."""
    out = {}
    if "CustomName" in nb:
        out["name"] = plain(nb["CustomName"])
    for a in as_list(nb.get("attributes", nb.get("Attributes"))):
        if isinstance(a, dict):
            out.setdefault("attributes", {})[ATTR.sub("", str(a.get("id", a.get("Name", ""))))] = a.get("base", a.get("Base"))
    if "Health" in nb:
        out["health"] = nb["Health"]
    eq = nb.get("equipment")
    if isinstance(eq, dict):
        out["gear"] = {k: _stack(v) for k, v in sorted(eq.items()) if isinstance(v, dict)}
    old = [k for k, _c, _s in LEGACY_GEAR if any(isinstance(v, dict) and v.get("id") for v in as_list(nb.get(k)))]
    old += [k for k, _s, _c in LEGACY_SINGLE if isinstance(nb.get(k), dict) and nb[k].get("id")]
    if old:
        out["legacy_ignored"] = old
    for e in as_list(nb.get("active_effects", nb.get("ActiveEffects"))):
        if isinstance(e, dict):
            out.setdefault("effects", []).append({"effect": nice(e.get("id", e.get("Id"))), "amplifier": e.get("amplifier", e.get("Amplifier", 0)),
                                                  "duration": e.get("duration", e.get("Duration"))})
    if "DeathLootTable" in nb:
        out["death_loot"] = nb["DeathLootTable"]
    if nb.get("Tags"):
        out["tags"] = list(nb["Tags"])
    if "Passengers" in nb:
        out["passengers"] = [entity_facts(p) | {"entity": p.get("id")} for p in as_list(nb["Passengers"])
                             if isinstance(p, dict)]
    return out
LEGACY_GEAR = (("HandItems", "HandDropChances", ("mainhand", "offhand")),
               ("ArmorItems", "ArmorDropChances", ("feet", "legs", "chest", "head")))
# single legacy stacks EquipmentFormatFix also moves into `equipment`: key, slot, its chance key
LEGACY_SINGLE = (("body_armor_item", "body", "body_armor_drop_chance"), ("SaddleItem", "saddle", None))


def _offer_stack(s):
    """An offer's stack, named by its written book's title when it has no other name, so different books are different
    offers (- see docs/TC/records//tc_record.html)."""
    st = _stack(s)
    if st and "name" not in st:
        comps = s.get("components") or {}
        wb = comps.get("minecraft:written_book_content") or comps.get("written_book_content")
        title = plain(wb.get("title")) if isinstance(wb, dict) and wb.get("title") else ""
        if title:
            st["name"] = title
    return st


def offers_of(nb: dict) -> list:
    """A trader's Offers.Recipes, in one shape for function summons and template traders alike."""
    return [{"buy": _offer_stack(r.get("buy")), "buyB": _offer_stack(r.get("buyB")), "sell": _offer_stack(r.get("sell")),
             "max_uses": r.get("maxUses"), **({"uses": r["uses"]} if r.get("uses") is not None else {})}
            for r in as_list((nb or {}).get("Recipes")) if isinstance(r, dict)]


# ------------------------------------------------------------------------------------------------- worldgen
def structures(pack: Pack) -> dict:
    out = {}
    for sid, n in pack.names("worldgen/structure").items():
        s = pack.json(n)
        b = s.get("biomes")
        biomes = pack.tag("worldgen/biome", b) if isinstance(b, str) and b.startswith("#") else as_list(b)
        out[sid] = {"type": short(s.get("type", "")), "biomes": biomes, "start_pool": s.get("start_pool"),
                    "size": s.get("size"), "max_distance_from_center": s.get("max_distance_from_center"),
                    "step": s.get("step"), "terrain_adaptation": s.get("terrain_adaptation"),
                    "start_height": s.get("start_height"), "project_start_to_heightmap": s.get("project_start_to_heightmap"),
                    "spawn_overrides": {cat: [{"mob": x.get("type"), "weight": x.get("weight"),
                                               "group": f"{x.get('minCount')}-{x.get('maxCount')}"}
                                              for x in as_list((v or {}).get("spawns"))]
                                        for cat, v in sorted((s.get("spawn_overrides") or {}).items())}}
    return out
# ------------------------------------------------------------------------------------------------- worldgen
# biomes, dimensions and world types, features, carvers, terrain, recipes and item modifiers - the
# docstring's old "Not in v1" list,
# read from released packs.
# Game rules below are read from the 26.3 server's bytecode.
STEPS = ("raw generation", "lakes", "local modifications", "underground structures", "surface structures",
         "strongholds", "underground ores", "underground decoration", "fluid springs", "vegetal decoration",
         "top layer modification")                  # GenerationStep.Decoration, the order a biome lists its features in
SNOW_BELOW = 0.15            # Biome.warmEnoughToRain: temperature >= 0.15 rains, below it snows (bytecode)
SNOW_PER_BLOCK = 0.05 / 40   # getHeightAdjustedTemperature: above sea level + 17 each block up is this much colder
SEA_DEFAULT, TOP_DEFAULT = 63, 320                 # the vanilla overworld's sea level and build top
FILTERS = {"biome", "block_predicate_filter", "environment_scan", "surface_water_depth_filter",
           "surface_relative_threshold_filter"}             # skip a try where it does not fit
VARIABLE_COUNTS = {"count_on_every_layer", "noise_based_count", "noise_threshold_count", "carving_mask"}
QUIET = {"in_square", "random_offset", "offset"}    # move a try; never add or drop one (fixed_placement does:)
HEIGHTMAP_WORDS = {"OCEAN_FLOOR": "on the ground or the sea floor", "OCEAN_FLOOR_WG": "on the ground or the sea floor",
                   "MOTION_BLOCKING_NO_LEAVES": "on the ground, under any leaves"}
NOT_PLACED = {"predicate", "predicates", "target", "replaceable", "can_grow_through", "allowed_search_condition",
              "placement", "can_place_on", "can_replace", "below_trunk_provider"}   # tests, not placed blocks
REF_KEYS = {"feature", "default", "vegetation_feature"}     # a string here names another feature


def _jnames(pack: Pack, registry: str) -> dict:
    """pack.names() for a JSON registry: only .json files, as the game reads (a README.txt in a
    biome folder must not stop the run)."""
    return {k: n for k, n in pack.names(registry).items() if n.endswith(".json")}


def _jload(pack: Pack, n: str):
    try:
        return pack.json(n)
    except (ValueError, UnicodeDecodeError):
        return None


def _av(att: dict, key: str):
    """An environment attribute's value: 26.3 may wrap it as {modifier, argument} (vanilla's ambient_particles)."""
    v = att.get(key)
    if isinstance(v, dict) and "argument" in v and "modifier" in v:
        return v["argument"]
    return v


def int_mean(p):
    """(lo, hi, mean) of an int provider. The mean is None where the game's distribution is not a plain average
    (biased_to_bottom, clamped_normal ...), so no number is guessed for it."""
    if isinstance(p, bool):
        return None, None, None
    if isinstance(p, (int, float)):
        return p, p, float(p)
    if not isinstance(p, dict):
        return None, None, None
    t = short(p.get("type", ""))
    if t == "constant":
        v = p.get("value")
        return (v, v, float(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) else (None, None, None)
    lo, hi = p.get("min_inclusive"), p.get("max_inclusive")
    ok = all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (lo, hi))
    if t == "uniform" and ok:
        return lo, hi, (lo + hi) / 2
    if t == "weighted_list":
        d = [(x.get("data"), x.get("weight", 1)) for x in as_list(p.get("distribution")) if isinstance(x, dict)]
        tot = sum(w for _, w in d if isinstance(w, (int, float)))
        ms = [int_mean(v) for v, _ in d]
        if d and tot and all(m[2] is not None for m in ms) and all(isinstance(w, (int, float)) for _, w in d):
            return min(m[0] for m in ms), max(m[1] for m in ms), sum(m[2] * w for m, (_, w) in zip(ms, d)) / tot
        return None, None, None
    if t == "clamped":                             # the source's range, cut to the clamp
        s = int_mean(p.get("source"))
        if not ok or s[0] is None:
            return (lo, hi, None) if ok else (None, None, None)
        a, b = max(lo, s[0]), min(hi, s[1])
        return a, b, (s[2] if s[0] >= lo and s[1] <= hi else None)
    if ok:                                         # a known range with an uneven spread: the range, no mean
        return lo, hi, None
    return None, None, None


def rng(lo, hi) -> str:
    if lo is None:
        return "varies"
    return _n(lo) if lo == hi else f"{_n(lo)}-{_n(hi)}"


def anchor_words(a) -> str:
    if isinstance(a, dict):
        for k, w in (("absolute", "y {}"), ("above_bottom", "{} above the bottom"), ("below_top", "{} below the top")):
            if k in a:
                return w.format(_n(a[k]))
    if isinstance(a, (int, float)) and not isinstance(a, bool):
        return f"y {_n(a)}"
    return "a height the facts cannot read"


def height_words(h) -> str:
    if not isinstance(h, dict) or ("type" not in h and any(k in h for k in ("absolute", "above_bottom", "below_top"))):
        return "at " + anchor_words(h)
    t = short(h.get("type", ""))
    if t == "constant":
        return "at " + anchor_words(h.get("value"))
    if t == "weighted_list":                       # never "from ? to ?"
        return "at heights picked from a weighted list"
    tail = {"trapezoid": ", most often in the middle", "biased_to_bottom": ", mostly low",
            "very_biased_to_bottom": ", mostly very low"}.get(t, "" if t == "uniform" else f" ({t.replace('_', ' ')})")
    return f"from {anchor_words(h.get('min_inclusive'))} to {anchor_words(h.get('max_inclusive'))}{tail}"


def placement(mods) -> dict:
    """A placed feature's modifiers: tries per chunk where they are fixed (count x 1/rarity) and whether that number
    is exact or an average, the filters that skip a try where it does not fit, and where it goes in words. An
    unknown, noise-driven or position-driven count gives no number."""
    tries, exact, words, filters, unknown, kinds = 1.0, True, [], [], [], []
    for m in as_list(mods):
        t = short(m.get("type", "")) if isinstance(m, dict) else str(m)
        kinds.append(t)
        if t == "count":
            lo, hi, mean = int_mean(m.get("count"))
            tries = None if mean is None or tries is None else tries * mean
            exact = exact and lo is not None and lo == hi
        elif t == "rarity_filter":
            ch = m.get("chance")
            if isinstance(ch, int) and not isinstance(ch, bool) and ch > 0:
                tries = None if tries is None else tries / ch       # RarityFilter keeps a try with chance 1/chance
                exact = exact and ch == 1
                words.append(f"1 try in {ch} kept")
            else:
                tries = None
        elif t == "fixed_placement":               # only the listed spots that fall in the chunk
            n = len(as_list(m.get("positions")))
            tries = None
            words.append(f"at {n} fixed spot{'s' if n != 1 else ''}")
        elif t in VARIABLE_COUNTS:
            tries = None
            words.append({"count_on_every_layer": "on every layer", "carving_mask": "in carved-out spaces"}.get(
                t, "a count that varies with the terrain"))
        elif t == "height_range":
            words.append(height_words(m.get("height")))
        elif t == "heightmap":
            words.append(HEIGHTMAP_WORDS.get(m.get("heightmap"), "on the surface"))
        elif t in FILTERS:
            filters.append(t)
        elif t not in QUIET:
            unknown.append(t)
            tries = None
    return {"tries": tries, "exact": exact, "filters": sorted(set(filters)), "words": words, "unknown": unknown,
            "modifiers": kinds}


def feature_info(o, providers: dict | None = None) -> dict:
    """A configured feature: its kind, the blocks it names (tests and targets left out), the features it nests, and a
    weighted_random_selector's choices with their weights. (both, 1): a choice's `data` names a placed feature,
    unlike a weighted block provider's `data`, which names a block."""
    blocks, refs, weights = set(), set(), {}
    providers = providers or {}

    def block(v):
        blocks.update(providers.get(v) or [v])

    def walk(x, key=None):
        if isinstance(x, dict):
            bid = x.get("id") if isinstance(x.get("id"), str) else x.get("Name") if isinstance(x.get("Name"), str) else None
            if bid and ":" in bid:
                blocks.add(bid)
            for k, v in x.items():
                if k in NOT_PLACED:
                    continue
                if k in REF_KEYS and isinstance(v, str):
                    refs.add(v)
                elif isinstance(v, str) and ":" in v and (k in ("data", "to_place", "state") or k.endswith("_provider")):
                    block(v)                       # a block state or a block_state_provider id written as a string
                else:
                    walk(v, k)
        elif isinstance(x, list):
            for v in x:
                if isinstance(v, str) and key == "features":
                    refs.add(v)
                elif isinstance(v, dict) and key == "features" and "data" in v:      # a weighted_random_selector choice
                    d, w = v["data"], v.get("weight", 1)
                    if isinstance(d, str):
                        refs.add(d)
                        if isinstance(w, (int, float)) and not isinstance(w, bool):
                            weights[d] = weights.get(d, 0) + w
                    else:
                        walk(d, "feature")         # an inline placed feature
                    walk({k: u for k, u in v.items() if k not in ("data", "weight")}, key)
                else:
                    walk(v, key)
    walk(o)
    total = sum(weights.values())
    return {"type": short(o.get("type", "")) if isinstance(o, dict) else "?", "blocks": sorted(blocks),
            "nested": sorted(refs), **({"choices": {r: w / total for r, w in sorted(weights.items())}} if total else {})}


def _placed_feature(p, providers: dict) -> dict:
    ft = p.get("feature")
    return {"feature": ft if isinstance(ft, str) else None,
            **({"inline": feature_info(ft, providers)} if isinstance(ft, dict) else {}), **placement(p.get("placement"))}


def _music(att: dict, eff: dict) -> list:
    out = []
    bm = _av(att, "minecraft:audio/background_music")
    if isinstance(bm, dict):
        for k, v in sorted(bm.items()):
            if isinstance(v, dict) and isinstance(v.get("sound"), str):
                out.append({"when": k, "sound": v["sound"], "min_delay": v.get("min_delay"), "max_delay": v.get("max_delay")})
    m = eff.get("music")                                # the older shape
    for v in (m if isinstance(m, list) else [m] if m else []):
        v = v.get("data", v) if isinstance(v, dict) else v
        if isinstance(v, dict) and isinstance(v.get("sound"), str):
            out.append({"when": "default", "sound": v["sound"], "min_delay": v.get("min_delay"), "max_delay": v.get("max_delay")})
    return out


def _spawns(b: dict, att: dict) -> tuple:
    nm = att.get("minecraft:gameplay/natural_mob_spawns")
    cats, costs, mod = {}, {}, None
    if isinstance(nm, dict):
        arg = nm.get("argument", nm) if isinstance(nm.get("argument", nm), dict) else {}
        cats, costs, mod = arg.get("spawns_by_category") or {}, arg.get("spawn_costs") or {}, nm.get("modifier")
    elif isinstance(b.get("spawners"), dict):                              # the older shape
        cats = {k: [{"type": x.get("type"), "weight": x.get("weight"),
                     "count": {"type": "uniform", "min_inclusive": x.get("minCount"), "max_inclusive": x.get("maxCount")}}
                    for x in as_list(v) if isinstance(x, dict)] for k, v in b["spawners"].items()}
        costs = b.get("spawn_costs") or {}
    out = {}
    for cat, lst in sorted(cats.items()):
        lst = [x for x in as_list(lst) if isinstance(x, dict)]
        ws = [x.get("weight") if isinstance(x.get("weight"), (int, float)) and not isinstance(x.get("weight"), bool)
              else None for x in lst]
        total = sum(w for w in ws if w is not None)
        out[cat] = [{"mob": x.get("type"), "weight": w,
                     "share": (w / total) if (w is not None and total > 0 and None not in ws) else None,
                     "group": rng(*int_mean(x["count"])[:2]) if "count" in x else "?"} for x, w in zip(lst, ws)]
    return out, dict(sorted(costs.items())) if isinstance(costs, dict) else {}, mod


def snow_line(t: float, sea) -> int:
    """The height a biome of temperature t starts to snow: sea level + 17 + (t - 0.15) / SNOW_PER_BLOCK, to the nearest
    10 (the game adds up to about 8 blocks of noise either way, so it is 'about')."""
    sea = SEA_DEFAULT if not isinstance(sea, (int, float)) else sea
    return int(round((sea + 17 + (t - SNOW_BELOW) / SNOW_PER_BLOCK) / 10.0) * 10)


def weather(b: dict, homes=((SEA_DEFAULT, TOP_DEFAULT),)) -> str:
    """the game compares the HEIGHT-ADJUSTED temperature with 0.15, and FROZEN sets 0.2 in its patches.
    `homes` are the (sea level, build top) of the dimensions that place the biome."""
    if b.get("has_precipitation") is False:
        return "none: it never rains or snows"
    t = b.get("temperature")
    if not isinstance(t, (int, float)) or isinstance(t, bool):
        return "unknown"
    if t < SNOW_BELOW:
        return "snow" + (", with patches where it rains" if b.get("temperature_modifier") == "frozen" else "")
    lines = [snow_line(t, sea) for sea, top in homes if top is None or snow_line(t, sea) < top]
    return "rain" + (f"; snow above about y {min(lines)}" if lines else "")


def biomes(pack: Pack, providers: dict) -> dict:
    out = {}
    for bid, n in _jnames(pack, "worldgen/biome").items():
        b = _jload(pack, n)
        if not isinstance(b, dict):
            continue
        att = b.get("attributes") if isinstance(b.get("attributes"), dict) else {}
        eff = b.get("effects") if isinstance(b.get("effects"), dict) else {}
        colours = {k.split("/")[-1]: _av(att, k) for k in sorted(att) if k.startswith("minecraft:visual/")
                   and k.endswith("_color") and isinstance(_av(att, k), (str, int))}
        colours.update({k: v for k, v in sorted(eff.items()) if k.endswith("_color") and isinstance(v, (str, int))})
        parts = _av(att, "minecraft:visual/ambient_particles")
        particles = [{"particle": short(((p.get("particle") or p.get("options") or {}).get("type", ""))),
                      "probability": p.get("probability")} for p in as_list(parts) if isinstance(p, dict)]
        if isinstance(eff.get("particle"), dict):
            p = eff["particle"]
            particles.append({"particle": short((p.get("options") or {}).get("type", "")), "probability": p.get("probability")})
        amb = _av(att, "minecraft:audio/ambient_sounds")
        amb = amb if isinstance(amb, dict) else {}
        ambient = {k: (v if isinstance(v, str) else (v or {}).get("sound") if isinstance(v, dict) else None)
                   for k, v in sorted(amb.items())}
        for k in ("ambient_sound", "mood_sound", "additions_sound"):                # the older shape
            v = eff.get(k)
            if v:
                ambient[k] = v if isinstance(v, str) else (v or {}).get("sound") if isinstance(v, dict) else None
        spawns, costs, mod = _spawns(b, att)
        steps, inline = [], {}
        for i, s in enumerate(as_list(b.get("features"))):
            if isinstance(s, str):
                ids = pack.tag("worldgen/placed_feature", s)
            else:
                ids = []
                for x in as_list(s):
                    if isinstance(x, str):
                        ids.append(x)
                    elif isinstance(x, dict):               # an inline placed feature
                        key = f"(inline {len(inline) + 1})"
                        inline[key] = _placed_feature(x, providers)
                        ids.append(key)
            if ids:
                steps.append({"step": STEPS[i] if i < len(STEPS) else f"step {i}", "features": ids})
        cv = b.get("carvers")
        if isinstance(cv, str) and cv.startswith("#"):
            carv = pack.tag("worldgen/carver", cv)              # 26.3's tag folder; the old one as a fallback
            if carv == [cv]:
                carv = pack.tag("worldgen/configured_carver", cv)
        else:
            carv = [x for x in (as_list(cv) if not isinstance(cv, dict) else sum((as_list(v) for v in cv.values()), []))
                    if isinstance(x, str)]
        out[bid] = {"temperature": b.get("temperature"), "downfall": b.get("downfall"),
                    "has_precipitation": b.get("has_precipitation"), "temperature_modifier": b.get("temperature_modifier"),
                    "weather": weather(b), "colours": colours, "music": _music(att, eff), "particles": particles,
                    "ambient": ambient, "spawns": spawns, "spawn_costs": costs, "spawns_modifier": mod,
                    "carvers": carv, "features": steps, **({"inline_features": inline} if inline else {}),
                    "other_attributes": sorted(k for k in att if not k.startswith("minecraft:visual/") and k not in (
                        "minecraft:audio/background_music", "minecraft:audio/ambient_sounds",
                        "minecraft:gameplay/natural_mob_spawns"))}
    return out
