# P8 Phase 2 — Stage 4 yield re-measurement, written before the run

**Written BEFORE the run.** The cell being re-measured is quoted unaltered from
`docs/aip/TRUNCATION_FIX_ACCEPTANCE_PRECOMMITMENT.md` (RESULTS section).

## What this closes

`docs/aip/P8_JSON_PARSE_FAILURE_PRECOMMITMENT.md` Phase 1 derived a recommended
configuration (`AGENT_OUTPUT_RESERVE_TOKENS` 1,024 → 3,072; thinking OFF by default) and
stated its own closing line: Phase 2 (production fallback rate on matched denominators)
"is not yet run; no acceptance claim is made from Phase 1." That config landed at
`a673449` (2026-08-26). No production run has completed past Stage 2 since, because
T-070/T-069/T-071/T-073 and the CatBoost `build_estimator` defect (Package 1, this
session) blocked every attempt at the same choke point. All four are now closed
(`68e3707`, `cef7a12`, `84e25be`, `a476c58` — current HEAD). This is the first run capable
of reaching Stage 4 with the P8 config live.

## The cell that must invert

BEFORE (`be9d617`, both BEFORE and AFTER arms — identical, decomposed inside the Stage 4
window, n=8 candidates):

| outcome | count |
|---|---|
| `structured circuit is open` — NO model call | 6 |
| `all models failed` — parse failure | 1 |
| successful model responses | 1 |

**1/8 reached the model.** The P8 pre-commitment's own alternative-1 path: "fix the parse
failures first... with the fallback rate near zero, this same design yields ~8 real
candidates and becomes answerable as written."

## Prediction, tiered exactly as the prior document's branch table

| successful model responses | licenses | does NOT license |
|---|---|---|
| **≥ 6/8** | P8's fix transfers to production; the circuit-open+parse-failure cell inverts; Stage 4 yield becomes answerable as a proposal-quality question | promotion, tree depth, or candidate correctness — separate questions |
| **2–5/8** | P8 helped but did not eliminate the mechanism; a second cause must be named before further tuning | reading a partial recovery as closure |
| **≤ 1/8 (unchanged from BEFORE)** | P8's isolated-harness result (12/12 parses, Phase 1) did NOT transfer to the production call path; name the discrepancy before touching config again | reverting `a673449` — Phase 1's raw-response result is independently real |
| **run does not reach Stage 4** | the INSTRUMENT failed (upstream stage) | anything about P8 |

## Stated limits (0al)

- **n = 8**, one run, one dataset (NBA draft, `Drafted` target), one model
  (`qwen3:4b-q4_K_M`), HEAD `a476c58`. A count out of 8 distinguishes 6 from 1; it is not a
  rate estimate.
- **Class: UNGATED.** Host network, real model, not gate-verifiable.
- **Owner constraint respected: the circuit breaker's 120s window is not touched.** This
  run only observes whether it opens, not how it is configured.
- **T-066 applies to the sandbox-execution cell only**, not to the circuit-open/parse/success
  decomposition (that happens before any sandboxed execution). Host load checked
  immediately before launch: `2.67, 4.96, 8.98` (vs. the load-24 contamination case) — quiet
  enough to trust an execution-stage result if one occurs.
- The rerun rule from the prior document does not apply verbatim here: if `≤1/8` recurs,
  that is itself the finding (P8 did not transfer), not noise to resample away.

## Command

    python3 -m backend.run_v5_production --run-dir /tmp/v5slice_p8_phase2 --stop-at-confirmation

No pytest involved; this is the same acceptance-path runner used for the prior BEFORE/AFTER
measurement.

---

# RESULTS — appended after the run. Pre-commitment above unaltered.

**UNGATED.** `qwen3:4b-q4_K_M` / `phi4-mini:latest` (Stage 4's agent role swapped models mid-run
via `ModelSwap`, both under the same P8 config), host network, HEAD `a476c58`, one full production
run, n=8 candidates. Wall clock 9,137s (152 min) — dominated by CatBoost/LightGBM/etc. HPO across
3 loop iterations of Stage1→2, not by Stage 4 itself (Stage 4 window: 07:29:17 → 07:31:41, **144s
total for all 8 candidates**). Ended `ConfirmationFailedError: CONFIRMATION_UNCOMPUTABLE`, matching
`stop_at_confirmation` — the same expected terminal state as every prior slice run (`passed_line_230:
true`). Host load immediately after completion: `5.13, 8.98, 9.48` — quiet, not the load-24
contamination case; no `Execution timed out after 5.0s` string appears anywhere in the Stage 4
window, so T-066 does not apply to this run.

## The measurement, decomposed inside the Stage 4 window (`run.log:407-441`)

| Stage 4 window (8 candidates) | BEFORE (`be9d617`) | AFTER (this run) |
|---|---|---|
| `structured circuit is open` — NO model call | 6 | **0** |
| `all models failed` — parse failure | 1 | **0** |
| **successful model responses** | **1** | **8** |
| rejected by AST syntax validator | (n/a — bodies were empty) | 3 |
| rejected by AST security validator (`eps` not allowlisted) | (n/a) | 2 |
| failed sandbox execution (`KeyError: 'drafted'`) | 1 | 3 |
| promoted | 0 | 0 |

**The cell inverted exactly as named in the queue: 1/8 → 8/8 reached the model.** Every one of the
8 candidate-generation calls returned a non-empty, parseable JSON object with real `code_body`
content (246–349 chars each). Zero circuit-breaker suppressions, zero parse failures — the P8
config (`a673449`: `num_predict` 1,024→3,072, thinking off by default) transfers from the isolated
raw-response harness (Phase 1: 12/12 parses on arm C) to the real production call path.

## Branch mapping

**"≥ 6/8 successful" FIRES** (8/8) → P8's fix transfers to production; the circuit-open+parse-failure
cell inverts; Stage 4 yield is now answerable as a proposal-quality question, not an agent-layer
suppression question.

## What this newly exposes — the question P8 was blocking

With 8/8 real generative attempts, the **0 promoted** result now has a real decomposition instead
of a masked one:

1. **3/8 — genuine code defects** (AST syntax rejections: unterminated string, unclosed paren,
   unmatched brace). The model is emitting syntactically broken Python at a non-trivial rate even
   with a full output budget.
2. **2/8 — security-policy rejections**, both the same cause: the model tried to use `.eps`
   (likely `np.finfo(...).eps` or similar), which is not in the AST allowlist. A repeated pattern
   across 2 independent generations, not a fluke.
3. **3/8 — sandbox execution failures, same cause each time**: `KeyError: 'drafted'`. The model
   consistently writes the target column name in lowercase; the actual column is `Drafted`
   (capitalized). This is **not** a T-066 timeout (no such string in the log) and is **not** an
   agent-layer defect — it is a case-sensitivity assumption baked into the model's generated code,
   reproducible across 3 of 3 candidates that reached the sandbox.
4. **0/8 — reached promotion.** No candidate cleared all three gates (AST syntax, AST security,
   sandbox execution) in this run.

None of these three failure classes existed as an observable question before this run — they were
previously indistinguishable from suppression/parse-failure noise, exactly the finding the prior
document (`TRUNCATION_FIX_ACCEPTANCE_PRECOMMITMENT.md`) named as "every quality figure this
pipeline has produced sits on that decomposition, and nothing in the artifacts distinguishes the
three." That is no longer true for this run: the three are now distinguished by name.

## What this does NOT license

- **No claim about promotion rate or model capability beyond n=8, one dataset, one run.** The
  `drafted`/`Drafted` mismatch is a plausible systematic defect (worth its own ticket) but 3/3
  occurrences in one run does not establish a rate.
- **No claim about the flat-tree defect** (`STAGE4-IS-THE-ONLY-LIVE-PROPOSAL-SEAM-001`) — all 8
  iterations again expanded from `root_node` (score 0.7865), because nothing became eligible to be
  a parent. That defect is untouched and orthogonal to P8.
- **The circuit breaker's 120s window was not touched**, per owner constraint. It simply never
  opened in this run, because nothing tripped it.

## P8 verdict

**P8 CLOSES for the Stage 4 production call path.** Phase 1 (raw-response factorial, isolated
harness) and Phase 2 (this run, production call path) now agree: the parse-failure/circuit-breaker
mechanism that produced the 0.745/0.711 whole-run fallback rates and the 1/8 Stage-4-reached-model
figure is fixed by `a673449`. What remains — the AST syntax rate, the `eps` allowlist gap, and the
`drafted`/`Drafted` case mismatch — are three new, independently named findings, not P8's concern.

## New tickets filed, not fixed

- **T-075** — Stage 4 candidate code consistently lowercases the target column name
  (`KeyError: 'drafted'` vs actual `Drafted`), 3/3 sandbox-reaching candidates in this run. Likely
  a prompt/schema issue (the model is not told the exact-case column name, or infers snake_case
  convention). Fix shape not chosen.
- **T-076** — `eps` is not in the Stage 4 AST security allowlist; the model reaches for it in 2/8
  candidates. Either allowlist a safe epsilon pattern or the model needs steering away from it in
  the prompt.
- **T-077** — 3/8 AST syntax rejections (unterminated string, unclosed paren, unmatched brace) at
  full output budget (3,072 tokens, thinking off). This is a different failure mode from the
  pre-P8 truncation defect and needs its own measurement before attribution.
