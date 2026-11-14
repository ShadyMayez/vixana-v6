# Pre-XL fix plan and decision rules (pre-registered)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Written 2026-11-04, before reading any result of `fix_study_v1.json` or
`fix_study_t9_v1.json` (both running when this was written) and before any gen_v2 / gen_xl draw. Agreed with the
reviewer session (rounds 1-3). Owner rule: fixes must be general, not task bypasses.

## Sequencing

Every candidate fix is decided before the XL freeze. A fix enters that freeze **only if its system-level check
passed**. Anything else is left out (not shipped as pending). Candidates: T12 (large-table CV), T9 (`lightgbm#fe`),
T10 (numbers in text), T11 (regression Extra Trees defaults), TabICL OOF for log loss, network fix (nn_fix).

## Two steps per fix

1. **Screen (model alone)**: the changed model, alone, on the core's real input path (`tools/research/fix_study.py`),
   3 folds per table, dev suite + gen_v1 tables where the fix fires. **Unit = table** (mean over its 3 folds). Pass:
   wins > losses and median > 0. A failed screen stops the fix. Screens run to completion on the tables below (fixed
   by the scripts' trigger rules when they started); no early stop and no reading of partial results.
   - t11 (27): dev 44957 44959 46931 44964 44979; gen 46131 46726 46663 46266 41938 46731 564 503 47284 46168 46946
     46747 46735 43359 41022 43462 47247 42164 42495 46748 47345 46613
   - **Amendment (11-04 eve2*, reviewer ruling, applied after the screen results were read):** gen_v1 46266,
     47247 and 42164 are copies of seen tables under gen_v1's own pre-registered family rule (strengthened check
     `gen_suite._copy_of`: 46266 = 46265's X; 47247 ⊂ Stage L 47248; 42164 = 42734's OkCupid profiles). They are
     removed from all screens and system checks. With them: T11 18/9 (+1.50%), T9 16/15 (+0.13%). Without them:
     **T11 16/8 on 24 tables (passes)**; **T9 14/15 on 29 tables, 14/14 also without the non-firing text table
     46663 (fails: stopped at the screen, left out of the XL freeze)**. Both excluded T9 tables were T9 wins, so the
     ruling goes against the fix.
   - **Amendment (11-04 eve2*):** the two-tier check (`copy_audit_v2.txt`) also flags gen_v1 41938
     MIP-2016-PAR10-regression as a copy (145 of its named columns are 43071 MIP-2016-regression's). Removed the same
     way. **T11 screen: 15/8 on 23 tables (passes)**; 41938 was a T11 win (+4.80%), so again against the fix. T9 is
     unaffected (not a t9 table).
   - **Amendment (11-04, reviewer rulings on copy_audit_v2):** gen_v1 47284 AmesHousing (same Ames sales as seen
     42563) and 564 fried (same rows × features × target as Stage L 2dplanes; target names now compared
     case-insensitively) are removed the same way. 564 was a T11 win, 47284 a T11 loss. **T11 screen: 14/7 on 21
     tables, median +1.50% (passes).** Audit `copy_audit_v3.txt`: no COPY row in gen_v2, gen_xl, the 14 reserve or
     the 10 XL tasks; those sets are cleared.
   - t10 (3): gen 43607 46758 46613 (pass needs all 3 not worse and median > 0: the trait is rare)
   - t9 (31): dev 1464 1067 1489 23 188 1497 44957 44959 46931 44979; gen 46131 46726 46663 46731 564 503 46168
     46946 46747 42530 46735 43359 43607 41022 43462 47247 42164 42495 46748 47345 46758
2. **System-level check**: new version vs prior version (same seeds), 300 s, 2 CPUs, on the dev + fresh tables where
   the fix fires (≥ 6 tables; small_dev protocol for small-table fixes). Pass: wins ≥ ⌈0.6 × tables⌉, median > 0, no
   table worse than −2%; a time-out, memory failure or crash counts as a loss.

Lost-task re-checks (Amendment 2) are reported apart and never decide adoption.

## T12: cross-validation above 30k training rows

Today (`research_core_v5_7.py:521-526`): above 30,000 training rows a single 80/20 holdout.

Arms, forced one at a time:
- **(a)** holdout (today);
- **(b)** 3-fold CV on all rows + l2 stack;
- **(c)** 3-fold CV on a seeded (stratified) subsample of s ≥ 50k rows; fold models bagged as the final predictor;
- **(d)** 3-fold CV on the subsample for screening, Caruana weights and the l2 stack, then the selected level-1
  members refitted on **all** rows (iterations scaled from the folds), the l2 stackers on those refits' predictions.

**Amendment (11-04, reviewer round on the arm code):** in (d), "iterations scaled from the folds" means the core's
existing rule, median fold iterations × (1 + 1/k) ≈ × 1.33, not the row ratio (a known underfit risk for early-stopped
boosters, recorded as a limitation). Stacked members never refit in (d): they keep their bagged fold models, as l2 does;
an all-row refit projected past the deadline (member's fold time × row ratio) falls back to the bagged fold models.
The l2 stackers' eval inputs are the first-level bagged fold-model test predictions (how they were trained). In (c),
regression uses `refit: false` (V5.7 has no `bag_only`); in (d), classification uses `bag_only: false` so the selected
level-1 members really refit on all rows. Walls are reported both as the system's own `wall_seconds` and as the
harness wall.

The GPU lane, where used, receives the arm's row set and fold indices (its OOF rows must line up with the CPU
members'); Kumo's row guard is unchanged.

Self-choosing rule (built only after the forced arms): after the screen, project per-member CV cost from measured
screen times with a per-family exponent fitted on the gen_xl fold timings (not assumed), capped screen fits projected
from cap × (iterations needed / done) or excluded, plus prediction cost (3 folds of OOF + test) and a memory
projection against the 12 GiB XL cap; choose (b) if it fits before the core's own `cv_deadline`, else (d)/(c) by the
forced-arm result, else (a).

**gen_xl draw** (written before any run, `docs/research/gen_xl.json`): active OpenML datasets with 100k-500k rows,
2-200 features, rows × features ≤ 20M; excluded by id and name family: dev suite and corpora (`gpu_unseen.used`),
gpu_unseen_v1 (incl. the 17 reserve tasks), every vs_autogluon_v1 task (S/M/L/XL), gen_v1, gen_v2; one per family;
seeded order (seed 20261107); stop at 7 accepted tables or 300 scanned; < 6 → reported, T12 not adopted.
Plus dev tables of that size (MiniBooNE). 1,800 s, 2 CPUs, 12 GiB, one fold each, CPU core.

**Amendment (11-04, reviewer ruling on memory):** the machine has 15.4 GiB of RAM, so (1) gen_xl runs one lane only,
after the gen_v2 check has finished; (2) before each cell the runner waits until MemAvailable ≥ 13 GiB (the 12 GiB cap
plus 1 GiB) and records MemAvailable, swap used and the pswpin / pswpout counters at the start and end of each cell
(`sys_check.run_xl`, `cell_env/`); (3) cells run next to gen_v2 are quarantined and never counted (none had finished:
`pre_xl_sys_check_gen_xl_quarantine_memory_contention`); (4) order is table by table with the arms in a seeded
permutation per table (`sys_check.xl_order`, seed 20261108): 1509 b a c d; 41708 a d c b; 42333 a c d b; 42876 d c a
b; 45081 d a b c; 46337 b c a d; 43439 c d a b. The 12 GiB cap is not lowered; expected serial time about 20-28 h.

**Amendment (11-05 00:20, reviewer fallback (b), measured):** after gen_v2 ended, with the owner's apps closed and
stale /tmp files removed, MemAvailable held steady at 9.25-9.41 GiB (13 GiB is not reachable on this machine).
Gate **G = 9 GiB** (start a cell only when MemAvailable ≥ 9 GiB); cap stays 12 GiB. A cell is **valid** only if its
swap-out (pswpout delta) is ≤ 65,536 pages (256 MiB) and its child's peak RSS is below MemAvailable at its start; an
invalid cell is re-run once, and if invalid again is recorded as **machine-memory-limited** (not a loss for that arm,
not a win for the others; reported apart; that table is left out of the arm comparison for that arm). If more than 2 of
the 7 tables are machine-memory-limited for any arm, T12 cannot be judged on this machine and is not adopted. A
"fits in memory" conclusion of the self-choosing rule then holds for an effective budget of about 9 GiB, not 12.

**Decision**: the rule is adopted only if, against today's version, it wins ≥ 5 of 7 tables (≥ ⌈0.7 × n⌉ if fewer),
median > 0, no table worse than −2%, time/memory failures counted as losses. Otherwise XL runs with the holdout and the
pre-XL note records it as a known handicap.

## T9: `lightgbm#fe`

One candidate; `FeatureGen` (no target use) fitted inside each of its own fits (screen, each CV fold, refit), other
members untouched. Trigger: ≤ 30 features after preparation (text tables, with 64 SVD columns, never qualify:
narrow-table only). Implementation as a scope patch (new family `lgbfe`: estimator holds a FeatureGen and a LightGBM;
`_fit3` fits FeatureGen on that fit's rows, then LightGBM with the core's early stopping; `_pred3` transforms then
predicts; `_plumb` maps it to `lightgbm`), frozen sources untouched.
Screen: `fix_study_t9_v1` (LightGBM alone, 500 trees: a screen only). System-level check as above on dev + gen_v1
narrow tables.

## T10, T11

T10: screen = `fix_study_v1` study t10 (3 fresh tables where it fires; the trait is rare, so the screen pass needs
all 3 not worse and a positive median), system-level check on those 3 + the dev suite (where it must change
nothing). T11: screen = `fix_study_v1` study t11 (dev + gen_v1 regression tables), then the system-level check.

## TabICL OOF for log loss

Provisional (dev: 8 log-loss cells, chosen after seeing them). Confirm on **gen_v2** (`docs/research/gen_v2.json`,
seed 20261106, written before any run): 5 binary tables scored on log loss + 5 multiclass (the trigger as stated is
"metric = log loss"); 1k-60k rows; a table is accepted only if every class keeps ≥ 8 rows in the seeded 250-row
stratified cut; stop at 8 accepted + 2 spares or 600 scanned; no relaxing after the draw. Protocol: seeded 5-fold,
folds 0-1, training cut to **250 and to 800** rows, test whole; V5.7.3 vs V5.7.1, 300 s.
**Unit = table** (mean of folds 0-1). Pass at **both** cuts: wins > losses, median > 0, no table worse than −3%;
sign-test p and paired bootstrap interval reported; binary and multiclass also reported apart (the pass is decided on
all tables together). **Minimum count:** fewer than 8 tables completing both cuts → provisional, not frozen, whatever
the score. A tie removes the OOF lane (simpler V5.7.1 kept). The 8 dev cells are reported apart.
(An earlier draw under the first rules wrote `superseded/gen_v2_old_rules.json` before any run; it was replaced when
the rules changed and is never used. The reviewer ruled to keep seed 20261106.)

**Result (11-05 00:15): REJECTED.** gen_v2, V5.7.3 vs V5.7.1, 10 tables: cut 250 won 6 lost 3, median +0.41%,
worst −3.24% (454); cut 800 won 5 lost 5, median −0.04%, worst −31.81% (47151). Fails at both cuts (the −3% floor, and
at 800 also wins > losses and median > 0). The OOF lane is removed; V5.7.1's holdout blend is kept for all metrics.

## Network fix (nn_fix)

Model-alone evidence only (mlp_batch_dev). System-level check: G1.2 with vs without nn_fix on dev small tables (small_dev
protocol) and gen_v1 tables ≤ 5,000 rows. Fails → removed from the XL version.

## Combined (interaction) check before the XL freeze

Fixes are checked one at a time but frozen together. Before the freeze, the combined version is checked against
V5.7.3 (CPU line) and against G1.2 (GPU line) on the dev + gen tables where any of its fixes fires, with the
system-level pass rule. If it fails, fixes are dropped one at a time and the check repeated, in this fixed order:
the fix whose own system-level check passed on the **fewest tables** first (ties: the smaller median gain first).

## T12 on the GPU line

The forced arms run on the CPU core. G1's XL version inherits the T12 rule only if the chosen arm also beats the
holdout with the GPU lane on, on ≥ 3 gen_xl tables, with the system-level pass rule; otherwise T12 enters the CPU
line only and G1's XL version keeps the holdout (recorded as a known handicap).

## Final evidence

After the XL freeze: no further changes. One evaluation of the frozen version on the 17 untouched gpu_unseen_v1 reserve
tasks plus XL. That run is the evidence a production claim must stand on. Pass rule (fixed now): the
vs_autogluon_v1 pre-registration's own "beats" rule (every stage gate passed and the overall Wilcoxon p < 0.05), and
the reserve on its own with the same per-pair rule (wins > losses, median > 0). **Amendment 4** of
`vs_autogluon_v1_preregistration.md` applies: AutoGluon raw-strings arms are the primary reference, extreme claims
need ≥ 8 completed tasks, and a blocking copy audit of the reserve and XL tasks comes before any run.

## Outcome before the XL freeze (2026-11-05, reviewer ruling)

- **T12 rejected** on gen_xl (28/28 cells valid): no arm (b, c or d) met the rule against (a). Loss-review note: the
  order is a > d > c on 6 of 7 tables, so fitting on all rows matters more at this size than OOF quality from a
  subsample. Full CV (b) won clearly only on 46337 (+6.15%) and 1509 (+1.83%), so it is parked as a gen_v3 study
  question, with its time cost measured.
- **T12 on the GPU line: not applicable.** The lane-on check exists only to let the G line inherit a chosen T12 arm,
  and no arm was chosen. It is replaced by an engineering smoke of the frozen G configuration on gen_xl 41708 and
  45081 (1,800 s, memory gate 9 GiB). Pass: the cell completes, the route tag is clean (no nn/tabicl), system wall
  ≤ 1.2 × budget, the lane-guard note is present, and the cell is valid. Scores are never used.
- **Combined check not applicable: no pre-XL fix adopted** (T9, T11, T12 and TabICL OOF rejected; nn_fix and lane
  TabICL removed).
- XL / final freeze: CPU = V5.7.1 (`core_v5_7_1_freeze.json`); G = G1.1 + Kumo row guard, nn_fix false,
  small_tabicl_rows 0 (`core_g1_final_freeze.json`). Known handicap: both lines select on one 80/20 holdout above
  30k training rows.
- **T12 limitation (item 18, reviewer):**
  - 3 of 7 tables (45081, 46337, 43439) ran in power-saver after the 10:26 reboot on 11-05. This biases against the
    budget-filling arms b-d.
  - The rejection holds even if every post-reboot loss of b flips: 4/7 is short of 5.
  - The pre-reboot power state was not recorded either. That it was faster is only inferred from timings.
