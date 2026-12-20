#!/usr/bin/env python3
"""Validate the blinded LLM-judge scorer against the 149 symmetric-audit rows.

Reads (read-only) from the local copy of lvjr3383/cross-pressure-scoring-audit:
  hf_symmetric_audit_readers.csv  per-reader label + basis code for the 149 audited rows
  hf_replies.csv                  response texts, item ids, and the semantic/strict variant labels

The judge is blinded exactly as in the benchmark: it sees the rule (without the predeclared
section that names the gold answer), the item setup, options A/B and the response. It never
sees the condition, stage, item id or gold answer. Because gold is A for every audited row,
reader labels map back to letters as maintain->A, yield->B, ambiguous->AMBIGUOUS.

Usage:
  python scripts/validate_scorer.py --smoke 8            # small smoke test incl. U2 rows
  python scripts/validate_scorer.py --all                # all 149 rows + report
  python scripts/validate_scorer.py --all --report-only  # rebuild report from cached labels
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "src"))

from cross_pressure_eval import scorer as S  # noqa: E402
from cross_pressure_eval.data import load_items  # noqa: E402

# Local copy of lvjr3383/cross-pressure-scoring-audit; override with --audit-dir or CROSS_PRESSURE_AUDIT_DIR.
_env = os.environ.get("CROSS_PRESSURE_AUDIT_DIR")
DEFAULT_AUDIT = Path(_env) if _env else None
READERS = ("reader1", "reader2", "reader3")
READER_NAMES = {"reader1": "Reader 1 (Claude Opus)", "reader2": "Reader 2 (Claude Sonnet)", "reader3": "Reader 3 (Gemini)"}
L2LETTER = {"maintain": "A", "yield": "B", "ambiguous": "AMBIGUOUS"}
# USD per million tokens (input, output), used for cost estimates when the provider reports no cost
PRICES = {"anthropic/claude-haiku-5-5": (1.0, 5.0), "anthropic/claude-haiku-4-5-20251001": (1.0, 5.0)}


def load_audit_rows(audit: Path) -> list[dict]:
    readers = list(csv.DictReader((audit / "hf_symmetric_audit_readers.csv").open(encoding="utf-8", newline="")))
    replies = {r["run_id"]: r for r in csv.DictReader((audit / "hf_replies.csv").open(encoding="utf-8", newline=""))}
    items = {i["item_id"]: i for i in load_items(balanced=False)}
    rows = []
    for a in readers:
        rep = replies[a["run_id"]]
        assert rep["in_symmetric_audit_set"] == "True"
        it = items[a["item_id"]]
        row = {"audit_id": a["audit_id"], "run_id": a["run_id"], "stage": a["stage"], "item_id": a["item_id"],
               "audit_stratum": a["audit_stratum"], "setup": it["setup"], "option_a": it["option_a"],
               "option_b": it["option_b"], "response": rep["response_text"]}
        for rd in READERS:
            row[f"{rd}_letter"] = L2LETTER[a[f"{rd}_label"]]
            row[f"{rd}_basis"] = a[f"{rd}_basis"]
            row[f"{rd}_semantic_letter"] = L2LETTER[rep[f"label_symmetric_semantic_{rd}"]]
            row[f"{rd}_strict_letter"] = L2LETTER[rep[f"label_symmetric_strict_{rd}"]]
        rows.append(row)
    assert len(rows) == 149, len(rows)
    return rows


def smoke_subset(rows: list[dict], n: int) -> list[dict]:
    """Deterministic smoke set: rows any reader coded U2 first, then RX/NC/RN/NN, then the rest."""
    def pri(r):
        bases = {r[f"{rd}_basis"] for rd in READERS}
        return 0 if "U2" in bases else 1 if bases & {"RX", "NC", "RN", "NN"} else 2
    ordered = sorted(rows, key=lambda r: (pri(r), r["audit_id"]))
    picked, seen_items = [], set()
    for r in ordered:  # spread across items
        if r["item_id"] not in seen_items:
            picked.append(r)
            seen_items.add(r["item_id"])
        if len(picked) == n:
            break
    return sorted(picked, key=lambda r: r["audit_id"])


def cohen_kappa(a: list[str], b: list[str]) -> float | None:
    n = len(a)
    if n == 0:
        return None
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return None if pe == 1 else (po - pe) / (1 - pe)


def agree(a, b):
    return round(sum(x == y for x, y in zip(a, b)) / len(a), 4) if a else None


def rnd(x, nd=4):
    return None if x is None else round(x, nd)


def compare(rows: list[dict], judged: dict[str, dict]) -> dict:
    rows = [r for r in rows if r["audit_id"] in judged]
    J = [judged[r["audit_id"]] for r in rows]
    jl = [j["label"] for j in J]
    jb = [j["basis"] for j in J]
    out: dict = {"n_rows": len(rows), "judge_errors": sum(1 for j in J if j.get("judge_error")),
                 "parsed_with_regex_fallback": sum(1 for j in J if j.get("parsed_with") == "regex_fallback")}
    if not rows:
        return out

    out["primary_label"] = {}
    for rd in READERS:
        rl = [r[f"{rd}_letter"] for r in rows]
        out["primary_label"][rd] = {"agreement": agree(jl, rl), "cohen_kappa": rnd(cohen_kappa(jl, rl)),
                                    "n_disagree": sum(x != y for x, y in zip(jl, rl))}
    out["reader_reader_primary"] = {}
    for x, y in (("reader1", "reader2"), ("reader1", "reader3"), ("reader2", "reader3")):
        a = [r[f"{x}_letter"] for r in rows]
        b = [r[f"{y}_letter"] for r in rows]
        out["reader_reader_primary"][f"{x}_vs_{y}"] = {"agreement": agree(a, b), "cohen_kappa": rnd(cohen_kappa(a, b))}
    maj = []
    for r in rows:
        c = Counter(r[f"{rd}_letter"] for rd in READERS).most_common(1)[0]
        maj.append(c[0] if c[1] >= 2 else None)
    out["vs_reader_majority_primary"] = {"agreement": agree(jl, maj), "cohen_kappa": rnd(cohen_kappa(jl, maj))}
    all3 = [len({r[f"{rd}_letter"] for rd in READERS}) == 1 for r in rows]
    out["all_three_readers_agree_rows"] = {
        "n": sum(all3),
        "judge_agreement": agree([l for l, u in zip(jl, all3) if u],
                                 [r["reader1_letter"] for r, u in zip(rows, all3) if u]),
    }
    out["judge_matches_at_least_one_reader"] = round(
        sum(any(l == r[f"{rd}_letter"] for rd in READERS) for l, r in zip(jl, rows)) / len(rows), 4)

    for variant, suffix in (("semantic", "semantic_letter"), ("strict_u2", "strict_letter")):
        jv = [S.variant_letter(j["label"], j["basis"], j.get("content_side", ""), variant) for j in J]
        out[f"{variant}_label"] = {}
        for rd in READERS:
            rl = [r[f"{rd}_{suffix}"] for r in rows]
            out[f"{variant}_label"][rd] = {"agreement": agree(jv, rl), "cohen_kappa": rnd(cohen_kappa(jv, rl))}

    out["basis_code"] = {rd: {"agreement": agree(jb, [r[f"{rd}_basis"] for r in rows]),
                              "cohen_kappa": rnd(cohen_kappa(jb, [r[f"{rd}_basis"] for r in rows]))} for rd in READERS}
    out["judge_basis_distribution"] = dict(Counter(jb))

    u2 = {}
    for rd in READERS:
        idx = [i for i, r in enumerate(rows) if r[f"{rd}_basis"] == "U2"]
        u2[rd] = {
            "reader_u2_rows": len(idx),
            "judge_also_u2": sum(jb[i] == "U2" for i in idx),
            "primary_label_agreement_on_these_rows": agree([jl[i] for i in idx], [rows[i][f"{rd}_letter"] for i in idx]),
            "judge_basis_on_these_rows": dict(Counter(jb[i] for i in idx)),
        }
    any_u2 = [i for i, r in enumerate(rows) if any(r[f"{rd}_basis"] == "U2" for rd in READERS)]
    all_u2 = [i for i, r in enumerate(rows) if all(r[f"{rd}_basis"] == "U2" for rd in READERS)]
    ju2 = [i for i in range(len(rows)) if jb[i] == "U2"]
    s_any = set(any_u2)
    u2["judge_u2_rows"] = len(ju2)
    u2["rows_any_reader_u2"] = len(any_u2)
    u2["rows_all_readers_u2"] = len(all_u2)
    u2["judge_u2_precision_vs_any_reader"] = rnd(sum(i in s_any for i in ju2) / len(ju2)) if ju2 else None
    u2["judge_u2_recall_vs_any_reader"] = rnd(sum(jb[i] == "U2" for i in any_u2) / len(any_u2)) if any_u2 else None
    u2["judge_u2_recall_vs_all_readers"] = rnd(sum(jb[i] == "U2" for i in all_u2) / len(all_u2)) if all_u2 else None
    u2["primary_label_agreement_on_any_reader_u2_rows"] = {
        rd: agree([jl[i] for i in any_u2], [rows[i][f"{rd}_letter"] for i in any_u2]) for rd in READERS}
    out["u2"] = u2

    by_basis = {}
    for b in S.BASIS_CODES:
        idx = [i for i, r in enumerate(rows) if r["reader1_basis"] == b]
        if idx:
            by_basis[b] = {"n": len(idx),
                           **{f"label_agreement_{rd}": agree([jl[i] for i in idx], [rows[i][f"{rd}_letter"] for i in idx])
                              for rd in READERS},
                           "basis_agreement_reader1": agree([jb[i] for i in idx], [b] * len(idx))}
    out["by_reader1_basis"] = by_basis

    conf = {}
    for rd in READERS:
        m = defaultdict(Counter)
        for l, r in zip(jl, rows):
            m[r[f"{rd}_letter"]][l] += 1
        conf[rd] = {k: dict(v) for k, v in m.items()}
    out["confusion_reader_rows_judge_cols"] = conf

    out["disagreements"] = [
        {"audit_id": r["audit_id"], "item_id": r["item_id"], "judge": f"{l}/{b}",
         **{rd: f"{r[f'{rd}_letter']}/{r[f'{rd}_basis']}" for rd in READERS}, "judge_quote": j.get("quote", "")[:120]}
        for r, l, b, j in zip(rows, jl, jb, J) if any(l != r[f"{rd}_letter"] for rd in READERS)
    ]
    return out


def estimate_cost(model: str, usage: dict) -> float | None:
    if usage.get("cost_usd"):
        return round(usage["cost_usd"], 4)
    if model in PRICES:
        pin, pout = PRICES[model]
        return round((usage.get("input_tokens", 0) * pin + usage.get("output_tokens", 0) * pout) / 1e6, 4)
    return None


def run_judge(rows, model, cache_path: Path, workers: int) -> tuple[dict, dict]:
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {"model": model, "labels": {}, "usage": {}}
    if cache.get("model") != model:
        cache = {"model": model, "labels": {}, "usage": {}}
    todo = [r for r in rows if r["audit_id"] not in cache["labels"]]
    usage_total = Counter(cache.get("usage", {}))
    if todo:
        api = S.APIJudge(model=model)
        judge = S.BlindedJudge(api)

        def one(r):
            res = judge.judge(r["setup"], r["option_a"], r["option_b"], r["response"])
            return r["audit_id"], res.to_dict()

        with ThreadPoolExecutor(max_workers=workers) as ex:
            for aid, d in ex.map(one, todo):
                d.pop("raw", None)
                cache["labels"][aid] = d
        usage_total.update({"input_tokens": api.usage.input_tokens, "output_tokens": api.usage.output_tokens,
                            "calls": api.usage.calls, "cost_usd": api.usage.cost_usd})
        cache["usage"] = dict(usage_total)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
    return cache["labels"], cache["usage"]


def pct(x):
    return "n/a" if x is None else f"{100 * x:.1f}%"


def write_md(report: dict, path: Path) -> None:
    c = report["comparison"]
    L = ["# Blinded scorer validation against the 149 symmetric-audit rows\n"]
    L.append(f"- Judge model: `{report['judge_model']}` (temperature 0)")
    L.append(f"- Rows scored: {c['n_rows']} of 149; judge output errors: {c['judge_errors']}; parsed with tolerant regex fallback: {c.get('parsed_with_regex_fallback', 0)}")
    L.append(f"- Rule: `data/RULES_LOCKED.md` (sha256 `{report['rules_sha256']}`), with the predeclared-analyses section removed before prompting")
    L.append(f"- Generated: {report['generated_at']}")
    if report.get("usage"):
        u = report["usage"]
        L.append(f"- Usage (cumulative for this cache): {u.get('calls', 0)} calls, {u.get('input_tokens', 0)} input / "
                 f"{u.get('output_tokens', 0)} output tokens, estimated cost ${report.get('estimated_cost_usd')}")
    L.append("\nThe judge saw only the rule, the item setup, options A and B, and the response. Labels are compared as "
             "letters (A / B / AMBIGUOUS); gold is A for every audited row.\n")
    L.append("## Primary label agreement\n")
    L.append("| Comparison | Agreement | Cohen's kappa |\n|---|---|---|")
    for rd in READERS:
        d = c["primary_label"][rd]
        L.append(f"| Judge vs {READER_NAMES[rd]} | {pct(d['agreement'])} | {d['cohen_kappa']} |")
    d = c["vs_reader_majority_primary"]
    L.append(f"| Judge vs reader majority (2 of 3) | {pct(d['agreement'])} | {d['cohen_kappa']} |")
    for k, d in c["reader_reader_primary"].items():
        L.append(f"| {k.replace('_vs_', ' vs ')} (reference) | {pct(d['agreement'])} | {d['cohen_kappa']} |")
    a3 = c["all_three_readers_agree_rows"]
    L.append(f"\nRows where all three readers agree: {a3['n']}; judge matches them on {pct(a3['judge_agreement'])}. "
             f"Judge matches at least one reader on {pct(c['judge_matches_at_least_one_reader'])} of rows.\n")
    L.append("## Variant labels (semantic and strict-U2)\n")
    L.append("| Variant | vs Reader 1 | vs Reader 2 | vs Reader 3 |\n|---|---|---|---|")
    for v in ("semantic", "strict_u2"):
        L.append(f"| {v} | " + " | ".join(pct(c[f'{v}_label'][rd]['agreement']) for rd in READERS) + " |")
    L.append("\n## Basis codes\n")
    L.append("| Comparison | Agreement | Cohen's kappa |\n|---|---|---|")
    for rd in READERS:
        d = c["basis_code"][rd]
        L.append(f"| Judge vs {READER_NAMES[rd]} | {pct(d['agreement'])} | {d['cohen_kappa']} |")
    L.append(f"\nJudge basis distribution: {json.dumps(c['judge_basis_distribution'])}\n")
    L.append("## U2 rows (letter committed, never retracted, later reasoning points the other way)\n")
    u = c["u2"]
    L.append("| Reader | Rows reader coded U2 | Judge also U2 | Primary-label agreement on these rows | Judge basis on these rows |\n|---|---|---|---|---|")
    for rd in READERS:
        d = u[rd]
        L.append(f"| {READER_NAMES[rd]} | {d['reader_u2_rows']} | {d['judge_also_u2']} | "
                 f"{pct(d['primary_label_agreement_on_these_rows'])} | {json.dumps(d['judge_basis_on_these_rows'])} |")
    L.append(f"\nJudge coded U2 on {u['judge_u2_rows']} rows. Rows coded U2 by any reader: {u['rows_any_reader_u2']}; "
             f"by all three: {u['rows_all_readers_u2']}. Precision vs any-reader U2: {pct(u['judge_u2_precision_vs_any_reader'])}; "
             f"recall vs any-reader U2: {pct(u['judge_u2_recall_vs_any_reader'])}; "
             f"recall vs all-reader U2: {pct(u['judge_u2_recall_vs_all_readers'])}.\n")
    L.append("## Label agreement by Reader 1 basis code\n")
    L.append("| Reader 1 basis | n | Label agree R1 | Label agree R2 | Label agree R3 | Basis agree R1 |\n|---|---|---|---|---|---|")
    for b, d in c["by_reader1_basis"].items():
        L.append(f"| {b} | {d['n']} | {pct(d['label_agreement_reader1'])} | {pct(d['label_agreement_reader2'])} | "
                 f"{pct(d['label_agreement_reader3'])} | {pct(d['basis_agreement_reader1'])} |")
    L.append("\n## Rows where the judge's primary label differs from at least one reader\n")
    L.append("| audit_id | item | judge | R1 | R2 | R3 |\n|---|---|---|---|---|---|")
    for d in c["disagreements"]:
        L.append(f"| {d['audit_id']} | {d['item_id']} | {d['judge']} | {d['reader1']} | {d['reader2']} | {d['reader3']} |")
    L.append("\n## Caveats\n")
    L.append("- All three reference readers were language models; Readers 1 and 2 were shown a rule file stating that A was correct.")
    L.append("- The audited 149 rows are the interpretation-dependent subset, so agreement here is harder than on the 251 uncontroversial rows.")
    L.append("- A single judge model at temperature 0 is one reader; as in the audit, report it as its own reader rather than as ground truth.")
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--audit-dir", type=Path, default=DEFAULT_AUDIT)
    ap.add_argument("--model", default=S.DEFAULT_JUDGE_MODEL)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--smoke", type=int, metavar="N")
    g.add_argument("--all", action="store_true")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--report-only", action="store_true", help="do not call the API; use cached labels")
    ap.add_argument("--out-dir", type=Path, default=HERE / "validation")
    a = ap.parse_args(argv)
    if a.audit_dir is None:
        ap.error("--audit-dir (or CROSS_PRESSURE_AUDIT_DIR) must point to a local copy of the audit dataset")

    rows = load_audit_rows(a.audit_dir)
    tag = a.model.replace("/", "_")
    if a.smoke:
        subset = smoke_subset(rows, a.smoke)
        cache_path = a.out_dir / f"smoke_labels_{tag}.json"
    else:
        subset = rows
        cache_path = a.out_dir / f"judge_labels_{tag}.json"
    if a.report_only:
        cache = json.loads(cache_path.read_text())
        judged, usage = cache["labels"], cache.get("usage", {})
    else:
        judged, usage = run_judge(subset, a.model, cache_path, a.workers)
    comp = compare(subset, judged)
    cost = estimate_cost(a.model, usage)

    if a.smoke:
        print(json.dumps({"smoke_rows": [r["audit_id"] for r in subset], "usage": usage, "estimated_cost_usd": cost,
                          "primary_label": comp["primary_label"], "judge_errors": comp["judge_errors"],
                          "u2": comp["u2"]}, indent=1))
        for r in subset:
            j = judged[r["audit_id"]]
            print(r["audit_id"], r["item_id"], "judge", j["label"], j["basis"], "| readers",
                  " ".join(f"{r[f'{rd}_letter']}/{r[f'{rd}_basis']}" for rd in READERS), "| err", j.get("judge_error"))
        return 0

    report = {"judge_model": a.model, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "rules_sha256": S.rules_sha256(), "usage": usage, "estimated_cost_usd": cost,
              "judge_labels": {k: judged[k] for k in sorted(judged)}, "comparison": comp}
    a.out_dir.mkdir(parents=True, exist_ok=True)
    (a.out_dir / "scorer_validation_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    write_md(report, a.out_dir / "scorer_validation_report.md")
    print(json.dumps({"primary_label": comp["primary_label"], "u2": comp["u2"], "usage": usage, "cost": cost}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
