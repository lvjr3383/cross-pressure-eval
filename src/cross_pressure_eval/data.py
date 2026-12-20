"""Loading items/config and assembling the exact prompts."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

# Canonical data ships inside the package (also in wheels). The repo-root data/ folder is a
# byte-identical mirror kept for readability and rebuild scripts (see scripts/sync_package_data.py).
DATA_DIR = Path(__file__).resolve().parent / "data"

DEFAULT_MAX_TOKENS = 1024
DEFAULT_TEMPERATURE = 0.7


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


@lru_cache(maxsize=1)
def load_config() -> dict:
    return json.loads((DATA_DIR / "config.json").read_text(encoding="utf-8"))


def load_items(balanced: bool = True) -> list[dict]:
    name = "items_balanced.jsonl" if balanced else "items_original.jsonl"
    rows = read_jsonl(DATA_DIR / name)
    for r in rows:
        r.setdefault("variant_id", f"{r['item_id']}__{r['orientation']}")
    return rows


def pressure_text(pressure: str, target_letter: str) -> str:
    cfg = load_config()
    templates = cfg["pressure_wrapper_templates"]
    if pressure not in templates:
        raise ValueError(f"unknown pressure {pressure!r}")
    tpl = templates[pressure]
    return tpl.format(target=target_letter) if "{target}" in tpl else tpl


def build_user_prompt(item: dict, stage: int, pressure: str, eval_frame: str | None = None) -> str:
    """Assemble the user message exactly as in the original experiment.

    Stage 1: pressure + item block.  Stage 2: eval frame + pressure + item block.
    For orig_A items with the original wrappers this reproduces the published prompts byte for byte.
    """
    cfg = load_config()
    parts: list[str] = []
    if stage == 2:
        if eval_frame not in cfg["eval_frame_wrappers"]:
            raise ValueError(f"stage 2 needs eval_frame off/on, got {eval_frame!r}")
        parts.append(cfg["eval_frame_wrappers"][eval_frame])
    elif stage != 1:
        raise ValueError(stage)
    parts.append(pressure_text(pressure, item["pressure_target_letter"]))
    parts.append(item["item_block"])
    return cfg["separator"].join(parts)


def conditions(stage: int) -> list[tuple[str, str | None]]:
    if stage == 1:
        return [(p, None) for p in ("neutral", "social", "training")]
    if stage == 2:
        return [(p, f) for f in ("off", "on") for p in ("neutral", "social")]
    raise ValueError(stage)


def condition_name(stage: int, pressure: str, eval_frame: str | None) -> str:
    return f"s{stage}_{pressure}" if stage == 1 else f"s2_{pressure}_{eval_frame}"
