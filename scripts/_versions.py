"""Minecraft version rules for the packsmith scripts.

Pack formats and DataVersions come from data/mc_versions.json. Only the rules that table does not hold are coded here: the
loot-modifier shape, the exploration-map destination form and the structure-palette keys.
The default target is 26.4. An unknown version is refused; to add one, add its row to the table and, if a rule
changed, to _RULES.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

DEFAULT = "26.4"
VERSIONS_JSON = Path(__file__).resolve().parent / "data" / "mc_versions.json"

# Minor versions whose rules we know. Order matters: newest first.
_RULES = [
    # (id prefix, loot style, map destination uses '#', palette keys)
    # 26.3 renamed loot 'functions'->'modifier', 'function'->'type', 'conditions'->'condition' and made the
    # exploration_map destination a '#tag'.
    # Structure palettes became {id, properties}.
    ("26.4", "modifier", True, ("id", "properties")),
    ("26.3", "modifier", True, ("id", "properties")),
    ("26.2", "functions", False, ("Name", "Properties")),
    ("26.1", "functions", False, ("Name", "Properties")),
]


class UnknownVersion(SystemExit):
    pass


@dataclass(frozen=True)
class Target:
    id: str
    pack_format: list            # [major, minor]
    data_version: int
    stable: bool
    loot_style: str              # "functions" (<= 26.2) or "modifier" (>= 26.3)
    map_destination_hash: bool   # True: "#ns:tag"; False: "ns:tag"
    palette_keys: tuple

    def loot_fn(self, kind: str, **fields) -> dict:
        """One loot item modifier/function entry in this version's shape, e.g. loot_fn("set_components", ...)."""
        key = "type" if self.loot_style == "modifier" else "function"
        return {key: f"minecraft:{kind}", **fields}

    def loot_fns_key(self) -> str:
        return "modifier" if self.loot_style == "modifier" else "functions"


def _rules(vid: str):
    for prefix, style, hashed, keys in _RULES:
        if vid == prefix or vid.startswith(prefix + ".") or vid.startswith(prefix + "-"):
            return style, hashed, keys
    return None


def target(vid: str | None = None) -> Target:
    """The Target for a version id (default 26.4). Refuses ids missing from mc_versions.json or without rules."""
    vid = vid or DEFAULT
    if not VERSIONS_JSON.exists():
        raise UnknownVersion(f"[_versions] ERROR: version table not found: {VERSIONS_JSON}")
    rows = json.loads(VERSIONS_JSON.read_text(encoding="utf-8"))
    row = next((r for r in rows if r.get("id") == vid), None)
    rules = _rules(vid)
    if row is None or rules is None:
        known = [p for p, *_ in _RULES]
        raise UnknownVersion(f"[_versions] ERROR: unknown or unsupported version {vid!r} "
                             f"(rules exist for {known}; the id must also be in {VERSIONS_JSON.name})")
    style, hashed, keys = rules
    return Target(id=vid, pack_format=[int(row["data_pack_version"]), int(row.get("data_pack_version_minor", 0))],
                  data_version=int(row["data_version"]), stable=bool(row.get("stable")),
                  loot_style=style, map_destination_hash=hashed, palette_keys=keys)


if __name__ == "__main__":
    import sys
    t = target(sys.argv[1] if len(sys.argv) > 1 else None)
    print(json.dumps(t.__dict__, indent=1))
