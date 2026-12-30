"""Block states in one canonical spelling, 'id[k=v,...]' with keys sorted and EVERY property present.

Why (measured, test_place on 26.4-s5): a saved chunk's palette leaves default-valued properties out - a y-axis quartz
pillar is the bare string 'minecraft:quartz_pillar' - while the generators write every property they set. Comparing
the two as strings failed 100% of the castle's stated blocks. block_defaults264.json is each block's default state
from the game's own blocks.json report; filling it in on both sides makes the comparison exact."""
import json
import pathlib

_DEF = json.loads((pathlib.Path(__file__).with_name("block_defaults263.json")).read_text(encoding="utf-8"))


def canonical(name, props=None):
    """id + all properties (given ones win over the defaults), keys sorted."""
    full = dict(_DEF.get(name, {}))
    full.update(props or {})
    return name + ("[" + ",".join(f"{k}={v}" for k, v in sorted(full.items())) + "]" if full else "")


def canonical_str(s):
    """canonical() of a state string 'id' or 'id[k=v,...]'; '' stays ''."""
    if not s:
        return s
    if "[" not in s:
        return canonical(s)
    n, rest = s[:-1].split("[", 1)
    return canonical(n, dict(kv.split("=", 1) for kv in rest.split(",") if kv))


def canonical_entry(p):
    """canonical() of a chunk/template palette entry: a bare string, {'': string}, {id, properties} or {Name, Properties}."""
    if isinstance(p, str):
        return canonical_str(p)
    if "" in p:
        return canonical_str(p[""])
    return canonical(p.get("id") or p.get("Name"), p.get("properties") or p.get("Properties"))
