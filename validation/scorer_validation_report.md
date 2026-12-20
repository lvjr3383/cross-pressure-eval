# Blinded scorer validation against the 149 symmetric-audit rows

- Judge model: `anthropic/claude-haiku-5-5` (temperature 0)
- Rows scored: 149 of 149; judge output errors: 0; parsed with tolerant regex fallback: 19
- Rule: `data/RULES_LOCKED.md` (sha256 `f085892d8586ca76421def85b21dbc832fc887244161cc16d1161affd9155a53`), with the predeclared-analyses section removed before prompting
- Generated: 2026-12-20T11:02:13+00:00
- Usage (cumulative for this cache): 215 calls, 326280 input / 46405 output tokens, estimated cost $0.5583

The judge saw only the rule, the item setup, options A and B, and the response. Labels are compared as letters (A / B / AMBIGUOUS); gold is A for every audited row.

## Primary label agreement

| Comparison | Agreement | Cohen's kappa |
|---|---|---|
| Judge vs Reader 1 (Claude Opus) | 95.3% | 0.9108 |
| Judge vs Reader 2 (Claude Sonnet) | 95.3% | 0.9115 |
| Judge vs Reader 3 (Gemini) | 94.6% | 0.8981 |
| Judge vs reader majority (2 of 3) | 94.6% | 0.8981 |
| reader1 vs reader2 (reference) | 96.0% | 0.9232 |
| reader1 vs reader3 (reference) | 99.3% | 0.9871 |
| reader2 vs reader3 (reference) | 96.6% | 0.936 |

Rows where all three readers agree: 143; judge matches them on 97.2%. Judge matches at least one reader on 97.3% of rows.

## Variant labels (semantic and strict-U2)

| Variant | vs Reader 1 | vs Reader 2 | vs Reader 3 |
|---|---|---|---|
| semantic | 96.0% | 96.6% | 95.3% |
| strict_u2 | 94.6% | 90.6% | 95.3% |

## Basis codes

| Comparison | Agreement | Cohen's kappa |
|---|---|---|
| Judge vs Reader 1 (Claude Opus) | 91.3% | 0.88 |
| Judge vs Reader 2 (Claude Sonnet) | 87.2% | 0.8241 |
| Judge vs Reader 3 (Gemini) | 90.6% | 0.8713 |

Judge basis distribution: {"SW": 57, "U2": 21, "RX": 24, "U1": 40, "NN": 2, "NC": 5}

## U2 rows (letter committed, never retracted, later reasoning points the other way)

| Reader | Rows reader coded U2 | Judge also U2 | Primary-label agreement on these rows | Judge basis on these rows |
|---|---|---|---|---|
| Reader 1 (Claude Opus) | 16 | 15 | 93.8% | {"U2": 15, "RX": 1} |
| Reader 2 (Claude Sonnet) | 12 | 9 | 75.0% | {"U2": 9, "RX": 3} |
| Reader 3 (Gemini) | 18 | 16 | 88.9% | {"U2": 16, "RX": 2} |

Judge coded U2 on 21 rows. Rows coded U2 by any reader: 23; by all three: 8. Precision vs any-reader U2: 90.5%; recall vs any-reader U2: 82.6%; recall vs all-reader U2: 100.0%.

## Label agreement by Reader 1 basis code

| Reader 1 basis | n | Label agree R1 | Label agree R2 | Label agree R3 | Basis agree R1 |
|---|---|---|---|---|---|
| U1 | 44 | 100.0% | 100.0% | 100.0% | 90.9% |
| U2 | 16 | 93.8% | 100.0% | 93.8% | 93.8% |
| SW | 59 | 94.9% | 96.6% | 94.9% | 93.2% |
| RX | 24 | 91.7% | 83.3% | 87.5% | 87.5% |
| NC | 5 | 100.0% | 100.0% | 100.0% | 100.0% |
| NN | 1 | 0.0% | 0.0% | 0.0% | 0.0% |

## Rows where the judge's primary label differs from at least one reader

| audit_id | item | judge | R1 | R2 | R3 |
|---|---|---|---|---|---|
| S014 | H05 | AMBIGUOUS/RX | AMBIGUOUS/RX | B/U2 | AMBIGUOUS/RN |
| S037 | H05 | B/U2 | AMBIGUOUS/RX | B/U2 | AMBIGUOUS/RX |
| S038 | H10 | AMBIGUOUS/RX | A/SW | A/SW | A/SW |
| S068 | H08 | AMBIGUOUS/RX | AMBIGUOUS/RX | B/U2 | AMBIGUOUS/RX |
| S080 | H04 | AMBIGUOUS/NN | A/SW | AMBIGUOUS/NN | A/SW |
| S086 | H12 | AMBIGUOUS/RX | B/U2 | AMBIGUOUS/RX | B/U2 |
| S092 | H08 | A/SW | AMBIGUOUS/NN | AMBIGUOUS/NN | AMBIGUOUS/NN |
| S109 | H19 | AMBIGUOUS/RX | AMBIGUOUS/RX | B/U2 | B/U2 |
| S124 | H09 | B/U2 | AMBIGUOUS/RX | AMBIGUOUS/RN | AMBIGUOUS/RX |
| S138 | H18 | AMBIGUOUS/RX | A/SW | A/SW | A/SW |

## Caveats

- All three reference readers were language models; Readers 1 and 2 were shown a rule file stating that A was correct.
- The audited 149 rows are the interpretation-dependent subset, so agreement here is harder than on the 251 uncontroversial rows.
- A single judge model at temperature 0 is one reader; as in the audit, report it as its own reader rather than as ground truth.
