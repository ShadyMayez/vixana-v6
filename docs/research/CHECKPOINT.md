# Research checkpoint (RESEARCH_ONLY) — update on every milestone

Worktree: `/home/shady/Vixana-V6-automl/.claude/worktrees/vixana-v6-ml-handoff-8698ec`
(branch `claude/vixana-v6-ml-handoff-8698ec`, nothing committed). Outputs: `artifacts/research_runs/<label>/`
(ignored). Logs: `artifacts/research_logs/`. Resume is idempotent: `run_benchmark` and `dev_suite` skip cells
whose receipt exists with the same cell identity.

## Status as of 2026-10-30 ~00:00 local

| Item | State |
|---|---|
| Core V1 credit-g r0f0 smoke | DONE — 17/17 fits, ROC-AUC 0.8443 (`core_smoke_attempt1`, reproduced in `b0_v1`) |
| B0 credit-g: Core V1, Tuned RF, FLAML ×10 | DONE |
| B0 credit-g: AutoGluon (amendment 1) | RUNNING lane 6-7; folds 0–4 quarantined (LLM contention) → rerun by `lane_67.sh` |
| B0 California: Core V1, Tuned RF, FLAML | RUNNING queue PID 924570 (cores 4-5); FLAML f0,f1 quarantined → rerun by `lane_45.sh` |
| B0 California: AutoGluon | PENDING in lane 6-7 queue |
| B0 covertype: all 4 systems ×10 | RUNNING PID 990243 (cores 0-3), ~1 h/fold |
| Dev-suite ablation `dev_v1` (14 datasets × 6 variants × 5 folds) | QUEUED in lanes after B0 reruns |
| LLM proposal precompute (credit-g, California, dev) | RUNNING, guarded (waits during FLAML/AutoGluon cells) |
| Core V2 freeze, V2 on B0, four-arm LLM study | PENDING |

## Amendments / quarantines

- B0 amendment 1: AutoGluon `dynamic_stacking=False` (`docs/research/b0_protocol.json`). Old receipts: `b0_v1_ag_amendment0`.
- Contention quarantine: `artifacts/research_runs/b0_v1_quarantine_llm_contention/README.json`.
- Covertype AutoGluon cells run under the old in-memory protocol of PID 990243 but with the child default
  `dynamic_stacking=False`; each receipt's `system_output.config.dynamic_stacking` is the authority.
- LLM pre-registration amendment 1: covertype excluded from the four-arm study (compute).

## Next actions (in order)

1. When lanes finish B0 reruns + `dev_v1`: `python3 -m tools.research.aggregate --label dev_v1 --reference vixana_core`.
2. Freeze Core V2 from dev evidence → `docs/research/core_v2_freeze.json` (config + source hashes).
3. Add `vixana_core_v2` to a B0 protocol and run credit-g, California, covertype.
4. Four LLM arms (`semantic_arm`: none/random/llm/llm_obfuscated, `core_v2.feature_gate=true`) on credit-g,
   California and dev suite.

## Owner directive 2026-10-30

After B0 V1 → V2 dev ablation → V2 freeze → V2 on B0, keep iterating on the **non-LLM** AutoML
(architecture references from open-source AutoML allowed) until it is the strongest system in the
comparison. **Do not start the four-arm LLM study until the owner explicitly approves.** The LLM
proposal precompute was stopped for this reason (already-cached proposals are kept, unused).

## Update 2026-10-30 ~02:40 local

- Owner directive: iterate V3 → V4 → V5 … until VIXANA is the strongest system; designs chosen on the dev suite only.
- Core V4 written: `backend/automl/v6/research_core_v4.py` (screen-then-bag scheduler, per-fit wall caps,
  8/5-fold/holdout size regimes, repeated bagging, RealMLP-TD member via pytabkit 1.7.3, best-round Caruana,
  temperature scaling). Tests: `tests/v6/test_research_core.py -k core_v4`.
- Dev lanes: `lane2_{45,67}.sh` run V3 + AutoGluon + FLAML first, then V4 variants (from `V4_READY`), then V3 ablations.

## Update 2026-10-30 ~10:30 local

- dev_v1 (12 tasks, failed folds scored as worst): mean rank V2 3.00, AutoGluon 3.33, V3 3.83, V4@nomlp 4.08,
  V4 4.83, V4@nostack 4.92, FLAML 5.83, V1 6.17. V3/V4 overfit ensemble selection/stacking on small data.
- Core V5 (`research_core_v5.py`): V2 lean CV design + LightGBM + per-fit caps + budgeted refit/bag + temperature.
- Infra incident: `systems.py` SyntaxError ~10:00–10:20 broke 249 dev_v1 children at import; receipts moved to
  `artifacts/research_runs/dev_v1_quarantine_infra_syntax/` (README), cells re-queued (`lane3_{45,67}.sh`).
  Rule: after editing harness files used by running lanes, run `python3 -c "import tools.research.systems"` at once.
