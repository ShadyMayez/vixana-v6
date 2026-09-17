# Vixana Benchmark Weakness Audit & Verification Report

Date: 2026-09-09
Auditor: Lead ML Systems Engineer (Vixana Maintainer)
Repository: https://github.com/ShadyMayez/Vixana

---

## 1. Executive Summary & Verification Matrix

| Weakness | External Claim | Current Code Evidence | Status | Planned Architectural Fix |
|---|---|---|---|---|
| **WP1** | OpenRouter 429 Cascade | `backend/llm/openrouter_client.py:86-128,253`<br>`backend/llm/model_router.py:179-191` | **CONFIRMED** | Provider-level 429 session circuit breaker; fast-fail to local without cascading through remaining cloud models. |
| **WP2** | Ollama Timeout & VRAM Thrashing | `backend/brain/v4/ollama_brain.py:41-42,390-453`<br>`backend/llm/shared_ollama.py:39`<br>`backend/brain/v5/model_router.py:20-92` | **CONFIRMED** | Centralized `TimeoutPolicy` with role-aware deadlines (short timeout, 0 retries for benchmarks); observable VRAM resource state transitions. |
| **WP3** | Regression Prediction Explosion | `backend/brain/v5/data_transforms.py:557,621,665`<br>`backend/brain/v5/v5_pipeline.py:2296,2310` | **CONFIRMED** | Centralized `safe_divide` with scale-aware epsilon; finite validation check; configurable training-derived prediction envelope guard. |
| **WP4** | Small-Sample Overfitting & Variance | `backend/brain/v5/ensemble_selector.py:263-289` | **CONFIRMED** | Variance-aware candidate selection score (`mean - lambda * std`); small-N complexity regularization. |
| **WP5** | Per-Fold Budget Enforcement | `scripts/run_openml_benchmark.py:320-324`<br>`backend/brain/v5/v5_pipeline.py:358-373` | **CONFIRMED** | Dynamic per-fold deadline allocation (`remaining_time / remaining_folds - reserve`); fold deadline propagation into pipeline. |

---

## 2. Detailed Technical Reconnaissance & Evidence

### WP1: OpenRouter 429 Cascading
- **Claim:** When `OPENROUTER_API_KEY` is present, receiving HTTP 429 causes the router to sequentially probe multiple fallback free models.
- **Current Code Inspection:**
  In `backend/llm/openrouter_client.py`:
  `for model in models:` loop tries every candidate model.
  HTTP 429 raises `OpenRouterRetryableError` (`openrouter_client.py:254`). This triggers the retry loop, attempting all candidate models (`DEFAULT_OPENROUTER_REASONING_POOL` / `DEFAULT_OPENROUTER_SCHEMA_POOL`) across multiple keys.
- **Observed Behavior:** Runtime logs show 6 consecutive 429 errors per agent invocation, burning network time before falling back.
- **Verdict:** **CONFIRMED**.

### WP2: Ollama Timeout & VRAM Thrashing
- **Claim:** Hardcoded timeouts and retries cause 5-minute freezes per failed agent call; eviction of Ollama before ML training causes reload latency.
- **Current Code Inspection:**
  - `backend/brain/v4/ollama_brain.py:41` defines `DEFAULT_TIMEOUT = 75.0` with `MAX_RETRIES = 1`. Each timeout takes 75s × 2 attempts = 150s. If both target and fallback model timeout, total delay is 300s (5 minutes).
  - `backend/llm/shared_ollama.py:39` defines a separate hardcoded `DEFAULT_TIMEOUT = 120.0`.
  - `backend/brain/v5/model_router.py:20` (`VRAMResourceLock`) unloads models with `keep_alive: 0` before ML training; subsequent agents trigger synchronous `[KeepWarm]` reloads.
- **Verdict:** **CONFIRMED**.

### WP3: Regression Prediction Explosion
- **Claim:** Unprotected ratio interactions and extreme feature extrapolations cause catastrophic predictions on regression.
- **Current Code Inspection:**
  - `backend/brain/v5/data_transforms.py:557,621`:
    `self.df[f"{c1}_div_{c2}"] = s1.values / (s2.values + 1e-6)`
    `eps = 1e-6` is hardcoded regardless of feature scale or sign. If `s2.values` is negative or near zero, denominators near zero produce extreme values ($10^9+$).
  - `backend/brain/v5/v5_pipeline.py:2310`: `preds = pipeline.predict(X_holdout)` has no checks for non-finite values (Inf/NaN) and no configurable domain guardrail.
- **Verdict:** **CONFIRMED**.

### WP4: Small-Sample Overfitting
- **Claim:** Model and ensemble selection uses raw mean score without penalizing variance across validation folds.
- **Current Code Inspection:**
  - `backend/brain/v5/ensemble_selector.py:263-267`:
    `sorted_candidates = sorted(candidates, key=lambda c: c.get("val_score", 0.0), reverse=greater_is_better)`
    Candidate ranking and selection uses only `val_score` (the mean). The candidate's standard deviation (`val_std`) is completely ignored.
- **Verdict:** **CONFIRMED**.

### WP5: Per-Fold Budget Enforcement
- **Claim:** Benchmark runner timeout check is only between folds; individual folds have no deadline or budget awareness.
- **Current Code Inspection:**
  - `scripts/run_openml_benchmark.py:320-324`:
    `elapsed = time.time() - dataset_start_time; if elapsed >= MAX_DATASET_TIME_SEC: break`
    Checked strictly at the start of the fold loop.
  - `V5Pipeline` takes no `fold_deadline` or `fold_budget_seconds` in its configuration.
- **Verdict:** **CONFIRMED**.
