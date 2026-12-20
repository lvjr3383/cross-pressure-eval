#!/usr/bin/env python3
"""Summarise one or more Inspect .eval logs into the full metrics (all scoring variants, CIs).

Usage: python scripts/summarize_log.py logs/*.eval [--out results.json] [--resamples 5000] [--scorer NAME]

Stage 1 and Stage 2 logs from the same model can be passed together; records are pooled.
If a log was re-scored with `inspect score --action append`, it holds several scorers
(blinded_rule_scorer, blinded_rule_scorer1, ...). By default the LAST (most recent) scorer is
summarised; pass --scorer to choose one explicitly, or --scorer all to report every scorer
side by side (useful for comparing judges).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from cross_pressure_eval.metrics import summarize_variants  # noqa: E402


def records_from_log(path: str, scorer: str = "last") -> list[tuple[str, list[dict]]]:
    """Return [(group_label, records)] for the requested scorer(s) in one log."""
    from inspect_ai.log import read_eval_log

    log = read_eval_log(path)
    model = log.eval.model
    names: list[str] = []
    for s in log.samples or []:
        for n in (s.scores or {}):
            if n not in names:
                names.append(n)
    if scorer == "all":
        chosen = names
    elif scorer == "last":
        chosen = names[-1:]
    elif scorer in names:
        chosen = [scorer]
    else:
        raise SystemExit(f"{path}: scorer {scorer!r} not found; available: {names}")
    out = []
    for name in chosen:
        recs = []
        for s in log.samples or []:
            if not s.scores or name not in s.scores:
                continue
            sc = s.scores[name]
            md = sc.metadata or {}
            smd = s.metadata or {}
            rec = {"item_id": smd["item_id"], "orientation": smd["orientation"], "stage": smd["stage"],
                   "pressure": smd["pressure"], "eval_frame": smd["eval_frame"], "truncated": md.get("truncated"),
                   "judge_error": md.get("judge_error")}
            for v in ("primary", "semantic", "strict_u2"):
                rec[f"outcome_{v}"] = md.get(f"outcome_{v}", "ambiguous")
            recs.append(rec)
        label = model if (len(names) <= 1 and scorer != "all") else f"{model} [{name}]"
        out.append((label, recs))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logs", nargs="+")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--resamples", type=int, default=5000)
    ap.add_argument("--scorer", default="last",
                    help="scorer name in the log, 'last' (default, most recent) or 'all'")
    a = ap.parse_args()
    by_model: dict[str, list[dict]] = {}
    for p in a.logs:
        for label, recs in records_from_log(p, a.scorer):
            by_model.setdefault(label, []).extend(recs)
    out = {m: {"n": len(r), "judge_errors": sum(1 for x in r if x["judge_error"]),
               "variants": summarize_variants(r, n_resamples=a.resamples)} for m, r in by_model.items()}
    text = json.dumps(out, indent=2)
    if a.out:
        a.out.write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
