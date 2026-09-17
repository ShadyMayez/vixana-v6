---
name: vixana-sherlock-holmes
description: vixana sherlock holmes intelligence layer for building or improving vixana automl agents that reason about datasets before preprocessing, create data-understanding hypotheses, search for external ml knowledge safely, handle time-series data, detect plateaus, and generate prompts, registries, implementation plans, tests, and backend integration guidance for vixana.
---

# Vixana Sherlock Holmes

## Purpose

Use this skill to create, review, or implement Vixana's Sherlock Holmes intelligence layer: a pre-pipeline reasoning system that understands a dataset before preprocessing, feature engineering, model selection, training, or HPO.

The key principle is: **understand the data first, then choose the pipeline.**

## Workflow

1. Start with Sherlock reasoning before normal AutoML.
   - Inspect dataset clues: shape, target behavior, missingness, leakage risk, high-cardinality columns, text-like columns, datetime structure, imbalance, nonlinear signals, clustering hints, and possible interactions.
   - Infer whether the data is standard tabular ML, time-aware tabular ML, forecasting, anomaly detection, ranking, text-heavy, or unusual.

2. Decide whether external research is needed.
   - Search only with abstract dataset summaries, task descriptions, feature-type summaries, and problem constraints.
   - Never send raw rows, labels, IDs, private values, customer names, emails, or sensitive text to external search.
   - Use the two-phase search strategy from `references/search-and-privacy.md`.

3. Generate ranked hypotheses.
   - Sherlock hypotheses must be placed before generic AutoML choices.
   - Treat plateau as evidence that the current framing is wrong, not just as a reason to try more hyperparameters.
   - Use `references/output-schemas.md` for JSON contracts.

4. Handle time series separately.
   - Never use random train/test splits for detected time-dependent data.
   - Use chronological split, rolling-origin validation, blocked CV, lag features, rolling features, calendar features, and leakage-safe target encoding.
   - Follow `references/time-series-playbook.md`.

5. Produce implementation-ready output.
   - For prompts, read `references/implementation-prompts.md`.
   - For architecture and pipeline wiring, read `references/sherlock-workflow.md`.
   - For data processing and model knowledge, read `references/processing-registry.yaml`, `references/model-registry.yaml`, `references/time-series-registry.yaml`, and `references/plateau-strategies.yaml`.
   - For Antigravity/Cursor build instructions, read `references/antigravity-prompts.md`.

## Scaffold generation

When asked to add the Sherlock layer files into a Vixana repo, run:

```bash
python /path/to/vixana-sherlock-holmes/scripts/generate_scaffold.py /path/to/Vixana
```

The script writes prompt files, registries, and a starter `backend/skills/sherlock_holmes.yaml`. It does not overwrite existing files unless `--overwrite` is provided.

## Core rules

- Always run Sherlock before DataProfiler, FeatureEngineer, HypothesisOrchestrator, HPO, and TrainingEngine.
- Validate LLM output with JSON/Pydantic-style schemas before downstream use.
- Use local Ollama/Qwen3 only through the backend. Frontend must not call Ollama directly.
- If Ollama is offline, use deterministic fallback rules.
- If accuracy is stuck, trigger plateau escape instead of repeating similar trials.
- If data looks novel or target score remains low, trigger external research before wasting compute.
- Save successful deductions, search leads, and plateau escapes to memory for future warm-starts.

## Source note

This skill was created from the user's Vixana Sherlock Holmes draft and hardened into a valid skill package with separated references, schemas, registries, and generation utilities.
