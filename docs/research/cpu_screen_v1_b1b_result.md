# cpu_screen_v1 B1b — result (post-hoc, outside the ranking, descriptive)

18 cells, 22:24–23:47 on 2026-11-14, serial, CPUs (1,5), 6 GiB cap, OOMPolicy=continue with the kill record. Code record
11f46a4 (backend 8c00c879, tools 657ea362). Analysis `docs/research/analysis/cpu_screen_b1b_analysis.py`; output
`cpu_screen_v1_b1b_result.json`.

| did | table | rows | C3k vs C0 | lane fired (weight) | peak GB C0 / C3k | wall s C0 / C3k | C3k oom_kill (victim) |
|---|---|---|---|---|---|---|---|
| 6 | letter | 20,000 | — (C3k swap-invalid after retry) | no, deadline | 1.26 / 5.42 | 264 / 264 | 0 |
| 12 | mfeat-factors | 2,000 | 0.0 | no, deadline | 2.67 / 4.43 | 241 / 254 | 0 |
| 300 | isolet | 7,797 | −4.6% | no (worker killed) | 1.52 / 6.44 | 297 / 303 | 1 (worker 5.3 GB); main scored |
| 1468 | cnae-9 | 1,080 | +3.8% | yes (0.08) | 3.36 / 4.82 | 199 / 246 | 0 |
| 1485 | madelon | 2,600 | −0.33% | no, deadline | 0.82 / 4.55 | 226 / 232 | 0 |
| 4534 | PhishingWebsites | 11,055 | 0.0 | yes (0.0) | 2.16 / 3.54 | 140 / 217 | 0 |
| 40499 | texture | 5,500 | — (C3k died at 33 s) | no | 2.25 / 6.44 | 256 / 33 | 2 (worker 4.4 GB, then main 1.9 GB) |
| 46960 | students_dropout | 4,424 | −0.14% | no, deadline | 0.82 / 4.51 | 230 / 232 | 0 |
| 46962 | taiwanese_bankruptcy | 6,819 | +0.04% | no, deadline | 3.21 / 5.45 | 207 / 256 | 0 |

Summary (7 units where both arms scored validly): **2 won / 3 lost / 2 tied, non-tied median −0.14%.** The lane fired on 2 of
9 units. C3k died at 6 GiB on texture: worker then main, a result, not a rerun.

## Reading

- On these tables the Kumo lane does not pay, even with memory. It mostly misses its time share ("stopped at its
  deadline") while its worker holds 2–5 GB. Most are wide tables (isolet 617 features, madelon 500, cnae-9 856,
  mfeat 216, texture 40 columns with 5,500 rows).
- With OOMPolicy=continue, a killed worker can leave the main process scoring (isolet). But on texture the main was
  killed next, so "C3k = C0 in the product" is not guaranteed even at 6 GiB.
- The C3k gains in B1 (regression, multiclass) come from the other tables. For C3k2 this argues for a guard that also
  projects the lane's time and memory from rows × columns and skips the lane where neither fits. The lane would then
  equal C0 on tables like these, which the "lane fired on ≥ 15 units" condition must still allow.
- The wall times are input to the serial time check: C3k adds 47–77 s on cnae-9 and PhishingWebsites even when the lane
  fires.
