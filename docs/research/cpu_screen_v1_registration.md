# cpu_screen_v1: registration (CPU plan phase 1; drafted 2026-11-14, before any draw or cell)

RESEARCH_ONLY. Owner request 2026-11-14 (relayed by the reviewer; the owner confirmed to the ML session "Start Phase 0
now"). Plan: notes `reports/CPU plan - beating AutoGluon on CPU.md` (sha 6381bffc), phase 0 answer and reviewer
ruling of 2026-11-14. **Purpose: rank Vixana CPU versions against each other. No claim against AutoGluon, no time
rule, no use of vs_autogluon_v2 (spent).**

Amended 2026-11-14 by the reviewer's ruling (items 1–5), before the draw.

## 1. Candidates (frozen before this draw)

`docs/research/cpu_screen_v1_candidates.json` (commit 67fc71f, sha256 c492c58a…): C0 V5.7.1 (options 3eea101f),
C1 V5.7.5 (c6559ab4), C2 V5.8 units + et_defaults + icl_oof with icl_logloss_only (5ba167e2), C3k V5.7.1 + Kumo
small on CPU (9918d0b3; guard frozen; serial re-measure before any claim run). C3 retracted (options diff on file).

## 2. Draw

Code `tools/research/cpu_screen.py` = `vs_ag_v2.select` (v1/v2 size, class and target rules; one table per name
family and per shape; no subsamples or `test` names; copy audit, any flag drops; pools sorted by id, one seeded
permutation per pool, taken in order S, M, L × binary, multiclass, regression).

- **Seed 20261114** (new; differs from every earlier seed).
- **Strata** S 100–999, M 1,000–9,999, L 10,000–30,000 rows (≤ 30,000 inclusive).
- **Quota (40)**: S 5/5/4, M 5/4/5, L 4/4/4 (binary/multiclass/regression).
- **Folds** seeded split with seed 20261114: S 5-fold, M and L 10-fold; folds 0 and 1. 80 units.
- **Exclusion** = v2's (a) `used()`, (b) every did in `docs/research/*.json`, (c) every run folder, (d) the local
  OpenML cache, plus the reviewer's explicit list: corpus_v1 (158 ids, design and confirmation), vs_autogluon_v2 (181,
  tasks and rejected draws), vs_autogluon_v2_fill (158), the reserve (14), probe/smoke tables (44311, 1049, 40984,
  44958). The explicit list adds 0 ids beyond (a)–(d), as expected.

**Pool dry run (2026-11-14, before the draw; `artifacts/research_runs/cpu_screen_v1_pools.json`):** 7,124 listed,
924 ids / 854 names excluded, 288 eligible families.

| Stratum | binary | multiclass | regression | quota b/m/r |
|---|---|---|---|---|
| S | 53 | 6 | 179 | 5/5/4 |
| M | **4** | 5 | 16 | 5/4/5 |
| L | **0** | **3** | 22 | 4/4/4 |

The unseen OpenML pool is nearly exhausted for classification above 1,000 rows. M binary (4 < 5), L binary (0 < 4)
and L multiclass (3 < 4) are short before any target-check or audit rejection.

**Fill rule (reviewer ruling 2026-11-14, amendment 1–2):** one separate fill draw after the main draw, seed
20261115, no redraw of anything kept: every unfilled slot of stratum *s* is filled by **regression in the same
stratum *s*** (same rules, exclusion now including the main manifest, and copy audit). If a regression pool runs
short, the fill takes what exists and says so. Manifest `docs/research/cpu_screen_v1_fill.json`; the main manifest
stays byte-identical. Origin (main or fill) is recorded per task. Every table is reported under **its own row-count
stratum**, and every rule below uses that label only. The final stratum × type table is printed before the first
cell. Why regression and not borrowing from S: strata encode the time and lane regime; borrowed S tables would push
the screen toward 100–999-row tables, where foundation-model lanes help most, while the CPU line's real losses are
medium regression and medium and large multiclass. The type imbalance is reported, not corrected.

## 3. Regime

- 4 candidates × 40 tasks × 2 folds = 320 cells, 300 s budget, 2 threads per cell, wall limit 1,800 s.
- **3 lanes**, CPU pairs (1,5) (2,6) (3,7); (0,4) left to the system. Memory cap 3.5 GiB per cell (cgroup, as v2,
  OOMPolicy=continue, kill record); start gate ≥ 11 GiB available, disk ≥ 15 GB.
- **Pairing (amendment 5):** unit = (task, fold). The four cells of a unit run back to back on one lane in a seeded
  order (seed 20261114); units are assigned to lanes in seeded round-robin. Same-lane contention applies within a
  unit only, not between lanes: the screen compares candidates, never lanes or absolute wall times.
- **Cap kills (amendment 4):** a cell killed at the 3.5 GiB cap (oom_kill ≥ 1 and no score) makes its unit
  cap-limited and removes the unit for all four candidates; the units and the per-candidate kill counts are
  reported. C3k may have at most 1 more cap kill than C0; otherwise the lane's memory cost is reported as a
  blocker. Timeouts and other failures remain failures (0 allowed). If C0 itself fails a unit, the unit is excluded
  and reported (nothing to penalise against).
- No reruns except the v2 validity retry (swap, power change), recorded.
- Code identity per cell (backend/ and tools/ trees), registered before the first cell.

## 4. Scoring and keep rule (from the plan, unchanged)

Per task: mean over its 2 folds; a failed cell takes C0's score worsened by 10%. Relative difference vs C0 per task
(positive = better). **Keep rule per candidate C1, C2, C3k vs C0:** median > 0, wins ≥ 2 × losses, no task worse than
−1% (−3% below 1,000 rows), 0 failures (as defined in §3), **and (amendment 3, decided before any result)
median ≥ 0 within classification, within regression, and within the M+L tables**, so that a gain carried only by
small classification tables is not "kept". A group with under 5 tasks is reported as untested for that group only.
C* = the passing candidate with the highest median; if none passes, C* = C0.
Reported beside it (descriptive): by stratum and by type, Wilcoxon p, wall time, Kumo lane firing and weight (C3k).

## 5. Caveats stated now

A lane is one physical core with 2 SMT threads; cells are slower than in the serial v2 regime and contention differs
from both v2 and any later claim run. The screen ranks versions under identical conditions only. The thin
classification pool (above) means the screen leans to S classification and regression.

## 6. Amendment A: draw result and the owner's choice (2026-11-14, before any cell)

**Draw result.** The sealed draw (commit cb3f337; main sha 0c42da1b…, fill 3ca02d69…) kept 16 of 40 tables: S 14
(5 binary, 2 multiclass, 7 regression), M 1 regression, L 1 regression. Of the 55 M/L candidates skipped, 36 have no
default target or no parquet and 19 failed the copy audit. Under the v1/v2 rules the fresh OpenML pool above 1,000
rows is exhausted. (The first draw attempt got an empty OpenML listing; its empty manifests are quarantined in
`artifacts/research_runs/cpu_screen_v1_quarantine_empty_listing/`, no table seen; listing guard bf65795.)

**Owner's choice, in his words.** Asked how to rank the four CPU versions given this, the owner chose:
**"Dev tables + the 16 (Recommended)"** — "Rank the 4 versions on the 58 development tables (all sizes; ranking
only, never a paper claim), plus the 16 fresh tables as a secondary check."

**Regime (reviewer ruling 2026-11-14, which replaces the proposal first sent with this amendment): B first, A as a
secondary check, C only after a candidate survives. No new draw of any kind; the registered rules are not widened.**

- **Stage B1, ranking:** all 58 corpus_v1 design tables, fold 0 of corpus_v1's registered 3-fold split, the four
  candidates = 232 cells, 3 lanes, regime §3 (3.5 GiB cap; a cap kill removes the unit for all four candidates, so
  tables above 30,000 rows take part where they fit). Keep rule §4 as amended (median > 0, wins ≥ 2 × losses, worst-
  task limit, 0 failures, medians ≥ 0 within classification, within regression and within M+L; cap kills remove the
  unit). C* = the passing candidate with the highest median; **if none passes, C* = C0 and the screen stops.**
- **Stage B2, generality for C* only (if C* ≠ C0):** C* vs C0 on the 57 corpus_v1 confirmation tables, fold 0 (114
  cells), and on the 16 fresh sealed S tables of this registration, folds 0–1 (64 cells). Gate: median ≥ 0 in each
  set, Wilcoxon p < 0.05 on the confirmation tables, no table worse than the §4 limits.
- **A (the fresh draw):** used only as the B2 check. It covers S (plus 1 M and 1 L regression table); M and L
  classification stay untested on fresh data.
- **C (a non-OpenML fresh source):** not started. Only worth it if a candidate passes B1 and B2. A mechanical rule
  for such a source (target rule, licence list, copy audit against all manifests) is drafted for the owner meanwhile.
- Total at most about 12 h on 3 lanes.

**Bias statement (registered before any cell).** This is a ranking on development data: the design split has been
development data since V5.2, the confirmation split was spent at V5.3. It carries no claim against AutoGluon and no
time rule. The V5.x lineage was tuned on these tables, so the bias favours C0: a candidate that beats C0 here is a
conservative result; one that loses is weak evidence. C3k's Kumo lane was never tuned on them. C1 and C2 were
screened on the dev suite and the gen sets, not on the design split.

## 7. Runner fixes before any cell (reviewer, 2026-11-14)

The first code identity (d54fcfa) was registered and the three lanes were started, then stopped before any cell (all
three were waiting at the 11 GiB gate; `cell_env` empty). That record is superseded and kept as
`artifacts/research_runs/cpu_screen_v1_superseded_code_d54fcfa.json`. Fixes:
1. **One 11 GiB check.** `cpu_screen_run launch` waits for ≥ 11 GiB available once, then starts the three lane units
   together. It is the only 11 GiB check; inside a lane every cell, the first included, waits for ≥ 4.5 GiB (cap + 1)
   and ≥ 15 GB disk.
2. **Global OOM guard.** Per cell: /proc/vmstat oom_kill before and after and the minimum MemAvailable (2 s samples)
   are recorded. Before each cell the lane reads the kernel log since launch; any OOM kill that was not cgroup-limited
   (`constraint=CONSTRAINT_NONE`, i.e. a global OOM that can take a desktop process) stops all three lanes.
3. **Power.** The power state (tuned and platform profile, no_turbo, governor, AC) is recorded at every cell start; a
   lane does not start a cell on battery or under a powersave profile. Record only; no new retry rule.
4. **Memory kills in the analysis.** Cap-limited units (oom_kill ≥ 1 and no score) are removed for all four
   candidates. A cell with oom_kill ≥ 1 that still scored (OOMPolicy=continue) stays valid and is counted in a separate
   column, as in v2. Analysis `docs/research/analysis/cpu_screen_analysis.py`, registered before the first cell and
   dry-run on the C3k smoke cells (C0 vs C3k, 3 tables: 2/1/0, median +26.9%; groups untested, < 5 tasks).

## 8. Amendment B: start gate 10.5 GiB (owner, 2026-11-14, before any cell)

The launcher waited from 15:25 to about 18:20 at 9.4–9.6 GiB available. After the owner approved freeing memory
(a stale AppImage copy deleted, three idle sessions archived, his Docker containers stopped), 10.6 GiB was available.
Asked "With Docker stopped, 10.6 GB is free; the registered start gate needs 11.0 GB. Nothing big is left to close.
How should I start the CPU screen?", the owner chose: **"Lower the gate to 10.5 GB (Recommended)"**. The launcher's
one start check becomes ≥ 10.5 GiB available; the per-cell 4.5 GiB gate, the global-OOM stop and everything else are
unchanged. No cell had run (`cell_env` empty). The code record 949610c is superseded and kept as
`artifacts/research_runs/cpu_screen_v1_superseded_code_949610c.json`. The reviewer was archived at the owner's
approval to free memory and is told at the B1 result.
