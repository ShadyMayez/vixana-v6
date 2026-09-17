# Output Schemas

Use these JSON-compatible contracts for LLM and agent outputs.

## SherlockDeduction

```json
{
  "data_nature": "string",
  "task_type": "binary_classification | multiclass_classification | regression | forecasting | anomaly_detection | clustering | ranking | multilabel | unknown",
  "problem_framing": "string",
  "target_behavior": {
    "target_type": "string",
    "distribution_summary": "string",
    "risk_notes": ["string"]
  },
  "data_pathologies": ["string"],
  "hidden_signals": ["string"],
  "leakage_risks": ["string"],
  "missingness_interpretation": "string",
  "time_series_profile": {
    "is_time_series": false,
    "time_column": null,
    "frequency": "hourly | daily | weekly | monthly | quarterly | yearly | irregular | unknown",
    "trend_expected": false,
    "seasonality_expected": false,
    "regime_change_possible": false,
    "validation_required": "chronological | rolling | grouped_time | standard"
  },
  "preprocessing_hypotheses": [
    {"name": "string", "why": "string", "risk": "string", "confidence": 0.0}
  ],
  "feature_engineering_hypotheses": [
    {"name": "string", "why": "string", "risk": "string", "confidence": 0.0}
  ],
  "model_hypotheses": [
    {"model_family": "string", "why": "string", "risk": "string", "confidence": 0.0}
  ],
  "approaches_to_avoid": [
    {"approach": "string", "reason": "string"}
  ],
  "search_needed": false,
  "search_reason": "string",
  "search_queries": ["string"],
  "novelty_score": 0,
  "confidence": 0.0,
  "sherlock_summary": "string"
}
```

## SearchQueryPlan

```json
{
  "safe_task_description": "string",
  "phase1_queries": [
    {"query": "string", "source_hint": "general | paperswithcode | github | kaggle | huggingface | arxiv", "why": "string"}
  ],
  "phase2_queries": [
    {"query": "string", "source_hint": "general | paperswithcode | github | kaggle | huggingface | arxiv", "why": "string"}
  ],
  "privacy_check": {
    "contains_raw_data": false,
    "contains_sensitive_values": false,
    "safe_to_search": true
  }
}
```

## SearchSynthesis

```json
{
  "best_external_leads": [
    {
      "title": "string",
      "source": "huggingface | kaggle | github | arxiv | paperswithcode | web",
      "url": "string",
      "method": "string",
      "why_relevant": "string",
      "local_feasibility": "high | medium | low",
      "expected_value": "high | medium | low",
      "implementation_hint": "string",
      "risk": "string",
      "score": 0.0
    }
  ],
  "recommended_action": "use_builtin | try_external_model | adapt_notebook | read_paper_method | manual_review",
  "new_hypotheses": [
    {"name": "string", "processing": ["string"], "model": "string", "validation": "string", "reason": "string", "confidence": 0.0}
  ],
  "summary": "string"
}
```

## PlateauEscape

```json
{
  "plateau_level": "minor | major | emergency",
  "diagnosis": "string",
  "why_current_loop_is_stuck": ["string"],
  "next_escape_strategy": {
    "name": "string",
    "action_type": "rethink_features | switch_model_family | reframe_problem | external_search | check_leakage | check_target | time_series_reframe | unsupervised_discovery | metric_reframe | ensemble_diversity",
    "steps": ["string"],
    "expected_effect": "string",
    "risk": "string"
  },
  "forbidden_next_steps": ["string"],
  "new_hypotheses": [
    {"name": "string", "preprocessing": ["string"], "feature_engineering": ["string"], "model": "string", "validation": "string", "reason": "string"}
  ],
  "should_trigger_search": true,
  "search_focus": "string"
}
```
