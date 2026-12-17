# V6 / G6: combined plan (owner, 2026-12-08)

Owner: "do the full 8 day [D0] … and the rest that you said we will do after that, make [it] included in this plan to save
more time." The machine runs one counted cell at a time; everything else is done beside it as light work (code, unit tests
on tiny tables pinned to CPUs 6–7 with `nice -n 19`, documents), never a second counted cell.

| When | On the machine (serial, counted) | Beside it (light, no counted cell) |
|---|---|---|
| Day 0 | — | Step 6 harness (this commit); D0 registration to the reviewer for signature |
| Days 0–8 | **D0a**: the full grid, pressure runs, 60 s copies, additivity pairs (§2 of the registration; about 2,200 cells, fold 0 / folds 0–2, serial) | (1) step 7 code: `policy/cost.py`, `gain.py`, `choose.py`, `tools/research/v6_policy_train.py`, tests T4/T5b on synthetic receipts; (2) lever 8 (budget-aware FM aggregation) and lever 9 (TabPrep features) in a separate worktree, off by default, with parity tests; (3) S1 table search, contamination check, seeded draw and freeze; (4) S1 registration draft |
| Day 8 | **D0b**: lever 8 and lever 9 forced-option cells on the same 58 tables (about 170 cells, ~15 h) at the commit that adds them (base arms proven unchanged by T1/T2a) | train and pin the cost and gain models (step 7), check coverage (T4) |
| Day 9 | — | cap rule and power from the pressure runs; the reviewer fixes every [proposed] value and signs S1; lever keep decisions from D0b |
| Days 9–15 | **S1**: 30+ fresh tables, 5 folds, V6.0 / G6.0 policy on, off, prior, plus AutoGluon best (descriptive); kept levers enter as their own arms | analysis scripts committed before the last cell |
| Day 16 | — | reviewer recompute; paper novelty section; app integration spec |

What this saves: the lever keep tests (levers 8, 9) reuse D0's design tables, folds, receipts and harness instead of a
separate cycle, and the S1 tables, registration and step-7 code are ready the day D0 ends.

Gates kept: the reviewer signs D0 before its first cell and S1 before its first cell; no counted cells run side by side;
a code change stops the runner (code identity), so D0b runs at its own commit; nothing is pushed.

Machine: each D0 cell needs 9 GiB free memory to start (the harness gate), so the Vixana app, browsers and notebooks should
stay closed while it runs; the GPU must be idle; the power profile must not change during a cell.
