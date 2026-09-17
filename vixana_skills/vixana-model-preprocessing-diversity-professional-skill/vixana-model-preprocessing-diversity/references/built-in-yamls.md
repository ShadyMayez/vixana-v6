# Built-in YAML skills

Copy the YAML files in `references/builtin_skill_yamls/` into `backend/skills/` to seed Vixana's SkillInjector.

## Included seeds

- `imbalanced_classification.yaml`
- `high_cardinality_categoricals.yaml`
- `small_dataset.yaml`
- `many_features.yaml`
- `large_dataset_16gb.yaml`

## Upgrade guidance

Treat these as starting rules, not final truth. Each matched YAML should boost hypotheses, but should not override leakage checks, time-series validation, or Sherlock warnings.
