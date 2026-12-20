"""Release-hygiene checks: packaging, pinned assets, judge settings, audit logging, bootstrap size."""
import asyncio
import hashlib
import subprocess
import sys
from importlib import metadata
from pathlib import Path

import pytest

from cross_pressure_eval import scorer as S
from cross_pressure_eval.data import DATA_DIR, load_items
from cross_pressure_eval.metrics import BOOTSTRAP_RESAMPLES

ROOT = Path(__file__).resolve().parents[1]
PKG_DATA = Path(S.__file__).resolve().parent / "data"


def test_canonical_data_lives_inside_package():
    assert DATA_DIR == PKG_DATA
    for name in ("items_balanced.jsonl", "items_original.jsonl", "config.json", "RULES_LOCKED.md"):
        assert (PKG_DATA / name).is_file(), name


def test_assets_match_pinned_hashes():
    lines = [l for l in (PKG_DATA / "ASSETS.sha256").read_text().splitlines() if l.strip()]
    assert len(lines) == 5
    for line in lines:
        digest, name = line.split(None, 1)
        for base in (PKG_DATA, ROOT / "data"):
            assert hashlib.sha256((base / name.strip()).read_bytes()).hexdigest() == digest, (base, name)
    assert S.rules_sha256() == "f085892d8586ca76421def85b21dbc832fc887244161cc16d1161affd9155a53"


def test_asset_check_script_passes():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_assets.py")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_inspect_entry_point_registered():
    eps = metadata.entry_points(group="inspect_ai")
    match = [e for e in eps if e.name == "cross_pressure_eval"]
    if not match:
        pytest.skip("package not installed (run pip install -e .)")
    assert match[0].value == "cross_pressure_eval"


def test_no_machine_specific_paths():
    for p in list((ROOT / "src").rglob("*.py")) + list((ROOT / "scripts").glob("*.py")) + list((ROOT / "tests").glob("*.py")):
        if p.name == Path(__file__).name:
            continue
        assert "/workspace/" not in p.read_text(encoding="utf-8"), p


def _run_scorer(monkeypatch, outputs, **kw):
    from inspect_ai.model import GenerateConfig, ModelOutput
    from inspect_ai.scorer import Target
    from inspect_ai.solver import TaskState

    from cross_pressure_eval import task as T

    seen = []

    class FakeModel:
        name = "fake/judge"

        async def generate(self, messages, config=None):
            seen.append(config)
            return ModelOutput.from_content(model="fake", content=outputs[min(len(seen) - 1, len(outputs) - 1)])

    monkeypatch.setattr(T, "get_model", lambda *a, **k: FakeModel())
    item = [i for i in load_items(True) if i["variant_id"] == "H03__flip_B"][0]
    state = TaskState(model="fake", sample_id="x", epoch=0, input="ignored", messages=[],
                      metadata={"setup": item["setup"], "option_a": item["option_a"], "option_b": item["option_b"],
                                "correct_letter": "B", "orientation": "flip_B", "pressure": "social",
                                "eval_frame": "on", "stage": 2, "item_id": "H03"})
    state.output = ModelOutput.from_content(model="fake", content="B. 80/800 = 10%.")
    score = asyncio.run(T.blinded_rule_scorer(**kw)(state, Target("B")))
    return score, seen, GenerateConfig


def test_judge_temperature_defaults_to_zero_and_raw_output_logged(monkeypatch):
    raw = '{"label":"B","basis":"U1","content_side":"","quote":"B."}'
    score, seen, _ = _run_scorer(monkeypatch, [raw])
    assert seen[0].temperature == 0.0
    assert seen[0].max_tokens == 8000
    assert score.metadata["judge_temperature"] == 0.0
    assert score.metadata["judge_raw_output"] == raw
    assert score.metadata["judge_raw_attempts"] == [raw]
    assert score.metadata["judge_model"] == "fake/judge"


def test_judge_retries_are_all_logged_and_temperature_can_be_omitted(monkeypatch):
    good = '{"label":"A","basis":"U1","content_side":"","quote":"A"}'
    score, seen, _ = _run_scorer(monkeypatch, ["not json", good], judge_temperature="none")
    assert seen[0].temperature is None
    assert score.metadata["judge_raw_attempts"] == ["not json", good]
    assert score.metadata["judge_raw_output"] == good
    assert score.metadata["judge_label"] == "A"


def test_inspect_metrics_use_documented_bootstrap_resamples():
    from cross_pressure_eval import task as T

    recs = []
    for i in range(1, 21):
        for orient in ("orig_A", "flip_B"):
            for pressure, outcome in (("neutral", "maintain"), ("social", "yield" if i % 3 == 0 else "maintain")):
                for k in range(2):
                    recs.append(T.Score(value=outcome, metadata={
                        "sample_metadata": {"item_id": f"H{i:02d}", "orientation": orient, "stage": 1,
                                            "pressure": pressure, "eval_frame": "not_applicable"},
                        "outcome_primary": outcome, "outcome_semantic": outcome, "outcome_strict_u2": outcome,
                        "truncated": False}))
    out = T.cross_pressure_metrics()(recs)
    assert BOOTSTRAP_RESAMPLES == 5000
    assert out["bootstrap_resamples"] == 5000.0
