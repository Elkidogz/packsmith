"""Get the two checkers dp_test uses, from their own website. Run it yourself: nothing else in this plugin downloads.

    python -I -X utf8 get_tools.py                 # MCDDD (the static pack check) and MCJIG (the jigsaw check)
    python -I -X utf8 get_tools.py mcddd           # only one of them
    python -I -X utf8 get_tools.py --status        # what is here, and from when. Downloads nothing

They go in a tools folder beside the config file (~/.packsmith/tools), where every script finds them without a setting.
Run it again to update. It downloads programs and this plugin then runs them on your computer: the source is
https://elkonia.com, the site of this plugin's author, and nothing vouches for the files but that address. The SHA-256
values it prints and keeps in source.json are a record of what you got, not a proof.

A new copy must check a tiny pack in full before it replaces the old one; if anything fails, the old one stays.
MCVIEW, the 3D viewer, has nothing to install: open https://elkonia.com/mcview/ and drop a pack on it.

Exit 0 all done, 1 something could not be fetched or did not work, 2 bad arguments.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _config  # noqa: E402
import _versions  # noqa: E402

TAG = "[get_tools]"
VERSIONS = ("26.3", "26.4")                             # the versions this plugin builds for
MB = 1024 * 1024
MAX_FILE, MAX_UNPACKED = 20 * MB, 40 * MB               # the real files are under 3 MB
DATA = {"mcddd": [f"spec/{v}/{n}.json" for v in VERSIONS for n in ("commands", "registries")] + ["spec/mcdoc/symbols.json"],
        "mcjig": []}


class Failed(Exception):
    """This tool could not be fetched or does not work; the copy that was there stays."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise Failed(f"{req.full_url} points somewhere else ({newurl}); refused")


def fetch(url: str) -> bytes:
    if not url.startswith(_config.SITE + "/"):
        raise Failed(f"{url} is not on {_config.SITE}")
    req = urllib.request.Request(url, headers={"User-Agent": "packsmith-get-tools"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=60) as r:
            data = r.read(MAX_FILE + 1)
    except (urllib.error.URLError, OSError) as e:
        raise Failed(f"{url}: {e}")
    if len(data) > MAX_FILE:
        raise Failed(f"{url} is larger than {MAX_FILE // MB} MB; refused")
    return data


def unpack(tool: str, data: bytes, dest: Path) -> None:
    """Only <tool>/**.py may be in the zip. One member of any other kind refuses all of it."""
    want = re.compile(rf"{tool}/(?:[a-z0-9_]+/)*[a-z0-9_]+\.py", re.I)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            files = [i for i in z.infolist() if not i.is_dir()]
            odd = [i.filename for i in files if not want.fullmatch(i.filename)]
            if odd or not files:
                raise Failed(f"{tool}.zip holds something unexpected ({odd[0] if odd else 'nothing at all'}); refused")
            if sum(i.file_size for i in files) > MAX_UNPACKED:
                raise Failed(f"{tool}.zip unpacks to more than {MAX_UNPACKED // MB} MB; refused")
            for i in files:
                p = dest / i.filename
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(z.read(i))
    except zipfile.BadZipFile:
        raise Failed(f"{tool}.zip is not a zip file")


def try_out(tool: str, folder: Path) -> str:
    """Run the new copy on a tiny pack. Returns its version; raises when it does not check that pack in full."""
    version = "unknown"
    with tempfile.TemporaryDirectory(prefix="packsmith_get_tools_") as td:
        for mc in VERSIONS:
            pack = Path(td) / f"{mc}.zip"
            fmt = _versions.target(mc).pack_format
            with zipfile.ZipFile(pack, "w") as z:
                z.writestr("pack.mcmeta", json.dumps({"pack": {"description": "a test", "min_format": fmt, "max_format": fmt}}))
                z.writestr("data/packsmith_test/function/hello.mcfunction", "say hello\n")
            args = (["check", str(pack), "--mc", mc, "--format", "json", "--fail-on", "never"] if tool == "mcddd"
                    else ["graph", str(pack), "--json"])
            try:
                p = subprocess.run([sys.executable, "-X", "utf8", "-m", tool, *args], cwd=folder, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=120, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
                rep = json.loads(p.stdout)
            except (OSError, ValueError, subprocess.TimeoutExpired) as e:
                raise Failed(f"the new {tool} does not run: {str(e)[:200]}")
            if tool == "mcddd":
                if rep.get("complete") is not True:
                    raise Failed(f"the new mcddd did not check a {mc} pack in full")
                version = str(rep.get("version", version))
            elif rep.get("fault_count") != 0:
                raise Failed("the new mcjig finds faults in a pack that has no structures")
    if tool == "mcjig":
        m = re.search(r'__version__\s*=\s*"([^"]+)"', (folder / "mcjig" / "__init__.py").read_text(encoding="utf-8"))
        version = m.group(1) if m else version
    return version


def swap(new: Path, place: Path) -> None:
    """Put `new` where `place` is; whatever goes wrong, a working copy is left there."""
    old = place.with_name(place.name + ".old")
    if old.exists():
        shutil.rmtree(old)
    try:
        if place.exists():
            os.replace(place, old)
        try:
            os.replace(new, place)
        except OSError:
            if old.exists():
                os.replace(old, place)
            raise
    except OSError as e:
        raise Failed(f"{place} is in use and was not replaced ({e})")
    shutil.rmtree(old, ignore_errors=True)


def get(tool: str) -> str:
    root = _config.tools_dir()
    root.mkdir(parents=True, exist_ok=True)
    new = Path(tempfile.mkdtemp(prefix=f"{tool}.new.", dir=root))
    try:
        kept = {}
        for rel in [f"{tool}.zip"] + DATA[tool]:
            url = f"{_config.SITE}/{tool}/{rel}"
            data = fetch(url)
            kept[url] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            print(f"  {url}  {len(data)} bytes  sha256 {kept[url]['sha256']}")
            if rel.endswith(".zip"):
                unpack(tool, data, new)
            else:
                (new / rel).parent.mkdir(parents=True, exist_ok=True)
                (new / rel).write_bytes(data)
        version = try_out(tool, new)
        source = {"tool": tool, "version": version, "fetched": datetime.date.today().isoformat(), "files": kept}
        (new / "source.json").write_text(json.dumps(source, indent=1), encoding="utf-8")
        swap(new, root / tool)
        return version
    finally:
        shutil.rmtree(new, ignore_errors=True)


def status() -> None:
    for tool in _config.TOOLS.values():
        where = _config.path(f"{tool}_dir")
        try:
            s = json.loads((where / "source.json").read_text(encoding="utf-8")) if where else {}
        except (OSError, ValueError):
            s = {}
        print(f"{tool:<6} {where or 'not here'}" + (f"  version {s.get('version')}, fetched {s.get('fetched')}" if s else ""))
    print(f"mcview nothing to install: open {_config.MCVIEW} and drop a pack on it")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tools", nargs="*", metavar="TOOL", help="mcddd, mcjig (default: both)")
    ap.add_argument("--status", action="store_true", help="say what is here; download nothing")
    a = ap.parse_args(argv)
    unknown = sorted(set(a.tools) - set(DATA))
    if unknown:
        ap.error(f"unknown tool(s) {unknown}; known: {sorted(DATA)}")
    if a.status:
        status()
        return 0
    bad = 0
    for tool in dict.fromkeys(a.tools or DATA):
        try:
            print(f"{TAG} {tool}: version {get(tool)} is ready in {_config.tools_dir() / tool}")
        except (Failed, OSError) as e:
            bad = 1
            print(f"{TAG} ERROR: {tool}: {e}. Nothing was changed.", file=sys.stderr)
    return bad


if __name__ == "__main__":
    sys.exit(main())
