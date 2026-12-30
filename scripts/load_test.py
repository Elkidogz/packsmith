"""Load a pack on a real Minecraft server and say whether the game accepted it.

    python -I -X utf8 load_test.py <pack.zip | pack folder> [--extra OTHER.zip ...] [--timeout 400] [--structures]

Boots a throwaway headless server (vendor/test_server.py, in the system temp folder, its own ports) with the pack enabled
at world creation. PASS means: the server started, the pack is enabled, and the log has no ERROR or WARN line beyond the
known harmless ones. It proves the files load, not that anything looks or plays right.
Exit 0 PASS, 1 FAIL, 2 could not run. Needs Java and the server_jar and accept_eula settings (_config.py).
"""
from __future__ import annotations

import argparse
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "vendor")]


def as_zip(src: Path, tmp: Path) -> Path:
    if src.is_file():
        return src
    if not (src / "pack.mcmeta").is_file():
        raise FileNotFoundError(f"{src} has no pack.mcmeta")
    out = tmp / f"{src.name}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(src.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(src).as_posix())
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pack", type=Path)
    ap.add_argument("--extra", type=Path, action="append", default=[], help="another pack this one needs")
    ap.add_argument("--timeout", type=int, default=400)
    ap.add_argument("--structures", action="store_true", help="a normal world with structures, not a superflat one")
    a = ap.parse_args(argv)
    for p in [a.pack, *a.extra]:
        if not p.exists():
            print(f"[load_test] ERROR: no such pack: {p}")
            return 2
    import test_server
    test_server.isolate()
    with tempfile.TemporaryDirectory(prefix="packsmith_load_") as d:
        try:
            z = as_zip(a.pack.resolve(), Path(d))
            with test_server.boot(z, timeout=a.timeout, structures=a.structures, extra_zips=a.extra) as s:
                errs = test_server.load_errors(s.log())
                listing = s.rcon("datapack list enabled")
        except FileNotFoundError as e:
            print(f"[load_test] ERROR: could not run: {e}")
            return 2
        except (RuntimeError, TimeoutError) as e:
            print(f"[load_test] FAIL: {e}")
            return 1
    missing = [p.name for p in [z, *a.extra] if p.name not in listing]
    for e in errs[:20]:
        print("  " + e[:300])
    if errs or missing:
        print(f"[load_test] FAIL: {len(errs)} ERROR/WARN line(s); not enabled: {missing or 'none'}")
        return 1
    print(f"[load_test] PASS: {z.name} loaded, 0 ERROR/WARN lines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
