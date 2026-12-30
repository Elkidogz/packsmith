"""Vanilla data, read straight from the server jar: complete, offline, the game's own files.

It reads the server jar the test server already uses (the server_jar setting), and `fill` writes the whole worldgen set into such a cache so it is complete without the network.

    python -I -X utf8 vanilla_data.py registries            # the measured 26.3 worldgen folders and their counts
    python -I -X utf8 vanilla_data.py list worldgen/feature  # ids in one registry
    python -I -X utf8 vanilla_data.py show worldgen/noise_settings overworld
    python -I -X utf8 vanilla_data.py fill PACK/.cache/vanilla/26.3-data

`fill` writes the jar's data/minecraft/<registry>/... as DIR/<registry>/... (the mcmeta layout the pack caches use),
every worldgen registry, dimension_type, tags/worldgen, and dimension/<id>.json taken from the `normal` world preset
(vanilla has no dimension/ folder; mcmeta's is generated the same way). It never overwrites a file that differs
unless --force, and reports what it wrote.
"""
import argparse
import io
import json
import pathlib
import re
import sys
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _config  # noqa: E402

JAR = _config.path("server_jar")
PREFIX = "data/minecraft/"
# Registries `fill` copies (folder under data/minecraft/). Measured from the 26.3 jar.
FILL_ROOTS = ("worldgen/", "dimension_type/", "tags/worldgen/")
# 26.3 renames (26.2 folder -> 26.3 folder), measured from both jars.
RENAMED_263 = {"worldgen/configured_feature": "worldgen/feature",
               "worldgen/configured_carver": "worldgen/carver",
               "tags/worldgen/configured_feature": "tags/worldgen/feature"}
NEW_263 = ("worldgen/material_rule", "worldgen/material_condition", "worldgen/block_state_provider")


class Vanilla:
    """The data/minecraft/ files of one bundler server jar, read on demand."""

    def __init__(self, jar=JAR):
        jar = self.jar = pathlib.Path(jar or _config.require("server_jar"))
        if not jar.is_file():
            raise FileNotFoundError(f"server jar not found: {jar} (set PACKSMITH_SERVER_JAR)")
        outer = zipfile.ZipFile(jar)
        inner = [n for n in outer.namelist() if re.fullmatch(r"META-INF/versions/[^/]+/server-[^/]+\.jar", n)]
        self.zip = zipfile.ZipFile(io.BytesIO(outer.read(inner[0]))) if inner else outer
        self.version = inner[0].split("/")[2] if inner else "?"
        self.names = [n for n in self.zip.namelist() if n.startswith(PREFIX) and n.endswith(".json")]

    def registries(self):
        """{folder: count} for worldgen/*, tags/worldgen/*, dimension_type."""
        out = {}
        for n in self.names:
            rel = n[len(PREFIX):]
            m = re.match(r"(worldgen/[a-z_]+|tags/worldgen/[a-z_]+|dimension_type|dimension)/", rel)
            if m:
                out[m.group(1)] = out.get(m.group(1), 0) + 1
        return dict(sorted(out.items()))

    def ids(self, registry):
        pre = PREFIX + registry.strip("/") + "/"
        return sorted(n[len(pre):-5] for n in self.names if n.startswith(pre))

    def get(self, registry, rid):
        rid = rid.split(":", 1)[1] if rid.startswith("minecraft:") else rid
        return json.loads(self.zip.read(f"{PREFIX}{registry.strip('/')}/{rid}.json"))

    def dimensions(self):
        """vanilla dimension files, taken from the `normal` world preset: {id: json}."""
        dims = self.get("worldgen/world_preset", "normal")["dimensions"]
        return {k.split(":", 1)[1]: v for k, v in dims.items()}

    def fill(self, dest, force=False):
        """Write every FILL_ROOTS file and the preset's dimensions under dest (mcmeta layout). Returns counts."""
        dest = pathlib.Path(dest)
        wrote = same = kept = 0
        items = [(n[len(PREFIX):], self.zip.read(n)) for n in self.names if n[len(PREFIX):].startswith(FILL_ROOTS)]
        items += [(f"dimension/{k}.json", (json.dumps(v, indent=2) + "\n").encode("utf-8"))
                  for k, v in self.dimensions().items()]
        for rel, data in items:
            p = dest / rel
            if p.exists():
                if p.read_bytes() == data or _same_json(p.read_bytes(), data):
                    same += 1
                    continue
                if not force:
                    kept += 1
                    continue
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
            wrote += 1
        return {"wrote": wrote, "already": same, "differs_kept": kept}


def _same_json(a, b):
    try:
        return json.loads(a) == json.loads(b)
    except ValueError:
        return False


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--jar", default=str(JAR))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("registries")
    p = sub.add_parser("list"); p.add_argument("registry")
    p = sub.add_parser("show"); p.add_argument("registry"); p.add_argument("id")
    p = sub.add_parser("fill"); p.add_argument("dir"); p.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    v = Vanilla(a.jar)
    if a.cmd == "registries":
        print(f"vanilla {v.version} ({a.jar})")
        for k, n in v.registries().items():
            note = " (new in 26.3)" if k in NEW_263 else ""
            old = [o for o, nn in RENAMED_263.items() if nn == k]
            note += f" (was {old[0]})" if old else ""
            print(f"  {k:52s} {n:4d}{note}")
        print("  dimension (from world_preset normal)                ", len(v.dimensions()))
        return 0
    if a.cmd == "list":
        ids = v.ids(a.registry)
        if not ids:
            hint = RENAMED_263.get(a.registry.strip("/"))
            print(f"no such registry in {v.version}: {a.registry}" + (f" - 26.3 calls it {hint}" if hint else ""),
                  file=sys.stderr)
            return 1
        print("\n".join(ids))
        return 0
    if a.cmd == "show":
        try:
            print(json.dumps(v.get(a.registry, a.id), indent=2))
        except KeyError:
            print(f"not in {v.version}: {a.registry}/{a.id}", file=sys.stderr)
            return 1
        return 0
    if a.cmd == "fill":
        print(json.dumps(v.fill(a.dir, a.force)))
        return 0


if __name__ == "__main__":
    sys.exit(main())
