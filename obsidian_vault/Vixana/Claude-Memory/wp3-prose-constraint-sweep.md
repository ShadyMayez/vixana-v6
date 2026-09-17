---
name: wp3-prose-constraint-sweep
description: "Spec constraints written as PROSE rather than transition rows, diffed against runtime — five findings, all permissive"
metadata: 
  node_type: memory
  type: project
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# Prose-constraint sweep — 2026-08-10 (read-only, verified from bytes)

**Why this sweep existed.** The P0 (`S_CONFIRMATION → S_SEARCH`) was stated in the frozen spec as a
**capitalised sentence, not a table row** (`state_transition_table.md:50`). An edge-list diff would
never have found it. So: are there other constraints expressed only in prose?

**Yes. Five more, and every one leans permissive.**

## 1. ⛔ Confirmation failure must not map to `S_STOP_BUDGET` either — runtime violates BOTH edges
`vixana_baseline_2_1_normative_spec.md:103`:
> *"If confirmation returns `FAIL` or `INCONCLUSIVE`, the study SHALL terminate immediately via
> `ConfirmationFailedError` / `ConfirmationFailureReceipt` directly to `S_END`. **Confirmation
> failure MUST NOT be treated as search budget exhaustion (`S_STOP_BUDGET`).**"*

Runtime `run_state.py:91-95` has **both** non-PASS edges wrong:
- `S_CONFIRMATION → S_SEARCH` — the P0
- `S_CONFIRMATION → S_STOP_BUDGET` — **also explicitly prohibited by this sentence**

I had treated the second as legitimate. It is not. **Both must become `S_END`.**

## 2. ⛔ The prescribed failure mechanism does not exist
`ConfirmationFailedError` → **0 backend files.** `ConfirmationFailureReceipt` → **0 backend files.**
The spec names the exact mechanism by which a study must terminate on confirmation failure, and
neither symbol exists in the runtime.

## 3. ⛔ `NO_PROMOTION` does not exist in the runtime
→ **0 backend files.** The spec makes it a terminal search-selection outcome
(`spec:74`, `state_transition_table.md:17,51`) that "SHALL NOT automatically restart search".
The runtime has no such outcome, and instead offers `S_FINALIST_SELECT → S_SEARCH`.

## 4. ⛔ `PreregisteredStabilityCatalog` does not exist
→ **0 backend files.** `spec:86` requires production stability checks to consume a
**preregistered** threshold from it. Without it, thresholds are chosen at evaluation time —
which is threshold selection after seeing results.

## 5. ⛔ The stability std-dev is POPULATION, not SAMPLE — and systematically too lenient
`state_transition_table.md:14` requires *"sample std dev ($s$, `ddof=1`)"*; `spec:83` adds the
calculation *"MUST NOT be labeled or calculated as variance."*

`backend/brain/v5/finalist_selection.py:36-41`:
```python
variance = sum((x - mean) ** 2 for x in self.fold_scores) / len(self.fold_scores)
return variance ** 0.5
```
Divides by **N**, i.e. **ddof=0 — population standard deviation** — and both names *and* computes an
intermediate called `variance`, contrary to the prohibition.
Also `ensemble_selector.py:234` uses bare `np.std(scores)`, whose default is likewise ddof=0.

**Measured effect (4 folds): 0.022361 vs 0.025820 — the population figure is ~13% SMALLER.**
So the stability gate **systematically understates variability and admits candidates that a
correct sample std would reject.** Permissive, like every other divergence in this sweep.

## The pattern
**Six of six** divergences found here and in the transition-table diff lean the same way: the
runtime is more permissive than the spec. Not random drift — every deviation buys progress at the
cost of a guarantee. The `# FAIL, budget remains` comment shows the reasoning at the time:
*we still have budget, keep going* — a local optimisation made without the global constraint in view.

## Method note worth reusing
**Constraints expressed as prose are invisible to structural diffs.** An edge-list comparison finds
row mismatches; it cannot find a capitalised sentence forbidding an edge that is otherwise
well-formed. **Sweep the spec for `MUST NOT` / `SHALL NOT` / `PROHIBITED` separately, and diff each
against runtime by symbol search.** That sweep cost minutes and found five findings the structural
diff could not.

See [[wp3-divergence-diff]], [[decisions]].
