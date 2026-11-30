# cpu_screen_v1 B1 — correction record (post-hoc, 2026-11-14)

Corrects `cpu_screen_v1_b1_result.json` (commit c778ff8), which is kept unchanged. Reviewer recomputation from the 232
receipts agrees with the numbers below. **The verdict is unchanged: no candidate kept, C* = C0 (V5.7.1).**

## Defect

The runner's kill detection returned `{}` for every cell, so `cap_limited_units` was empty and `cap_kills` was 0
everywhere. Cells killed by the cgroup at the 3.5 GiB cap were scored as failures at −10%. The cap kills, read from
the systemd journal (`artifacts/research_runs/cpu_screen_v1/correction/journal_cell_lines.txt`):

| unit | killed | scope(s) |
|---|---|---|
| 6, 12, 300, 1468, 1485, 4534, 40499, 46960, 46962 | C3k | `vixana-cell-dev_<did>-fold0-vixana_core_v5_7_1k-<ts>.scope` (one each) |
| 46939 | C0, C1, C2 (twice: attempt and retry), C3k | 5 scopes, journal lines kept |

Rerun with the registered rule (§3 amendment 4: a cap-killed unit is removed for all four candidates), by
`docs/research/analysis/cpu_screen_b1_correction.py`, which imports the registered analysis (sha 4e2a6bc6) and changes
only the kill source. Output: `cpu_screen_v1_b1_correction.json`.

**Unregistered case (decides nothing):** 5 cells were still swap-invalid after the one validity retry. C0 on 40966 and
44973 excludes those units (as "C0 failed"). C2 on 11 and C3k on 44983 exclude that unit for that candidate only.
C2 on 46939 falls in a cap-limited unit.

## Corrected result (registered rule)

| vs C0 | tasks | W/L/T | median | non-tied median* | Wilcoxon p* | failures | failed checks |
|---|---|---|---|---|---|---|---|
| C1 V5.7.5 | 46 | 9/3/34 | 0.0 | +0.41% | 0.034 | 0 | median > 0 only |
| C2 V5.8 | 45 | 8/6/31 | 0.0 | 0.0 | 0.43 | 0 | median > 0, wins ≥ 2 × losses, worst task (white_wine −1.0%) |
| C3k V5.7.1+Kumo CPU | 45 | 26/14/5 | +0.07% | +0.28% | 0.0023 | 0 | wins ≥ 2 × losses, worst task, **memory blocker (10 cap kills vs C0's 1)** |

\* descriptive, not part of the registered rule. Do not use the mean: near-zero log losses give relative gains such as
+99.97% (analcatdata_authorship, C1).

C3k by type: multiclass 7 won / 2 lost (median +4.2%), regression 10/3 (+3.5%), binary 9/9 (0). By band: S +1.1%,
M +0.2%, L +0.06%. Worst tasks: pendigits −32.5% relative, which is log loss 0.0056 → 0.0074 (absolute 0.0018), and
white_wine −3.0% (MAE 0.367 → 0.378).

C1 (all 55 tasks, cap units in): 14/3/38, p 0.0056. Its wins are small multiclass log-loss tables, and its losses
are small AUC drops on binary tables (kc2 −0.38%, cylinder-bands −0.34%). This is the V5.7.3 mechanism.

## Rule note (stated, not changed)

C1 fails only "median > 0". With 34 to 38 exact ties out of 46 to 55 tasks, that clause cannot pass for a candidate
that changes few tables. The reviewer approved the clause unchanged after fixing the same flaw in round 2 of the
stacking cycle and records that miss. The rule is not changed after reading the result.

## Reading

- The decision stands: the frozen CPU engine stays V5.7.1.
- C3k gains exactly where the CPU line lost in v2 (regression, multiclass), but its memory does not fit a 3.5 GiB cell:
  the lane worker's peaks are 2.2–3.6 GiB anon on 6 of the 10 killed units. It is a candidate for a second iteration
  with a general memory guard (see `cpu_screen_v1_next_draft.md`), not a rejection.
