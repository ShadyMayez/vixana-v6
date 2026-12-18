# Evidence inventory: Vixana V5 (LLM multi-agent) before the new study

Written 2026-11-30, before any run of the new study. Purpose: list what already exists about the V5 multi-agent
pipeline (`backend/brain/v5`, with the V4 agents in `backend/brain/v4`), what it can and cannot support, and what is
missing for a fair V5-versus-V6 comparison.

Naming used from here on. **V5-Agents** is the LLM multi-agent pipeline (`backend/brain/v5/v5_pipeline.py`, class
`V5Pipeline`). It is not the same thing as the non-LLM research cores `vixana_core_v5*` or the frozen engine
**V5.7.1**, whose names also contain "V5". The V6 engines are **V5.7.1** (CPU) and **G-final** (GPU), as in the V6 paper.

## Code identity

- `backend/brain` tree is `6554e3e31a6e049d19c40b49fbacc0f2711fe866` at the V6 evaluation's code record `fb50604`, on
  `main` and on this branch: the multi-agent code has not changed since the V6 evaluation.
- Size: `backend/brain/v5` 96 files, 32,373 lines of Python (`wc -l`); `backend/brain/v4` 24 files, 12,988 lines.
- Local LLM client: `backend/brain/v4/ollama_brain.py` (`OllamaBrain.reason`): a structured call returns either a
  parsed model answer or `_deterministic_fallback(...)`; a structured circuit breaker opens for 120 s after an
  all-models failure. `VIXANA_DETERMINISTIC_AGENTS=1` makes every call return the deterministic fallback (an
  agents-off switch that already exists in the code).

## What exists

| # | Evidence | Where | What it shows | Limits |
|---|---|---|---|---|
| E1 | Liveness case study (owner's paper, 2026-09-15) | `~/Downloads/Schema_Valid_Liveness_Shady_Mayez.pdf` | 73 of 100 structured agent calls in two discovery runs were deterministic fallbacks (14+13 model, 8+6 parse failures, 33+26 breaker suppressions); qwen3:4b-q4_K_M on Ollama, GTX 1650. Post-repair benchmark: 3,101 calls, 2,525 genuine, 82 parse/timeout failures, 494 suppressions (fallback 18.6%). Code-generation stage: 0 of 8 proposals promoted after liveness was restored | Call-level logs are not in this repository (the paper's supplementary archive); the 3,101-call benchmark is "a different workload"; no accuracy comparison |
| E2 | V5-Agents AMLB run, local Ollama only (2026-09-09 onward) | `docs/benchmark/live_benchmark_tracker.md`, `docs/openml_benchmark_real_results.json`, driver `scripts/run_openml_benchmark.py` | 10-fold AMLB on 19 tasks with a 3 h cap per dataset; recorded durations 3h01m52s (credit-g), 3h01m50s, ~3h01m12s, ~2h26m47s, i.e. 15 to 18 min per fold; 9 tasks completed, `cmc` stopped on a stacking schema bug, 9 pending | Run before the clean-repo import (history not in this repo); no memory, call counts or code hash per fold; scores are not comparable with the V6 runs (different tables, folds, budget, metric policy; the tracker's "Mean Val Score" column disagrees with its own holdout column on several rows) |
| E3 | AMLB comparison table | `docs/openml_benchmark_amlb_comparison.md` | V5-Agents against published AMLB numbers (1 h/4 h, cloud hardware) | Published comparators ran on other hardware and budgets; not a same-machine comparison |
| E4 | V-7 role ablation | `docs/v7/v7_contribution_table.json` | Removing any of four of the five removable roles changed nothing (the sixth, memory retrieval, has no mechanism and was not ablated) (delta 0.0 on both studies); an arbitrary three-candidate shortlist chosen with no model call matched the full team | Two development studies, one synthetic; closed five-candidate space; ran on `v6_arms`, not the full pipeline |
| E5 | V-7b deliberation | `docs/v7/v7b_deliberation_result.json` | Deliberation did not beat arbitrary or random shortlists on classification; it did on the regression study (registered rule) | Same two studies; `v6_arms` harness |
| E6 | V-7c novel proposal | `docs/v7/V7C-RESULT.md` | A local model proposed 3 admissible candidates outside the list; selection changed by 0.0009 (stated as noise); four calls gave two distinct responses | Authorship test, not an accuracy test |
| E7 | Architecture ceiling | `docs/architecture_ceiling_agent_loop_unused.md`, `docs/legacy/docs-root-2026-11/V0-V8-FINAL-STATUS.md` | `agent_loop` had no production caller; V-6..V-9 results ran on `v6_arms` | Statement about reachability, no measurement |
| E8 | Production start ticket | `docs/TICKET-A0-production-cannot-run-v5.md` | In 2026-08 `V5Pipeline.run()` could not start outside pytest (signing configuration required) | Later drivers (E2) set up keys; mechanism only |
| E9 | Agent-layer fallback "about 1 in 3" | `docs/aip/CAP_F_AGENTS_VS_STRENGTHENED_BASELINE_PRECOMMITMENT.md` | The planned agents-vs-strengthened-baseline phase was never run; it required a fresh fallback measurement | Plan only |
| E10 | V6 engines, registered | `paper/main.tex`, `docs/research/V2_RESULTS.md`, receipts in the handoff worktree `artifacts/research_runs/vs_autogluon_v2_run`, 1 h in `.local-worktrees/v2-harness/artifacts/research_runs/v2_budget_3600` | 30 held-out tables, 3 folds, 300 s, receipts with wall time, peak memory and kill records for G-final and V5.7.1; 1 h on 10 tables, fold 0 | These tables are spent (used in the V6 paper) |

| E11 | Original V5 repository with the AMLB run logs (found 2026-12-01) | `~/.codex/Vixana` (read-only): `benchmark_folds_run.log`, `benchmark_run_prev_sep11.log`, `benchmark_run.log`, cached OpenML split files | Fold-level provenance and timing for 140 of 190 folds; 16 folds scored by the driver's emergency estimator; 4 regression tasks on local K-fold (official splits not downloadable); 3 h time-outs and resumed sessions (`evidence/v5_logs.py`) | Not in this repository; logs do not cover credit-g, phishing, kc1, cmc final runs |

## What is missing

1. No run of V5-Agents and the V6 engines on the same tables, folds, machine, budget, memory caps and scorer.
2. No per-run wall time, peak memory, GPU memory, LLM call count or liveness for V5-Agents under a fixed budget.
3. No measurement of what the LLM agents add inside V5-Agents (the same pipeline with the agents switched off).
4. No failure accounting for V5-Agents under registered rules (failures counted, not removed).
5. The E1 call logs and the E2 per-fold logs are not in this repository, so their numbers can be quoted only as
   reported in E1 and in the tracker, not recomputed.

## Consequence

A new registered study is needed (step 3 of the brief): V5-Agents on the 30 spent v2 tables at 300 s, with an
agents-off arm of the same pipeline, compared with the existing G-final and V5.7.1 receipts, plus the 1 h subset.
E1, E2 and E4 to E6 enter the paper only as prior evidence, quoted with their limits.
