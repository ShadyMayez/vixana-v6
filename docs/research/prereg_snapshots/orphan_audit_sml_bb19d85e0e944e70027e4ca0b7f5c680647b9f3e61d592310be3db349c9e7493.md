# S/M/L orphan-process audit (reviewer request, 2026-11-05; reporting only, post-hoc)

Question: did a killed or timed-out cell in S/M/L leave worker processes alive in its scope, which would take memory
or GPU from the cells after it? `execute_isolated` killed only the systemd-run process on a timeout. Script:
`orphan_audit_sml.json`, built from all 720 S/M/L receipts.

- **(a) Cells that hit their wall cap or were killed: none.**
  - Exit codes: 690 cells exited 0.
  - 30 cells exited 1. All are AutoGluon extreme in L, which exits cleanly with "No models were trained
    successfully".
  - None timed out, none was killed by a signal, and none reached its wall deadline.
  - So the timeout orphan path never fired in S/M/L.
- **(b) Memory after the 30 clean exit-1 cells:**
  - AutoGluon extreme's own "Memory Avail" at the start of its next cells stays at 6.5-8.0 GB over the whole L run
    (first ten cells mean 7.58 GB, last ten 6.91 GB). There is no step down after a failure.
  - AutoGluon best (CPU) in L logged 2.6-7.2 GB available. That is contention from the concurrent lanes
    registered for L (4 lanes at 8 GiB caps on 15.4 GiB), not orphans.
- **(c) GPU out-of-memory halvings in any G cell (S/M/L): none.** No receipt has an "out of GPU memory" note.

**Conclusion.** No orphan contamination was found in S/M/L.

**Disclosure for the final report's L section** (classification under Amendment 7 item 15, post-hoc, gates
unchanged): AutoGluon memory skips per stage and arm.

| Stage | Arm | Cells with a memory skip | Classification |
|---|---|---|---|
| S | best, extreme | 0 | none |
| M | extreme | 9 of 60 | Available 7.2-7.9 GB, at or above M's 6 GiB cap, so AutoGluon's own decision |
| L | extreme | 9 of 60 (corrected 11-06; was 24) | 6 of the 9 failed (12 of the old 24 had). These cells had about 7 GB available, below L's 8 GiB cap, and skipped models that needed ≤ 0.9 × cap, so they are machine-limited. The other 15 had only skips AutoGluon would also make at the cap |
| L | best | 1 of 60 (corrected 11-06; was 3) | One real skip, below the 8 GiB cap, so machine-limited. Two more cells had only AutoGluon's warning line ("Potentially not enough memory…") and trained normally, so they are not skips |

**Symmetry note (reviewer).**
- S/M/L ran 4 concurrent lanes on the 15.4 GiB machine. No swap or MemAvailable counters were recorded per cell
  for either system.
- AutoGluon's logs show the contention: best at 2.6-7.2 GB available; extreme 9/60 cells limited under item 15 (corrected 11-06; was 24/60 before corrections 2-3).
- Vixana does not read available memory, so any slowdown from swapping in its cells is not visible in its receipts.
- So the L contention effect can be quantified for AutoGluon only. The direction of its net effect on the L gate is
  not established. "AutoGluon was memory-starved" is not a one-sided correction of the L result.

**Correction (11-06 ~13:50, reviewer ruling on the AG_SKIP defect; see `final_eval_post_registration.md`, Correction 2).**
- The item-15 classification matched AutoGluon's warning-only line as well as real skips. The earlier counts are
  recounted with the real-skip line only ("Warning: Not enough memory to safely train model. Estimated…", the
  NotEnoughMemoryError branch).
- **Recount:**

  | Stage | Arm | Real skips | Real skips below cap | Warning-only cells |
  |---|---|---|---|---|
  | S | best | 0 | 0 | 0 |
  | S | extreme | 0 | 0 | 0 |
  | M | best | 0 | 0 | 0 |
  | M | extreme | 9 | 0 (6 GiB cap) | 0 |
  | L | best | 1 | 1 | 2 |
  | L | extreme | 24 | 24 | 0 |

- The extreme figures are unchanged. Only the L best row changes, from 3 to 1.
- In the symmetry note, "best at 2.6-7.2 GB available" quotes log lines that include warning-only lines. It shows
  memory pressure, not skips.
- The note's conclusion is unchanged: the contention effect is measurable for AutoGluon only, and its net direction
  on the L gate is not established.

**Correction 3 (11-06, reviewer).** A real skip limits a cell only if available < cap AND required ≤ 0.9 × cap. Larger
requirements are AutoGluon's own skip at the cap: the model would be absent on the reference machine too.
- **L extreme machine-limited: 24 → 9.** The other 15 cells had only own-skips at the 8 GiB cap.
- **L best:** still 1.
- **M and S:** still 0 limited.

The symmetry note's conclusion is unchanged.
