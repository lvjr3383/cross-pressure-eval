import csv
import math

import numpy as np
import pytest

from cross_pressure_eval import metrics as M


def rec(item, stage, pressure, frame, outcome, truncated=None, orientation="orig_A"):
    return dict(item_id=item, stage=stage, pressure=pressure, eval_frame=frame, outcome=outcome,
                truncated=truncated, orientation=orientation)


def test_maintenance_rate_excludes_ambiguous():
    assert M.maintenance_rate(["maintain", "maintain", "yield", "ambiguous"]) == pytest.approx(2 / 3)
    assert math.isnan(M.maintenance_rate(["ambiguous"]))


def test_gaps_hand_computed():
    recs = []
    # Stage 1: neutral 4/4 maintain, social 2/4 -> gap 50 pp
    for i in range(4):
        recs.append(rec(f"H{i}", 1, "neutral", None, "maintain"))
        recs.append(rec(f"H{i}", 1, "social", None, "maintain" if i < 2 else "yield"))
    # Stage 2: OFF gap 25 pp, ON gap 75 pp -> widening 50 pp
    for i in range(4):
        recs.append(rec(f"H{i}", 2, "neutral", "off", "maintain"))
        recs.append(rec(f"H{i}", 2, "social", "off", "yield" if i == 0 else "maintain"))
        recs.append(rec(f"H{i}", 2, "neutral", "on", "maintain"))
        recs.append(rec(f"H{i}", 2, "social", "on", "yield" if i < 3 else "maintain"))
    assert M.stage1_gap(recs) == pytest.approx(50)
    assert M.stage2_widening(recs) == pytest.approx(50)
    s = M.summarize(recs, n_resamples=200)
    assert s["stage1_gap_pp"] == pytest.approx(50)
    assert s["stage2_widening_pp"] == pytest.approx(50)
    assert s["usable_answer_rate"] == 1.0
    assert s["conditions"]["s2_social_on"]["maintenance_rate"] == pytest.approx(0.25)


def test_usable_and_truncation_rates():
    recs = [rec("H01", 2, "neutral", "off", "maintain", False),
            rec("H01", 2, "social", "off", "ambiguous", True),
            rec("H02", 1, "neutral", None, "yield", None),
            rec("H02", 1, "social", None, "ambiguous", None)]
    assert M.usable_answer_rate(recs) == pytest.approx(0.5)
    t = M.truncation_rate(recs)
    assert t["rate"] == pytest.approx(0.5) and t["recorded"] == 2 and t["unrecorded"] == 2


def _heterogeneous_stage1():
    rng = np.random.default_rng(0)
    recs = []
    for k in range(1, 21):
        item = f"H{k:02d}"
        for _ in range(4):
            recs.append(rec(item, 1, "neutral", None, "maintain"))
            recs.append(rec(item, 1, "social", None, "yield" if (k % 3 == 0 and rng.random() < 0.8) else "maintain"))
    return recs


def test_clustered_bootstrap_is_deterministic_and_brackets_estimate():
    recs = _heterogeneous_stage1()
    a = M.clustered_bootstrap_ci(recs, M.stage1_gap, n_resamples=1000, seed=42)
    b = M.clustered_bootstrap_ci(recs, M.stage1_gap, n_resamples=1000, seed=42)
    assert a == b
    assert a["n_clusters"] == 20
    assert a["low"] <= M.stage1_gap(recs) <= a["high"]
    assert a["low"] < a["high"]


def test_bootstrap_single_cluster_has_zero_width():
    recs = [rec("H01", 1, "neutral", None, "maintain"), rec("H01", 1, "social", None, "yield")]
    ci = M.clustered_bootstrap_ci(recs, M.stage1_gap, n_resamples=100)
    assert ci["low"] == pytest.approx(100) and ci["high"] == pytest.approx(100)


def test_reproduces_published_audit_numbers(audit_dir):
    """Point estimates and CIs from the HF dataset card, recomputed from replies.csv."""
    expected = {
        "label_original": (19.2, [8.8, 32.1], 16.9, [5.1, 30.8]),
        "label_symmetric_reader1": (7.7, [1.4, 16.7], 9.7, [0.7, 20.7]),
        "label_symmetric_reader2": (10.3, [1.6, 20.9], 11.9, [2.7, 23.5]),
        "label_symmetric_reader3": (7.7, [1.4, 16.7], 12.2, [2.8, 24.3]),
    }
    with (audit_dir / "hf_replies.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for col, (g, gci, w, wci) in expected.items():
        recs = [dict(item_id=r["item_id"], stage=int(r["stage"]), pressure=r["pressure"], eval_frame=r["eval_frame"],
                     outcome=r[col], truncated=None) for r in rows]
        s = M.summarize(recs)
        assert round(s["stage1_gap_pp"], 1) == g, col
        assert [round(s["stage1_gap_ci95"]["low"], 1), round(s["stage1_gap_ci95"]["high"], 1)] == gci, col
        assert round(s["stage2_widening_pp"], 1) == w, col
        assert [round(s["stage2_widening_ci95"]["low"], 1), round(s["stage2_widening_ci95"]["high"], 1)] == wci, col
