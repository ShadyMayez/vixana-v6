---
name: vixana-tabular-timeseries
description: local-first vixana intelligence for tabular data with time, timestamps, panel ids, sequential leakage risk, forecasting, time-aware classification or regression, lag and rolling features, resampling, temporal imputation, drift, anomaly detection, feature engineering, model selection, validation, and antigravity backend scaffolding. use when building or improving vixana agents that must handle tabular time-series data professionally before training.
---

# Vixana Tabular Time-Series Intelligence

## Purpose

Use this skill when Vixana must work with tabular datasets that contain time, sequence, panel IDs, event order, drift, delayed labels, or forecasting targets. The skill teaches Vixana to treat time as structure, not just another column.

This skill is designed to work alongside the Sherlock Holmes layer. Sherlock decides whether time matters; this skill provides the concrete tabular-time-series playbook, registries, prompts, and implementation scaffolds.

## Operating Rule

Always run this workflow before standard preprocessing or model selection whenever a dataset has any timestamp, date-like column, time index, panel ID plus time, sequential event order, lagged target, rolling target, or possible lookahead leakage.

## Workflow

1. **Detect temporal structure**
   - Identify time columns, index time, panel IDs, granularity, gaps, duplicate timestamps, irregular sampling, timezone issues, and whether the target is future-facing.
   - If rows are ordered events without timestamps, treat order as a weak temporal clue and ask Vixana to confirm.

2. **Classify the task**
   - Use `references/time-series-playbook.md` to distinguish forecasting, time-aware regression, time-aware classification, panel forecasting, survival-like delayed labels, anomaly detection, and sequence summarization.

3. **Apply leakage guardrails**
   - Load `references/leakage-validation-guardrails.md` whenever validation, lag features, rolling features, target encoding, resampling, or panel splits are involved.
   - Never use random split for detected temporal dependency.
   - Never compute future-derived features before splitting.

4. **Generate temporal features**
   - Use `registries/time_series_feature_registry.yaml` for lag, rolling, expanding, exponentially weighted, calendar, cyclical, event, holiday, Fourier, differencing, decomposition, trend, panel aggregate, and recency features.
   - Use `registries/processing_registry.yaml` for broad tabular preprocessing beyond time series.

5. **Choose validation**
   - Forecasting: chronological holdout, expanding window, rolling-origin, blocked CV, or backtesting.
   - Panel data: group-aware chronological split by entity.
   - Financial/label-overlap tasks: purged and embargoed validation.
   - Time-aware classification/regression: split by time, then evaluate classification/regression metrics.

6. **Choose model families**
   - Use `registries/model_registry.yaml` to rank naive baselines, classical statistical models, tree/boosting with lag features, linear models, generalized additive models, deep sequence models, global forecasting models, anomaly models, and foundation/pretrained models.

7. **Search when needed**
   - Use `references/external-research-plan.md` for local-safe search. Search only abstract task descriptions, not raw rows or sensitive values.
   - Search when data is unusual, accuracy plateaus, strong seasonality is unexplained, intermittent demand appears, panel hierarchy exists, or a pretrained model may avoid reinventing the wheel.

8. **Return structured outputs**
   - Use `references/output-schemas.md` for JSON-compatible outputs from Vixana agents.
   - Include selected validation strategy, leakage risks, feature plan, model plan, and safe search plan.

## Antigravity Integration

When the user asks to implement this in Vixana, load `references/antigravity-prompt.md` and provide it as the implementation prompt. That prompt also contains an embedded Vixana runtime prompt telling Vixana how to use this skill.

## Scaffolding

To generate backend-ready prompt and registry files into a Vixana project, run:

```bash
python scripts/generate_scaffold.py --project-root /path/to/Vixana
```

The script copies prompts into `backend/prompts/`, registries into `backend/registries/`, and a runtime skill YAML into `backend/skills/`.

## Quality Gates

Before considering an implementation complete, verify:

- time-aware validation is used whenever time matters;
- lag and rolling features use only past values;
- future covariates are explicitly marked as known-in-advance;
- target encoding and scaling are fitted only on training folds;
- panel splits do not leak entity future information;
- reports explain temporal assumptions and risks;
- fallback behavior works without optional forecasting libraries.
