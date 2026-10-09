# Vixana V6 AutoML — Complete Architecture & End-to-End Pipeline Visualization

**Document ID:** `VIXANA_V6_ARCHITECTURE_VISUALIZATION`  
**Version:** `1.0.0`  
**System Type:** Local-First, Privacy-Preserving Tabular AutoML Application  
**Execution Topology:** Hybrid CPU Prediction Engine + Local GPU Agent Subsystem  
**Scope:** From Initial User Input to Final Verified Model Artifacts & Deliverables  

---

## 1. High-Level Architecture Overview

Vixana V6 is designed from the ground up to be a **deterministic, scientifically audited AutoML engine**. The architecture strictly separates **generative LLM heuristic proposal** from **deterministic validation, execution, and evaluation**.

```mermaid
flowchart TD
    classDef inputStyle fill:#1e293b,stroke:#38bdf8,stroke-width:2px,color:#fff;
    classDef intakeStyle fill:#334155,stroke:#94a3b8,stroke-width:2px,color:#fff;
    classDef agentStyle fill:#312e81,stroke:#818cf8,stroke-width:2px,color:#fff;
    classDef evalStyle fill:#064e3b,stroke:#34d399,stroke-width:2px,color:#fff;
    classDef outputStyle fill:#431407,stroke:#fb923c,stroke-width:2px,color:#fff;

    subgraph Phase1 ["1. USER INTAKE & SPECIFICATION"]
        A["User Input: Tabular File (CSV / Parquet)"]:::inputStyle
        B["TaskSpec: Target Column, Objective, Metric, Budget"]:::inputStyle
        A --> C["Coordinator Intake Interface"]:::intakeStyle
        B --> C
    end

    subgraph Phase2 ["2. DETERMINISTIC PROFILING & LEAKAGE AUDIT"]
        C --> D["Dataset Profiler (Cardinality, Types, Missingness)"]:::intakeStyle
        D --> E["Conservative Leakage Auditor (Target Contamination Check)"]:::intakeStyle
        E --> F["Deterministic Splitter (Train / Val / Sealed Holdout)"]:::intakeStyle
    end

    subgraph Phase3 ["3. PREPROCESSING & FEATURE SEARCH"]
        F --> G["Model-Specific Views (Raw, Categorical, Quantile)"]:::intakeStyle
        G --> H["Deterministic Feature Transform Search"]:::intakeStyle
    end

    subgraph Phase4 ["4. HYBRID MODELING AGENT (QWEN + VALIDATOR)"]
        H --> I["Modeling Agent Context (Dataset Metadata Profile)"]:::agentStyle
        I --> J["Fine-Tuned Qwen-3B Model Proposes Candidates (JSON)"]:::agentStyle
        J --> K{"Deterministic Proposal Validator"}:::agentStyle
        K -- "Rejected (Max 3 Rounds)" --> L["Structured Error Feedback"]:::agentStyle
        L --> J
        K -- "Accepted" --> M["Validated Proposal Specification"]:::agentStyle
    end

    subgraph Phase5 ["5. CPU MULTI-LEARNER EXECUTION & OOF SCORING"]
        M --> N["CPU Worker Pool (LightGBM, XGBoost, CatBoost, Sklearn)"]:::evalStyle
        N --> O["3-Fold Complete Out-of-Fold (OOF) Cross-Validation"]:::evalStyle
        O --> P["Append-Only Empirical Evidence Ledger"]:::evalStyle
    end

    subgraph Phase6 ["6. SHORTLISTING, ENSEMBLING & LOCKED REFIT"]
        P --> Q["Pareto Shortlist Selection (Score vs Complexity)"]:::evalStyle
        Q --> R["Weighted Stacking Ensemble Optimization"]:::evalStyle
        R --> S["Locked Full Refit on 100% Training Data"]:::evalStyle
    end

    subgraph Phase7 ["7. FINAL DELIVERABLES & EXPLAINABILITY"]
        S --> T["ModelBundle (Production Pickle + ONNX Pipeline)"]:::outputStyle
        S --> U["Explainability Report (SHAP Values & Feature Importance)"]:::outputStyle
        S --> V["Out-of-Sample Predictions & Confidence Intervals"]:::outputStyle
        S --> W["Cryptographic Provenance Manifest (SHA-256 Hashes)"]:::outputStyle
    end
```

---

## 2. Step-by-Step Pipeline Walkthrough

### Step 1: User Intake & Specification
The user interacts via the Vixana React Desktop Workspace (`vixana/src/`):
1. **Dataset Upload:** The user selects a tabular dataset (`.csv`, `.tsv`, or `.parquet`).
2. **Task Specification (`TaskSpec`):**
   - The user selects the **Target Column** (or accepts auto-detection).
   - The system automatically infers task type: `REGRESSION`, `BINARY_CLASSIFICATION`, or `MULTICLASS_CLASSIFICATION`.
   - The user picks the primary optimization metric (e.g., `ROC_AUC`, `LOG_LOSS`, `RMSE`, `F1_MACRO`) and resource budget (e.g., Fast 10-min, Standard 1-hour).

---

### Step 2: Intake Profiling & Leakage Audit
Before any modeling starts, Vixana runs automated deterministic safety gates:
1. **Deterministic Profiling (`V6DatasetProfile`):**
   - Counts row and column dimensions, detects numeric vs categorical vs datetime columns.
   - Calculates missingness ratios and detects constant or duplicate feature columns.
   - Computes a canonical SHA-256 digest of the dataset for reproducibility.
2. **Conservative Leakage Auditor (`V6LeakageAuditEvidence`):**
   - Verifies the target column is not duplicated or leaked into feature predictors.
   - Checks for target recoding leakage (e.g., raw IDs perfectly correlating with the target).
   - Fails immediately if data contamination is detected.
3. **Split Custody Partitioning:**
   - Divides rows into strictly isolated subsets: 3-fold cross-validation folds and a protected held-out test split.

---

### Step 3: Preprocessing & Feature Engineering
Vixana builds model-specific feature representations rather than forcing a one-size-fits-all transformation:
1. **Raw Canonical View:** Direct categorical strings and raw numerics for native tree handling (CatBoost).
2. **Transformed Numerical View:** Missing-value imputation (median/indicator), robust scaling, and quantile transforms for linear models and neural networks.
3. **Categorical Encodings:** One-hot encoding for low cardinality; smooth out-of-fold target encoding for high cardinality.
4. **Deterministic Feature Interactions:** Generates high-signal non-linear features (ratios, differences, aggregations) and evaluates them via feature importance.

---

### Step 4: The LLM Modeling Proposal Engine (Qwen Agent Loop)

This is the brain of the AutoML search. The LLM acts as an untrusted proposer governed by strict validation:

```mermaid
sequenceDiagram
    autonumber
    actor User as User / Coordinator
    participant Agent as Fine-Tuned Qwen-3B
    participant Validator as ProposalValidator (Deterministic)
    participant Executor as CPU Worker Pool
    participant Ledger as AgentProposalLedger

    User->>Agent: Submit Dataset Profile (Shape, Missingness, Types, Metric)
    Agent->>Validator: Propose Candidate Config (JSON: Learner, Preprocessor, Hyperparameters)
    alt Proposal Has Schema Error or Invalid Range
        Validator-->>Agent: Rejection Feedback (Specific Violation, Round 1/3)
        Agent->>Validator: Corrected Proposal (JSON)
    end
    Validator->>Executor: Validation Passed: Dispatch Candidate Spec
    Executor->>Executor: 3-Fold Cross-Validation Fit on CPU
    Executor->>Ledger: Record Empirical Score (OOF Metric, Latency, Memory)
    Ledger-->>User: Update Live Search Leaderboard
```

#### Core Architectural Guarantees:
1. **Qwen Has Zero Execution Authority:** The LLM cannot execute Python code directly or modify files. It outputs structured JSON specifications.
2. **Sole Semantic Judge:** Every proposal must pass the deterministic `ProposalValidator`.
3. **Bounded Correction (Max 3 Rounds):** If Qwen makes a mistake, it receives structured error feedback. It is allowed at most 3 correction rounds; Round 4 is physically impossible.
4. **Why Fine-Tuning Matters Here:** The base un-tuned Qwen model fails validation ~40–60% of the time. The **fine-tuned Qwen adapter** (trained on 563 empirical decisions and 256 validator corrections) achieves **$\ge 95\%$ first-turn valid proposals**, drastically accelerating search.

---

### Step 5: CPU Machine Learning Execution & Complete OOF Scoring
The accepted proposals are dispatched to the CPU execution worker pool:
1. **Diverse Learner Pool:**
   - **LightGBM:** High-speed gradient boosting with histogram-based splitting.
   - **XGBoost:** Exact and approximate greedy tree search with depth regularizers.
   - **CatBoost:** Oblivious trees with categorical feature handling.
   - **Scikit-Learn:** Extra Trees, Random Forest, HistGradientBoosting, and Ridge.
2. **Strict Complete Out-of-Fold (OOF) Scoring:**
   - Every candidate is trained on 2 folds and evaluated on the remaining fold, rotating through all 3 folds.
   - Predictions are concatenated to form a complete out-of-fold prediction vector over 100% of the training rows.
   - Metric scores are calculated globally, completely eliminating optimistic fold bias.
3. **Cryptographic Ledger:** Every attempt (accepted, rejected, score, fit duration) is written to the append-only `AgentProposalLedger`.

---

### Step 6: Finalist Selection, Ensembling & Locked Refit
1. **Pareto Shortlist Selection:**
   - Models are plotted on a 2D Pareto frontier: **Metric Score vs Inference Latency/Complexity**.
   - Ensures the pipeline does not choose an overly complex model for a negligible accuracy gain.
2. **Weighted Stacking Ensemble:**
   - Optimal combination weights are calculated using bounded non-negative least squares on the complete OOF probability matrices.
   - Combines diverse model families (e.g., 60% LightGBM + 25% CatBoost + 15% ExtraTrees).
3. **Locked Refit Phase:**
   - The winning individual champion and the ensemble pipeline are refitted on **100% of the training dataset** using the exact frozen hyperparameters.
   - Zero hyperparameter mutation occurs during refit.

---

### Step 7: Final Deliverables & Output Artifacts

The final output is packaged into a self-contained, deployable package:

```
artifacts/runs/<run_id>/
  ├── model_bundle/
  │     ├── model.pkl               # Full executable Scikit-Learn / Pipeline bundle
  │     ├── model.onnx              # High-performance portable ONNX export
  │     └── inference_pipeline.py   # Standalone Python inference script (zero AutoML dependencies)
  ├── predictions/
  │     ├── test_predictions.csv    # Out-of-sample predictions + calibrated probabilities
  │     └── confidence_intervals.csv
  ├── explainability/
  │     ├── shap_summary.png        # Global TreeSHAP feature impact visualizations
  │     ├── feature_importance.json # Normalized permutation & split feature weights
  │     └── partial_dependence.json
  └── audit_provenance/
        ├── RUN_MANIFEST.json       # SHA-256 hashes of all inputs, policies, and models
        └── PROPOSAL_LEDGER.jsonl   # Exact record of all LLM proposals and validator checks
```

---

## 3. Subsystem Resource Partitioning & Isolation

Vixana V6 enforces strict hardware separation to ensure that heavy machine learning execution never starves the local AI model or freezes the user interface:

| Subsystem | Hardware Target | Execution Details |
| :--- | :--- | :--- |
| **Prediction Engine (AutoML)** | **CPU Worker Pool** (Intel i5-11300H, up to 8 threads) | Parallel tree fitting, cross-validation, feature transforms, ensembling. **Zero GPU usage.** |
| **Modeling Agent (Qwen LLM)** | **NVIDIA GPU** (GeForce GTX 1650, 4096 MiB VRAM) | 4-bit NF4 quantized base model + LoRA adapter. Low memory footprint (~3.4 GB VRAM). |
| **Desktop UI / Coordinator** | **Host Process & System RAM** (Electron / React) | Asynchronous IPC via HTTP/WebSocket. Zero blocking of UI thread. |

---

## 4. Complete Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> INTAKE
    INTAKE --> PROFILED: Dataset upload & TaskSpec committed
    PROFILED --> SEARCH_AUTHORIZED: Leakage audit passes
    PROFILED --> FAILED: Target leakage or corrupted data detected
    
    SEARCH_AUTHORIZED --> BASELINE_PORTFOLIO: Fit single-learner baseline (CatBoost B0)
    BASELINE_PORTFOLIO --> DETERMINISTIC_FEATURE_SEARCH: Mine high-signal feature views
    
    DETERMINISTIC_FEATURE_SEARCH --> MODEL_PORTFOLIO_EVALUATION: Launch LLM Agent loop
    
    state MODEL_PORTFOLIO_EVALUATION {
        [*] --> Qwen_Proposal
        Qwen_Proposal --> Proposal_Validation
        Proposal_Validation --> Qwen_Correction: Invalid (Retry <= 3)
        Qwen_Correction --> Proposal_Validation
        Proposal_Validation --> CPU_Folds_Fit: Valid
        CPU_Folds_Fit --> OOF_Scored
        OOF_Scored --> [*]
    }
    
    MODEL_PORTFOLIO_EVALUATION --> FINALIST_FROZEN: Budget deadline reached
    FINALIST_FROZEN --> LOCKED_REFIT: Commit shortlist & ensemble weights
    LOCKED_REFIT --> EVALUATED: Refit on 100% train & score holdout
    EVALUATED --> REPORT_FROZEN: Compute SHAP, feature importances & bundle
    REPORT_FROZEN --> COMPLETE: Export ModelBundle & sign SHA-256 manifest
    COMPLETE --> [*]
```

---

## 5. Summary Table: From Input to Output

| Stage | Input | Core Operations | Output Deliverable |
| :--- | :--- | :--- | :--- |
| **1. Intake** | Raw CSV / Parquet | Type parsing, missingness scan | `V6DatasetProfile` |
| **2. Audit** | Profile + Target | Target contamination checks, split assignment | `V6LeakageAuditEvidence` |
| **3. Preproc** | Raw feature matrix | Missingness imputation, scaling, encodings | Model-specific feature views |
| **4. Agent Search** | Dataset summary JSON | Qwen proposals $\leftrightarrow$ Validator checks | Validated model specifications |
| **5. Execution** | Model specifications | 3-fold CPU CV, out-of-fold scoring | `AgentProposalLedger` |
| **6. Ensembling** | All candidate OOF matrices| Pareto pruning, stacking weights | Optimized ensemble formula |
| **7. Final Refit**| Full training dataset | Single-pass full fit on combined data | `ModelBundle` |
| **8. Delivery** | Trained pipeline | SHAP analysis, ONNX conversion, hashing | Complete Production Bundle |

---
*Created as part of the official Vixana V6 system architecture documentation.*
