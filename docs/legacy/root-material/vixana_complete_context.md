# VIXANA — Complete Project Context
# Project: OneWorld / Mcsana Initiative
# Hand this entire file to DeepSeek as your opening message.
# Everything DeepSeek needs to understand, continue, and improve Vixana is here.

---

## 1. WHAT VIXANA IS

Vixana is a **local-first, multi-agent AutoML desktop application** that autonomously
builds production-ready machine learning models from raw CSV/tabular data.
The user drops a CSV file, sets a target accuracy (e.g. 90%), and Vixana's agent
swarm does everything: understands the data, generates pipeline hypotheses, ranks them
in a tournament, trains the best ones, and exports a model with a full report.

Everything runs on the user's machine. No data leaves. No cloud required.

**Project name:** Vixana (also called Mcsana in some documents)
**Part of:** Project OneWorld
**Repo path:** /home/shady/Vixana
**Backend language:** Python 3.11+ (FastAPI)
**Frontend:** Electron + React (FloatCode-style pipeline UI — not being touched now)
**Agent orchestration:** Ruflo (github.com/ruvnet/ruflo)
**Local AI brain:** Ollama + Qwen3 4B Q4 (GPU, GTX 1650 4GB VRAM) with Phi-4-mini fallback (CPU)

---

## 2. HARDWARE TARGET

- CPU: Intel i5-11300H (4 cores / 8 threads)
- GPU: NVIDIA GTX 1650 / 4 GB GDDR6 VRAM
- RAM: 16 GB DDR4
- OS: Cross-platform (Windows / macOS / Linux)
- LLM: Qwen3 4B Q4 on GPU (~3.9 GB VRAM), Phi-4-mini Q4 on CPU fallback
- LLM routing: ruflo-ruvllm plugin (auto-detects GPU/CPU)

---

## 3. ARCHITECTURE — THE BIG PICTURE

Vixana is inspired by Google's Co-Scientist paper (Gottweis et al., Nature 2026).
The core principle: **training is the LAST step**. Before any model is fit to data,
a full scientific reasoning loop runs:

```
LOOP:
  [SherlockAgent]           ← Layer 0: observe data deeply, form hypotheses about its NATURE
  [PhysicsMathAgent]        ← Layer 0b: detect physics/math structure, build domain features
  [VixanaSearchEngine]      ← Layer 1: search HuggingFace/ArXiv/Kaggle/GitHub if novel data
  [PipelineGenerationAgent] ← Layer 2: propose diverse candidate ML pipelines
  [ReflectionAgent]         ← Layer 3: critically review each pipeline
  [TournamentAgent]         ← Layer 4: Elo-based pairwise ranking tournament
  [DiversityAgent]          ← Layer 4b: ensure pipeline diversity, prevent CatBoost monopoly
  [RefinementAgent]         ← Layer 5: evolve top-ranked pipelines
  [TrainingEngine]          ← Layer 6: LAST — train best pipeline only
  [ResultGate / Supervisor] ← Decide: target met → DONE, or loop back with clue feedback
```

**When looping back:** the loop-back carries:
1. Failure mode classification (EMERGENCY / MAJOR / MINOR plateau)
2. Clue ledger delta (what changed and by how much)
3. Sherlock's REVISED deductions about the data

Not a blind retry. Genuine learning from failure.

---

## 4. ALL AGENTS — COMPLETE LIST

| Agent | Role | Key Output |
|---|---|---|
| SherlockAgent | Deep data observation before touching anything | 35+ clues + LLM deductions + novelty score |
| PhysicsMathAgent | Detect physics/math structure, build domain features | Physics-derived features (BMI, KE, Re, etc.) |
| VixanaSearchEngine | External search if novelty > 6 or accuracy < 65% | Pre-trained models, papers, Kaggle notebooks |
| PipelineGenerationAgent | Propose 15 diverse candidate pipelines | Ranked (preprocessor, model, hpo_space) list |
| ReflectionAgent | Peer-review each pipeline (4 review types) | Score + error analysis + qualitative feedback |
| TournamentAgent | Elo pairwise tournament with scientific debate | Ranked leaderboard |
| DiversityAgent | Prevent any single family monopolising budget | Cluster map + underexplored region alerts |
| RefinementAgent | Evolve top-3 pipelines via HPO + cross-pollination | Improved pipeline variants |
| TrainingEngine | Fit best pipeline, early stopping, MLflow logging | Trained model + val metrics |
| EnsembleBuilder | Combine top-N models if score within 2% | VotingClassifier or StackingClassifier |
| QualityEvaluator | SHAP, confusion matrix, cross-validation | Pass/Fail + diagnostic report |
| ReportWriter | Generate .ipynb + HTML report | Jupyter notebook + HTML |
| SkillInjector | Load YAML skill files, match to dataset profile | Skill recommendations |
| MemoryRecorder | Save run to AgentDB (HNSW) for warm-start | Run fingerprint → pipeline → metric |
| PlateauAwareness | Detect accuracy stagnation, classify level | EMERGENCY/MAJOR/MINOR + escape strategy |
| MetaReviewAgent | Synthesise all feedback into structured JSON | meta_feedback_structured.json |
| SupervisorAgent | Orchestrate all agents, manage compute budget | Done or loop-back payload |
| NeuralArchitectAgent | Build custom NNs when boosting plateaus | Trained PyTorch model |

---

## 5. CURRENT BACKEND STATUS (What Codex/Cursor Already Built)

These files EXIST in /home/shady/Vixana:

```
backend/
  hypotheses/
    hypothesis_schema.py
    hypothesis_store.py
    hypothesis_tournament.py
    hypothesis_similarity.py
    hypothesis_evolution.py
  orchestration/
    vixana_supervisor.py
  agents/
    ml_reflection_agent.py
    ml_ranking_tournament_agent.py
    ml_proximity_agent.py
    ml_evolution_agent.py
    ml_meta_review_agent.py
    sherlock_agent.py          (existing)
    feature_engineer.py        (existing)
    hpo_searcher.py            (existing)
    training_engine.py         (existing)
    quality_evaluator.py       (existing)
    model_availability_guard.py (existing)
    plateau_awareness.py       (existing)
    target_not_met_controller.py (existing)
  main.py                      (FastAPI, multi-cycle loop)
```

**Run artifacts produced:**
- supervisor_trace.json
- hypotheses_v2.json
- reflection_reviews.json
- fast_tournament.json
- deep_tournament.json
- meta_review.json
- scientific_cycle_summaries.json

**API endpoints:**
- POST /run
- POST /improve
- GET /status/{run_id}
- GET /results/{run_id}

---

## 6. KNOWN BUGS AND FIXES NEEDED

### Bug 1 — Status endpoint lies (CRITICAL)
`stage` stays at "hypothesis" even while real HPO/training runs.
**Fix:** Create `LiveRunState` shared object, pass to every agent, read from it in /status.

```python
# backend/orchestration/run_state.py
@dataclass
class LiveRunState:
    stage: str = "initializing"
    scientific_cycle: int = 1
    current_family: str = ""
    current_trial: int = 0
    best_score: float = 0.0
    evaluated_finalists: int = 0
    agent_messages: list = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def update(self, **kwargs): ...
    def to_dict(self) -> dict: ...
```

### Bug 2 — CatBoost monopolises budget (CRITICAL)
No per-family trial cap. Optuna runs CatBoost forever until global timeout.
**Fix:** `FamilyBudgetPolicy` with adaptive caps:

```python
# Adaptive: start at 40 trials / 600s, extend if still improving >0.5%/trial,
# cut to 15 trials if first 10 show <0.2% improvement
@dataclass
class FamilyBudgetPolicy:
    max_trials_per_family: int = 40
    max_seconds_per_family: float = 600.0
    plateau_trials: int = 12
    plateau_delta: float = 0.002
    max_families_per_cycle: int = 6
```

### Bug 3 — HPO search spaces missing log=True (CRITICAL)
`learning_rate` sampled uniformly → looks random → wastes trials.
**Fix:** ALL log-scale params need `log=True` in Optuna:

```python
# WRONG:
lr = trial.suggest_float("learning_rate", 1e-4, 1.0)
# CORRECT:
lr = trial.suggest_float("learning_rate", 1e-3, 0.3, log=True)

# Full corrected spaces for CatBoost:
"learning_rate":   ("float_log", 1e-3,  0.3),
"l2_leaf_reg":     ("float_log", 1e-2, 10.0),
"random_strength": ("float_log", 1e-3, 10.0),

# For XGBoost:
"reg_alpha":       ("float_log", 1e-4, 10.0),
"reg_lambda":      ("float_log", 1e-4, 10.0),
"gamma":           ("float_log", 1e-4,  1.0),

# Always warm-start trial 0 with literature defaults (not random):
warm_start = {"learning_rate": 0.05, "depth": 6, "l2_leaf_reg": 3.0}
study.enqueue_trial(warm_start)
```

### Bug 4 — Stop route returns 404
Route registered under wrong prefix.
**Fix:**
```python
@app.post("/run/{run_id}/stop")
@app.post("/api/run/{run_id}/stop")
@app.post("/run/{run_id}/confirm")
async def stop_run(run_id: str):
    _stop_events[run_id].set()
    return {"status": "stop_requested"}
```

### Bug 5 — Deep tournament never finishes
Blocks waiting for ALL finalists. If any hit timeout, artifact write is skipped.
**Fix:** Write partial artifact when 2 finalists complete, write final on timeout:
```python
if len(results) >= 2 and not written:
    write_artifact("deep_tournament.json", {"finalists": results, "partial": True})
    written = True
```

### Bug 6 — LogisticRegression convergence warnings everywhere
**Fix:** Always `max_iter=5000, solver="saga"`. Skip LR entirely if n_rows > 5000 and best > 0.75.

---

## 7. CYCLE TRANSITION POLICY

When should cycle 2 start?

```python
def _should_start_new_cycle(state, cycle_summary) -> bool:
    # Never if target already met
    if state.best_score >= goal_metric: return False
    # Must try at least 3 families in cycle 1
    if state.scientific_cycle == 1 and len(state.families_tried) < 3: return False
    # Plateau: last 2 families improved < 0.5%
    if improvement_across_last_2_families < 0.005: return True
    # All planned families tried
    if len(state.families_tried) >= budget.max_families_per_cycle: return True
    # Time budget exhausted
    if cycle_elapsed > max_cycle_seconds: return True
    return False
```

---

## 8. SHERLOCK HOLMES INTELLIGENCE LAYER (Layer 0)

Sherlock runs BEFORE any preprocessing, feature engineering, or model selection.
It asks: "What IS this data?" not "What models should I try?"

**3 phases:**
1. **Silent observation** — 35+ statistical clues (no LLM):
   - imbalance_ratio, missing patterns (MCAR/MAR/MNAR), outliers (IQR),
   - multicollinear pairs (corr > 0.95), data leakage suspects (corr > 0.95 with target),
   - cluster structure (KMeans drop test), nonlinearity (tree vs linear gap),
   - interaction effects (polynomial boost test), time series signals

2. **Deep reasoning** — LLM (Qwen3 4B) reasons about clues:
   - data_nature, data_pathologies, hidden_signals, best_approach, approaches_to_avoid,
   - novelty_score (0-10), needs_external_search (bool), time_series_structure,
   - preprocessing_hypotheses, model_hypotheses, sherlock_summary

3. **Search validation** — only if novelty_score > 6:
   - Searches HuggingFace, ArXiv, PapersWithCode, GitHub, Kaggle
   - Two-phase: general feasibility first, then specialized if novel

**Key rule:** Sherlock's output goes to EVERY downstream agent. HypothesisOrchestrator
reads it. FeatureEngineer reads it. TrainingEngine reads it.

---

## 9. PHYSICS & MATHEMATICS AGENT (Layer 0b)

**File:** `backend/knowledge_base/physics_math_kb.py`
**Agent:** `backend/agents/physics_math_agent.py`

Detects physical and mathematical structure in datasets.

**Detection:** `detect_physics_signature(profile)` checks:
- 60+ physics keywords in column names (velocity, pressure, forty, wingspan, temp...)
- Unit-pattern regex (.*_m$, .*_hz, .*_kg, .*_mph...)
- Sherlock's LLM text for domain mentions
- Skewness > 1.5 → power law suspected
- Datetime presence → periodicity suspected

**Domains covered:**
- Sports biomechanics (NFL combine, NBA draft, athletic metrics)
- Classical mechanics (KE, PE, momentum, Newton's laws)
- Thermodynamics (ideal gas law, Carnot efficiency, PV=nRT)
- Electromagnetism (Ohm's law, power=V*I, impedance)
- Fluid dynamics (Reynolds number, Mach, Bernoulli)
- Materials science (stress, strain, Young's modulus, safety factor)
- Signal/wave physics (FFT features, cyclical encoding)
- Chemical kinetics (Arrhenius, Michaelis-Menten, half-life)
- Population dynamics (exponential/logistic growth, SIR model)
- Power laws, periodicity, allometric scaling

**For sports data specifically (NFL Drafted dataset):**
```python
# These features beat raw measurements every time:
phys_speed_score = (10.0 / forty) * 100 - (weight - 200) * 0.1
phys_burst_score = (vertical + broad_jump) / 2
phys_power_to_weight = bench_press / weight
phys_allometric_speed = forty * weight^(1/3)
phys_agility_score = 1 / (shuttle + three_cone)
phys_bmi = weight_kg / height_m^2
phys_wingspan_ratio = wingspan / height
phys_athleticism_index = normalised composite of all above
```

**Integration in supervisor:**
```python
sig = detect_physics_signature(sherlock_profile)
decision = should_apply_physics_math(sherlock_profile, sig)
# decision["priority"] = "before_ml" | "alongside_ml" | "after_plateau"
if decision["apply"] and decision["priority"] == "before_ml":
    new_features = build_physics_features(df, sig, sherlock_profile)
    # add new_features to df before feature engineering runs
```

---

## 10. NEURAL NETWORK CAPABILITY

**File:** `backend/knowledge_base/neural_network_kb.py`
**Agent:** `backend/agents/neural_architect_agent.py`

NNs activate AFTER boosting plateaus (not before). Gate function:
```python
decision = should_try_neural_network(profile, current_best_score)
# Returns: {try_nn: bool, architectures: list, n_trials: int, timeout_seconds: int}
```

**Architecture priority:**
1. MLP_BASELINE — first NN, any data >= 500 rows
2. RESIDUAL_MLP — skip connections, >= 2000 rows, 10+ numeric cols
3. TABNET — attention-based, >= 3000 rows, 3+ categorical cols
4. FT_TRANSFORMER — SOTA tabular, >= 5000 rows, GPU recommended

**Critical HPO rules:**
```python
# ALL log-scale params MUST have log=True:
lr = trial.suggest_float("learning_rate", 1e-5, 1e-2, log=True)
wd = trial.suggest_float("weight_decay", 1e-6, 1e-2, log=True)

# Training non-negotiables:
# - AdamW (never plain Adam)
# - CosineAnnealingLR with 5-epoch warmup
# - early stopping patience=20, restore_best_weights=True
# - gradient clipping max_norm=1.0
# - BCEWithLogitsLoss for binary (includes sigmoid)
# - QuantileTransformer (NOT StandardScaler) for preprocessing
# - OrdinalEncoder for TabNet/FT-Transformer (they tokenize internally)
```

**Ensemble with boosting:** Only if NN score >= boosting score - 2%.
Use soft voting with learned weight (optimize on validation set).

---

## 11. SKILL SYSTEM

Skills are YAML expert knowledge capsules that SkillInjector loads at runtime.
Stored in `backend/skills/`.

**Built-in skills:**
- `imbalanced_classification.yaml` — SMOTE + scale_pos_weight, triggers on imbalance > 5:1
- `high_cardinality_categoricals.yaml` — TargetEncoder
- `small_dataset.yaml` — Ridge + LOOCV
- `many_features.yaml` — PCA + SelectKBest
- `large_dataset_16gb.yaml` — LightGBM chunked

**YAML format:**
```yaml
name: xgboost_imbalanced_classification
trigger_conditions:
  imbalance_ratio: ">5"
  task_type: classification
confidence_boost: 0.08
preprocessing: [SMOTE, StratifiedKFold]
model: XGBoostClassifier
hyperparams:
  scale_pos_weight: auto
  eval_metric: auc
```

---

## 12. MODEL REGISTRY — ALL 32 CLASSIFICATION MODELS

Vixana knows all of these. HypothesisGenerationAgent draws from this list.

**Boosting (primary):** XGBoost, LightGBM, CatBoost, HistGradientBoosting,
GradientBoosting, AdaBoost

**Ensemble tree:** RandomForest, ExtraTrees, BaggingClassifier

**Linear:** LogisticRegression (max_iter=5000, solver=saga ALWAYS),
RidgeClassifier, LinearSVC, SGDClassifier

**Kernel/distance:** SVC (RBF), KNeighborsClassifier

**Probabilistic:** GaussianNB, BernoulliNB, MultinomialNB

**Neural:** MLPClassifier, and custom PyTorch (via NeuralArchitectAgent)

**Ensemble meta:** VotingClassifier, StackingClassifier

**Anomaly:** IsolationForest, OneClassSVM

**Skipping rules:**
- Skip LogisticRegression if n_rows > 5000 AND best_score > 0.75
- Skip SVC (RBF) if n_rows > 10000 (too slow)
- Skip KNeighbors if n_rows > 20000 (too slow)
- Skip FT-Transformer on CPU if n_rows > 20000

---

## 13. PREPROCESSING FULL UNIVERSE

**Scaling:** StandardScaler, MinMaxScaler, RobustScaler, MaxAbsScaler,
Normalizer, QuantileTransformer, PowerTransformer, Log1p, Sqrt, BinaryThresholder

**Encoding:** OneHotEncoder, OrdinalEncoder, TargetEncoder, LeaveOneOutEncoder,
BinaryEncoder, HashingEncoder, FrequencyEncoder, WOEEncoder, CatBoostEncoder

**Imputation:** MeanImputer, MedianImputer, ModeImputer, ConstantImputer,
KNNImputer, IterativeImputer (MICE), MissForestImputer, MissingnessIndicator,
ForwardFill, BackwardFill, InterpolateLinear

**Feature engineering:** PolynomialFeatures, RatioFeatures, DifferenceFeatures,
Featuretools DFS (depth=2, max_features=300), AutoFeat, TSFresh (for time series),
Boruta selector, SHAP importance selector, PCA, UMAP, TruncatedSVD

**Balancing:** SMOTE, ADASYN, BorderlineSMOTE, RandomOverSampler,
RandomUnderSampler, TomekLinks, SMOTETomek, ClassWeights, ScalePosWeight

---

## 14. HPO STRATEGY CASCADE

```
Round 1: Optuna Bayesian TPE (40 trials, 600s max per family)
  ↓ plateau < 0.2% over 12 trials → FamilyBudgetPolicy stops it
Round 2: Try next family in ranked list (max 6 families per cycle)
  ↓ all families tried or time budget exhausted
Round 3: Check should_start_new_cycle() — if True, reseed cycle 2
  In cycle 2: inject meta_feedback, try Stacking + untried families
  ↓ still below target after all cycles
Trigger NeuralArchitectAgent (if n_rows >= 500)
  ↓ still below target
Trigger external search engine
Return best found + full report
```

---

## 15. PLATEAU AWARENESS — THREE ESCAPE LEVELS

```
🔴 EMERGENCY (best < 60% after 10+ models):
   - Rethink features entirely (DFS depth 3)
   - Trigger external search (Kaggle/ArXiv/HuggingFace)
   - Reframe as anomaly detection
   - Unsupervised first (clustering + PCA)

🟡 MAJOR (best 60-75%, stagnant 5+ rounds):
   - Switch model family (kernel/neural)
   - Boruta aggressive feature selection
   - Diverse stacking (tree + linear + kernel)

🟢 MINOR (best 75-89%, slow progress):
   - Try untried model families
   - Expand HPO search space
   - Ensemble top-5 models
```

---

## 16. TIME SERIES SUPPORT

Activated when Sherlock detects: datetime index, datetime columns, time keywords
in column names, or monotonically increasing integer index with n > 100.

**Pipeline:**
1. STL decomposition → trend + seasonal + residual
2. Frequency detection (hourly/daily/weekly/monthly/yearly)
3. Lag features (lag-1 to lag-N based on frequency)
4. Rolling stats (mean, std, min, max over 3/7/14/30 windows)
5. Calendar features (day, month, year, weekday, is_weekend, hour)
6. Cyclical encoding: `sin(2π*hour/24)`, `cos(2π*hour/24)` — NEVER raw ordinal

**TS model priority:**
1. Chronos (Amazon pre-trained, zero-shot) — install: `pip install chronos-forecasting`
2. LightGBM + lag features — usually best for tabular TS
3. Prophet — trend + seasonality + holidays
4. NeuralProphet — Prophet + AR neural components
5. ARIMA/SARIMA — small datasets, univariate

---

## 17. EXTERNAL SEARCH ENGINE

`VixanaSearchEngine` searches when:
- Sherlock novelty_score > 6
- Best accuracy < 65% after 10+ models tried
- After EMERGENCY plateau escape

**Two-phase:**
1. Phase 1: PapersWithCode/ArXiv — is this a known problem type?
2. Phase 2 (if novel): HuggingFace + Kaggle + GitHub + ArXiv — find pre-trained models

**Privacy:** Queries are ABSTRACTED. Example:
`"tabular binary classification severe class imbalance 68:1 sports biomechanics"`
— never raw column names or data values.

---

## 18. MEMORY AND META-LEARNING

**AgentDB (Ruflo + SQLite + HNSW):**
- Stores every run: dataset fingerprint → winning pipeline → achieved metric
- Warm-starts future runs on similar datasets (150x faster lookup via HNSW)
- Dataset fingerprint = hash(n_rows_bucket, n_cols_bucket, task_type,
  imbalance_bucket, missing_pct_bucket, top_dtypes)

**Ruflo plugins in use:**
- ruflo-ruvllm: GPU/CPU LLM routing
- ruflo-rag-memory: past run storage
- ruflo-intelligence + SONA: self-learning from successful runs
- ruflo-goals (GOAP A*): accuracy goal → structured agent action plan
- ruflo-loop-workers: background HPO without blocking UI
- ruflo-observability: logs, traces, metrics per run

---

## 19. OUTPUT ARTIFACTS (per run)

```
outputs/run_YYYYMMDD_HHMMSS/
  model.joblib                  ← trained model (or ensemble)
  nn_model.pt                   ← if NN was trained
  nn_preprocessor.joblib        ← NN-specific preprocessor
  pipeline_config.json          ← full reproducibility spec
  validation_metrics.json
  training_curve.png
  shap_summary.png
  report.ipynb                  ← auto-generated Jupyter notebook
  report.html                   ← rendered HTML
  supervisor_trace.json         ← full agent execution trace
  hypotheses_v2.json            ← all generated pipeline hypotheses
  reflection_reviews.json
  fast_tournament.json
  deep_tournament.json
  meta_review.json
  meta_feedback_structured.json ← machine-readable feedback for cycle 2
  scientific_cycle_summaries.json
  cycle_instrumentation.json    ← per-family trial counts, stop reasons, times
```

---

## 20. TECHNOLOGY STACK

| Layer | Technology |
|---|---|
| Desktop shell | Electron (cross-platform) |
| Frontend | React + TailwindCSS (FloatCode-style) |
| Backend API | FastAPI + uvicorn (localhost:8765) |
| Agent orchestration | Ruflo (npx ruflo@latest init) |
| LLM brain (GPU) | Ollama + Qwen3 4B Q4 |
| LLM brain (CPU) | Ollama + Phi-4-mini Q4 |
| LLM routing | ruflo-ruvllm |
| ML core | scikit-learn, XGBoost, LightGBM, CatBoost |
| Feature engineering | Featuretools, AutoFeat, TSFresh |
| HPO | Optuna (TPE + MedianPruner) |
| NN architectures | PyTorch, pytorch-tabnet, rtdl |
| Time series | Prophet, statsmodels, darts |
| Memory | ruflo-rag-memory + AgentDB + HNSW |
| Self-learning | ruflo-intelligence + SONA |
| Goal planning | ruflo-goals (GOAP A*) |
| Experiment tracking | MLflow (local, file:./mlruns) |
| Explainability | SHAP (TreeExplainer for trees) |
| Balancing | imbalanced-learn |
| Reporting | nbformat + Jinja2 |
| Search | requests + HuggingFace API + ArXiv API |

---

## 21. THE DEBATE SKILL (Planned — Not Yet Built)

**Planned next feature:** Two agents debate each pipeline hypothesis before it goes to
the tournament. One agent argues FOR (best case), one argues AGAINST (failure modes,
edge cases, why it might not work). The tournament judge agent reads both sides.

This is based on Co-Scientist's "self-play based scientific debate" step.
It reduces positional bias in ranking and produces stronger hypotheses.

```python
class DebateAgent:
    """
    ProponentAgent argues why this pipeline will work for THIS dataset.
    SkepticAgent argues why it will fail: overfitting risk, imbalance handling,
    categorical encoding mismatch, data size insufficiency, etc.
    TournamentAgent reads both and ranks with reduced bias.
    """
```

---

## 22. KNOWN OBSERVATIONS FROM HARD DATASET (NFL Drafted)

Dataset: /home/shady/Vixana/test/nada test/train.csv
Target: Drafted (binary classification)
Majority baseline: 0.6481
Class imbalance: 68:1

**What happened in runs:**
- Sherlock correctly identified class imbalance 68:1 and triggered SMOTE skill
- Encoding tournament selected frequency encoding for high-cardinality categoricals
- Missingness indicator features: +0.043 accuracy (KEEP)
- Athletic composite features: +0.011 accuracy (KEEP)
- Position-aware normalisation: +0.002 (marginal, keep)
- Year-aware trend features: NEGATIVE (remove)
- Best boosting score reached: ~0.809 (CatBoost / RandomForest)
- System got stuck running repeated CatBoost HPO instead of moving to cycle 2

**Root cause of stuck:** No FamilyBudgetPolicy. CatBoost ran Optuna trials indefinitely.

**What the physics/math agent would add for this dataset:**
- phys_speed_score (Bill Barnwell formula) — weight-adjusted forty time
- phys_burst_score (vertical + broad jump / 2)
- phys_power_to_weight (bench / weight)
- phys_allometric_speed (forty * weight^1/3)
- phys_agility_composite (shuttle + three_cone)
- phys_wingspan_ratio, phys_bmi, phys_athleticism_index
These are the actual scout metrics used by NFL teams. They encode domain physics
that standard feature engineering cannot discover.

---

## 23. WHAT TO BUILD NEXT (Priority Order)

1. **FamilyBudgetPolicy** — adaptive per-family trial cap (prevents CatBoost lock)
2. **LiveRunState** — shared mutable state, fixes /status endpoint
3. **log=True in all HPO search spaces** — fixes random-looking hyperparameters
4. **PhysicsMathAgent** — add to supervisor, activate before_ml for sports data
5. **Stop route fix** — /run/{id}/stop and /api/run/{id}/stop as aliases
6. **NeuralArchitectAgent** — activate after boosting plateau, MLP → ResidualMLP → TabNet
7. **Debate skill** — two-agent debate before tournament
8. **Structured meta_feedback** — machine-readable JSON for cycle 2 reseeding

---

## 24. DESIGN PRINCIPLES (Non-Negotiable)

1. **Local-first** — no data leaves the machine, ever
2. **Training is LAST** — always observe → hypothesise → rank → evolve → THEN train
3. **No blind retries** — loop-back always carries clue ledger + failure mode + revised Sherlock
4. **Diversity over depth** — 6 families tried once beats 1 family tried 40 times
5. **Physics before ML** — if physical structure exists, encode it as features first
6. **Warm-start always** — trial 0 uses literature defaults, never random
7. **log=True for log-scale params** — always, no exceptions
8. **AdamW not Adam** — always for neural networks
9. **QuantileTransformer not StandardScaler** — for neural network preprocessing
10. **Ensemble only if competitive** — NN must be within 2% of boosting to ensemble
11. **Simplicity first** — good results do not require complex models; complexity is a last resort

---

*Vixana / Mcsana — Project OneWorld*
*Complete context as of June 2026*
*Pass this entire file as your opening message to DeepSeek.*
