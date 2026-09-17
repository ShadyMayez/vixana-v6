# Contract A — implementation verified (Claude Code verification pass)

Implemented by antigravity 2026-09-08 13:00. Verified independently below; antigravity's report
was treated as corroboration only.

## Change isolated

Diffed `backend/brain/v5/stage2_model_council.py` against a pre-dispatch snapshot: **121 lines**,
all confined to a new `_compute_avoid_families()` static method plus its call site. (A raw
`git diff --stat` shows 353 lines for that file, but that figure includes pre-existing uncommitted
work from earlier in the session — attribution required the snapshot.)

- Unconditional comprehension `[r["model"] for r in all_results]` — **GONE**.
- Call site at what is now line 1767 reads
  `"avoid_families": self._compute_avoid_families(best_result, all_results)`.

## Constraints checked, not assumed

- `scripts/run_openml_benchmark.py` shows as modified, but its mtime is 2026-09-07 23:21 —
  **before** antigravity ran — and its diff is byte-identical to the pre-dispatch snapshot. That
  `M` is earlier session work. **Constraint respected.**
- `docs/handoff/` untouched (shows `??` because the directory is untracked, not modified).
- `target_metric=0.999` NOT clamped, as required.

## Rule antigravity chose

`best_score(family) < best_overall - 2 * fold_std(best_overall)`, falling back to a 0.05 noise
floor when dispersion is unavailable. The fallback errs toward avoiding FEWER families, which is
the safe direction — a too-permissive filter leaves a competitive family in the portfolio, while a
too-aggressive one recreates the defect.

## Independent behavioural check (my own, not antigravity's tests)

Reconstructed the real credit-g scenario — the seven families at their actual observed scores
(0.7188-0.7375) and fold stds (~0.03):

| case | result |
|---|---|
| real credit-g scenario | `avoid = []` — **EMPTY, as the contract requires** |
| same plus a genuinely bad family (0.50) | `avoid = ['ConstantPredictor']` — still discriminates |
| degenerate all-equal case | `avoid = []`, never equals the full tried set |

The exact input that previously blacklisted all seven competitive families now blacklists none.

## Gate

Full suite: **1583 passed** (+4 = antigravity's new tests), failing set **28 = 28, byte-for-byte
identical to baseline, zero regressions**. `PYTEST_EXIT=1` (real result, not a void run).

## Still open

Code correctness is established; BEHAVIOURAL effect is not. A 5-seed re-run (42-46) is executing to
measure whether removing the blacklist changes the finalist distribution and the holdout spread.
Baseline to compare against: Vixana mean 0.7649, sd 0.0475, finalists
Layer2_LogisticRegression x3 / Layer2_RandomForest x2.

**Contract B was deliberately NOT dispatched during this run.** Editing `backend/` while seeds are
executing would mean early and late seeds ran different code — silently corrupting the measurement.
