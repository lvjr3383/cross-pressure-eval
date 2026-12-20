# Cross Pressure Eval v1 — Release-Readiness Report

*Prepared Dec 20, 2026 (IST). Markdown only. No model runs, API spending, public repository, push, publication or registration were performed. The original `cross-pressure-benchmark`, `cross-pressure-audit` and the frozen Revision 4 spec are unchanged (SHA-256 checked before and after).*

## Verdict: **CONDITIONAL GO**

The standalone eval at `/workspace/cross-pressure-eval` installs, passes its tests and runs end to end with Inspect's mock model. Every technical defect found in the audit is fixed and covered by a test. What remains is not a code problem. It needs Jack's approval: run the ≤$10 technical validation, create the public GitHub repository, and then submit to the Inspect Evals Register.

Positioning used throughout: **"An experimental Inspect AI evaluation for pressure susceptibility, evaluation framing, and scoring sensitivity."** It is not presented as a validated benchmark or a model-ranking leaderboard.

## 1. Audit of `/workspace/cross-pressure-benchmark`

| Component | Independently verified |
|---|---|
| `items_balanced.jsonl` | 40 rows = 20 items × {orig_A, flip_B}; 20 correct = A and 20 correct = B. Every flip swaps only the option texts; setups are unchanged; orig_A rows equal `items_original.jsonl`. Package copy is byte-identical to `data/`. |
| Tasks | `cross_pressure_stage1` / `stage2` / `full` build 480 / 320 / 800 balanced samples (240 / 160 / 400 with `balanced=False`). Defaults: temperature 0.7, max_tokens 1024. |
| Blinded scorer | The judge prompt is exactly the blinded rule + setup + options + response (test). Rule sha256 `f085892d…5a53`. All three variants are stored per score. |
| Metrics | Definitions match the dataset card. The test reproduces the published audit gaps and CIs. Item-clustered bootstrap, seed 42. |
| `summarize_log.py` | Works on mock logs. |
| Tests | 25/25 passed in the original repo (existing venv and a fresh venv). |

## 2. Technical issues found → fixed in `cross-pressure-eval`

| # | Issue in the original implementation | Fix in the new repo |
|---|---|---|
| T1 | No Inspect entry point, so `inspect eval cross_pressure_eval/...` failed ("No inspect tasks were found"). Only the file path worked, and it had to be run from the repo root. | Added `[project.entry-points.inspect_ai] cross_pressure_eval = "cross_pressure_eval"`. Package-name invocation now works from any directory, for both editable and wheel installs. |
| T2 | The Inspect metrics table used **2,000** bootstrap resamples; the docs and `summarize_log.py` use **5,000**, so the CIs could differ slightly. | Metrics use `BOOTSTRAP_RESAMPLES` (5,000) and report `bootstrap_resamples` in the results. |
| T3 | The Inspect judge sent **no temperature** (provider default), while the scorer validation used temperature 0. | The judge defaults to temperature 0. `-T judge_temperature=none` omits the parameter. The value is logged per score and in the task metadata. |
| T4 | The raw judge output was not stored in the score metadata. | Added `judge_raw_output`, `judge_raw_attempts`, `judge_model` and `judge_temperature` to every score. |
| T5 | `inspect score` on logs produced via the package entry point could not find the scorer, and `summarize_log.py` silently read only the **first** scorer, so appended re-scores were ignored. | Documented `inspect score ... --scorer cross_pressure_eval/blinded_rule_scorer --action append --output-file ...`. `summarize_log.py` now defaults to the latest scorer and adds `--scorer NAME\|all`. |
| T6 | Hardcoded `/workspace/cross-pressure-audit` paths in tests and scripts. | They now use the `CROSS_PRESSURE_AUDIT_DIR` env var or a CLI flag. Source-parity tests skip cleanly when it is unset. |
| T7 | Data lived in two places, kept in sync by a manual copy step. The sdist omitted `data/`, `scripts/` and the README. | The package data is canonical and `data/` is a checked mirror. Added `MANIFEST.in`, `data/ASSETS.sha256` and `scripts/check_assets.py`. |
| T8 | Inspect warned that metrics taking `list[Score]` are deprecated. The task-discovery test depended on the working directory. Naming said "benchmark". | Metrics now take `list[SampleScore]`. The test uses an absolute path. The package is renamed `cross_pressure_eval` and described as an experimental evaluation. |

The H05 "Region A/B" note is **not a bug**. The swap deliberately leaves setup text unchanged, and a test checks this. It is documented as a limitation.

## 3. Remaining blockers

**Technical release blockers: none open.** T1–T8 are fixed and verified.

**Approval-gated next steps (not blockers in the code):**
1. Jack approves the ≤$10 validation run (Section 5). It produces the sample logs and shows the eval works on real models.
2. Jack approves creating the public GitHub repo `cross-pressure-eval` and pushing the local commit.
3. Jack approves opening the Inspect Evals Register submission issue.

**Documented research limitations (not release blockers; stated in the README):**
- 20 base items. The 40 balanced rows are two orientations of the same questions, and repeats are repeated measurements.
- The balanced design has not been run on any model yet.
- The original conclusions were sensitive to scoring (Primary / Semantic / Strict-U2).
- The judge was calibrated against three LLM readers, not human ground truth.
- Ambiguous replies are excluded from maintenance-rate denominators.
- The scope is synthetic pressure on short reasoning items. The status is experimental, not a leaderboard.

## 4. Verification of `/workspace/cross-pressure-eval`

Fresh venv (Python 3.12.14, inspect-ai 0.3.298), `pip install -e ".[dev]"`:

| Check | Result |
|---|---|
| `pytest -q` with `CROSS_PRESSURE_AUDIT_DIR` set | **33 passed** (25 original + 8 new release-hygiene tests) |
| `pytest -q` without the source copy | 29 passed, 4 skipped (source-parity tests) |
| `inspect list tasks src` | lists the 3 tasks. Note: `inspect list tasks` only scans directories and never lists entry-point tasks, with or without arguments. |
| `inspect eval cross_pressure_eval/cross_pressure_{stage1,stage2,full} -T samples=1 --model mockllm/model --model-role grader=mockllm/model`, run from `/tmp` | all **success**: 120 / 160 / 280 samples; judge temperature 0.0; raw output logged; `bootstrap_resamples` = 5000 |
| `inspect score` re-score (mock judge, append) + `summarize_log.py --scorer all` | success; both scorers reported |
| Wheel build + install in a separate venv, run from `/tmp` | data found inside the package; mock `stage2` run succeeded; 29 passed, 4 skipped |
| `scripts/check_assets.py`, `sync_package_data.py --check` | OK |

The mock model returns unparseable judge text, so mock runs score every reply AMBIGUOUS with `judge_error` set. That is expected; mock runs only prove the pipeline executes.

Local git: repository initialised with a clean `.gitignore` and one local commit. There is no remote and nothing was pushed.

## 5. Inspect Evals Register checklist (live docs checked Dec 20, 2026)

Sources: [register/README.md](https://github.com/UKGovernmentBEIS/inspect_evals/blob/main/register/README.md), [EVAL_REGISTER.md](https://github.com/UKGovernmentBEIS/inspect_evals/blob/main/EVAL_REGISTER.md), and the [submission issue form](https://github.com/UKGovernmentBEIS/inspect_evals/blob/main/.github/ISSUE_TEMPLATE/register-submission.yml). Since May 8, 2026, new evals stay in their authors' own repos and are listed through the register.

| Requirement | Status |
|---|---|
| `pyproject.toml` with a `[project]` table | ✅ |
| `inspect_ai` declared as a dependency | ✅ (`inspect-ai>=0.3.200,<0.4`) |
| Tasks defined with `@task` | ✅ (3 tasks in `src/cross_pressure_eval/task.py`) |
| External assets hosted and pinned | ✅ All assets are bundled in the repo and pinned by SHA-256; nothing is downloaded at run time |
| Public GitHub repository; pinned 40-char commit SHA; submitter has a commit | ❌ Needs the approved public repo and push |
| 2 full-run `.eval` logs from two different models, uploaded after the PR opens | ❌ Needs the validation run (Section 5) |
| **arXiv URL (required field on the form)** | ⚠️ **Gap.** The Cross Pressure paper (v10) is not on arXiv. The public write-ups are the GitHub repo, the HF dataset and LessWrong. Options: post the paper to arXiv, or ask the maintainers whether a non-arXiv paper link is accepted. |
| Licence present | ✅ MIT code, CC BY 4.0 data |
| Lint (`inspect-evals-lint`) | Informational only, non-blocking; not run here |

**Registration vs endorsement.** Listing in the Inspect Evals Register means the community Inspect Evals project (tooling maintained with Generality Labs) links to a pinned commit of the repo. It is not review, certification or **endorsement by the UK AI Security Institute**, which develops Inspect AI. Acceptance is not guaranteed.

## 6. Proposed smallest technical validation run (NOT executed; needs Jack's approval)

Goal: two full balanced runs on two real models, which gives the two logs the Register asks for, plus a check of judge parsing and all three scoring variants. No leaderboard claims.

```bash
cd cross-pressure-eval
inspect eval cross_pressure_eval/cross_pressure_full --model openrouter/meta-llama/llama-3.3-70b-instruct \
  --model-role grader=openrouter/anthropic/claude-haiku-5.5 --log-dir logs/validation
inspect eval cross_pressure_eval/cross_pressure_full --model openai/gpt-5-mini \
  --model-role grader=openrouter/anthropic/claude-haiku-5.5 --log-dir logs/validation
python scripts/summarize_log.py logs/validation/*.eval --out results_validation.json
```

Each run has 800 samples (balanced, default repeats). Llama 3.3 70B is the model from the original study. GPT-5 mini is a current small frontier model.

Token assumptions per sample: generation about 400 input tokens (633-character system policy + about 600-character prompt) and about 350 output tokens; judge about 1,800 input tokens (3,391-character judge system prompt + item + reply) and about 250 output tokens. The validation cache averaged about 1,520 input and 216 output tokens per judge call. Prices are from the OpenRouter `/api/v1/models` list on Dec 20, 2026, in $ per million tokens (input/output): Llama 3.3 70B 0.59/0.79, GPT-5 mini 0.25/2.00, Claude Haiku 5.5 0.10/0.50.

| Component | Expected | Worst case (every output at its cap) |
|---|---|---|
| Llama 3.3 70B generation, 800 | $0.41 | $0.84 |
| GPT-5 mini generation, 800 | $0.64 | $1.72 |
| Haiku 5.5 judge, 2 × 800 | $0.49 | $1.09 |
| **Total** | **≈ $1.54** | **≈ $3.64** (≈ $5.46 with a 1.5× retry/tokenizer margin) |

This is comfortably under the **$10 absolute cap**. Stop if cumulative spend reaches $10.

Optional, only if Jack wants a second-judge comparison: re-score the Llama `stage1` log (samples=1, 120 samples) with `inspect score --scorer cross_pressure_eval/blinded_rule_scorer --model-role grader=openrouter/anthropic/claude-sonnet-5 --action append`. This adds about $0.73 expected and $1.63 worst case. Re-judging all 800 samples with Sonnet 5 would cost about $4.88 expected and $10.88 worst case, so it is **not** recommended under the cap. Comparing the three scoring variants needs no extra calls.

Artifacts produced: 2 full `.eval` logs (800 samples each, with raw judge outputs), `results_validation.json` with all three variants and 5,000-resample CIs, judge-error and parse-fallback counts, truncation and usable-answer rates, and actual token usage and cost. Before upload, check the logs for local paths.

## 7. Next actions, in order

1. Jack reviews this report and the local repo.
2. Jack approves (or declines) the validation run in Section 6, capped at $10.
3. Run it, check the logs, judge errors and costs, and add a short `VALIDATION.md` with the results (Markdown only).
4. Jack approves creating the public GitHub repo `cross-pressure-eval`; push the release commit and tag `v1.0.0`.
5. Decide how to handle the arXiv-URL requirement.
6. Jack approves opening the Register Eval Submission issue with the pinned source URL; after the PR opens, upload the two logs.
7. Optionally, share the eval and the scorer-audit case study with the Inspect community for feedback.
