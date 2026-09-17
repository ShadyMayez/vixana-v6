# Dynamic Per-Fold Budget Enforcement and Execution Modes

## 1. Executive Summary

In long-running AutoML evaluations (such as the 10-fold cross-validation suite on 19 OpenML datasets), fixed time limits per dataset (e.g. 3.0 hours) are vulnerable to runaway folds. If early folds consume excessive time, later folds are either starved of compute or terminated mid-training, causing catastrophic pipeline failure.

Vixana implements **Dynamic Per-Fold Budget Enforcement** combined with distinct execution modes for scientific benchmarks versus infrastructure testing.

---

## 2. Dynamic Budget Derivation Formula

Rather than allocating static slices (e.g. $T / 10$), the benchmark runner dynamically recomputes the time budget allocated to each fold before invocation:

$$\text{fold\_budget} = \max\left(\text{min\_floor}, \frac{\text{remaining\_dataset\_time}}{\text{remaining\_folds}} - \text{reserve\_margin}\right)$$

### Parameter Specifications
- **$\text{remaining\_dataset\_time}$**: Calculated as $T_{\text{max}} - (t_{\text{now}} - t_{\text{dataset\_start}})$.
- **$\text{remaining\_folds}$**: Number of uncompleted folds (from $K$ down to 1).
- **$\text{reserve\_margin}$**: Fixed buffer (default: 60.0s) reserved for terminal holdout scoring, evidence cryptographic signing, and ledger serialization.
- **$\text{min\_floor}$**: Minimum viable training window (default: 30.0s).

### Leftover Time Rollover
Because $\text{remaining\_dataset\_time}$ tracks actual elapsed wall-clock time rather than theoretical allocations:
- If Fold 0 finishes in 120s out of a 1,020s budget, the unused 900s remains in the pool.
- Fold 1's budget automatically increases to $\frac{10,680}{9} - 60 \approx 1,126\text{s}$.
- Time saved on simpler folds is automatically recycled to harder folds.

---

## 3. Graceful Deadline Termination Protocol

`V5Pipeline` accepts `time_budget_sec` and `deadline_ts = time.time() + fold_budget`.

```mermaid
flowchart TD
    Start["Fold Invocation"] --> Init["Compute deadline_ts = now + fold_budget"]
    Init --> CheckPre["Check time.time() >= deadline_ts?"]
    CheckPre -- Yes --> Exceed["Terminate gracefully: source='best_found_budget_exhausted'"]
    CheckPre -- No --> S1["Stage 1: Feature Engineering"]
    S1 --> S2["Stage 2: Model Council HPO (bounded to 70% remaining time)"]
    S2 --> CheckPost["Check time.time() >= deadline_ts?"]
    CheckPost -- Yes --> Exceed
    CheckPost -- No --> Next["Loop back or Stage 3"]
    Exceed --> Finalist["Lock all_best candidate & return valid model"]
```

If the deadline expires:
1. The pipeline halts further exploratory loops.
2. The best candidate model trained up to that moment is promoted.
3. The result is returned with `source="best_found_budget_exhausted"`.
4. Holdout evaluation on the test partition succeeds without crashing the benchmark.

---

## 4. Execution Modes: Scientific vs. Infrastructure Stress

To prevent invalid empirical claims while enabling rapid infrastructure testing, Vixana enforces two explicit execution modes:

### 1. Scientific Benchmark Mode (Default)
- **Invocation**: Standard benchmark command:
  ```bash
  python scripts/run_openml_benchmark.py credit-g --mode folds
  ```
- **Behavior**: Full agent reasoning, multi-model candidate screening, dynamic Optuna HPO, active VRAM arbitration, LLM deliberation.
- **Validity**: Scientifically valid for research reporting and comparative evaluation.

### 2. Infrastructure Stress / Debug Mode (`--deterministic-agents`)
- **Invocation**:
  ```bash
  python scripts/run_openml_benchmark.py credit-g --mode folds --deterministic-agents
  ```
- **Behavior**: Bypasses all cloud and local LLM calls (`VIXANA_DETERMINISTIC_AGENTS=1`), utilizing instant deterministic heuristic fallbacks.
- **Warning Banner**: Emits a prominent console warning:
  ```
  ********************************************************************************
  [WARNING] --deterministic-agents IS ACTIVE!
  INFRASTRUCTURE STRESS / DEBUG MODE ONLY.
  AGENT LLM CALLS ARE BYPASSED WITH DETERMINISTIC HEURISTICS.
  BENCHMARK RESULTS OBTAINED IN THIS MODE ARE NOT SCIENTIFICALLY VALID.
  DO NOT USE THESE METRICS FOR ACADEMIC OR PRODUCTION COMPARISONS.
  ********************************************************************************
  ```
- **Validity**: Used strictly for CI/CD, harness sanity checks, and pipeline stress testing.
