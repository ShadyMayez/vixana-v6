# Vixana Resource and Timeout Policy

## 1. Executive Summary

During automated benchmarking and high-throughput evaluation, competing resource demands (local LLM reasoning versus heavy GPU-accelerated gradient boosting/deep learning) and unconstrained network timeouts cause severe pipeline stalls and out-of-memory (OOM) faults. This document defines the formal timeout hierarchy, VRAM resource arbitration state machine, and eviction protocol governing Vixana.

---

## 2. Timeout Hierarchy

Timeouts are managed centrally through `backend/llm/timeout_policy.py` (`TimeoutPolicy`) rather than disparate, hard-coded constants across agent code.

| Execution Mode | Target Timeout | Max Retries | Retry Backoff | Intended Context |
| :--- | :--- | :--- | :--- | :--- |
| **`BENCHMARK`** | 25.0s | 0 | None (fast-fail) | AMLB / OpenML automated benchmark runs |
| **`INTERACTIVE`** | 45.0s | 1 | 1.0s exponential | CLI interactive prompts and single-query REPL |
| **`RESEARCH`** | 75.0s | 1 | 1.0s exponential | Exploratory agent workflows, notebook runs |
| **`CRITICAL_REASONING`** | 120.0s | 1 | 2.0s exponential | Complex hypothesis generation, deep code synthesis |

### Environment Variable Overrides
The policy supports standard environment variable configuration:
- `VIXANA_TIMEOUT_BENCHMARK`: Overrides benchmark timeout in seconds (default: 25.0).
- `VIXANA_BENCHMARK_RETRIES`: Overrides benchmark max retries (default: 0).
- `VIXANA_OLLAMA_TIMEOUT`: Global upper ceiling across all local Ollama invocations.
- `VIXANA_OLLAMA_RETRIES`: Global retry limit across all local Ollama invocations.

---

## 3. VRAM Arbitration State Machine

GPU VRAM is treated as a single-occupancy, strictly arbitrated resource governed by `VRAMResourceLock` in `backend/brain/v5/model_router.py`.

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> LLM_REQUIRED: Agent Reasoning / Prompt Generation
    LLM_REQUIRED --> IDLE: Response extraction complete
    LLM_REQUIRED --> ML_TRAINING_REQUIRED: Transition to Model Training (requires VRAM eviction)
    ML_TRAINING_REQUIRED --> IDLE: Training complete (weights flushed)
    ML_TRAINING_REQUIRED --> CPU_FALLBACK: GPU memory allocation failure / OOM
    CPU_FALLBACK --> IDLE: Fallback training complete
```

### State Definitions
1. **`IDLE`**: No active hardware claim on GPU memory. Base memory reserved by OS.
2. **`LLM_REQUIRED`**: Active reasoning context. Local weights loaded into Ollama (e.g., `qwen3:4b` at ~3.1 GB including KV-cache).
3. **`ML_TRAINING_REQUIRED`**: Gradient boosting or tabular neural network training (e.g. CatBoost GPU, LightGBM CUDA, TabPFN). Requires complete eviction of LLM weights before allocation.
4. **`CPU_FALLBACK`**: Graceful degradation state entered when GPU allocation fails. Execution continues on host CPU cores.

---

## 4. Eviction Protocol and Latency Baselines

### Eviction Mechanism
Before any GPU-accelerated ML training begins:
1. `VRAMResourceLock.acquire(reason=...)` is entered.
2. The lock inspects current state; if transitioning from `LLM_REQUIRED`, it executes `POST /api/generate` with `keep_alive: 0` to Ollama.
3. Memory release is verified via `/api/ps` probe.
4. The transition is logged with millisecond-resolution telemetry (`transition_latency_ms`).

### Latency Baselines
- **Model Eviction Latency**: <= 1200 ms (typical ~350 ms on Linux NVMe/PCIe 4.0).
- **Model Reload Latency**: <= 4500 ms for 4B parameter models.
- **Probe Overhead**: < 5 ms non-blocking socket query.
