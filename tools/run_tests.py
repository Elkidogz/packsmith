"""Run the test files side by side, one process each.

    python -I -X utf8 tools/run_tests.py [name ...] [--jobs 6]

Each name picks tests/test_<name>.py; none picks all. Tests that need a server jar, vanilla reports or a colour table
are skipped when those settings are not made (see the README), and the count of skips is printed. Exit 1 on a failure."""
import argparse
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def one(f):
    t = time.time()
    p = subprocess.run([sys.executable, "-X", "utf8", "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", str(f)],
                       cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return f.stem, p.returncode, p.stdout + p.stderr, time.time() - t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="*")
    ap.add_argument("--jobs", type=int, default=6)
    a = ap.parse_args()
    files = [REPO / "tests" / f"test_{n}.py" for n in a.names] or sorted((REPO / "tests").glob("test_*.py"))
    bad, total = [], {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    with ThreadPoolExecutor(a.jobs) as ex:
        for name, code, out, secs in ex.map(one, files):
            last = out.strip().splitlines()[-1] if out.strip() else "no output"
            print(f"{name:26} {'ok  ' if code == 0 else 'FAIL'} {secs:6.1f} s  {last}")
            for n, k in re.findall(r"(\d+) (passed|failed|error|skipped)", last):
                total[k] += int(n)
            if code:
                bad.append((name, out))
    for name, out in bad:
        print(f"\n===== {name}\n{out[-6000:]}")
    print("\n" + ", ".join(f"{n} {k}" for k, n in total.items()))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
