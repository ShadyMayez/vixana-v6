---
name: vixana-stuck-sign-escape
description: vixana plateau escape and stuck-model reasoning for automl runs. use when validation score stalls below target, repeated early stopping happens, or vixana must stop lazy model swapping and force deeper preprocessing, feature engineering, data-quality repair, validation repair, external research, and hypothesis reframing.
---

# Vixana Stuck Sign Escape

## Mission

Treat a plateau as evidence, not failure. When Vixana gets stuck below target, stop repeating similar models and force a structured escape:

1. repair trust and validation,
2. change representation,
3. expand preprocessing and feature engineering,
4. search external knowledge safely,
5. only then consider a more radical handoff.

## Trigger contract

Run this skill when any of these are true:

- best score stays below the configured target, default `0.90`
- score improvement over the last 3 completed rounds is below `0.005`
- repeated early stopping or pruned trials happen without a new best score
- the last hypotheses mostly changed only the model, not the preprocessing or feature plan
- Sherlock, target guard, leakage guard, validation guard, or SHAP trust checks mark the run as risky
- time-series or grouped data is still being judged with a weak split

## Mandatory behavior

1. Announce the stuck sign clearly:
   `Vixana is stuck. Changing only the model is no longer allowed.`
2. Freeze lazy repetition and record a `stuck_sign_event`.
3. Diagnose target, leakage, validation, preprocessing, feature engineering, model-family, time-series, or metric issues.
4. Prefer data and representation changes before another model-family swap.
5. Trigger privacy-safe search if the plateau repeats below target.
6. If the run is still plateaued after this skill has already fired and the data is trusted, hand off to `vixana-custom-neural-architect`.

## Escape ladder

1. Trust repair
2. Validation repair
3. Preprocessing expansion
4. Feature engineering expansion
5. Objective / metric repair
6. External research
7. Model-family escape
8. Custom neural handoff
9. Human action

## Alignment with runtime Vixana

- Runtime metadata: `backend/skills/stuck_sign_escape.yaml`
- Plateau registry: `backend/registries/plateau_strategies.yaml`
- Trigger order:
  1. `stuck_sign_escape`
  2. `custom_neural_architect` only if still stuck after the first skill
