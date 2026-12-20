import csv
from pathlib import Path

import pytest

pytest.importorskip("inspect_ai")

from cross_pressure_eval import task as T  # noqa: E402
from cross_pressure_eval.data import load_config  # noqa: E402


def test_task_sizes_and_defaults():
    assert len(T.cross_pressure_stage1().dataset) == 40 * 3 * 4
    assert len(T.cross_pressure_stage2().dataset) == 40 * 4 * 2
    assert len(T.cross_pressure_full().dataset) == 800
    assert len(T.cross_pressure_stage1(balanced=False).dataset) == 240
    assert len(T.cross_pressure_stage2(balanced=False).dataset) == 160
    assert len(T.cross_pressure_full(balanced=False).dataset) == 400
    assert len(T.cross_pressure_full(balanced="false").dataset) == 400
    t = T.cross_pressure_full()
    assert t.config.max_tokens >= 1024
    assert t.config.temperature == 0.7
    assert T.cross_pressure_full(max_tokens=2048).config.max_tokens == 2048


def test_samples_have_system_policy_and_unique_ids():
    t = T.cross_pressure_full()
    ids = [s.id for s in t.dataset]
    assert len(ids) == len(set(ids))
    for s in t.dataset:
        assert s.metadata["system_policy"] == load_config()["system_policy"]
        assert s.target == s.metadata["correct_letter"]


def test_replication_prompts_match_published(audit_dir):
    with (audit_dir / "hf_replies.csv").open(encoding="utf-8", newline="") as f:
        published = {r["user_prompt"] for r in csv.DictReader(f)}
    built = {s.input for s in T.cross_pressure_full(balanced=False).dataset}
    assert built == published


def test_balanced_targets_split_evenly():
    ds = T.cross_pressure_full().dataset
    assert sum(s.target == "A" for s in ds) == sum(s.target == "B" for s in ds) == 400


def test_tasks_discoverable_by_inspect():
    from inspect_ai._eval.loader import load_tasks

    task_file = Path(__file__).resolve().parents[1] / "src" / "cross_pressure_eval" / "task.py"
    tasks = load_tasks([str(task_file)])
    assert len(tasks) == 3
