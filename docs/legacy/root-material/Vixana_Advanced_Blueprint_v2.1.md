# Vixana (Mcsana) — Advanced Technical Blueprint v2.1
**Project OneWorld · Confidential**
*Cross-platform Desktop AutoML System · Tabular Data Focus · Phase 1*
*Powered by Ruflo Agent Swarms + Local LLM Brain*

---

## 1. Executive Summary

Vixana is a **local-first, Ruflo-powered multi-agent AutoML desktop application** that autonomously builds, tunes, and delivers production-ready machine-learning models from raw CSV/tabular data. The user drops a dataset, sets a target metric (e.g., accuracy ≥ 90%), and Vixana's Ruflo agent swarm takes over — profiling data, engineering features, selecting models, tuning hyperparameters, and delivering a trained model with a reproducible notebook. Everything runs on the user's machine. No data leaves.

---

## 2. Hardware Profile

| Component | Spec | Implication for Vixana |
|---|---|---|
| CPU | Intel Core i5-11300H (4 cores / 8 threads, 3.1 GHz) | Main compute for sklearn, XGBoost, LightGBM |
| GPU | NVIDIA GTX 1650 / **4 GB GDDR6 VRAM** | Can run 7B model at Q4 (fits in ~3.9 GB VRAM) |
| RAM | **16 GB DDR4** | Comfortable for training + LLM simultaneously |
| Storage | 256–512 GB NVMe SSD | Fast checkpointing |
| OS | Windows / macOS / Linux | Electron + Python backend |

### GPU vs CPU LLM Mode
Vixana auto-detects hardware and selects the best path:

| Condition | LLM Mode | Model | Speed |
|---|---|---|---|
| GTX 1650 / 4 GB VRAM detected | **GPU (CUDA)** | Qwen3 4B Q4 or Phi-4-mini Q4 | ~30–50 tok/s |
| No CUDA / less than 4 GB VRAM | **CPU fallback** | Phi-4-mini Q4 (2.5 GB RAM) | ~8–12 tok/s |
| 8+ GB VRAM (future users) | **GPU full** | Llama 3.1 8B Q4 | ~60–90 tok/s |

**Recommended model for your hardware: `qwen3:4b-q4_k_m` via Ollama on GPU**
- Fits in ~3.9 GB VRAM at Q4 — leaves 100 MB headroom
- Supports tool/function calling (required for agent coordination)
- Stronger reasoning than Phi-4-mini, especially for ML hypothesis tasks
- Install: `ollama pull qwen3:4b`
- Fallback: `ollama pull phi4-mini`

---

## 3. Architecture Overview

```
┌────────────────────────────────────────────────────────────────┐
│                    VIXANA DESKTOP APP                          │
│              (Electron / Tauri · Cross-platform)               │
│                                                                │
│  ┌─────────────────────────────────────────────────────────┐  │
│  │                   RUFLO SWARM LAYER                     │  │
│  │   npx ruflo init  →  MCP Server  →  27 Hooks           │  │
│  │                                                         │  │
│  │  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐  │  │
│  │  │ Profiler │→│FeatureEng│→│ HypoGen  │→│ HPSearch │  │  │
│  │  └──────────┘ └──────────┘ └──────────┘ └──────────┘  │  │
│  │  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐  │  │
│  │  │ Trainer  │→│Evaluator │→│Ensembler │→│Reporter  │  │  │
│  │  └──────────┘ └──────────┘ └──────────┘ └──────────┘  │  │
│  │                                                         │  │
│  │  Ruflo Memory (AgentDB/HNSW) · SONA Learning           │  │
│  └─────────────────────────────────────────────────────────┘  │
│                           │                                    │
│  ┌────────────────────────▼───────────────────────────────┐   │
│  │              PYTHON ML BACKEND (FastAPI)                │   │
│  │   scikit-learn · XGBoost · LightGBM · Optuna · TPOT    │   │
│  │   Featuretools · AutoFeat · MLflow · SHAP               │   │
│  └────────────────────────────────────────────────────────┘   │
│                           │                                    │
│  ┌────────────────────────▼───────────────────────────────┐   │
│  │            LOCAL AI BRAIN (Ollama)                      │   │
│  │   qwen3:4b-q4_k_m  →  GPU (CUDA, GTX 1650)            │   │
│  │   phi4-mini:q4_k_m →  CPU fallback                     │   │
│  │   Routing via: ruflo-ruvllm plugin                      │   │
│  └────────────────────────────────────────────────────────┘   │
└────────────────────────────────────────────────────────────────┘
```

---

## 4. Why Ruflo for Vixana

Ruflo (53.3k GitHub stars, formerly Claude-Flow) is the leading agent orchestration platform for Claude. Here is why it is the exact right fit for Vixana:

| Ruflo Capability | How Vixana Uses It |
|---|---|
| **100+ Specialized Agents** | Map directly to Vixana pipeline stages (profiler, trainer, evaluator...) |
| **Swarm Coordination** | Agents collaborate on finding best pipeline without manual orchestration |
| **ruflo-ruvllm plugin** | Smart LLM routing: GPU when available, CPU fallback automatically |
| **ruflo-rag-memory** | Stores past ML runs; warm-starts future searches (meta-learning) |
| **AgentDB + HNSW memory** | 150x faster vector search; recalls best pipelines for similar datasets |
| **SONA Self-Learning** | Agents get better at picking models as more runs complete |
| **ruflo-intelligence** | Agents learn from successful pipeline patterns |
| **ruflo-goals + GOAP planner** | "Achieve 90% accuracy" becomes a structured agent goal with A* planning |
| **ruflo-workflows** | Each pipeline stage is a reusable workflow template |
| **ruflo-loop-workers** | Background HPO workers run on a timer without blocking the UI |
| **ruflo-observability** | Logs, traces, metrics for every training run |
| **ruflo-cost-tracker** | Tracks token usage if using cloud LLMs (optional) |

### Ruflo Installation for Vixana
```bash
# Full install (gives all 98 agents, MCP server, hooks, memory)
npx ruflo@latest init wizard

# Add key plugins for Vixana
/plugin install ruflo-core@ruflo
/plugin install ruflo-swarm@ruflo
/plugin install ruflo-ruvllm@ruflo        # local LLM routing
/plugin install ruflo-rag-memory@ruflo    # meta-learning memory
/plugin install ruflo-intelligence@ruflo  # self-learning from runs
/plugin install ruflo-goals@ruflo         # GOAP accuracy planner
/plugin install ruflo-workflows@ruflo     # pipeline stage templates
/plugin install ruflo-loop-workers@ruflo  # background HPO
/plugin install ruflo-observability@ruflo # training logs + traces
```

---

## 5. Vixana Agent Team (Ruflo Swarm)

Each agent is a Ruflo-registered agent with a defined role, tools, memory namespace, and LLM assignment. The swarm runs in **hierarchical mode**: a Queen agent (HypothesisOrchestrator) directs the worker agents.

| Agent | Ruflo Role | Primary Tools | Output |
|---|---|---|---|
| **DataProfiler** | Worker | ydata-profiling, pandas, dtype detector | Profile JSON (shape, dtypes, missing, task type, imbalance) |
| **FeatureEngineer** | Worker | Featuretools DFS, AutoFeat, sklearn transformers | Transformed dataset + feature importance scores |
| **HypothesisOrchestrator** | **Queen** | AgentDB memory lookup, GOAP planner, Qwen3 LLM | Ranked `(preprocessor, model, hpo_space)` candidate list |
| **HPOSearcher** | Worker | Optuna (Bayesian), TPOT (evolutionary), MLflow | Best hyperparams per candidate |
| **TrainingEngine** | Worker | XGBoost, LightGBM, sklearn, early stopping | Trained model artifact + val metrics |
| **EnsembleBuilder** | Worker | VotingClassifier, StackingClassifier | Final ensemble model |
| **QualityEvaluator** | Worker | SHAP, cross-validation, confusion matrix | Pass/Fail + diagnostic report |
| **ReportWriter** | Worker | nbformat, Jinja2, Qwen3 LLM (narration) | .ipynb + HTML report |
| **SkillInjector** | Worker | YAML skill store, SQLite registry | Skill recommendations to HypothesisOrchestrator |
| **MemoryRecorder** | Worker | ruflo-rag-memory, AgentDB | Saves run fingerprint → pipeline → metric to HNSW store |

### Swarm Configuration
```javascript
// ruflo swarm config for Vixana
{
  "topology": "hierarchical",         // Queen directs workers
  "queen": "HypothesisOrchestrator",
  "consensus": "accuracy_threshold",  // workers report back metrics
  "memory": {
    "backend": "agentdb",
    "namespace": "vixana-ml-runs",
    "index": "hnsw"
  },
  "llm_routing": {
    "provider": "ollama",
    "primary": "qwen3:4b-q4_k_m",    // GPU
    "fallback": "phi4-mini:q4_k_m",  // CPU
    "detect_hardware": true
  },
  "learning": {
    "sona": true,                     // self-learning enabled
    "reasoning_bank": true            // stores successful reasoning paths
  }
}
```

---

## 6. Module-by-Module Technical Spec

### 6.1 Data Ingestion & Profiling

```python
import pandas as pd
from ydata_profiling import ProfileReport

class DataProfiler:
    def run(self, filepath: str, target_col: str) -> dict:
        df = pd.read_csv(filepath)
        return {
            "n_rows": len(df),
            "n_cols": len(df.columns),
            "dtypes": df.dtypes.astype(str).to_dict(),
            "missing_pct": df.isnull().mean().to_dict(),
            "task_type": self._infer_task(df, target_col),
            "imbalance_ratio": self._imbalance(df, target_col),
            "high_cardinality_cols": self._high_card(df),
            "datetime_cols": self._datetime_cols(df),
            "size_mb": df.memory_usage(deep=True).sum() / 1e6,
        }
```

**Validation gates:**
- Missing > 80% column → drop + warn
- Dataset > 800 MB → chunked processing mode (16 GB RAM allows more headroom than 8 GB)
- Imbalance > 10:1 → auto-flag SMOTE skill
- Duplicate rows > 5% → auto-dedup offer

---

### 6.2 Feature Engineering

**Pipeline priority:**
1. `Featuretools` — deep feature synthesis (depth=2, max_features=300 with 16 GB RAM)
2. `AutoFeat` — non-linear combinations for linear model boost
3. `sklearn.preprocessing` — scaling, OHE, imputation
4. `TSFresh` — activated when datetime columns detected

**Automated encoding decisions:**
- High cardinality (> 20 unique) → Target Encoding
- Low cardinality (≤ 20 unique) → One-Hot Encoding
- Numeric skew > 1.5 → Log transform
- Datetime detected → extract day, month, year, weekday, is_weekend, hour

---

### 6.3 Hypothesis Generation (GOAP-Powered)

The HypothesisOrchestrator uses Ruflo's GOAP A* planner to decompose the accuracy goal into a state-space search:

```
Goal: accuracy >= 0.90
Current state: raw_data_loaded, no_preprocessing, no_model

Actions available:
  apply_standard_scaler    → precond: numeric_cols_exist
  apply_target_encoding    → precond: high_cardinality_cols > 0
  apply_featuretools_dfs   → precond: n_rows > 500
  train_xgboost            → precond: preprocessing_done
  train_lgbm               → precond: preprocessing_done
  train_random_forest      → precond: preprocessing_done
  build_ensemble           → precond: n_trained_models >= 2

A* plans shortest path to goal → ordered hypothesis list
```

**SONA learning**: after each run, GOAP trajectory stored in AgentDB. Future runs on similar datasets retrieve the best past path first (meta-learning via HNSW).

**Confidence temperature** per hypothesis:
- Warm-started from AgentDB memory similarity match
- Boosted by SkillInjector if matching YAML skill exists
- Decays after 3 consecutive failures (explore new path)

---

### 6.4 Hyperparameter Optimization

**Strategy cascade (auto-switching):**

```
Round 1: Optuna Bayesian (40 trials, 600s max)
  → if plateau < 1% over 10 trials:
Round 2: TPOT evolutionary (20 generations, 300s max)
  → if still below target:
Round 3: FeatureEngineer re-run with expanded strategy (DFS depth 3)
  → if budget exhausted:
Return best found + notify user
```

**Optuna config (16 GB RAM safe):**
```python
study = optuna.create_study(
    direction="maximize",
    sampler=optuna.samplers.TPESampler(seed=42),
    pruner=optuna.pruners.MedianPruner(n_warmup_steps=5)
)
study.optimize(objective, n_trials=40, timeout=600, n_jobs=1)
# n_jobs=1: single-core safe; can increase to 2 with 16 GB RAM
```

---

### 6.5 Training Engine & Early Stopping

```python
from copy import deepcopy

class TrainingEngine:
    def fit_with_monitoring(self, model, X_train, y_train, X_val, y_val,
                             target_metric=0.90, patience=10):
        best_score, no_improve, best_model = 0, 0, None
        history = []

        for epoch in range(1000):
            model.fit(X_train, y_train)
            score = model.score(X_val, y_val)
            history.append({"epoch": epoch, "val_score": score})

            if score > best_score:
                best_score = score
                best_model = deepcopy(model)
                no_improve = 0
            else:
                no_improve += 1

            # Log to MLflow + Ruflo observability
            mlflow.log_metric("val_score", score, step=epoch)

            if score >= target_metric:
                return best_model, history, "TARGET_MET"
            if no_improve >= patience:
                return best_model, history, "EARLY_STOPPED"

        return best_model, history, "BUDGET_EXHAUSTED"
```

---

### 6.6 Ensemble Construction

```python
from sklearn.ensemble import VotingClassifier, StackingClassifier
from sklearn.linear_model import LogisticRegression

# Option A: Soft voting (fast)
ensemble = VotingClassifier(estimators=top_models, voting='soft')

# Option B: Stacking (better accuracy, recommended with 16 GB RAM)
ensemble = StackingClassifier(
    estimators=base_models,
    final_estimator=LogisticRegression(max_iter=500),
    cv=5, n_jobs=2  # parallel with 16 GB
)
```

Ensemble only built if it improves validation metric by ≥ 0.5%.

---

### 6.7 Skill Injection System

Skills are expert knowledge capsules the SkillInjector agent loads at runtime:

```yaml
# vixana/skills/xgboost_imbalanced.yaml
name: xgboost_imbalanced_classification
trigger_conditions:
  imbalance_ratio: ">5"
  task_type: classification
confidence_boost: 0.08
preprocessing:
  - SMOTE
  - StratifiedKFold
model: XGBoostClassifier
hyperparams:
  scale_pos_weight: auto
  eval_metric: auc
notes: "Use when positive class < 17% of data"
```

**Built-in skills (Phase 1):**
- `imbalanced_classification` — SMOTE + scale_pos_weight
- `high_cardinality_categoricals` — Target encoding + hash encoding
- `small_dataset` — Ridge + strong regularization + LOOCV
- `many_features` — PCA + SelectKBest pre-filter
- `linear_target` — LinearRegression baseline first
- `datetime_heavy` — TSFresh full extraction mode
- `large_dataset_16gb` — chunked processing + LightGBM (lower memory than XGBoost)

---

### 6.8 Result Storage & Reproducibility

```
outputs/
  run_2026_05_20_143022/
    model.joblib              ← trained model (or ensemble)
    pipeline_config.json      ← full reproducibility spec
    feature_names.json
    validation_metrics.json
    training_curve.png
    shap_summary.png          ← feature importance explainability
    report.ipynb              ← auto-generated Jupyter notebook
    report.html               ← rendered for non-technical users
    mlflow_run_id.txt
    ruflo_memory_key.txt      ← key to retrieve this run from AgentDB
```

---

## 7. Desktop App Interface (FloatCode-Style)

### Tech Stack
| Layer | Technology |
|---|---|
| Desktop shell | Electron (cross-platform: Win / macOS / Linux) |
| Frontend | React + TailwindCSS |
| Backend API | FastAPI + uvicorn (localhost:8765) |
| Agent layer | Ruflo (MCP server, swarm) |
| IPC | Electron ↔ FastAPI via HTTP |

### Key Screens

**Screen 1 — Data Drop**
```
┌──────────────────────────────────────┐
│  📂 Drop your CSV here               │
│  ┌──────────────────────────────┐   │
│  │   Browse or drag & drop      │   │
│  └──────────────────────────────┘   │
│  Target Column:  [auto-detect ▼]    │
│  Goal:           Accuracy ≥ [90]%   │
│  Max Time:       [30] minutes        │
│  Mode:           ● GPU  ○ CPU Only  │
│  [▶ Start Vixana]                   │
└──────────────────────────────────────┘
```

**Screen 2 — Pipeline Flow (FloatCode-style)**
```
[Profile] ──▶ [Features] ──▶ [Hypothesis] ──▶ [HPO] ──▶ [Train] ──▶ [Evaluate] ──▶ [Report]
   ✅              🔄              ⏳             ⏳        ⏳          ⏳            ⏳

Accuracy so far: 84.2%   Best model: XGBoost   Time elapsed: 4m 12s
[Ruflo Swarm: 6 agents active · Memory: 12 past runs retrieved]
```

**Screen 3 — Agent Chat Sidebar**
```
🤖 DataProfiler:  Found class imbalance 8:1. Activating SMOTE skill.
🤖 HypoOrch:      Warm-start from 3 similar past runs. XGBoost historically best.
🤖 HPOSearcher:   Trial 24/40. Current best: 87.4%. Trying higher learning rate.
👤 You:           Why not neural networks?
🤖 HypoOrch:      Only 1,800 rows. Neural nets overfit below ~10k. XGBoost + ensemble safer.
🤖 TrainingEngine: Early stop at epoch 47. Val accuracy: 89.1%. Trying ensemble now.
```

**Screen 4 — Results**
- Accuracy badge (large, color-coded: green = target met)
- Confusion matrix heatmap
- SHAP feature importance bar chart
- Download: model (.joblib), notebook (.ipynb), report (.html)
- "Re-run with new target" button

---

## 8. Full Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| Desktop shell | Electron | Cross-platform wrapper |
| Frontend | React + TailwindCSS | Pipeline UI + chat |
| Backend API | FastAPI + uvicorn | Python ML engine |
| Agent orchestration | **Ruflo** (npx ruflo init) | Swarm of specialized agents |
| LLM routing | **ruflo-ruvllm** | GPU/CPU auto-select |
| Local AI brain | Ollama + Qwen3 4B Q4 (GPU) | Hypothesis, chat, narration |
| ML core | scikit-learn, XGBoost, LightGBM | Model training |
| Feature engineering | Featuretools, AutoFeat, TSFresh | Deep feature synthesis |
| HPO | Optuna + TPOT | Hyperparameter search |
| Experiment tracking | MLflow (local) | Reproducibility |
| Agent memory | **ruflo-rag-memory + AgentDB** | Meta-learning, warm-start |
| Self-learning | **ruflo-intelligence + SONA** | Gets smarter over time |
| Goal planning | **ruflo-goals (GOAP A*)** | Accuracy goal → agent plan |
| Background workers | **ruflo-loop-workers** | HPO runs without blocking UI |
| Observability | **ruflo-observability** | Logs, traces, metrics |
| Report generation | Jupyter nbformat + Jinja2 | Auto notebooks |
| Skill store | YAML + SQLite | Expert knowledge injection |

---

## 9. RAM & GPU Memory Guidelines (16 GB RAM / GTX 1650 4 GB VRAM)

| Resource | Budget | Notes |
|---|---|---|
| Qwen3 4B Q4 on GPU | ~3.9 GB VRAM | Leaves ~100 MB — tight but workable |
| Training data in RAM | Up to 1.5 GB | For a 500 MB CSV after feature engineering |
| sklearn/XGBoost model | 200–500 MB RAM | Depends on n_estimators |
| Featuretools DFS | max 600 MB RAM | depth=2, max_features=300 |
| MLflow + Ruflo overhead | ~300 MB RAM | Keep MLflow UI off during training |
| Optuna study | ~100 MB RAM | |
| **Total peak** | ~14 GB RAM | Safe within 16 GB |

**GPU note:** If VRAM pressure causes issues during LLM inference mid-training, `ruflo-ruvllm` automatically offloads LLM to CPU for that request only. Training continues on CPU uninterrupted.

---

## 10. Development Phases

### Phase 1 — CLI Pipeline (Now)
- [ ] DataProfiler module (pandas + ydata-profiling)
- [ ] FeatureEngineer (sklearn + Featuretools basics)
- [ ] Rule-based HypothesisGenerator (no LLM yet)
- [ ] HPO with Optuna (Bayesian)
- [ ] TrainingEngine + early stopping
- [ ] MLflow logging
- [ ] CLI interface (`vixana run --data data.csv --target label --goal 0.90`)
- [ ] Basic HTML report export

### Phase 2 — Ruflo Swarm + Local Brain
- [ ] `npx ruflo init` integration
- [ ] All 10 agents registered in Ruflo swarm
- [ ] Ollama + Qwen3 4B via ruflo-ruvllm (GPU/CPU routing)
- [ ] AgentDB memory (meta-learning warm-start)
- [ ] SONA self-learning activation
- [ ] GOAP goal planner for accuracy targeting
- [ ] Skill registry (7 built-in skills)
- [ ] Ensemble builder

### Phase 3 — Desktop App
- [ ] Electron shell
- [ ] React pipeline flow UI (FloatCode-style nodes)
- [ ] Agent chat sidebar (Ruflo swarm events → UI)
- [ ] Results dashboard (confusion matrix, SHAP)
- [ ] Package for Windows / macOS / Linux

### Phase 4 — Extensibility
- [ ] Computer vision module (AutoKeras + CNN)
- [ ] NLP module (BERT embeddings + transformer pipeline)
- [ ] Skill marketplace (user-contributed YAML skills)
- [ ] Ruflo federation — multi-machine training collaboration

---

*Blueprint v2.1 — Vixana / Mcsana Project OneWorld*
*Ruflo-powered · GPU + CPU adaptive · 16 GB RAM optimized*
