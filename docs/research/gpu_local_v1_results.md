# gpu_local_v1 — results (2026-11-03)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Development signal: 12 unseen tasks, fold 0 only, GTX 1650 4 GB, 2 CPUs,
8 GiB, 300 s, no network, one system on the GPU at a time. Protocol: `gpu_local_v1_preregistration.md`
(amendments 1-2). Receipts: `artifacts/research_runs/gpu_unseen_v1/dev_<did>/fold0/<system>/`.

## Pre-registered: Vixana G1 (Kumo) vs AutoGluon 1.6.3 `extreme_quality` (GPU)

G1 won 9, lost 0, tied 3 (monks-1, monks-2, irish: both 1.0); median +9.5 %; Wilcoxon p = 0.004. AutoGluon failed
on eeg-eye-state (no model trained in 300 s). Mean wall: G1 263 s, AutoGluon 194 s.

## Post-hoc (amendment 2, decided after the above was seen)

| Task | Metric | G1 | V5.7.1 | AG best_quality | AG extreme |
|---|---|---|---|---|---|
| monks-problems-1 | AUC | 1 | 1 | 1 | 1 |
| monks-problems-2 | AUC | 1 | 1 | 1 | 1 |
| irish | AUC | 1 | 1 | 1 | 1 |
| eeg-eye-state | AUC | 0.9999 | 0.9972 | 0.9939 | failed |
| SpeedDating | AUC | 0.8575 | 0.8526 | 0.8515 | 0.8403 |
| eye_movements | AUC | 0.9057 | 0.7729 | 0.7629 | 0.8394 |
| synthetic_control | log loss | 1.6e-10 | 0.0475 | 0.0650 | 0.1038 |
| gas-drift | log loss | 0.0071 | 0.0148 | 0.0313 | 0.7225 |
| LED-display-domain-7digit | log loss | 0.8007 | 0.8041 | **0.7702** | 0.8023 |
| analcatdata_supreme | MAE | 0.01355 | 0.01501 | 0.01499 | 0.01790 |
| visualizing_soil | MAE | 0.00116 | 0.00578 | 0.00288 | 0.06624 |
| Ailerons | MAE | 9.58e-5 | 1.02e-4 | 1.05e-4 | 1.89e-4 |

- **G1 vs AutoGluon best_quality** (AutoGluon's strongest setting on this machine): won 8, lost 1 (LED-display),
  tied 3; median +4.9 %; p = 0.020.
- **V5.7.1 vs AutoGluon best_quality** (CPU vs CPU): won 6, lost 3, tied 3; median +0.06 %; p = 0.50.
- **G1 vs V5.7.1** (what Kumo adds): won 9, lost 0, tied 3; median +3.2 %; p = 0.004.
- AutoGluon best_quality beat its own extreme preset 8-1 here: extreme is built for large GPUs.

## Reading

On this hardware G1 beats AutoGluon 1.6.3 in both its settings; the GPU member (Kumo) is what makes the difference
over the CPU core. The one loss (LED-display, 500 rows, 10 classes, noisy digits) is a log-loss calibration case.
12 tasks and one fold are not enough for a paper claim; the confirmation is the 17 untouched `gpu_unseen_v1` tasks.
