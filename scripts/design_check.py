"""Two release checks: worldgen features in and around every jigsaw structure, and the design record
(research/, design/). dp_test runs them at the release level."""
from __future__ import annotations

import hashlib
import json
import re
import traceback
import zlib
from collections import defaultdict
from pathlib import Path
import pack_facts
import pack_inventory
from pack_facts import Pack, short
import mcjig_nbt as nbt

NOT_PLACED = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air", "minecraft:structure_void", "minecraft:jigsaw"}
FLUIDS = {"minecraft:water", "minecraft:lava", "minecraft:bubble_column", "minecraft:flowing_water", "minecraft:flowing_lava",
          "minecraft:seagrass", "minecraft:tall_seagrass", "minecraft:kelp", "minecraft:kelp_plant"}   # water plants hold water
KINDS = {"structure", "worldgen", "mechanic"}
DECL_KEYS = {"kind", "exempt"}
QUOTE = re.compile(r"[^\W\d_][^\n,]{0,40}, ?\d{4}-\d{2}-\d{2}: ?.*\S")   # <name>, YYYY-MM-DD: "..."
PNG = b"\x89PNG\r\n\x1a\n"


class DeclError(ValueError):
    pass


def validate_decl(d) -> dict:
    """: the declaration is checked before anything is gated on it."""
    if not isinstance(d, dict):
        raise DeclError("design_rules.json is not an object")
    bad = sorted(set(d) - DECL_KEYS)
    if bad:
        raise DeclError(f"unknown key(s): {', '.join(bad)}")
    if d.get("kind") not in KINDS:
        raise DeclError(f"kind must be one of {sorted(KINDS)}, not {d.get('kind')!r}")
    ex = d.get("exempt", [])
    if not isinstance(ex, list):
        raise DeclError("exempt must be a list of {rule, subject, quote}")
    for e in ex:
        if not (isinstance(e, dict) and set(e) == {"rule", "subject", "quote"} and all(isinstance(e[k], str) and e[k] for k in e)):
            raise DeclError(f"an exemption needs exactly rule, subject and quote: {e!r}")
        if not QUOTE.search(e["quote"]):
            raise DeclError(f"an exemption must be a dated quote (<name>, YYYY-MM-DD: ...): {e['quote']!r}")
    return d


def strip_comments(text: str) -> str:
    return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))


# ------------------------------------------------------------------------------------------------- reading
class Zip:
    def __init__(self, path: str):
        self.path = path
        self.pack = Pack([path])
        self._tpl, self._fns = {}, None

    def json(self, n):
        try:
            return self.pack.json(n)
        except (ValueError, UnicodeDecodeError):
            return None

    def reg(self, registry: str) -> dict:
        return {k: self.json(n) for k, n in self.pack.names(registry).items() if n.endswith(".json")}

    def template(self, tid: str):
        """{size, blocks {pos: block} from palette 0, fluid (count over EVERY palette, jigsaw final_states and
        waterlogged states), top (highest placed block + 1), hash} or None when the zip lacks it."""
        if tid in self._tpl:
            return self._tpl[tid]
        ns, _, p = str(tid).partition(":")
        n = f"data/{ns}/structure/{p}.nbt"
        if n not in self.pack.files:
            self._tpl[tid] = None
            return None
        root, _, _ = nbt.load(self.pack.files[n])
        pals = [root["palette"]] if root.get("palette") else list(root.get("palettes") or [[]])
        name = lambda e: e.get("Name", e.get("id", "?")) if isinstance(e, dict) else "?"         # noqa: E731
        props = lambda e: (e.get("Properties", e.get("properties")) or {}) if isinstance(e, dict) else {}  # noqa: E731
        blocks, fluid = {}, 0
        for b in root.get("blocks") or []:
            if not isinstance(b, dict) or "state" not in b:
                continue
            s = b["state"]
            for k, pal in enumerate(pals):
                e = pal[s] if isinstance(s, int) and s < len(pal) else {}
                if name(e) in FLUIDS or str(props(e).get("waterlogged")) == "true":
                    fluid += 1
                if k == 0 and name(e) not in NOT_PLACED:
                    blocks[tuple(int(x) for x in b.get("pos", (0, 0, 0)))] = name(e)
            j = b.get("nbt") if isinstance(b.get("nbt"), dict) else {}
            fs = str(j.get("final_state", ""))
            fn = fs.split("[")[0].split("{")[0].strip()
            fn = fn if ":" in fn or not fn else "minecraft:" + fn       # a bare "water"
            if fn in FLUIDS or re.search(r"waterlogged\s*=\s*true", fs):   # a jigsaw that turns into water
                fluid += 1
        top = (max(p[1] for p in blocks) + 1) if blocks else 0
        h = hashlib.sha256(json.dumps(sorted((list(p), v) for p, v in blocks.items())).encode()).hexdigest()
        self._tpl[tid] = {"size": list(root.get("size", [0, 0, 0])), "blocks": blocks, "fluid": fluid, "top": top, "hash": h,
                          "raw": root}
        return self._tpl[tid]

    def templates(self) -> list:
        return [k for k, n in self.pack.names("structure").items() if n.endswith(".nbt")]

    def pools(self) -> dict:
        return {k: v for k, v in self.reg("worldgen/template_pool").items() if isinstance(v, dict)}

    def variants(self, pid: str) -> list:
        """One entry per top-level pool element: a list_pool_element is ONE variant whose sub-elements all take its
        projection."""
        out = []
        for e in pack_facts.as_list((self.pools().get(pid) or {}).get("elements")):
            el = (e or {}).get("element") if isinstance(e, dict) else None
            if not isinstance(el, dict):
                continue
            t = short(el.get("element_type", ""))
            proj = el.get("projection", "rigid")
            subs = [s for s in pack_facts.as_list(el.get("elements")) if isinstance(s, dict)] if t == "list_pool_element" else [el]
            out.append({"type": t, "projection": proj, "pool": pid,
                        "parts": [{"type": short(s.get("element_type", "")), "location": s.get("location"),
                                   "processors": s.get("processors"), "liquid": s.get("override_liquid_settings")}
                                  for s in subs]})
        return out

    def variant_blocks(self, v: dict):
        """The union of a variant's templates' blocks, and the ids the zip lacks."""
        blocks, missing = {}, []
        for p in v["parts"]:
            if p["type"] in ("single_pool_element", "legacy_single_pool_element") and p["location"]:
                t = self.template(p["location"])
                if t is None:
                    missing.append(p["location"])
                else:
                    blocks.update(t["blocks"])
        return blocks, missing

    def variant_size(self, v: dict) -> tuple:
        """The box the game rotates a variant inside: the largest of its templates' sizes."""
        s = [0, 0, 0]
        for p in v["parts"]:
            t = self.template(p["location"]) if p["location"] else None
            if t:
                s = [max(a, int(b)) for a, b in zip(s, (t["size"] + [0, 0, 0])[:3])]
        return tuple(s)

    def functions(self) -> dict:
        if self._fns is None:
            self._fns = {k: self.pack.files[n].decode("utf-8", "replace") for k, n in self.pack.names("function").items()
                         if n.endswith(".mcfunction")}
        return self._fns

    def call_tree(self, start: str) -> tuple:
        """(functions reached, their non-comment text) from a function id or a #tag, through function tags and calls."""
        fns, seen, todo, text = self.functions(), set(), [start], []
        while todo:
            f = todo.pop()
            if f in seen:
                continue
            seen.add(f)
            if f.startswith("#"):
                todo += [v for v in self.pack.tag("function", f) if not v.startswith("#") or v != f]
                continue
            if f not in fns:
                continue
            body = strip_comments(fns[f])
            text.append(body)
            todo += re.findall(r"\bfunction\s+(#?[a-z0-9_.-]+:[a-z0-9_/.-]+)", body)
        return seen, "\n".join(text)


def processors_of(z: Zip, ref):
    if isinstance(ref, str):
        return z.json(z.pack.names("worldgen/processor_list").get(ref, "")) if ref in z.pack.names("worldgen/processor_list") else None
    return ref


def rule_swaps(proc) -> tuple:
    """({input block: {output blocks that can really be placed}}, {fluid outputs}) of a processor list or inline list:
    rules in first-match order, so a certain rule shadows later ones for its block; probability 0 never fires
   ; capped processors are walked into."""
    out, fl = defaultdict(set), set()

    def procs(o):
        if isinstance(o, dict):
            if "processors" in o:
                yield from procs(o["processors"])
            elif short(o.get("processor_type", "")) == "capped":
                yield from procs(o.get("delegate"))
            else:
                yield o
        elif isinstance(o, list):
            for x in o:
                yield from procs(x)
    consumed = set()                                   # blocks an earlier processor always replaced
    for p in procs(proc):
        certain, gone = set(), set()
        for r in pack_facts.as_list(p.get("rules")):
            if not isinstance(r, dict):
                continue
            ip = r.get("input_predicate") or {}
            t = short(ip.get("predicate_type", ""))
            src = ip.get("block") or ((ip.get("block_state") or {}).get("Name") or (ip.get("block_state") or {}).get("id"))
            label = short(src) if isinstance(src, str) else (f"#{short(str(ip.get('tag')))}" if t == "tag_match" else
                                                              "any block" if t == "always_true" else t or "?")
            o = r.get("output_state")
            dst = o if isinstance(o, str) else ((o or {}).get("Name") or (o or {}).get("id")) if isinstance(o, dict) else None
            prob = ip.get("probability", 1.0) if t.startswith("random_") else 1.0
            if not isinstance(prob, (int, float)) or prob <= 0:
                continue
            if isinstance(src, str) and (src in certain or src in consumed):
                continue
            wet = isinstance(o, dict) and str(((o.get("Properties") or o.get("properties")) or {}).get("waterlogged")) == "true"
            if dst in FLUIDS or wet:                   # whatever the input predicate
                fl.add(f"{label} -> {'waterlogged ' if wet else ''}{short(str(dst))}")
            if not (isinstance(src, str) and isinstance(dst, str)):
                continue
            if dst != src:
                out[src].add(dst)
            always = short(((r.get("location_predicate") or {}).get("predicate_type", "always_true"))) == "always_true" and \
                short(((r.get("position_predicate") or {}).get("predicate_type", "always_true"))) == "always_true"
            if prob >= 1 and always:
                certain.add(src)                       # later rules for this block can never fire
                if dst != src:
                    gone.add(src)                      # nor can a later processor's: the block is no longer there
        consumed |= gone
    return out, fl


# ------------------------------------------------------------------------------------------------- the report
class Report:
    def __init__(self, decl: dict):
        self.rows, self.exempt, self.used = [], list(decl.get("exempt") or []), set()

    def add(self, cid: str, verdict: str, detail: str, subject: str = "", todo: str = ""):
        m = re.match(r"\d+(?:\.\d+)?", cid)                 # "4.5.pieces" -> rule 4.5; "7.x" -> rule 7
        rule = m.group(0) if m else cid
        if verdict == "FAIL":
            for k, e in enumerate(self.exempt):
                if e["rule"] == cid and e["subject"] == subject:
                    verdict, detail = "PASS", f"exempt ({e['quote']}): {detail}"
                    self.used.add(k)
                    break
        self.rows.append({"rule": rule, "id": cid, "subject": subject, "verdict": verdict, "detail": detail,
                          "todo": todo or detail, "exempted": detail.startswith("exempt (")})

    def finish(self):
        for k, e in enumerate(self.exempt):
            if k not in self.used:
                self.add("exempt", "WARN", f"the exemption for {e['rule']} {e['subject']} matches no row", e["subject"])

    @property
    def failed(self):
        return [r for r in self.rows if r["verdict"] == "FAIL"]


def manual(rep, cid, what):
    rep.add(cid, "MANUAL", what)


def fluid(z, rep):
    for t in sorted(z.templates()):
        tt = z.template(t)
        if tt and tt["fluid"]:
            rep.add("4.5.pieces", "FAIL", f"{t}: {tt['fluid']} water, lava, water-plant or waterlogged block(s), in any "
                    f"palette or jigsaw final state", t, f"liquid-scrub {t} ({tt['fluid']})")
    lists = set()
    for p in sorted(z.pools()):
        for v in z.variants(p):
            for part in v["parts"]:
                if part["type"] in ("single_pool_element", "legacy_single_pool_element") and part["liquid"] != "ignore_waterlogging":
                    rep.add("4.5.liquid", "FAIL", f"{p}: {part['location']} without override_liquid_settings ignore_waterlogging",
                            f"{p} {part['location']}", f"{p}: set ignore_waterlogging on {part['location']}")
                if part["type"] == "feature_pool_element":
                    manual(rep, "4.5.feature", f"{p}: a feature element; check by hand that it places no fluid")
                pr = part["processors"]
                lists.add(json.dumps(pr, sort_keys=True) if not isinstance(pr, str) else pr)
    for ref in sorted(lists):
        pr = json.loads(ref) if ref.startswith(("{", "[")) else ref
        fl = rule_swaps(processors_of(z, pr))[1]
        if fl:
            rep.add("4.5.processors", "FAIL", f"processor list {ref[:60]} places fluid: {', '.join(sorted(fl))}", ref[:120],
                    f"processor list {ref[:60]}: stop it placing {', '.join(sorted(fl))}")
    if not any(r["id"].startswith("4.5") and r["verdict"] == "FAIL" for r in rep.rows):
        ex = sum(1 for r in rep.rows if r["id"].startswith("4.5") and r["exempted"])
        rep.add("4.5", "PASS", (f"no fluid apart from {ex} exempted row(s)" if ex else "no fluid in any piece, palette, final "
                "state or processor output; every element ignores waterlogging"))
    manual(rep, "4.5.placement", "no structure sits in or opens onto water or lava where it generates (look at copies)")
# ------------------------------------------------------------------------------------------------- rules 15-17
IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".pdf", ".svg"}
REFS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".pdf"}


def image_side(b: bytes) -> int:
    """The longer side of a PNG or JPEG in pixels; 0 when it cannot tell (other files are judged by size)."""
    if b[:8] == PNG and len(b) >= 24:
        if b[12:16] != b"IHDR" or b"IDAT" not in b[:65536] or zlib.crc32(b[12:29]) != int.from_bytes(b[29:33], "big"):
            return -1                                   # a header with no image is not a picture
        return max(int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big"))
    if b[:3] == b"\xff\xd8\xff":
        i = 2
        while i + 9 < len(b):
            if b[i] != 0xFF:
                i += 1
                continue
            m = b[i + 1]
            if m in (0xC0, 0xC1, 0xC2):
                return max(int.from_bytes(b[i + 5:i + 7], "big"), int.from_bytes(b[i + 7:i + 9], "big"))
            i += 2 + int.from_bytes(b[i + 2:i + 4], "big")
    return 0


def real_ref(f: Path) -> bool:
    """A reference worth keeping: a raster at least 400 px on its long side, or a PDF or other image of 20 KB+."""
    b = f.read_bytes()
    side = image_side(b)
    if side < 0 or len(b) < 1024:
        return False
    return side >= 400 if side else len(b) >= 20480
VERDICT = re.compile(r"(?im)^\W*verdict\W*:?\W*(special|generic)\b")


def _jigsaw_pools(raw) -> set:
    """The pools a template's jigsaw blocks point at."""
    out = set()
    for b in (raw or {}).get("blocks") or []:
        j = b.get("nbt") if isinstance(b, dict) and isinstance(b.get("nbt"), dict) else {}
        if isinstance(j.get("pool"), str) and j["pool"] not in ("minecraft:empty", ""):
            out.add(j["pool"] if ":" in j["pool"] else "minecraft:" + j["pool"])
    return out


def reachable_features(z, start: str, pools: dict, aliases=None) -> int:
    """Feature elements in every pool a structure can reach from its start pool through its templates' jigsaws, and
    through the structure's pool_aliases."""
    alias = {}
    for a in aliases or []:
        if not isinstance(a, dict):
            continue
        tg = [a.get("target")] if isinstance(a.get("target"), str) else []
        tg += [x.get("data") for x in a.get("targets") or [] if isinstance(x, dict) and isinstance(x.get("data"), str)]
        for grp in a.get("groups") or []:
            for x in (grp or {}).get("data") or []:
                tg += [y.get("target") for y in (x or {}).get("data") or [] if isinstance(y, dict)] if isinstance(x, dict) else []
        if isinstance(a.get("alias"), str):
            alias.setdefault(a["alias"], []).extend(t for t in tg if t)
    seen, todo, n = set(), [start], 0
    while todo:
        pid = todo.pop()
        if pid in alias and pid not in seen:
            seen.add(pid)
            todo.extend(alias[pid])
            continue
        if pid in seen or pid not in pools:
            continue
        seen.add(pid)
        for e in pools[pid].get("elements") or []:
            for loc in pack_inventory._pool_locations((e or {}).get("element")):
                if loc.startswith("feature="):
                    n += 1
                elif ":" in loc:
                    todo.extend(_jigsaw_pools((z.template(loc) or {}).get("raw")))
        fb = pools[pid].get("fallback")
        if isinstance(fb, str):
            todo.append(fb)
    return n


def features(z, rep):
    """Rule 15: EVERY structure plans worldgen features in and around it. Counted per structure over the pools
    it can reach (start pool, then each template's jigsaw targets): a feature_pool_element (trees, hay, crops,
    geodes, rocks placed at a jigsaw) is the vanilla way to put features around a structure that stands in biomes the
    pack does not own. One row per structure, so an exemption names the structure."""
    pools = {k: v for k, v in z.pools().items()}
    structs = {k: v for k, v in z.reg("worldgen/structure").items()
               if isinstance(v, dict) and str(v.get("type", "")).endswith("jigsaw") and isinstance(v.get("start_pool"), str)}
    if not structs:
        rep.add("15", "N/A", "no jigsaw structure")
        return
    have = 0
    for sid, s in sorted(structs.items()):
        n = reachable_features(z, s["start_pool"], pools, s.get("pool_aliases"))
        rep.add("15", "PASS" if n else "FAIL",
                f"{short(sid)}: {n} feature element(s) in its reachable pools" if n else
                f"{short(sid)}: no worldgen feature in or around it", sid,
                todo=f"features: give {short(sid)} decor pools with feature_pool_element (trees, hay, crops, geodes, "
                     "rocks) - the dp-worldgen skill and worldgen-builder agent")
    have = sum(1 for r in rep.rows if r["id"] == "15" and r["subject"] in structs and r["verdict"] == "PASS")
    rep.add("15.count", "INFO", f"{have} of {len(structs)} structures have features or an exemption")
    manual(rep, "15.look", "the features read as part of the place (crops and hay at farms, the faction's trees, "
                           "geodes or ore near mines), not scattered decoration")


def design(pack_dir, rep):
    """Rule 16: the design phase left its record in the pack folder (dp-design skill). Files only: whether
    the design is any good is the user's to judge (16.quality)."""
    if not pack_dir:
        manual(rep, "16", "the design record needs the pack folder (--pack-dir)")
        return
    root = Path(pack_dir)

    def files(rel, exts=None):
        d = root / rel
        return [f for f in d.rglob("*") if f.is_file() and (exts is None or f.suffix.lower() in exts)] if d.is_dir() else []

    def text(rel):
        f = root / rel
        return f.read_text(encoding="utf-8-sig", errors="replace") if f.is_file() else ""

    sources = text("research/refs/SOURCES.md")
    refs, digests = [], set()
    for f in files("research/refs", REFS):              # real, distinct, credited references
        h = hashlib.sha256(f.read_bytes()).hexdigest()
        if real_ref(f) and h not in digests and f.name in sources:
            refs.append(f)
            digests.add(h)
    checks = [
        ("16.research", len(refs) >= 3,
         f"research/refs: {len(refs)} distinct reference(s) of real size named in SOURCES.md (3+)",
         "research: save 3+ reference images (400 px+) or documents into research/refs, each named in SOURCES.md "
         "(save_refs.py does both)"),
        ("16.findings", len(text("research/findings.md").strip()) >= 400,
         f"research/findings.md: {len(text('research/findings.md').strip())} characters (400+)",
         "research: write research/findings.md - what the references show and what the pack takes from them"),
    ]
    m = VERDICT.search(text("design/SPECIAL.md"))
    checks.append(("16.special", bool(m) and m.group(1).lower() == "special",
                   "design/SPECIAL.md verdict: " + (m.group(1).lower() if m else "none"),
                   "special: answer 'what is special?' in design/SPECIAL.md; a generic verdict goes back to research"))
    checks += [
        ("16.palette", len(text("design/PALETTE.md").strip()) >= 200,
         "design/PALETTE.md: palette, feel and look", "palette: write design/PALETTE.md (blocks, feel, look)"),
        ("16.sketches", any(f.stat().st_size >= 200 for f in files("design/sketches", IMAGES)),
         f"design/sketches: {len(files('design/sketches', IMAGES))} drawing(s), 200 bytes+",
         "sketches: plan, elevation and section drawings in design/sketches"),
        ("16.renders", any(f.stat().st_size >= 1024 for f in files("design/renders", {".png", ".jpg", ".jpeg", ".html"})),
         f"design/renders: {len(files('design/renders', {'.png', '.jpg', '.jpeg', '.html'}))} render(s)",
         "renders: render or screenshot the build and save the images in design/renders"),
        ("16.missing", len(text("design/MISSING.md").strip()) >= 100,
         "design/MISSING.md: 'what am I missing that I could add?'",
         "missing: answer 'what am I missing that I could add?' in design/MISSING.md before release"),
    ]
    appr = text("design/APPROVAL.md")
    checks.append(("16.approval", bool(QUOTE.search(appr)),
                   "design/APPROVAL.md: the user's word on the design, quoted with a date",
                   "approval: show the user SPECIAL.md, PALETTE.md, the sketches and renders; put their words (<name>, YYYY-MM-DD: ...) in "
                   "design/APPROVAL.md"))
    for cid, ok, detail, todo in checks:
        rep.add(cid, "PASS" if ok else "FAIL", detail if ok else detail + " - missing or too short", cid, todo)
    manual(rep, "16.quality", "the user: the research is real, the special thing shows in the build, nothing reads generic")


# ------------------------------------------------------------------------------------------------- the run
def run_check(fn, rep, *args):
    try:
        fn(*args, rep)
    except Exception as e:                                 # noqa: BLE001  (a crash is not a FAIL)
        rep.add("error", "ERROR", f"{fn.__name__} crashed: {type(e).__name__}: {e}", fn.__name__,
                f"design_check {fn.__name__} crashed: {traceback.format_exc(limit=1).strip().splitlines()[-1]}")
