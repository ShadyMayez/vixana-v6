---
name: t018-confirmation-authority
description: "T-018 planning turn — the confirmation predicate, the P0 threshold-tuning-on-protected-labels finding, and the ConfirmationCriterion ruling"
metadata: 
  node_type: memory
  type: project
  originSessionId: f34d1f46-13a5-46e5-804f-380a1dfd3e79
---

# T-018 — confirmation authority (planning turn, 2026-08-11)

Full record: `docs/t018_confirmation_authority_planning.md`.
Instrument: `docs/t018_target_metric_authority_detector.py` (AST). **No production byte changed.**

## The ticket's own text was wrong about the repo, both ways
- **Hardcoded entry-point values: 8, not 4** (`0.9` ×5, `0.0` ×3).
- **Authority-bearing sites: 14, not 4** — 8 comparisons + 6 `is_target_met_with_confidence` calls.
- **110 sites total, 20 files.** Six comparisons are `GUARD_COMPARE` — `target_metric > 1.0`
  (unit normalisation) and `> 0` (sentinel). They decide nothing about a model.
  ⚠ A comparison-only search reports **14** and a correct authority count is **also 14** — the six
  guards it wrongly includes are offset by the six threshold calls it misses. **Two errors
  cancelling is not a derivation.**

## ⛔ Exactly ONE of the 14 is confirmation
`v5_pipeline.py:1263` — `if score < self.target_metric: FAIL, "CONFIRMATION_FLOOR_NOT_MET"`.
The other 13 **steer the search** and are §9.1-legal advisory metadata. **T-018 is a one-line
authority problem wearing a 110-site costume.** Do not rename the 13.

## ⛔ P0 — T-051: the live path tunes a threshold on protected labels
`_evaluate_confirmation` → `_evaluate_holdout` → `v5_pipeline.py:1208-1212` calls
`optimize_threshold_oof(y_holdout, y_prob_pos)` — **`y_holdout` is the confirmation partition's
labels** — scanning 41 thresholds and keeping the one maximising **accuracy**, then scoring with it.
- **`confirmation_evaluator.py`'s docstring forbids exactly this**; the prohibition is written on
  the object that is **not wired**, and the wired path does it.
- Same function scores the **terminal** partition too (`1467`, `1511`).
- **Every binary confirmation/terminal figure this pipeline produced is a tuned-on-protected-data
  figure.** Joins ~71% / 80.80% / 82.87–85.20% as unattributable.

## Three predicates, one specified, none matching
| | live `_evaluate_confirmation` | `LockedConfirmationEvaluator` | BL21-CLAUSE-17 |
|---|---|---|---|
| mode | ABSOLUTE vs `target_metric` | NONINFERIORITY vs `development_score` | ABSOLUTE vs `absolute_floor` |
| default | `0.9` | **`0.0`** → every finite score PASSes | n/a |
| importers | live | **ZERO production** (tests only) | never built |

**`absolute_floor` has ZERO references in `backend/`.** It is required by
`normative_schema_registry.md:196` and **`BenchmarkManifest` does not emit it** — the implemented
manifest is non-conformant to the schema it is registered under. `LockedConfirmationEvaluator` is
the `UniversalAgentKernel` shape again: better-governed, tested, unwired.

## THE RULING
**The guarantee lives in a committed record held by custody; the predicate that reads it must not
be a method of the object being judged.** `self.target_metric` fails on structure — a predicate
reading an attribute of the pipeline is one assignment away from being set by what it judges, and
**A2/C2b are open**. Relocating the number is not the fix; moving the authority is.

1. **`absolute_floor` is NOT resurrected** — it is MAXIMIZE-only and would be deleted at V-5.
   Amend the registry to `criterion_ref` (**T-055**), same shape as `c8deebd`.
2. **`direction` is why T-018 is a GENERALITY blocker.** All three predicates hardcode
   higher-is-better. **Under V-5's lower-is-better metric they pass the worse model, silently.**
3. Metric identity **derived and asserted**, never `getattr`-defaulted.
4. **P0 first, criterion second** — independent; the criterion is a **V-6** prerequisite and
   V-4/V-5 never touch protected evaluation.
5. Predicate must be a **pure function of (criterion, score, uncertainty)** outside `V5Pipeline`.
   **If it can read `self`, the ruling was not implemented.**

## New tickets
**T-051** P0 threshold tuning on protected labels · **T-052** P1 `self.primary_metric` never
assigned, `getattr` default always wins while lines 993/1041 read the manifest correctly; 1219-1220
silently rewrites `accuracy`→`balanced_accuracy` · **T-053** P1 `task_type` re-derived from the
protected partition's label cardinality (`:1178`) · **T-054** P2 `X_holdout` unbound on the
`is_stacked` path → `StackedEnsemble` finalist forces `INCONCLUSIVE`→`S_END` · **T-055** P2 registry
`absolute_floor` amendment · **T-056** P2 `LockedConfirmationEvaluator` unwired, `development_score`
default `0.0`.

## §5 LANDED at `b273e30` — the ruling implemented, verified from bytes
`backend/brain/v5/confirmation_criterion.py` holds `ConfirmationCriterion` (frozen dataclass,
validating `__post_init__`) and module-level `evaluate_confirmation(criterion, score, uncertainty,
observed_metric_id)`. **The predicate cannot read `self` — it is not a method.** Ruling item 5 met
structurally, not by convention. `direction ∈ {MAXIMIZE, MINIMIZE}` ×
`comparison_mode ∈ {ABSOLUTE, BASELINE_RELATIVE, NONINFERIORITY}`; item 2 discharged.
`score < self.target_metric` is gone. Criterion travels
`config["confirmation_criterion"]` → `build_manifest` → `governance_thresholds.criterion_ref` →
`_evaluate_confirmation`, is **bound into the manifest hash**, and is rejected unless
`metric_id == primary_metric`. Absence fails closed to **INCONCLUSIVE**, which does not open
terminal. **T-052 closed** — metric identity manifest-authoritative; `getattr` default, the
`accuracy`→`balanced_accuracy` rewrite and the hardcoded `r2_score` branch all removed; absence is
`COMMITTED_METRIC_NOT_COMPUTED`, never a silent `0.0`. **T-055 closed** (registry `criterion_ref`).

### Each green explained, not accepted — 5 of 7 reds shared one cause
Attack committed red at `9160f39` (2P/5F). C-A..C-E all failed because the module was absent, so a
7/7 proves little on its own. Discharged individually:
- **C-B by mutation** — `sed` `criterion.direction == "MAXIMIZE"` → `True` at
  `confirmation_criterion.py:147/156/161` turns **C-B red and only C-B**; restore byte-identical.
- **C-E by behavioural trace** — MAXIMIZE 0.85→PASS / 0.75→FAIL, MINIMIZE inverted, no criterion at
  0.99→INCONCLUSIVE, and **5/5** calls into `evaluate_confirmation` originate from
  `_evaluate_confirmation`. Delegation is real, not merely importable.
- **Step 7a satisfied** — the installed symbols are reached by the passing run (contrast T-051).

### The three regressions — pre-§5 contract, not a defect
`test_v5_pipeline.py` went 3F/32P against 4P at baseline, all
`assert 'INCONCLUSIVE' == 'FAIL'`. All three drove their outcome through `target_metric` — **the
mechanism §5 removes** — and two carried an in-file comment disclaiming it. Ruled: bring them to the
new contract by supplying a committed criterion via the production route, **every assertion
byte-identical**. Verified by my own probe *before* dispatching, so Codex was correcting to a known
answer rather than adjusting until green. Final: **36 passed**, re-run by me, not taken on report.

## ✅ COVERAGE REOPENED AND CLOSED — `83a8e71`. §5 is now fully accepted.
§5's original acceptance rested on a **selection**, because the full gate aborted at collection and I
substituted a narrower run. The abort was the addressing defect (fixed `1ec1e69`). With a
verified-subject gate, **three further regressions appeared that the selection never saw** —
`test_evaluate_holdout_with_control_columns`, `test_touchless_holdout_evaluation`,
`test_stage5_tier_b_holdout_gate`, all `COMMITTED_PRIMARY_METRIC_REQUIRED`.

Owner ruled §5 **stays committed** and its acceptance is **reopened as a package**: unwinding
`b273e30` would remove a mechanism verified thoroughly because its **test coverage** was verified
incompletely — *those are separable*. The earlier "tests encode the pre-§5 contract" ruling was
**not** applied by analogy; its premise was void. Re-derived from scratch:

1. **No production path** reaches `_evaluate_holdout` without a committed metric. AST: three call
   sites (1386/1615/1659), all only via `_confirm_finalist_and_terminal_audit` at 730/876, both in
   `run()`; `build_manifest` at 465 is in `run()` with **no conditional ancestor**;
   `benchmark_manifest` assigned at **exactly one** site (488); no resume path. **§5 broke nothing.**
2. ⛔ **The pre-§5 behaviour was VACUOUS, not merely different.** Measured on main: `manifest=NONE`,
   metric **invented** as `balanced_accuracy`. Two scored **exactly 0.5** — the balanced accuracy of
   a constant predictor is 0.5 **by construction, whatever the data**. `0.0 <= score <= 1.0` *could
   not have failed*. **Two tests verified "touchless holdout evaluation works" against a constant.**
   §5 did not break them; it stopped inventing the number that made them vacuous.
3. Fix verified **by injection before any file was edited**: 1.0 · 0.5→**0.3** · 0.5→**0.65**. The
   scores become **data-dependent** — discrimination these tests never had.

Gate: **844P / 14F / 3S / 2D**, matching the pre-commitment exactly, failing set **byte-identical to
`gate-baseline-14.txt`**. Baseline was 841/17/3 — the three moved fail→pass, nothing else moved.
New: **T-064** (that first test fits its model on its own holdout — pre-existing).

> ⚠ **Codex's report was lost when the MCP thread dropped mid-package**, so every figure is mine from
> bytes rather than corroborated. The work was already on disk; the report was not. **Verify-from-
> bytes is what made the lost report a non-event.**

> **The generalisable bit:** a test that fails when a defect is fixed is either encoding the defect
> or asserting something real. The tell here was that the test's *own comment* named `target_metric`
> as provisional. Read what the test says about itself before deciding it is authority.

> ⛔ **AND THE PART THAT MUST BE STATED IN THE PACKAGE RECORD (owner):** *"you verified both
> directions yourself before dispatching, so Codex corrected toward a known answer rather than
> adjusting until green. That distinction is the whole difference between a fixed test and a tuned
> one"* — **and "tests updated to match new contract" reads identically in both cases.** The
> provenance of the expected value is the evidence; the diff is not.

### Fixture adequacy — the `0.0` that wasn't inversion
The FAIL test scored **exactly 0.0**, which on a balanced binary set reads as label inversion.
Probed: the confirmation partition is **5 rows (3/2)**, where the score can only be a fifth. Mundane,
not a defect — but **T-061**: two governance tests decide PASS/FAIL on five observations. They
exercise the route correctly; the number crossing the gate is noise. Alarming-looking constants
deserve one measurement before a ticket alleging a mechanism.

## Not established
No specific historical number is shown to change (they were already unattributable — this adds a
**mechanism, not a measurement**). T-054 is derived from control flow, **not observed**. The other
three pipelines still have **no confirmation path at all**. The criterion, once built, is
**advisory until process isolation**.

Related: [[active-task]] · [[process-tiers]] · [[agent-layer-divergence-diff]] · [[tickets]]
