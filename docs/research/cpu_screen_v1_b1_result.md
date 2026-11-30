# cpu_screen_v1 stage B1 — result (2026-11-14)

232/232 cells run 18:02–21:59 (3 lanes, code identity 783e5f2). Registered analysis
`docs/research/analysis/cpu_screen_analysis.py` (sha 4e2a6bc6), output `cpu_screen_v1_b1_result.json`.

> **Corrected:** cap kills were not detected by the runner; the C3k row below is not the registered analysis. See `cpu_screen_v1_b1_correction.md`.

**Verdict under the registered rule: no candidate is kept. C* = C0 (V5.7.1). The screen stops; B2 is not run.**

| vs C0 | W/L/T | median | mean | Wilcoxon p | failures | failed checks |
|---|---|---|---|---|---|---|
| C1 V5.7.5 | 14/3/38 | 0.0 | +2.34% | 0.0056 | 0 | median > 0 |
| C2 V5.8 | 11/9/35 | 0.0 | +1.72% | 0.76 | 1 | median, wins ≥ 2×losses, worst task, failures |
| C3k V5.7.1+Kumo CPU | 26/24/5 | 0.0 | +1.92% | 0.53 | 10 | median, wins, worst task, failures, classification and M+L groups; **memory blocker** |

Groups (median rel.): C3k classification −0.01% (40), regression +2.17% (15), M+L −0.01% (43). C1 and C2: 0.0 in all
three groups.

## Runner defect found (does not change the verdict)

The runner recorded `kill_record {}` / `cap_kill false` for cells the cgroup OOM-killed at 3.5 GiB (exit −15, systemd
"Failed with result 'oom-kill'", 3.5G peak). From the journal, the cap-killed cells are:

- C3k: dev 6, 12, 300, 1468, 1485, 4534, 40499, 46939, 46960, 46962 (10)
- C0, C1: dev 46939; C2: dev 46939 (twice: first attempt and retry)

Under the registered rules (§3 amendment 4) unit 46939 is cap-limited and removed for all candidates (it is already
excluded as "C0 failed"), and C3k has 10 cap kills vs C0's 1: more than C0 + 1, so **C3k is a memory blocker**. The
other nine C3k cells counted as failures by the analysis are cap kills; either reading fails C3k. C1 and C2 are
unaffected (no cap kills outside 46939).

## Swap-invalid cells after the one validity retry (5)

C0 on 40966 and 44973 (units excluded as "C0 failed"), C2 on 11 (counted as a failure), C2 on 46939, and C3k on 44983
(counted as a failure). The registration has no rule for a cell still swap-invalid after the retry. The analysis
treats it as a failure (candidate) or an exclusion (C0). This decides no candidate: C1 has none, and C2 and C3k fail
on other checks as well.

## Kumo lane (C3k, descriptive)

Of the 48 C3k cells that scored, Kumo was in the ensemble on 40. Its weight was above 0 on 38, with a median weight of
0.48 and a mean of 0.50 (`artifacts/research_runs/cpu_screen_v1/kumo_lane_summary.txt`). The lane is used heavily when
it runs. Its cost is memory: the extra worker process plus the main process pass the 3.5 GiB cap on 10 of 58 tables,
including 1,080–2,600-row tables.

## Reading

- C1 (V5.7.5) is the most consistent: 14 wins and 3 losses, p = 0.006, no task beyond the limit. It fails only
  "median > 0", because 38 of 55 tasks are exact ties (C1 changes behaviour on few tables).
- C3k helps on regression (+2.2% median) but is not viable under a 3.5 GiB cell cap.
- Under the registered rule C* = C0: the frozen CPU engine stays V5.7.1.
