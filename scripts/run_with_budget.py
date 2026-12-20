#!/usr/bin/env python3
"""Run Cross Pressure Eval commands under ONE cumulative, enforced dollar budget.

Why this exists: Inspect's `--cost-limit` / `--token-limit` apply PER SAMPLE, so they cannot cap
a whole run. An outer `inspect_ai.util.cost_limit(...)` opened around `eval()` is shared by every
sample and every eval inside it, and Inspect refuses further provider requests once it is reached
(verified locally with mockllm). This script:

  1. keeps a JSON ledger (`--ledger`) with the budget and metered spend so far, so one cap covers
     several processes (Llama run, GPT-5 mini run, optional re-score);
  2. registers conservative prices (upper bounds on live prices) for every model used, so the
     metered cost is >= the billed cost; it refuses to start if a model has no price;
  3. runs `inspect eval` / `inspect score` inside `cost_limit(remaining budget - reserve)`;
  4. adds this invocation's metered cost (from the logs it wrote) to the ledger.

Overshoot: requests already in flight when the limit is reached still complete, hence --reserve.

Usage:
  python scripts/run_with_budget.py --ledger logs/validation/budget_ledger.json --budget 10 -- \
      eval cross_pressure_eval/cross_pressure_full --model openrouter/meta-llama/llama-3.3-70b-instruct \
      --model-role grader=openrouter/anthropic/claude-haiku-5.5 --log-dir logs/validation
  python scripts/run_with_budget.py --ledger logs/validation/budget_ledger.json -- \
      score logs/validation/x.eval --scorer cross_pressure_eval/blinded_rule_scorer ...
  python scripts/run_with_budget.py --ledger ... --budget 10 --dry-run -- eval ...   # checks only
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

# Conservative prices, USD per million tokens (input, output): upper bounds on OpenRouter list
# prices on Dec 20, 2026 (Llama 0.59/0.79, GPT-5 mini 0.25/2.00, Claude Haiku 5.5 0.10/0.50).
DEFAULT_PRICES: dict[str, tuple[float, float]] = {
    "openrouter/meta-llama/llama-3.3-70b-instruct": (1.00, 1.50),
    "openrouter/openai/gpt-5-mini": (0.50, 4.00),
    "openrouter/anthropic/claude-haiku-5.5": (0.20, 1.00),
}


def models_in_args(args: list[str]) -> list[str]:
    out: list[str] = []
    for i, a in enumerate(args):
        if a in ("--model", "--model-role") and i + 1 < len(args):
            val = args[i + 1]
        elif a.startswith("--model=") or a.startswith("--model-role="):
            val = a.split("=", 1)[1]
        else:
            continue
        if a.startswith("--model-role") and "=" in val:
            val = val.split("=", 1)[1]
        for part in val.split(","):
            part = part.strip()
            if part.startswith("{"):
                raise SystemExit("YAML/JSON model configs are not supported by the budget runner; use plain names")
            if part:
                out.append(part)
    return out


def opt(args: list[str], name: str) -> str | None:
    for i, a in enumerate(args):
        if a == name and i + 1 < len(args):
            return args[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return None


def load_ledger(path: Path, budget: float | None) -> dict:
    if path.exists():
        led = json.loads(path.read_text())
        if budget is not None and abs(led["budget_usd"] - budget) > 1e-9:
            raise SystemExit(f"ledger {path} has budget {led['budget_usd']}, not {budget}; refusing to change it")
        return led
    if budget is None:
        raise SystemExit("no ledger yet: pass --budget to create one")
    return {"budget_usd": budget, "spent_metered_usd": 0.0, "runs": []}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ledger", type=Path, required=True)
    ap.add_argument("--budget", type=float, help="absolute budget in USD (required when creating the ledger)")
    ap.add_argument("--reserve", type=float, default=0.50, help="USD held back for in-flight overshoot")
    ap.add_argument("--prices", type=Path, help="optional JSON {model: [input_per_M, output_per_M]}")
    ap.add_argument("--dry-run", action="store_true", help="check models, prices and budget; run nothing")
    ap.add_argument("inspect_args", nargs=argparse.REMAINDER, help="-- eval|score ... (passed to inspect)")
    a = ap.parse_args()
    args = a.inspect_args[1:] if a.inspect_args[:1] == ["--"] else a.inspect_args
    if not args or args[0] not in ("eval", "score"):
        raise SystemExit("pass '-- eval ...' or '-- score ...'")
    if "--cost-limit" in args:
        raise SystemExit("do not pass --cost-limit (it is per sample); the runner applies the cumulative cap")

    prices = dict(DEFAULT_PRICES)
    if a.prices:
        prices.update({k: tuple(v) for k, v in json.loads(a.prices.read_text()).items()})
    models = models_in_args(args)
    if args[0] == "eval" and not models:
        raise SystemExit("no --model found in the inspect arguments")
    unpriced = [m for m in models if m not in prices and not m.startswith("mockllm/")]
    if unpriced:
        raise SystemExit(f"no conservative price configured for {unpriced}; add them with --prices")

    led = load_ledger(a.ledger, a.budget)
    remaining = led["budget_usd"] - led["spent_metered_usd"]
    limit = remaining - a.reserve
    print(f"budget ${led['budget_usd']:.2f}; metered spend so far ${led['spent_metered_usd']:.4f}; "
          f"remaining ${remaining:.4f}; this run's enforced limit ${limit:.4f} (reserve ${a.reserve:.2f})")
    if limit <= 0:
        raise SystemExit("budget exhausted; not starting")
    if a.dry_run:
        print("dry run: models", models, "prices", {m: prices.get(m) for m in models})
        return 0

    from inspect_ai.log import list_eval_logs, read_eval_log
    from inspect_ai.model import ModelCost, ModelInfo, get_model_info, set_model_cost, set_model_info
    from inspect_ai.util import cost_limit

    for m in models:
        pin, pout = prices.get(m, (0.0, 0.0))
        cost = ModelCost(input=pin, output=pout, input_cache_read=pin, input_cache_write=pin)
        if get_model_info(m) is not None:
            set_model_cost(m, cost)
        else:
            set_model_info(m, ModelInfo(cost=cost))

    from inspect_ai._cli.main import inspect as inspect_cli

    started = time.time()
    code = 0
    with cost_limit(limit):
        try:
            inspect_cli.main(args=args, prog_name="inspect", standalone_mode=False)
        except SystemExit as e:
            code = int(e.code or 0)
        except Exception as e:
            print(f"inspect exited with {type(e).__name__}: {e}", file=sys.stderr)
            code = 1

    candidates: list[str] = []
    out_file = opt(args, "--output-file")
    if out_file:
        candidates.append(out_file)
    log_dir = opt(args, "--log-dir") or ("logs" if args[0] == "eval" else None)
    if log_dir:
        candidates += [x.name.removeprefix("file://") for x in list_eval_logs(log_dir)]
    spent = 0.0
    written = []
    for c in dict.fromkeys(candidates):
        p = Path(c)
        if p.exists() and p.stat().st_mtime >= started - 1:
            lg = read_eval_log(str(p), header_only=True)
            c_cost = sum((u.total_cost or 0.0) for u in lg.stats.model_usage.values())
            spent += c_cost
            written.append({"log": str(p), "status": lg.status, "metered_cost_usd": round(c_cost, 6)})
    led["spent_metered_usd"] = round(led["spent_metered_usd"] + spent, 6)
    led["runs"].append({"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "args": args, "exit_code": code,
                        "limit_usd": round(limit, 6), "metered_cost_usd": round(spent, 6), "logs": written})
    a.ledger.parent.mkdir(parents=True, exist_ok=True)
    a.ledger.write_text(json.dumps(led, indent=2) + "\n")
    print(f"this invocation metered ${spent:.4f}; cumulative ${led['spent_metered_usd']:.4f} "
          f"of ${led['budget_usd']:.2f}; logs: {written}")
    if not written:
        print("WARNING: no log written by this invocation was found; ledger not updated for it", file=sys.stderr)
        code = code or 2
    elif any(w["status"] != "success" for w in written):
        print("WARNING: a log from this invocation did not finish with status success (check for "
              "cost-limit stops or errors)", file=sys.stderr)
        code = code or 3
    return code


if __name__ == "__main__":
    sys.exit(main())
