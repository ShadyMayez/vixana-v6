# Competitive Accuracy Plan, Task #15 — Stage Architecture Restructure Precommitment

## Context & Finding
Vixana's existing pipeline is a sequential escalation ladder:
`Stage 2 (Trees) -> (if plateau) -> Stage 3 (Neural) -> (if plateau) -> Stage 4 (Code Search)`

In empirical benchmarks (AutoGluon, TabArena), state-of-the-art tabular pipelines do NOT discard neural models when they fail to beat tree models solo. Instead, diverse model families run in parallel, all contributing OOF prediction vectors to a post-hoc ensemble.

This restructure collapses the sequential escalation triggers:
1. Stage 3 models (`TabPFN`, `ft_transformer`, `residual_mlp`) become base learners in Stage 2's model zoo.
2. The plateau trigger for neural models is removed — neural models run, bag OOF predictions, and feed Layer-2 stacking / ensembling.
3. Stage 4 feature proposals feed the unified model zoo rather than requiring Stage 3 failure.
4. Stages 5, 6, 7 (Audit, Ceiling, Sealed Export) remain unchanged as governance authority.

## Closed Test List (Precommitment)

1. `test_stage2_model_zoo_includes_tabular_nn_and_tabpfn` (GATED):
   Assert that `Stage2ModelCouncil`'s default/required family queue includes `CustomTabularNN` and `TabPFN` when eligible.
2. `test_stage2_parallel_ensemble_includes_non_tree_model` (GATED):
   Run Stage 2 on a multi-family candidate pool (trees + neural) and verify that candidate collection produces OOF prediction vectors for both tree and neural models.
3. `test_stacking_ensemble_evaluates_diverse_model_pool` (GATED):
   Verify `_attempt_stacking` receives and evaluates candidates across both tree and neural family types.
4. **End-to-End Ensemble Diversity Verification** (UNGATED):
   Run pipeline on `credit-g` (P9 cohort) and report whether the finalist ensemble contains at least one non-tree base learner and measure ensemble delta over best single model vs dataset MDE (0.0450).

## Predicted Gate Outcome
GATED failing set unchanged (9 pre-existing failures), +3 new GATED tests passing. UNGATED execution reported separately with ensemble composition and delta.

## Stop Conditions & Licensing
- If stacking ensemble assigns 0 weight to every non-tree model, report as finding (neural diversity did not improve post-hoc ensemble on that dataset), do not iterate/force weights.
- If Stage 2 candidate execution crashes on non-tree integration, STOP and derive the boundary defect.
