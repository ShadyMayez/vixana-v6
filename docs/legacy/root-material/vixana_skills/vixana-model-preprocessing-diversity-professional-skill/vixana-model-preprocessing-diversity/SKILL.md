---
name: vixana-model-preprocessing-diversity
description: professional model, preprocessing, feature-engineering, ensemble, and plateau-escape diversity layer for vixana. use when vixana repeats the same models, preprocessing choices, or hypotheses; when accuracy plateaus; when an ensemble crashes with duplicate estimator names; when high-cardinality, imbalanced, small, wide, or large tabular datasets need specialized strategies; or when expanding vixana's hypothesis search space beyond basic automl defaults.
---

# Vixana Model and Preprocessing Diversity

Use this skill to stop Vixana from thinking narrowly. It expands the hypothesis space across model families, preprocessing families, feature engineering, validation choices, class imbalance handling, high-cardinality handling, ensemble diversity, and plateau escape.

## Core rule

Do not try more of the same. If the same family of model and preprocessing cannot move the score, change the representation, validation strategy, model family, metric, or problem framing.

## Workflow

1. Diagnose the dataset profile: rows, columns, target type, imbalance, high-cardinality columns, sparsity, outliers, missingness, size, and feature-to-row ratio.
2. Load `references/model-preprocessing-registry.md` for the available strategy universe.
3. Apply `references/smart-matching.md` to pair the right preprocessing with the right model family.
4. Apply `references/ensemble-deduplication.md` before creating Voting or Stacking ensembles.
5. Apply `references/plateau-playbook.md` when improvement stalls.
6. Use `references/built-in-yamls.md` and the YAML files in `references/builtin_skill_yamls/` to seed Vixana's SkillInjector.
7. Use `scripts/generate_scaffold.py` to generate the registries and skill YAMLs into a Vixana backend.

## Mandatory diversity constraints

- Generate hypotheses across at least four different model families before declaring a plateau: linear, tree ensemble, boosting, kernel/distance/neural.
- Do not scale tree-only pipelines unless another model in the same hypothesis requires it.
- Do not one-hot encode very high-cardinality categoricals by default.
- Do not use target encoding without leakage-safe cross-fold logic.
- Do not oversample before train/test split.
- Do not use random splitting for detected time series.
- Do not build ensembles with duplicate estimator names.
- Do not continue after 20 similar hypotheses without a plateau escape.

## Output expected from this skill

When asked to improve Vixana's modeling ability, return concrete model registries, preprocessing registries, matching rules, code patches, tests, or Antigravity prompts. Always include why each strategy is useful, when it is dangerous, and what validation rule protects it.
