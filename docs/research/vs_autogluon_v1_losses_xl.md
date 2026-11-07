# vs_autogluon_v1 final evaluation: XL review, item 1 (Vixana memory failures)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. 2026-11-07, after the run ended. **Tag: contaminated source.** It is used to
rank next work only, never to adopt a change.

## Case study: Vixana's own XL memory failures

| Task | Rows × features | Metric | G-final | V5.7.1 |
|---|---|---|---|---|
| 46684 HolisticBias | 472,991 × 14, 4 classes | log_loss | **FAILED** on both attempts (wall 1,258 / 1,200 s). No child peak recorded. Swap 827k / 279k pages | PASS, but invalid. Peak 8.4-8.7 GB, swap 176k / 113k pages. **Wall 2,134 / 1,998 s against the 1,800 s budget** |
| 46697 opensubtitles_inferred | 442,101 × 4 | mae | **FAILED** on both attempts (wall 650 / 649 s). Swap 395k / 277k pages | PASS, but invalid. Peak 10.6 GB, swap 83k / 71k pages. Wall 958 s |
| 1483 ldpa | 164,860 × 7, 11 classes | log_loss | PASS, but invalid. Peak 3.8-4.0 GB, swap 104k / 67k pages. Kumo hit GPU OOM and halved its context to 4,000 | valid |

**Observations, from the receipts only:**
- **Every G-final failure leaves the same trace.** It ends with leaked loky semaphores and has no peak-RSS record.
  That fits the child (or its GPU-lane worker) being killed under the registered 12 GiB memory cap after heavy
  swapping. The kill reason is not in the receipt, so this is **inferred, not established**.
- **The CPU line survives, but not within the rules.** It finishes with peaks of 8-11 GB, swaps past the validity
  limit, and on 46684 runs past the 1,800 s budget, by up to 19%.
- **Vixana never reads available memory.** Neither line projects peak memory against MemAvailable. At 440-470k
  rows, the 80/20 holdout and full-data refit hold several copies of the frame plus the member predictions. The G line
  also runs the GPU-lane worker process at the same time.

**Product consequence.** A user on a 16 GB laptop running G-final on a ~450k-row table would see a crash after 10-20
minutes. This is a real defect, independent of the benchmark.

## Fix candidate, registered as an engineering fix (not one of the compressed cycle's 7 levers)

**Memory-aware guard.** Before each phase (prep, CV, refit, lane start), project peak RSS from rows, features,
member family and fold count. Calibrate the projection on existing receipts' `child_peak_rss_bytes`. If projection >
0.8 × MemAvailable, step down in a fixed order:
1. Subsample the training rows for CV (stratified), keeping the full-data refit only if it fits.
2. Drop the heaviest members (projected).
3. Shrink the GPU lane context, or skip the lane.

Each step is recorded in the receipt notes.

**Requirements:**
- **Identity when memory suffices.** If no step-down fires, predictions are bit-identical to the frozen presets
  (P3 parity).
- **Registered test before any accuracy claim.** It needs fresh large tables, a 16 GiB-class limit and the time
  rule. Until then it ships to stop crashes, with no accuracy claim.
- **Time overrun.** CPU-line wall time up to 1.19 × budget on 46684 is reported with it. The compressed cycle's time
  rule (≤ 1.2 × max) applies to the next versions.
