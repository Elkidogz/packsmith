"""Write block_defaults263.json: every block's DEFAULT state properties, from the 26.3 game's own blocks.json report.

states.py (vendored from the ice castle) fills absent properties from this table, because a saved chunk leaves
default-valued properties out. The ice castle ships a 26.4-snapshot-5 table; saves read here are 26.3 ones, so the table is
generated from the 26.3 report instead. Blocks without properties are left out, as in
the 26.4 table. The drift test regenerates the table from the report and compares.

    python make_defaults263.py REPORT      (the 26.3 server's reports/blocks.json)
"""
import json
import sys
from pathlib import Path

OUT = Path(__file__).with_name("block_defaults263.json")


def defaults(report: dict) -> dict:
    out = {}
    for name in sorted(report):
        states = report[name].get("states", [])
        default = [s for s in states if s.get("default")]
        if len(default) != 1:
            raise SystemExit(f"[make_defaults263] {name}: {len(default)} default states in the report")
        props = default[0].get("properties") or {}
        if props:
            out[name] = dict(sorted(props.items()))
    return out


def render(report: dict) -> str:
    return json.dumps(defaults(report), indent=0, sort_keys=True) + "\n"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: make_defaults263.py PATH/TO/reports/blocks.json")
    src = Path(sys.argv[1])
    OUT.write_text(render(json.loads(src.read_text(encoding="utf-8"))), encoding="utf-8", newline="\n")
    print(f"[make_defaults263] {OUT}")
