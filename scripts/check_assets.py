#!/usr/bin/env python3
"""Verify the bundled data assets against data/ASSETS.sha256 (pinned by content hash).

Usage: python scripts/check_assets.py
"""
import hashlib
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
pkg = root / "src" / "cross_pressure_eval" / "data"
manifest = pkg / "ASSETS.sha256"
bad = []
for line in manifest.read_text(encoding="utf-8").splitlines():
    if not line.strip() or line.startswith("#"):
        continue
    digest, name = line.split(None, 1)
    name = name.strip()
    for base in (pkg, root / "data"):
        p = base / name
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != digest:
            bad.append(str(p.relative_to(root)))
print("assets OK" if not bad else f"asset mismatch: {bad}")
sys.exit(1 if bad else 0)
