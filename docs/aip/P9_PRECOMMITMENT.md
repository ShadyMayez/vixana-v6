# P9 — does the agent-first pipeline beat a strong deterministic baseline, now that agents run?

**Written BEFORE the harness exists, BEFORE any number exists.**

## Question

`V5Pipeline.run()` (agent-first, `backend/brain/v5/v5_pipeline.py`) vs a fixed
HistGradientBoosting baseline, both on `bank-marketing` (OpenML 1461, the only cohort
member that resolves near the target — [P9_COHORT_RECON.md](P9_COHORT_RECON.md)), same
row partition, same excluded `duration` (`V12`) column, same metric
(`balanced_accuracy`).

## Not reusing `v6_arms.py`

`run_development_arm` is bound to the accuracy program's own custody membership,
sealed-partition machinery, and freezable ledger — a different dataset (`v6_cls`/`v6_reg`,
the sports-outcomes study) and a different entitlement system (V-6's, already spent).
Calling it for P9 would either error (wrong study) or risk touching custody/ledger state
that has nothing to do with this question. **P9 gets its own standalone deterministic
baseline**, structurally identical in spirit (fixed HGB, no agent, no tuning) but with no
custody coupling — same discipline P6's harness already used for the agent arm's
counterpart.

## ⛔ Irreversible-resource guard (Trigger 8)

`run_v5_production.py` reaches a **confirmation verdict** and, unless told not to, a
**terminal one-shot evaluation** — the same class of resource V-6's entitlement was, and
V-6's is spent, never reused. **The agent arm MUST run with `stop_at_confirmation=True`**
(pipeline config, mirrors the CLI's `--stop-at-confirmation`) so the terminal audit is
declined, not touched. No `--criterion` flag either — P9 reads `val_score` after the S1↔S2
(↔S3/S4) loop settles, not a confirmation verdict. **If a harness draft reaches the
terminal step, that is a stop condition, not a result** — a bug that spends P9's own future
credibility, not just a wrong number.

## Design

- **Frame**: identical to P6's — `fetch_openml(data_id=1461)`, `V12`("duration") dropped
  before either arm sees it, `Class` as target.
- **Fold assignment**: `StratifiedKFold`, `k=20` (matches the floor derivation in
  `P9_COHORT_RECON.md` / `P6_RESOLUTION_SCREENING.md`), `seed=20260825` (same seed as P6,
  for continuity, not because it is special) — **both arms scored on the identical folds**.
- **Arm A (baseline)**: `HistGradientBoostingClassifier(learning_rate=0.1, max_iter=200)`
  fit per training fold, OOF `balanced_accuracy_score`, mean across folds. Fixed before
  any score is observed — no tuning, no early stopping on the held-out fold.
- **Arm B (agent-first)**: `V5Pipeline.run(df_raw, target_col="Class")` with
  `config={"decline_terminal_audit": True}`, per-fold: pipeline is stochastic (agent
  proposes structure) and its own internal validation is not literally these 20 folds —
  **the comparability unit is the FINAL `val_score`/OOF metric each pipeline run reports
  on a held-out partition it never trained on**, not an artificially forced identical
  fold loop inside the agent's own internal S1↔S2 search. Stated as a design compromise:
  the deterministic arm's 20-fold OOF mean is the closer thing to a "true" performance
  estimate; the agent arm gets **`k=20` independent full pipeline runs**, each on a
  different 95%-train/5%-held-out split matching the same fold partition, each held-out
  fold's prediction scored, then meaned — genuinely equal-fold, at the cost of `k` full
  agent-pipeline invocations (expensive, but the only design that is actually paired on
  the SAME instrument as the baseline rather than paired-by-assertion).
- **Compute budget note**: 20 full `V5Pipeline.run()` calls, each doing a real local
  qwen3:4b-q4_K_M multi-stage agentic loop, is a genuinely large wall-clock cost (single
  runs have taken minutes-to tens of minutes in prior sessions). **This package runs a
  reduced `k` first** — `k=5` (still ≥30 rows/fold, matches the accuracy program's
  original convention before P6 tightened it) — as a first measurement, explicitly
  UNGATED and explicitly under a WORSE (higher) floor than the k=20 cohort table. The
  k=20 run is registered as a follow-up, not owed by this package's close.
- **k=5 floor**: recomputed here, same reconciled formula as `P9_COHORT_RECON.md`
  (`z_α/2+z_β≈2.80`, `sd=0.25/√(minority_per_fold)`), minority=5289, k=5 →
  minority/fold=1058 → sd=0.0077 → floor ≈ **0.0074**. Lower `k` gives a SMALLER floor
  here (fewer, larger folds → larger minority-per-fold → smaller per-fold sd) — the
  opposite intuition from the resolution-screening table's `k` search, which was
  searching for the best (smallest) floor *subject to* `rows_per_fold≥30` and treated
  `k` as free; here `k` is capped low by compute cost, not chosen for its floor, and it
  happens to land on a *good* floor for this specific highly-imbalanced dataset. This is
  now the k=5 floor for THIS package's comparison, distinct from the k=20 cohort-screening
  floor and stated as such in the result.

## Closed test list

1. Positive control: baseline arm, run twice with the same seed, produces the identical
   score (determinism proof — no hidden randomness in the "fixed" arm).
2. `duration`/`V12` provably absent from both arms' feature space before fit (assert
   column not in `X.columns` post-drop, both arms).
3. Agent arm's `decline_terminal_audit` config is honored — assert no terminal-ledger
   write occurs (`docs/v6/*terminal*` or equivalent path untouched, mtime unchanged
   before/after the run).
4. Fold partition is byte-identical between arms (same indices array, asserted, not
   assumed from "same seed").
5. Paired difference and its `k=5`-appropriate floor (0.0074) computed and reported
   together — never the difference alone.

## Predicted outcome

No prior measurement of a full agent-first-pipeline-vs-deterministic-baseline paired
comparison exists (P6 measured operator selection, one component, not the whole
pipeline). This is a **genuine unknown**, not a derived prediction. Registering the
branches instead:

| observed | licenses |
|---|---|
| paired diff ≥ +0.0074 | agent pipeline beats baseline at k=5, above floor — real finding, k=20 follow-up next |
| paired diff ≤ −0.0074 | agent pipeline loses to baseline at k=5, above floor — equally real, report it |
| \|diff\| < 0.0074 | **unresolved at k=5**, not a null — report as such, k=20 follow-up decides whether it's a floor problem or a true small effect |
| agent arm errors on any fold (timeout, malformed output, fallback with no recovery) | record the fallback rate per the standing ceiling ([[v0-v8-final-status]] class of finding) — a fallback-heavy run is evidence about the agent layer, reported alongside, not silently averaged in |
| harness reaches the terminal/confirmation step | STOP — Trigger 8, do not land, do not report a score from that run |

## Evidence class

**UNGATED.** Real Ollama calls (`qwen3:4b-q4_K_M`), real OpenML fetch, not
gate-reproducible. k=5, seed 20260825, bank-marketing (OpenML 1461), reported inline with
every number.

## What this does NOT license

A verdict on the other nine cohort datasets (unresolvable at their own floors — run
separately, reported as unresolvable, never averaged into this result). A claim about
`k=20` (follow-up). A claim about P10's per-role ablation (separate package, reuses this
harness's fold/frame plumbing once it exists).
