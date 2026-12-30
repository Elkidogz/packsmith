"""Save a pack's design references into <pack>/research/refs, with their sources.

Research is documented in the pack's research/ folder, with the images and documents it was drawn from. The inspiration-researcher returns a save list; this script fetches it.

    save_refs.py REFS.json PACK_DIR [--max-mb 10]

REFS.json is a list of {"url": direct image or PDF url, "page": the page it came from, "credit": who made it,
"note": what it shows}. Each file is saved as research/refs/NN_<slug>.<ext>, and research/refs/SOURCES.md gets one
line per file. research/ is private reference material: it never ships in a zip.

What it refuses (the file is not saved, the line says why):
- anything that is not https;
- a response whose content type is not a raster image (png, jpeg, webp, gif) or a PDF - no HTML, no SVG (it can
  carry scripts), no archives, nothing executable;
- bytes whose signature does not match that type;
- anything bigger than --max-mb, measured while reading (a lying Content-Length cannot get past it);
- a redirect to another scheme;
- a host that resolves to a private, loopback, link-local or reserved address, checked before the request and on
  every redirect (the list is written from web pages, so it is untrusted).

Exit 0: every reference saved. 1: some refused (listed). 2: bad input. Stdlib only. Nothing it saves is ever run.
"""
from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import re
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TAG = "[save_refs]"
TYPES = {"image/png": (".png", (b"\x89PNG\r\n\x1a\n",)), "image/jpeg": (".jpg", (b"\xff\xd8\xff",)),
         "image/webp": (".webp", (b"RIFF",)), "image/gif": (".gif", (b"GIF87a", b"GIF89a")),
         "application/pdf": (".pdf", (b"%PDF-",))}
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) reference-saver"


class Refused(Exception):
    pass


def public_host(url: str, resolve=socket.getaddrinfo) -> None:
    """Refuse a URL whose host is, or resolves to, a non-public address."""
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        raise Refused("no host")
    try:
        addrs = {ai[4][0] for ai in resolve(host, 443, proto=socket.IPPROTO_TCP)}
    except OSError as e:
        raise Refused(f"the host does not resolve: {e}") from e
    for a in addrs:
        ip = ipaddress.ip_address(a.split("%")[0])
        if not ip.is_global:
            raise Refused(f"{host} resolves to a non-public address ({ip})")


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise Refused(f"redirect to a non-https address: {newurl[:80]}")
        public_host(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def one(s) -> str:
    """One line, so a field cannot forge a SOURCES.md entry."""
    return " ".join(str(s).split())[:300]


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:40] or "ref"


def fetch(url: str, max_bytes: int, opener=None, resolve=socket.getaddrinfo) -> tuple[bytes, str]:
    if not url.lower().startswith("https://"):
        raise Refused("not an https address")
    public_host(url, resolve)
    opener = opener or urllib.request.build_opener(_HttpsOnly)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with opener.open(req, timeout=30) as r:
        ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype not in TYPES:
            raise Refused(f"content type {ctype or 'none'} is not a raster image or PDF")
        data = b""
        while True:
            chunk = r.read(65536)
            if not chunk:
                break
            data += chunk
            if len(data) > max_bytes:
                raise Refused(f"bigger than {max_bytes // 1048576} MB")
    if not data.startswith(TYPES[ctype][1]):
        raise Refused(f"the bytes are not a {ctype}")
    if ctype == "image/webp" and data[8:12] != b"WEBP":
        raise Refused("the bytes are not a image/webp")
    return data, ctype


def save(refs: list, pack_dir: Path, max_bytes: int, opener=None, resolve=socket.getaddrinfo,
         max_files: int = 40, max_total: int = 200 * 1048576) -> tuple[list, list]:
    """Each reference on its own: any error refuses that one and the run goes on; SOURCES.md
    gets its line right after the file is written; numbers continue from the highest one present and a file is never
    overwritten; the same bytes are never saved twice; a run stops at max_files files or max_total bytes."""
    out = pack_dir / "research" / "refs"
    out.mkdir(parents=True, exist_ok=True)
    nums = [int(m.group(1)) for f in out.iterdir() if (m := re.match(r"(\d+)_", f.name))]
    nxt = max(nums, default=0) + 1
    seen = {hashlib.sha256(f.read_bytes()).hexdigest() for f in out.iterdir() if f.is_file() and f.name != "SOURCES.md"}
    src = out / "SOURCES.md"
    saved, refused, total = [], [], 0
    for ref in refs:
        url = ref.get("url", "")
        if len(saved) >= max_files or total >= max_total:
            refused.append((url, f"the run's cap ({max_files} files, {max_total // 1048576} MB) is reached"))
            continue
        try:
            data, ctype = fetch(url, max_bytes, opener, resolve)
            h = hashlib.sha256(data).hexdigest()
            if h in seen:
                raise Refused("the same file is already saved")
            name = f"{nxt:02d}_{slug(ref.get('note') or ref.get('credit') or 'ref')}{TYPES[ctype][0]}"
            with (out / name).open("xb") as f:          # exclusive: never overwrite
                f.write(data)
            with src.open("a", encoding="utf-8") as f:
                if f.tell() == 0:
                    f.write("# Reference sources\n\nPrivate design references for this pack. They never ship. "
                            "Credit stays with each maker.\n\n")
                f.write(f"- `{name}`: {one(ref.get('note', ''))} - {one(ref.get('credit', 'unknown'))} - page "
                        f"{one(ref.get('page', '?'))} - file {one(url)}\n")
        except Exception as e:                          # noqa: BLE001  one bad reference never stops the run
            refused.append((url, str(e) if isinstance(e, Refused) else f"{type(e).__name__}: {e}"))
            continue
        seen.add(h)
        nxt += 1
        total += len(data)
        saved.append((name, ref))
    return saved, refused


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("refs")
    ap.add_argument("pack_dir")
    ap.add_argument("--max-mb", type=int, default=10)
    a = ap.parse_args(argv)
    try:
        refs = json.loads(Path(a.refs).read_text(encoding="utf-8-sig"))
        if not isinstance(refs, list) or not all(isinstance(r, dict) and isinstance(r.get("url"), str) for r in refs):
            raise ValueError("REFS.json must be a list of objects with a url")
    except (OSError, ValueError) as e:
        print(f"{TAG} ERROR {e}")
        return 2
    saved, refused = save(refs, Path(a.pack_dir), a.max_mb * 1048576)
    for n, r in saved:
        print(f"saved {n}  ({r.get('credit', 'unknown')})")
    for u, why in refused:
        print(f"REFUSED {u[:100]}: {why}")
    print(f"{TAG} {len(saved)} saved, {len(refused)} refused, into {Path(a.pack_dir) / 'research' / 'refs'}")
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
