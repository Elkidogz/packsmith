"""Where things outside this plugin live. One place, no guesses.

A setting is looked up in this order: the script's own argument (each script does that itself), the environment
variable PACKSMITH_<KEY>, then the JSON file named by PACKSMITH_CONFIG (default: ~/.packsmith/config.json).
There is no built-in path: a setting nobody made is None, and require() says what to set. The two checkers are the one
exception: without a setting they are looked for where get_tools.py puts them, in tools/ beside the config file.

    python -I -X utf8 _config.py            # every setting, its value and where it came from
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

SITE = "https://elkonia.com"                             # the author's site: the checkers come from it
MCDDD, MCVIEW = SITE + "/mcddd/", SITE + "/mcview/"      # the pages: check a pack, see a pack in 3D
TOOLS = {"mcddd_dir": "mcddd", "mcjig_dir": "mcjig"}

KEYS = {
    "server_jar": "the Minecraft server jar the test server runs and vanilla data is read from",
    "accept_eula": "\"true\" once you have read and accept the Minecraft EULA (https://aka.ms/MinecraftEULA); the "
                   "test server will not start without it",
    "vanilla_reports": "the game's own data reports for a version (a folder holding reports/ and data/; {mc} in the "
                       "path is replaced by the version). Made by the server jar: see the README",
    "packs_root": "the folder dp_new makes new packs in",
    "saves": "your Minecraft saves folder, for dp_test --install",
    "mcddd_dir": "the folder of the MCDDD static checker; no need to set it after get_tools.py",
    "mcjig_dir": "the folder of the MCJIG jigsaw checker; no need to set it after get_tools.py",
    "block_colours": "optional: a block colour table (blocks-<version>.json) for the colour and lightness checks",
    "leak_names": "names leak_check must never find in a shipped zip (a list, or comma separated in the environment)",
}


class NotConfigured(SystemExit):
    """A setting this step cannot do without is missing."""


def config_file() -> Path:
    return Path(os.environ.get("PACKSMITH_CONFIG") or Path.home() / ".packsmith" / "config.json")


def _file() -> dict:
    f = config_file()
    if not f.is_file():
        return {}
    try:
        d = json.loads(f.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        raise NotConfigured(f"[packsmith] ERROR: {f} cannot be read: {e}")
    if not isinstance(d, dict):
        raise NotConfigured(f"[packsmith] ERROR: {f} must hold one JSON object")
    unknown = sorted(set(d) - set(KEYS))
    if unknown:
        raise NotConfigured(f"[packsmith] ERROR: {f} has unknown setting(s) {unknown}; known: {sorted(KEYS)}")
    return d


def get(key: str, default=None):
    """The setting's value, or `default` when nobody set it."""
    if key not in KEYS:
        raise KeyError(key)
    v = os.environ.get("PACKSMITH_" + key.upper()) or _file().get(key)
    return v if v else default


def tools_dir() -> Path:
    return config_file().parent / "tools"


def _fetched(key: str) -> Path | None:
    """The copy get_tools.py made, if it is there."""
    d = tools_dir() / TOOLS[key] if key in TOOLS else None
    return d if d and (d / TOOLS[key] / "__main__.py").is_file() else None


def path(key: str, mc: str | None = None) -> Path | None:
    """The setting as a path (with {mc} filled in), or None when nobody set it."""
    v = get(key) or _fetched(key)
    return Path(os.path.expanduser(str(v).replace("{mc}", mc or ""))) if v else None


def how(key: str) -> str:
    if key in TOOLS:
        return f"get it from {SITE}: python \"{Path(__file__).with_name('get_tools.py')}\" {TOOLS[key]}"
    return f"set PACKSMITH_{key.upper()}, or \"{key}\" in {config_file()}: {KEYS[key]}"


def require(key: str, mc: str | None = None) -> Path:
    p = path(key, mc)
    if p is None:
        raise NotConfigured(f"[packsmith] ERROR: {key} is not set. To fix it, {how(key)}")
    return p


def names() -> list:
    v = get("leak_names", [])
    return [n.strip() for n in (v.split(",") if isinstance(v, str) else v) if n.strip()]


def main() -> int:
    print(f"config file: {config_file()} ({'found' if config_file().is_file() else 'not there'})")
    for k, what in KEYS.items():
        v = get(k) or _fetched(k)
        src = "environment" if os.environ.get("PACKSMITH_" + k.upper()) else "config file" if get(k) else "get_tools.py"
        print(f"{k:<16} {v if v else 'not set'}" + (f"  ({src})" if v else f"  - {what}"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
