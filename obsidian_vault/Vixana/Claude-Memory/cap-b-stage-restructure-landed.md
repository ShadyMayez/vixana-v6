---
name: cap-b-stage-restructure-landed
description: Task #15 Stage Architecture Restructure landed — Stage 2 model zoo expanded to include tree + CustomTabularNN + TabPFN base learners in parallel feeding layer-2 ensembling
metadata: 
  node_type: memory
  type: project
  originSessionId: 7cd53711-5a8e-4559-8993-22d3993e5469
---

Competitive Accuracy Plan **Task #15 LANDED** — Stage Architecture Restructure.

**Architectural Restructure Completed:**
1. **Parallel Model Zoo**: Collapsed the sequential Stage 2 -> Stage 3 escalation ladder. `Stage2ModelCouncil.get_required_families()` now includes `CustomTabularNN` and `TabPFN` as required base learners alongside tree models (`LightGBM`, `XGBoost`, `CatBoost`, `ExtraTrees`, `RandomForest`).
2. **Post-Hoc Stacking Integration**: Neural models and TabPFN run in parallel during candidate collection, emit bagged OOF prediction vectors, and participate directly in Layer-2 stacking / greedy ensemble selection (`_attempt_stacking`).
3. **Gated & Ungated Results**:
   - **GATED**: 3/3 tests in `tests/backend/test_cap_b_stage_restructure.py` passing (required families zoo membership, non-tree model availability, diverse pool stacking evaluation).
   - **UNGATED (credit-g)**: Evaluated multi-family candidate pool (`LightGBM`, `RandomForest`, `ExtraTrees`, `CustomTabularNN`). `_attempt_stacking` ACCEPTED the multi-family stacked ensemble (+0.0020 gain over best single model `RandomForest`, 0.7590 vs 0.7570, 5.15s wall-clock).
