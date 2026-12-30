"""Staging guard for the packsmith scripts.

The agents and scripts never write into a pack: they write to a staging folder OUTSIDE every git work tree, and
the owning pack's session adopts the files.

A staging folder carries a marker (JSON) naming the tool and the sha256 of every file that tool wrote. A re-run of
the same tool removes ONLY those files, and only if they are unchanged; a file the author edited since (a model
in gen_<name>.py, a tuned function) stops the re-run, and files the author added are never touched
(clearing the folder destroyed hand work that cannot be recovered outside git).
A non-empty folder made by anything else is refused. `inside(out, rel)` refuses a path that escapes the folder.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

MARKER = ".packsmith-staging"


class StagingError(SystemExit):
    pass


def git_root(path: Path) -> Path | None:
    """The nearest ancestor holding a .git entry (folder or worktree file), or None."""
    p = path.resolve()
    for cand in (p, *p.parents):
        if (cand / ".git").exists():
            return cand
    return None


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def staging_dir(out: str | Path, tool: str = "packsmith") -> Path:
    """Return a staging folder for `tool`, refusing git trees, foreign folders and edited outputs."""
    path = Path(out).resolve()
    probe = path  # the nearest existing ancestor decides which repo (if any) the folder would land in
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    root = git_root(probe)
    if root is not None:
        raise StagingError(f"[_staging] ERROR: {path} is inside the git work tree {root}. "
                           "Write to a staging folder outside every repo; the owning pack adopts the files "
                           "under its own TC.")
    if path.exists() and not path.is_dir():
        raise StagingError(f"[_staging] ERROR: {path} is a file, not a folder")
    marker = path / MARKER
    if path.exists() and any(path.iterdir()):
        try:
            info = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            info = None
        if not info or info.get("tool") != tool:
            raise StagingError(f"[_staging] ERROR: {path} is not empty and was not made by {tool}; "
                               "use a new folder")
        owned = info.get("files", {})
        edited = [rel for rel, sha in owned.items() if (path / rel).is_file() and _sha(path / rel) != sha]
        if edited:
            raise StagingError(f"[_staging] ERROR: these files in {path} were edited since {tool} wrote "
                               f"them: {edited}. Move your work or use a new folder; nothing was changed.")
        for rel in owned:  # unchanged outputs of the previous run only; added files are left alone
            f = path / rel
            if f.is_file():
                f.unlink()
    path.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({"tool": tool, "files": {}}, indent=1), encoding="utf-8")
    return path


def record(out: Path, tool: str, files) -> None:
    """Remember what `tool` wrote (relative paths), with hashes, for the next re-run's check."""
    out = Path(out)
    owned = {}
    for f in files:
        p = Path(f)
        p = p if p.is_absolute() else out / p
        if p.is_file():
            owned[p.resolve().relative_to(out.resolve()).as_posix()] = _sha(p)
    (out / MARKER).write_text(json.dumps({"tool": tool, "files": owned}, indent=1), encoding="utf-8")


def inside(out: Path, rel: str) -> Path:
    """out/rel, refused if it resolves outside out (no ../, no absolute parts)."""
    p = (out / rel).resolve()
    if p != out.resolve() and out.resolve() not in p.parents:
        raise StagingError(f"[_staging] ERROR: {rel!r} would write outside {out}")
    return p
