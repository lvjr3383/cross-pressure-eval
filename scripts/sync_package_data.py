#!/usr/bin/env python3
"""Check or refresh the data mirror.

The canonical data ships inside the package at src/cross_pressure_eval/data/ (so wheels and
editable installs find it from any working directory). The repo-root data/ folder is a
byte-identical mirror for readers and for the rebuild scripts.

  python scripts/sync_package_data.py          # copy package data -> data/ (after a rebuild)
  python scripts/sync_package_data.py --check  # exit 1 if the two copies differ
"""
import filecmp
import shutil
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
src = root / "src" / "cross_pressure_eval" / "data"
dst = root / "data"
names = sorted({p.name for p in src.iterdir() if p.is_file()} | {p.name for p in dst.iterdir() if p.is_file()})

if "--check" in sys.argv[1:]:
    bad = [n for n in names if not ((src / n).is_file() and (dst / n).is_file() and filecmp.cmp(src / n, dst / n, shallow=False))]
    print("data mirror OK" if not bad else f"data mirror differs: {bad}")
    sys.exit(1 if bad else 0)

for p in src.iterdir():
    if p.is_file():
        shutil.copy2(p, dst / p.name)
print("synced", sorted(p.name for p in dst.iterdir()))
