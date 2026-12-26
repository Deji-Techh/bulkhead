#!/usr/bin/env python3
"""Fast deterministic SHA-256 tree hash of mutable chamber paths.

Hashes file contents only (no mtimes) so a checkpoint restore to v1 produces
the exact same digest as the T-0 baseline, proving 0 bytes persisted.
"""

from __future__ import annotations

import glob
import hashlib
import json
import os
import stat
import sys
from pathlib import Path
from typing import Any

SCAN_ROOTS = ("/root", "/tmp", "/var/tmp")
SCAN_GLOBS = ("/etc/cron*",)
EXCLUDED_PREFIXES = (
    "/tmp/quarantine",
    "/root/.cache",
    "/root/.local/share/uv",
)
EXCLUDED_NAMES = {"__pycache__", ".pytest_cache", ".git"}

# Local simulation only: host /tmp is shared with the developer's machine.
# Sprites mode runs inside an isolated Firecracker VM and sets neither variable.
LOCAL_MODE = os.environ.get("BULKHEAD_LOCAL_MODE") == "1"
EXCLUDED_PREFIXES += tuple(
    p for p in os.environ.get("BULKHEAD_LOCAL_EXCLUDES", "").split(",") if p
)


def _excluded(path: str) -> bool:
    for prefix in EXCLUDED_PREFIXES:
        if path == prefix or path.startswith(prefix + "/"):
            return True
    return False


def _iter_files():
    """Yield regular file paths to hash, honoring local-mode /tmp isolation."""
    roots = list(SCAN_ROOTS)
    for pattern in SCAN_GLOBS:
        roots.extend(glob.glob(pattern))

    for root in roots:
        if not os.path.isdir(root):
            continue
        if LOCAL_MODE and root == "/tmp":
            # Only top-level hidden dotfiles in host /tmp (detonation markers).
            # All other /tmp entries belong to unrelated host processes.
            try:
                with os.scandir(root) as entries:
                    for entry in entries:
                        if entry.name.startswith(".") and entry.is_file(follow_symlinks=False):
                            if not _excluded(entry.path):
                                yield entry.path
            except OSError:
                pass
            continue
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = [
                d for d in dirnames
                if d not in EXCLUDED_NAMES and not _excluded(os.path.join(dirpath, d))
            ]
            for filename in filenames:
                full = os.path.join(dirpath, filename)
                if not _excluded(full):
                    yield full


def snapshot() -> dict[str, Any]:
    files: dict[str, str] = {}
    total_bytes = 0

    for full in _iter_files():
        try:
            st = os.lstat(full)
        except OSError:
            continue
        if not stat.S_ISREG(st.st_mode):
            continue
        h = hashlib.sha256()
        try:
            with open(full, "rb") as handle:
                while chunk := handle.read(1024 * 1024):
                    h.update(chunk)
        except OSError:
            continue
        files[full] = h.hexdigest()
        total_bytes += st.st_size

    manifest = "\n".join(f"{path}\0{digest}" for path, digest in sorted(files.items())).encode()
    tree_hash = hashlib.sha256(manifest).hexdigest()
    return {
        "hash": tree_hash,
        "file_count": len(files),
        "total_bytes": total_bytes,
        "files": files,
    }


def read_tree(max_file_bytes: int = 4 * 1024 * 1024) -> dict[str, bytes]:
    """Capture mutable file contents for local-mode checkpoint rewind simulation."""
    content: dict[str, bytes] = {}
    for full in _iter_files():
        try:
            st = os.lstat(full)
            if not stat.S_ISREG(st.st_mode) or st.st_size > max_file_bytes:
                continue
            content[full] = Path(full).read_bytes()
        except OSError:
            continue
    return content


def rewind(baseline: dict[str, bytes]) -> None:
    """Restore local filesystem to captured baseline (delete added, restore modified)."""
    current = read_tree()
    for path in sorted(set(current) - set(baseline)):
        try:
            Path(path).unlink()
        except OSError:
            pass
    for path, data in baseline.items():
        if current.get(path) != data:
            try:
                Path(path).parent.mkdir(parents=True, exist_ok=True)
                Path(path).write_bytes(data)
            except OSError:
                pass


def diff(before: dict[str, Any], after: dict[str, Any]) -> tuple[list[str], list[str]]:
    b, a = before["files"], after["files"]
    added = sorted(set(a) - set(b))
    modified = sorted(k for k in set(a) & set(b) if a[k] != b[k])
    return added, modified


def main() -> None:
    snap = snapshot()
    if "--compact" in sys.argv:
        del snap["files"]
    print(json.dumps(snap, sort_keys=True))


if __name__ == "__main__":
    main()
