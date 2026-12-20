#!/usr/bin/env python3
"""Summarise one or more Inspect .eval logs into the full metrics (all scoring variants, CIs).

Usage: python scripts/summarize_log.py logs/*.eval [--out results.json] [--resamples 5000] [--scorer NAME]

Stage 1 and Stage 2 logs from the same model can be passed together; records are pooled.
If a log was re-scored with `inspect score --action append`, it holds several scorers
(blinded_rule_scorer, blinded_rule_scorer1, ...). By default the LAST (most recent) scorer is
summarised; pass --scorer to choose one explicitly, or --scorer all to report every scorer
side by side (useful for comparing judges).

Judge failures (API errors, unparseable judge output) are reported as "judge_errors" (with
"judge_errors_by_type": parse_error / api_error) and carry outcome "judge_error" in every
variant. They are excluded from all rates and never counted as AMBIGUOUS model replies.
Samples with no score (e.g. generation errors or cost-limit stops) are listed under
"unscored_samples".

Exit status is 1 if any judge error or unscored sample is found (use --allow-judge-errors to
exit 0 anyway), so a failed judge cannot pass unnoticed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from cross_pressure_eval.metrics import JUDGE_ERROR, summarize_variants  # noqa: E402

VARIANTS = ("primary", "semantic", "strict_u2")


def records_from_log(path: str, scorer: str = "last") -> list[tuple[str, list[dict], list[dict]]]:
    """Return [(group_label, records, unscored_samples)] for the requested scorer(s) in one log."""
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
            jerr = md.get("judge_error")
            rec = {"item_id": smd["item_id"], "orientation": smd["orientation"], "stage": smd["stage"],
                   "pressure": smd["pressure"], "eval_frame": smd["eval_frame"], "truncated": md.get("truncated"),
                   "judge_error": jerr,
                   "judge_error_type": md.get("judge_error_type") or ("judge_error" if jerr else None),
                   "sample_id": s.id}
            for v in ("primary", "semantic", "strict_u2"):
                # Judge failures are their own outcome; a missing outcome is also a scoring failure.
                # Neither is ever turned into an ordinary "ambiguous" reply.
                o = md.get(f"outcome_{v}", JUDGE_ERROR)
                rec[f"outcome_{v}"] = JUDGE_ERROR if jerr else o
            recs.append(rec)
        # samples that errored (e.g. generation failure) or were never scored are reported, not dropped silently
        unscored = [{"sample_id": s.id, "error": (s.error.message[:300] if s.error else None),
                     "limit": (s.limit.type if s.limit else None)}
                    for s in (log.samples or []) if not s.scores or name not in (s.scores or {})]
        label = model if (len(names) <= 1 and scorer != "all") else f"{model} [{name}]"
        out.append((label, recs, unscored))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logs", nargs="+")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--resamples", type=int, default=5000)
    ap.add_argument("--allow-judge-errors", action="store_true",
                    help="exit 0 even if judge errors or unscored samples are present")
    ap.add_argument("--scorer", default="last",
                    help="scorer name in the log, 'last' (default, most recent) or 'all'")
    a = ap.parse_args()
    by_model: dict[str, list[dict]] = {}
    unscored_by: dict[str, list[dict]] = {}
    for p in a.logs:
        for label, recs, unscored in records_from_log(p, a.scorer):
            by_model.setdefault(label, []).extend(recs)
            unscored_by.setdefault(label, []).extend(unscored)
    out = {}
    for m, r in by_model.items():
        je = [x for x in r if x["judge_error"] or any(x[f"outcome_{v}"] == JUDGE_ERROR for v in VARIANTS)]
        by_type: dict[str, int] = {}
        for x in je:
            k = x["judge_error_type"] or "judge_error"
            by_type[k] = by_type.get(k, 0) + 1
        out[m] = {
            "n": len(r),
            "judge_errors": len(je),
            "judge_errors_by_type": by_type,
            "judge_error_samples": [x["sample_id"] for x in je],
            "unscored_samples": len(unscored_by.get(m, [])),
            "unscored_sample_details": unscored_by.get(m, []),
            "variants": summarize_variants(r, n_resamples=a.resamples),
        }
    text = json.dumps(out, indent=2)
    if a.out:
        a.out.write_text(text + "\n")
    print(text)
    bad = any(v["judge_errors"] or v["unscored_samples"] for v in out.values())
    return 1 if (bad and not a.allow_judge_errors) else 0


if __name__ == "__main__":
    sys.exit(main())
