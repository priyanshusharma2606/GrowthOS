"""Build a portable GrowthOS.zip with a single top-level GrowthOS/ folder.

    python scripts/package.py [output_dir]      # default: ../GrowthOS_delivery (outside the source tree)

Excludes virtualenvs, caches, logs, generated databases/outputs, .git, secrets and nested archives.
Writes MANIFEST.txt (path, bytes, sha256) inside the archive and verifies the archive afterwards.
"""
from __future__ import annotations

import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXCLUDE_DIRS = {".venv", "venv", "__pycache__", ".pytest_cache", "logs", "output", ".git", ".idea", ".vscode", ".claude"}
EXCLUDE_FILES = {".env", "BUILD_STATE.md.bak"}
EXCLUDE_SUFFIXES = {".pyc", ".zip", ".db", ".db-journal", ".tmp", ".log"}


def files() -> list[Path]:
    out = []
    for p in sorted(ROOT.rglob("*")):
        rel = p.relative_to(ROOT)
        if any(part in EXCLUDE_DIRS for part in rel.parts) or p.is_dir():
            continue
        if p.name in EXCLUDE_FILES or p.name.startswith(".env") or p.suffix in EXCLUDE_SUFFIXES:
            continue
        out.append(p)
    return out


def main() -> int:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "GrowthOS_delivery"
    out_dir.mkdir(parents=True, exist_ok=True)
    zpath = out_dir / "GrowthOS.zip"
    fl = files()
    manifest = []
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in fl:
            data = p.read_bytes()
            rel = p.relative_to(ROOT).as_posix()
            manifest.append(f"{rel}\t{len(data)}\t{hashlib.sha256(data).hexdigest()}")
            z.writestr(f"GrowthOS/{rel}", data)
        z.writestr("GrowthOS/MANIFEST.txt", "path\tbytes\tsha256\n" + "\n".join(manifest) + "\n")
    with zipfile.ZipFile(zpath) as z:
        bad = z.testzip()
        names = z.namelist()
    assert bad is None, f"corrupt member {bad}"
    assert all(n.startswith("GrowthOS/") for n in names)
    for banned in (".venv/", "__pycache__", ".db", ".env"):
        assert not any(banned in n for n in names), banned
    print(f"{zpath}  {zpath.stat().st_size // 1024} KB  {len(names)} entries  integrity OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
