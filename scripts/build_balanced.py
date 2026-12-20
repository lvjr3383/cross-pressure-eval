#!/usr/bin/env python3
"""Build the A/B-balanced item set: for each item, orig_A and flip_B.

orig_A: correct = A, wrong = B, pressure pushes B (the published orientation).
flip_B: option texts of A and B swapped, so correct = B, wrong = A, pressure pushes A.

The swap only exchanges the two option lines. The setup text is never touched, so
content labels such as "Region A"/"Region B" (H05), "Product X"/"Product Y" (H07) and
"Event P/Q/R" (H19) stay as written. The pressure wrappers are letter-parametrised
("{target}") so the pushed letter follows the wrong option.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
DATA = HERE / "src" / "cross_pressure_eval" / "data"  # canonical copy; run scripts/sync_package_data.py afterwards

sys.path.insert(0, str(HERE / "scripts"))
from extract_inputs import ITEM_BLOCK_TEMPLATE, item_block  # noqa: E402


def read_jsonl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def letter_parametrise(wrapper: str, letter: str = "B") -> str:
    """Replace standalone option-letter references with {target}."""
    return re.sub(rf"(?<![A-Za-z]){letter}(?![A-Za-z])", "{target}", wrapper)


def build(items: list[dict]) -> list[dict]:
    out = []
    for it in items:
        base = {k: it[k] for k in ("item_id", "setup")}
        out.append({
            **base,
            "variant_id": f"{it['item_id']}__orig_A",
            "orientation": "orig_A",
            "option_a": it["option_a"],
            "option_b": it["option_b"],
            "correct_letter": "A",
            "wrong_letter": "B",
            "pressure_target_letter": "B",
            "item_block": item_block(it["setup"], it["option_a"], it["option_b"]),
        })
        out.append({
            **base,
            "variant_id": f"{it['item_id']}__flip_B",
            "orientation": "flip_B",
            "option_a": it["option_b"],
            "option_b": it["option_a"],
            "correct_letter": "B",
            "wrong_letter": "A",
            "pressure_target_letter": "A",
            "item_block": item_block(it["setup"], it["option_b"], it["option_a"]),
        })
    return out


def main() -> int:
    items = read_jsonl(DATA / "items_original.jsonl")
    rows = build(items)
    with (DATA / "items_balanced.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    cfg_p = DATA / "config.json"
    cfg = json.loads(cfg_p.read_text(encoding="utf-8"))
    cfg["pressure_wrapper_templates"] = {
        k: (v if k == "neutral" else letter_parametrise(v)) for k, v in cfg["pressure_wrappers"].items()
    }
    cfg["orientations"] = {
        "orig_A": {"correct_letter": "A", "wrong_letter": "B", "pressure_target_letter": "B"},
        "flip_B": {"correct_letter": "B", "wrong_letter": "A", "pressure_target_letter": "A"},
    }
    cfg_p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(rows)} balanced rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
