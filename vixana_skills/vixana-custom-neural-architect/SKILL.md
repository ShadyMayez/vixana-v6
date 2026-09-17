---
name: vixana-custom-neural-architect
description: vixana custom neural architecture builder for cases where safe classical automl, preprocessing escapes, and feature engineering still plateau below target. use when vixana must design task-specific neural baselines after the stuck-sign escape has already tried safe classical fixes.
---

# Vixana Custom Neural Architect

## Mission

Design custom neural candidates only when:

- the run is trusted,
- classical representation escapes have already been tried,
- and the search is still stuck below target.

This skill must never hide leakage, broken targets, weak validation, or lazy preprocessing behind a neural model.

## Trigger contract

Run this skill when:

- `vixana-stuck-sign-escape` already fired
- the run remains plateaued after that escape
- the data is trusted enough to train
- high-cardinality, temporal, or representation-heavy data may benefit from a learned representation

Do not run if target guard, leakage guard, or validation guard is blocking the run.

## Runtime alignment

- Runtime metadata: `backend/skills/custom_neural_architect.yaml`
- Plateau registry: `backend/registries/plateau_strategies.yaml`
- Current executable fallback inside Vixana:
  - `MLPClassifier`
  - `MLPRegressor`

This keeps the skill aligned with the current backend while leaving room for richer neural search later.

## Required behavior

1. Verify trust before handoff.
2. Build a structured neural search space, not one fixed network.
3. Compare neural candidates against the best safe classical baseline.
4. Keep the classical baseline if the neural candidate does not beat it.
5. Export portable artifacts and inference code when neural candidates win.
