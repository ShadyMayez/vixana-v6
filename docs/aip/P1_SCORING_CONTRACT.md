# P1 package 2 — the scoring path. CONTRACT, not an edit list.

## The contract

**A reported score must be an out-of-fold estimate on data that was not used to select the
candidate. Selection and estimation may not share a partition.**

That is the whole requirement. How it is achieved is the implementer's choice; what follows
is why each current behaviour violates it, and what must be observably true afterwards.

## What is wrong now

`scripts/run_openml_benchmark.py` reports
`max(candidate.val_score for candidate in stage2.candidates)`.

Three distinct defects, all in the REPORTING path, all landing in this one package so the
change is measured once:

**D1 — the statistic is the winner's curse.** A maximum over candidates of a *validation*
score is an estimate of the best candidate's performance *on the partition that chose it*.
Its expected value exceeds the truth by an amount that grows with the number of candidates.
This is structural: it is wrong on every dataset, including the nine whose data is correct.

**D2 — a crashed seed is recorded as `0.0` and averaged in.**
```
except Exception as exc:
    seed_acc_scores.append(0.0)
```
A crash is then indistinguishable from a model that predicts nothing useful. A mean over
`[0.0, 0.74, 0.0, 0.71, 0.73]` is not an estimate of anything.

**D3 — `except ConfirmationFailedError: pass`** swallows the INCONCLUSIVE that every run
produced. The harness cannot distinguish success, failure, and crash.

## What must be observably true afterwards

1. The reported score is produced on rows that took no part in selecting the candidate.
   A test must demonstrate this by construction, not by inspection — e.g. the selection
   partition is not an argument of the scoring function.
2. A crashed seed produces a **recorded failure with its exception**, and is excluded from
   the aggregate. `n_seeds_scored` and `n_seeds_failed` are both reported. A dataset where
   every seed crashed reports NO SCORE, not 0.0.
3. An INCONCLUSIVE confirmation is a recorded outcome, not a silently-swallowed exception.
4. The aggregate carries its dispersion and the count it was computed over.

## The closing claim, which must be stated in the artifact

**Every number in the 19-dataset report is superseded — all nineteen, not the seven with
wrong data.** The twelve with correct data were scored with an incorrect statistic. Those
two failures are independent and both are disqualifying.

## Sequencing

This lands BEFORE the executor fix. The scoring change moves every number, so an executor
improvement measured across it cannot be attributed.
