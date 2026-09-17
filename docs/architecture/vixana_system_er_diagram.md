# Vixana System Architecture: Layered Cross-Functional Architecture & Scientific Pipeline

This document presents the complete architectural specification for **Vixana**, an autonomous scientific ML experimentation and decision system. 

Unlike traditional database models (such as Entity-Relationship diagrams designed for static relations), Vixana is a **stateful, multi-agent scientific system governed by strict data custody boundaries, asynchronous deliberation councils, deterministic execution engines, and mathematical stopping controls**.

This specification is organized according to the **C4 Component Model / Cross-Functional Layered Architecture** standard for top-tier autonomous ML systems:
1. **Master Cross-Functional Architecture Diagram**: 4 functional planes (Governance & Custody, LLM Deliberation, Deterministic Execution, Verification & Audit).
2. **Figure 1 — Macro Scientific Execution Spine**: The linear 12-step scientific custody and execution pipeline.
3. **Figure 2 — Micro Council & Execution Matrix**: How LLM specialists propose, debate, hand off plans to deterministic Python executors, and clear verification gates.
4. **Formal System Policies, Operators & Mathematical Tables**: Concrete specifications for the 10 closed-form feature operators, the 7-predicate $\tau$ decision tree, and audit thresholds.

---

## 1. Master Cross-Functional Layered Architecture (4 Functional Planes)

```mermaid
---
config:
  layout: elk
---
flowchart TB
    classDef plane fill:#f8f9fa,stroke:#b0bec5,stroke-width:2px,color:#263238
    classDef gov fill:#eceff1,stroke:#455a64,stroke-width:2px,color:#263238
    classDef llm fill:#fff8e1,stroke:#ffa000,stroke-width:2px,color:#ff6f00
    classDef exec fill:#e8f5e9,stroke:#388e3c,stroke-width:2px,color:#1b5e20
    classDef audit fill:#ffebee,stroke:#d32f2f,stroke-width:2px,color:#b71c1c
    classDef artifact fill:#fffde7,stroke:#fbc02d,stroke-dasharray: 4 4,stroke-width:2px,color:#f57f17

    subgraph PLANE_GOV ["PLANE 1: Governance & Scientific Custody Plane"]
        RAW["<b>RAW DATASET</b><br/>User DataFrame / CSV + Target Column"]
        INTAKE["<b>Step 01: Intake & Target Validation</b><br/><code>validate_target()</code><br/><i>Rules: Detect task type, check missing target, validate schema</i>"]
        CUSTODY["<b>Step 02: Scientific Data Custody</b><br/><code>generate_three_way_split()</code><br/><i>Rules: 64% Search | 16% Confirmation | 20% Terminal Holdout</i><br/>SHA-256 Partition Digests"]
        COMMIT["<b>Step 03: Scientific Commitment Boundary</b><br/><code>benchmark_manifest.json</code><br/><i>Rules: Lock MetricPolicy, Stratified Folds k in {2,3,5}, TauBudget</i>"]
        SUPERVISOR["<b>Workflow Supervisors</b><br/><code>GodSupervisor</code> (Outer Loop Control, Max 3 Iterations)<br/><code>RealWorkflowSupervisor</code> (Signed Immutable WorkOrders)"]
        STATE_MACHINE["<b>Run State Machine</b><br/><code>S_SEARCH -> S_FINALIST_FROZEN -> S_CONFIRMATION -> S_TERMINAL -> S_END</code>"]
        TAU_CTRL["<b>Tau Mathematical Controller</b><br/><code>TauController</code> (7 Ordered Predicates)<br/><i>Target / Budget / Ceiling / Futility / Plateau Stop</i>"]
        FREEZE["<b>Step 11: Finalist Freeze</b><br/><code>FreezeManifest</code><br/><i>Rule: SHA-256 model bytes + calibrator locked; zero dev mutation</i>"]
        CONFIRM_GATE{"<b>Step 12: Confirmation Gate</b><br/><code>_evaluate_confirmation()</code><br/><i>Rule: One-shot on untouched 16% partition vs hurdle</i>"}
        TERM_LEDGER["<b>Terminal Entitlement Ledger</b><br/><code>TerminalEvalLedger</code><br/><i>Rule: Irreversible entitlement pre-reservation BEFORE holdout eval</i>"]
        LEDGER["<b>Persistent Experiment Memory</b><br/><code>ExperimentLedger</code> (Specification Hashes + Futility Deduplication)<br/><code>ExecutionReceiptStore</code> (SHA-256 Cryptographic Audit Trail)"]
    end

    subgraph PLANE_LLM ["PLANE 2: LLM Deliberation & Specialist Councils"]
        BASE_AGENT["<b>BaseAgent Protocol</b><br/>JSON Schema Enforcement | Reserved Token Window | Deterministic Fallback"]
        subgraph S1_COUNCIL ["Stage 1: Data Engineering Council"]
            S1_BRIEF["<b>Stage 1 Data Briefing</b><br/>Shape, Dtypes, Cardinality, Missingness, Correlations"]
            SHERLOCK["<b>SherlockLeadAgent</b><br/><i>Role: Council Leader & Synthesizer</i><br/>Synthesizes Specialist Proposals into Approved Plan"]
            S1_SPECS["<b>Specialist Agents (Proposals Only)</b><br/>- DomainPhysics (Units, Bounds, Physics Constraints)<br/>- BalanceAgent (Class Imbalance, Minority Counts)<br/>- FeatureEngineer (Polynomials, Interactions, Binning)<br/>- QualityAgent (Outlier Clipping, Imputation Audit)<br/>- AugmentationAgent (SMOTE, Mixup, Synthetic Bounds)<br/>- MemoryAgent (Retrieves Historical Strategy Hashes)<br/>- DataEnrichmentAdvisor (External Category Advice)"]
            ARBITRATOR["<b>Plan Conflict Arbitrator</b><br/><code>arbitrate_plan_conflicts()</code><br/><i>Rules: Clamp params, PCA vs SMOTE safety</i>"]
            H1["<b>DataHypothesis H1</b><br/>Approved Feature & Preprocessing Specification"]
        end

        subgraph S2_COUNCIL ["Stage 2: Model Strategy & HPO Council"]
            STRATEGIST["<b>StrategistAgent</b><br/>Proposes Model Zoo Priority & Hyperparameter Bounds"]
            ANALYST["<b>AnalystAgent</b><br/>Critiques Metric Overfit & Calibration Vulnerabilities"]
            DEBATE["<b>DebateAgent</b><br/>Mediates Consensus & Sets Training Priority Queue"]
            ESCALATION["<b>EscalationAgent</b><br/>Diagnoses Plateaus & Emits Feedback <b>DataHypothesis H2</b>"]
            S2_MEM["<b>S2 MemoryAgent</b><br/>Retrieves Historical Algorithm Performance"]
        end

        subgraph ESCALATION_LABS ["Escalation Laboratories (Triggered on Plateau)"]
            S3_NEURAL["<b>Stage 3: Neural & Foundation Lab</b><br/>- SearchAgent (Literature & Architecture Retrieval)<br/>- ArchitectAgent (TabPFN, Residual MLP, FT-Transformer, TabNet)<br/>- JudgeAgent (Pre-Execution VRAM & Stability Veto)"]
            S4_CODE["<b>Stage 4: Sandboxed Code Lab</b><br/>- CodeFeatureGenerator (Proposes Custom Python Transforms)<br/>- CodeValidator (Post-Execution Validation vs Baseline)"]
        end
    end

    subgraph PLANE_EXEC ["PLANE 3: Deterministic Execution Engines"]
        TRANSFORM_EXEC["<b>Step 05: DataTransformExecutor</b><br/>Deterministic Python Engine (Zero LLM Execution)<br/>Applies Approved Hypothesis H1"]
        subgraph OPERATORS ["10 Closed-Form Feature Operators"]
            PASS_A["<b>Pass A (Row-Local Transforms)</b><br/>- RATIO: x1 / (x2 + sign(x2)*eps) in [-10^6, 10^6]<br/>- PRODUCT: x1 * x2<br/>- SUM: x1 + x2<br/>- DIFFERENCE: x1 - x2<br/>- NORM_DIFF: (x1 - x2) / (|x1| + |x2| + eps)<br/>- MISSINGNESS: Indicator[x is NaN]"]
            PASS_B["<b>Pass B (Fold-Local Transforms)</b><br/>- GROUP_MINMAX: (x - min) / (max - min + eps)<br/>- FREQUENCY_TIER: {rare, low, medium, high}<br/>- GROUP_PERCENTILE: Empirical CDF Fhat_g(x)<br/>- GROUP_ZSCORE: (x - mu) / (sigma + eps)"]
        end

        subgraph HPO_ENGINE ["Step 06: Nested CV & HPO Execution"]
            OPTUNA["<b>AgentGuidedHPOExecutor</b><br/>Optuna TPE + MedianPruner (Prunes Bottom 66%, eta=3)<br/><i>Budget: 40 Trials, 600s Study Timeout</i>"]
            NESTED_CV["<b>Nested CV Engine</b><br/>Outer Folds Frozen Before Search; Inner Folds Optimize HPO<br/><i>Invariant: Zero Validation Leakage into Hyperparameters</i>"]
            MODEL_ZOO["<b>Model Zoo Adapters</b><br/>LightGBM, XGBoost, CatBoost, RandomForest, ExtraTrees, Ridge"]
            OOF_STORE["<b>OOF Prediction Store</b><br/>Aligned Out-of-Fold Vectors Aligned to Real Training Indices"]
            CAND_POOL["<b>Candidate Pool</b><br/>Trained Estimator Bytes, Parameters, and Fold Metrics"]
        end

        subgraph ENSEMBLE_ENGINE ["Step 07: Stacking & Post-Processing"]
            ENSEMBLE["<b>VixanaEnsembleSelector</b><br/>Greedy Forward Selection (T=50 with Replacement)<br/>Optimizes: V_sel = Q_ens + beta*Diversity - gamma*Variance - delta*Complexity"]
            CALIBRATOR["<b>Decision Threshold & Calibration</b><br/>- Threshold Optimizer: tau in [0.30, 0.70]<br/>- Calibrator: Isotonic (N >= 1000) or Platt (N < 1000)"]
            BEST_CAND["<b>Best Candidate / Ensemble Finalist</b><br/>Selected Pipeline Recipe"]
        end

        PYTORCH_EXEC["<b>PyTorch Neural Trainer</b><br/><code>VRAMResourceLock</code> Mutual Exclusion<br/>Trains Approved S3 Architectures"]
        SANDBOX_EXEC["<b>Sandboxed Code Executor</b><br/><code>validate_code_ast</code> (Allowlist Security Check)<br/>Isolated Child Process with 5.0s Timeout"]
        CONFIRM_EVAL["<b>Confirmation Evaluator</b><br/><code>_evaluate_confirmation()</code><br/>Single-shot on 16% Confirmation Partition"]
        TERM_EVAL["<b>Terminal Holdout Evaluator</b><br/><code>_evaluate_holdout()</code><br/>Single-shot on 20% Sealed Terminal Holdout"]
    end

    subgraph PLANE_AUDIT ["PLANE 4: Verification & Scientific Audit"]
        subgraph S5_MISMATCH ["Step 08: Stage 5 Development Mismatch Audit"]
            MISMATCH_AUDIT["<b>Stage5MismatchAuditor</b><br/>- Numeric: Kolmogorov-Smirnov, Anderson-Darling, Wasserstein<br/>- Categorical: Population Stability Index (PSI), Pearson Chi-Square<br/>- Multiple Testing Correction: Benjamini-Hochberg FDR at p < 0.01<br/>- Target Leakage Check: |r| > 0.98 Triggers Quarantine"]
            MISMATCH_GATE{"<b>Mismatch Gate</b><br/>PASS | DRIFT_DETECTED | LEAKAGE_SUSPECTED"}
        end

        subgraph S6_CEILING ["Step 09: Stage 6 Empirical Ceiling Audit"]
            CEILING_AUDIT["<b>Stage6CeilingAuditor</b><br/>- Conflict Rate: Conflicted Groups / Total Groups<br/>- Local Consistency: k-NN (k=3) Label Agreement<br/>- Signal Ceiling: min(1.0, max(0.50, 1.0 - 0.5 * ConflictRate))<br/>- Feasibility: Label Noise vs Feature vs Model Limit"]
            CEILING_REP["<b>stage6_ceiling_audit_report.json</b><br/>Signal Ceiling & Feasibility Classification"]
        end

        subgraph MATH_CONTROL ["Mathematical Evaluation Metrics"]
            SELECTION_MATH["<b>Penalized Selection Metric</b><br/>Selection = mean(s) - lambda(N) * std(s)<br/>lambda(N) = lambda0 * sqrt(1000 / max(N, 50))"]
            MDE_MATH["<b>Paired Minimum Detectable Effect (MDE)</b><br/>MDE = (z_alpha + z_power) * sqrt((1/n + 1/(K-1)) * s_delta^2)<br/>alpha=0.05, power=0.80, factor approx 2.8016"]
            HALF_MATH["<b>Half-Difference Signal</b><br/>Delta_half = mean(Second Half) - mean(First Half)"]
            STACK_AUDIT["<b>Stacking Overfit Auditor</b><br/>Vetoes if M < 3 and Gain > max(0.15, 5 * Spread)"]
        end

        subgraph S7_EXPORT ["Step 13: Stage 7 Sealed Terminal Export"]
            STAGE7_LOCK["<b>Stage 7 Sealed Exporter</b><br/><code>Stage7SealedExport</code><br/>Validates Cryptographic Receipts & Enforces <code>.stage7.lock</code>"]
            EXPORT_PKG["<b>final_pipeline_export.json</b><br/>Immutable Reproducible Artifact with Full Evidence Graph"]
        end
    end

    RAW --> INTAKE --> CUSTODY
    CUSTODY -->|64% Search Data| COMMIT
    COMMIT --> SUPERVISOR
    SUPERVISOR -->|WorkOrder| S1_BRIEF
    S1_BRIEF --> S1_SPECS --> SHERLOCK
    SHERLOCK --> ARBITRATOR --> H1
    H1 -->|Approved Transforms| TRANSFORM_EXEC
    TRANSFORM_EXEC --> OPERATORS
    OPERATORS -->|df_processed| S2_COUNCIL
    STRATEGIST --> DEBATE
    ANALYST --> DEBATE
    DEBATE -->|Prioritized Queue| OPTUNA
    OPTUNA --> NESTED_CV --> MODEL_ZOO
    MODEL_ZOO --> OOF_STORE & CAND_POOL
    OOF_STORE & CAND_POOL --> ENSEMBLE --> CALIBRATOR --> BEST_CAND

    BEST_CAND --> MISMATCH_AUDIT --> MISMATCH_GATE
    MISMATCH_GATE -->|PASS| CEILING_AUDIT --> CEILING_REP
    MISMATCH_GATE -->|LEAKAGE / FAIL| TAU_CTRL

    CEILING_REP & SELECTION_MATH & MDE_MATH & HALF_MATH --> TAU_CTRL

    TAU_CTRL -->|Predicate 7: CONTINUE_LOOP| ESCALATION
    ESCALATION -->|Hypothesis H2 Feedback| S1_COUNCIL

    TAU_CTRL -->|Predicate 6: PLATEAU_STOP| S3_NEURAL
    S3_NEURAL --> PYTORCH_EXEC --> CAND_POOL
    S3_NEURAL -->|Miss Target| S4_CODE --> SANDBOX_EXEC --> CAND_POOL

    TAU_CTRL -->|Predicate 2/3/4: TARGET / BUDGET / CEILING| FREEZE
    FREEZE --> STATE_MACHINE
    STATE_MACHINE --> CONFIRM_GATE
    CUSTODY -->|16% Confirmation Data| CONFIRM_EVAL --> CONFIRM_GATE

    CONFIRM_GATE -->|PASS| TERM_LEDGER
    TERM_LEDGER -->|Authorized Entitlement| TERM_EVAL
    CUSTODY -->|20% Sealed Holdout| TERM_EVAL
    TERM_EVAL --> STAGE7_LOCK --> EXPORT_PKG

    CONFIRM_GATE -->|FAIL| HALT_END["<b>Terminal Halt</b><br/>Confirmation Threshold Failed"]

    class INTAKE,CUSTODY,COMMIT,SUPERVISOR,STATE_MACHINE,TAU_CTRL,FREEZE,CONFIRM_GATE,TERM_LEDGER,LEDGER gov
    class BASE_AGENT,SHERLOCK,S1_SPECS,ARBITRATOR,STRATEGIST,ANALYST,DEBATE,ESCALATION,S2_MEM,S3_NEURAL,S4_CODE llm
    class TRANSFORM_EXEC,OPERATORS,OPTUNA,NESTED_CV,MODEL_ZOO,ENSEMBLE,CALIBRATOR,PYTORCH_EXEC,SANDBOX_EXEC,CONFIRM_EVAL,TERM_EVAL exec
    class MISMATCH_AUDIT,MISMATCH_GATE,CEILING_AUDIT,CEILING_REP,SELECTION_MATH,MDE_MATH,HALF_MATH,STACK_AUDIT,STAGE7_LOCK audit
    class RAW,H1,OOF_STORE,CAND_POOL,BEST_CAND,EXPORT_PKG artifact
```

---

## 2. Figure 1: Macro Scientific Execution Spine (12-Step Custody Lifecycle)

```mermaid
flowchart TD
    classDef step fill:#e8f0fe,stroke:#1a73e8,stroke-width:2px,color:#0d47a1
    classDef gate fill:#fff3e0,stroke:#ef6c00,stroke-width:2px,color:#e65100
    classDef seal fill:#ffebee,stroke:#c62828,stroke-width:2px,color:#b71c1c
    classDef loop fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px,color:#4a148c

    subgraph PHASE1 ["Phase I: Ingestion & Scientific Custody"]
        S01["<b>Step 01: Raw Intake & Validation</b><br/><code>validate_target()</code><br/>Detect task type & validate schema"]
        S02["<b>Step 02: Scientific Data Custody</b><br/><code>generate_three_way_split()</code><br/>64% Search | 16% Confirm | 20% Terminal"]
        S03["<b>Step 03: Commitment Boundary</b><br/><code>benchmark_manifest.json</code><br/>Freeze metrics, folds k in {2,3,5}, budget"]
    end

    subgraph PHASE2 ["Phase II: Search, Deliberation & Optimization"]
        S04["<b>Step 04: Stage 1 Data Council</b><br/>SherlockLead + 7 Specialists<br/>Synthesizes DataHypothesis H1"]
        S05["<b>Step 05: Deterministic Transforms</b><br/><code>DataTransformExecutor</code><br/>10 Closed Operators (Pass A & B)"]
        S06["<b>Step 06: Stage 2 Model Council & HPO</b><br/>Strategist vs Analyst Debate<br/>Nested CV + Optuna TPE Pruning"]
        S07["<b>Step 07: OOF Stacking Ensemble</b><br/><code>VixanaEnsembleSelector</code><br/>Greedy selection up to T=50 + Diversity"]
    end

    subgraph PHASE3 ["Phase III: Mathematical Audit & Control"]
        S08["<b>Step 08: Stage 5 Mismatch Audit</b><br/><code>Stage5MismatchAuditor</code><br/>KS, Wasserstein, PSI, FDR p<0.01, Leakage |r|>0.98"]
        S09["<b>Step 09: Stage 6 Ceiling Audit</b><br/><code>Stage6CeilingAuditor</code><br/>Duplicate conflicts & k-NN (k=3) ceiling"]
        S10{"<b>Step 10: Tau Mathematical Control</b><br/>7 Ordered Predicates<br/>Target / Plateau / Futility / Budget"}
        ESC["<b>Escalation Tiers</b><br/>Stage 3 Neural Lab (PyTorch)<br/>Stage 4 Sandbox Code Lab (AST)"]
    end

    subgraph PHASE4 ["Phase IV: Freeze, Confirmation & Export"]
        S11["<b>Step 11: Finalist Selection & Freeze</b><br/><code>FreezeManifest</code><br/>State: S_FINALIST_FROZEN (Zero dev mutation)"]
        S12{"<b>Step 12: Confirmation Gate</b><br/><code>_evaluate_confirmation()</code><br/>One-shot on 16% partition vs hurdle"}
        S13["<b>Step 13: Stage 7 Sealed Terminal Export</b><br/><code>TerminalEvalLedger</code> (Pre-reserve entitlement)<br/>One-shot 20% holdout + final_pipeline_export.json"]
    end

    S01 --> S02 --> S03 --> S04 --> S05 --> S06 --> S07 --> S08 --> S09 --> S10
    S10 -- "CONTINUE (outer loop)" --> S04
    S10 -- "PLATEAU / ESCALATE" --> ESC
    ESC --> S07
    S10 -- "TARGET / BUDGET / STOP" --> S11
    S11 --> S12
    S12 -- "PASS" --> S13
    S12 -- "FAIL" --> HALT["<b>Terminal Halt</b><br/>Experiment Failed Confirmation"]

    class S01,S02,S03,S04,S05,S06,S07 step
    class S08,S09,S10,S12 gate
    class S13,HALT seal
    class ESC loop
```

---

## 3. Figure 2: Micro Council Deliberation, Execution & Verification Matrix

```mermaid
flowchart LR
    classDef council fill:#fff8e1,stroke:#ffa000,stroke-width:2px,color:#ff6f00
    classDef executor fill:#e8f5e9,stroke:#388e3c,stroke-width:2px,color:#1b5e20
    classDef gate fill:#ffebee,stroke:#d32f2f,stroke-width:2px,color:#b71c1c
    classDef artifact fill:#fffde7,stroke:#fbc02d,stroke-dasharray: 4 4,stroke-width:2px,color:#f57f17

    subgraph S1_MATRIX ["Stage 1: Data Deliberation & Transform Matrix"]
        direction TB
        S1_BRIEF["<b>ContextPacket</b><br/>DatasetProfile + Constraints"]
        subgraph S1_AGENTS ["Data Engineering Specialists"]
            SHERLOCK["<b>SherlockLeadAgent</b><br/>Leader / Plan Synthesis"]
            DOMAIN["<b>DomainPhysics</b><br/>Physical Units & Bounds"]
            BALANCE["<b>BalanceAgent</b><br/>Imbalance & Thresholds"]
            FEAT["<b>FeatureEngineer</b><br/>Interactions & Transforms"]
            QUAL["<b>QualityAgent</b><br/>Outliers & Imputation"]
            AUG["<b>AugmentationAgent</b><br/>SMOTE & Jitter Bounds"]
        end
        ARBITRATE["<code>arbitrate_plan_conflicts()</code><br/>Deterministic Plan Clamping"]
        H1["<b>DataHypothesis H1</b><br/>Validated Transform Spec"]
        TRANSFORM_EXEC["<code>DataTransformExecutor</code><br/>Pass A (Row-local) & Pass B (Fold-local)"]
        DF_PROC["<b>df_processed</b><br/>Transformed Feature Matrix"]
    end

    subgraph S2_MATRIX ["Stage 2: Model Debate & Optimization Matrix"]
        direction TB
        STRAT["<b>StrategistAgent</b><br/>Proposes Model Zoo & HPO Grid"]
        ANAL["<b>AnalystAgent</b><br/>Critiques Overfit Risk & Calibration"]
        DEBATE["<b>DebateAgent</b><br/>Reconciles Training Priority Queue"]
        NESTED_OPTUNA["<code>AgentGuidedHPOExecutor</code><br/>Nested CV + Optuna TPE Pruner"]
        OOF_POOL["<b>CandidatePool + Aligned OOF</b><br/>K-Fold Predictions & Fitted Estimators"]
        ENS["<code>VixanaEnsembleSelector</code><br/>Greedy Forward Selection (T=50)"]
        FINALIST["<b>Best Candidate / Ensemble</b><br/>Frozen Pipeline Recipe"]
    end

    subgraph AUDIT_MATRIX ["Verification & Outer Loop Control Matrix"]
        direction TB
        MISMATCH["<code>Stage5MismatchAuditor</code><br/>KS, Anderson-Darling, Wasserstein, PSI, Chi2, FDR p<0.01<br/>Leakage Quarantine (|r| > 0.98)"]
        CEILING["<code>Stage6CeilingAuditor</code><br/>ConflictRate & k-NN (k=3) Empirical Ceiling"]
        TAU["<code>TauController</code><br/>7 Ordered Predicates Decision Engine"]
        ESCALATE["<b>EscalationAgent</b><br/>Diagnoses Plateaus & Synthesizes <b>H2 Feedback</b>"]
    end

    S1_BRIEF --> DOMAIN & BALANCE & FEAT & QUAL & AUG
    DOMAIN & BALANCE & FEAT & QUAL & AUG -->|Proposals| SHERLOCK
    SHERLOCK --> ARBITRATE --> H1 --> TRANSFORM_EXEC --> DF_PROC

    DF_PROC --> STRAT & ANAL
    STRAT & ANAL --> DEBATE --> NESTED_OPTUNA --> OOF_POOL --> ENS --> FINALIST

    FINALIST --> MISMATCH --> CEILING --> TAU
    TAU -- "CONTINUE_LOOP" --> ESCALATE
    ESCALATE -->|DataHypothesis H2| SHERLOCK
    TAU -- "TARGET / BUDGET" --> S_FREEZE["<b>Finalist Freeze</b><br/>Proceeds to Confirmation"]

    class SHERLOCK,DOMAIN,BALANCE,FEAT,QUAL,AUG,STRAT,ANAL,DEBATE,ESCALATE council
    class ARBITRATE,TRANSFORM_EXEC,NESTED_OPTUNA,ENS,MISMATCH,CEILING,TAU executor
    class H1,DF_PROC,OOF_POOL,FINALIST,S_FREEZE,S1_BRIEF artifact
```

---

## 4. Formal System Policies, Operators & Mathematical Controls

### 4.1. Scientific Data Custody Protocol
| Partition | Share | Visibility | Invariant |
| :--- | :---: | :--- | :--- |
| **Search Data ($D_{search}$)** | **64%** | Stages 1 through 6 | Used exclusively for feature transforms, cross-validation, and HPO. |
| **Confirmation Data ($D_{conf}$)** | **16%** | Sealed until Freeze | Evaluated **exactly once** on frozen finalist recipe; zero hyperparameter tuning. |
| **Terminal Holdout ($D_{term}$)** | **20%** | Sealed until PASS | Irreversible single evaluation; requires pre-reserved entitlement in `TerminalEvalLedger`. |

---

### 4.2. Closed-Form Deterministic Feature Operators
The `DataTransformExecutor` executes approved plan specifications using strictly closed-form, deterministic operations:

| Pass | Operator | Mathematical Definition | Bounds / Clamp |
| :--- | :--- | :--- | :--- |
| **Pass A** (Row-Local) | `RATIO` | $\frac{x_1}{x_2 + \text{sign}(x_2)\epsilon}$ | Clamped to $[-10^6, 10^6]$ |
| **Pass A** (Row-Local) | `PRODUCT` | $x_1 \cdot x_2$ | Float standard |
| **Pass A** (Row-Local) | `SUM` | $x_1 + x_2$ | Float standard |
| **Pass A** (Row-Local) | `DIFFERENCE` | $x_1 - x_2$ | Float standard |
| **Pass A** (Row-Local) | `NORM_DIFF` | $\frac{x_1 - x_2}{\|x_1\| + \|x_2\| + \epsilon}$ | Range $[-1, 1]$ |
| **Pass A** (Row-Local) | `MISSINGNESS` | $\mathbb{I}[x \text{ is NaN}]$ | Binary $\{0, 1\}$ |
| **Pass B** (Fold-Local) | `GROUP_MINMAX` | $\frac{x - \min(g_{train})}{\max(g_{train}) - \min(g_{train}) + \epsilon}$ | Scale to $[0, 1]$ |
| **Pass B** (Fold-Local) | `FREQUENCY_TIER`| Categorical binning by frequency | $\{\text{rare, low, medium, high}\}$ |
| **Pass B** (Fold-Local) | `GROUP_PERCENTILE`| $\hat{F}_g(x) = \frac{1}{\|g_{train}\|} \sum_{i} \mathbb{I}[x_i \le x]$ | Empirical rank $[0, 1]$ |
| **Pass B** (Fold-Local) | `GROUP_ZSCORE` | $\frac{x - \mu(g_{train})}{\sigma(g_{train}) + \epsilon}$ | Standardized |

---

### 4.3. $\tau$-Controller Decision Tree (7 Ordered Predicates)
The `TauController` evaluates predicates in strict sequential order:

```
Predicate 1: IF (N_used >= MaxEvals AND N_scored == 0)
             --> INCONCLUSIVE_INTRACTABLE (Stop)

Predicate 2: IF (Best_Score >= Target_Score)
             --> TARGET_REACHED (Stop & Promote)

Predicate 3: IF (N_used >= MaxEvals)
             --> RESOURCE_BUDGET_EXHAUSTED (Stop & Promote Best)

Predicate 4: IF (Ceiling - Best_Score <= MDE_noise)
             --> CEILING_REACHED (Stop & Promote Best)

Predicate 5: IF (Best_Score < Confirmation_Floor AND Patience_Exceeded AND Delta_half <= MDE)
             --> FUTILITY (Stop, Record Futility Hash)

Predicate 6: IF (N_scored >= Patience + 1 AND Delta_half <= MDE)
             --> PLATEAU_STOP (Escalate to Stage 3 Neural Lab)

Predicate 7: OTHERWISE
             --> CONTINUE_STAGE2_HPO_LOOP (Proceed to Next Iteration)
```

---

### 4.4. Verification, Signal Ceiling & Audit Standards
* **Penalized Model Selection**:
  $$\text{Selection} = \bar{s}_{val} - \lambda(N) \cdot \sigma_{val}, \quad \lambda(N) = \lambda_0 \sqrt{\frac{1000}{\max(N, 50)}}$$
* **Paired Minimum Detectable Effect (MDE)**:
  $$\text{MDE} = (z_{1-\alpha/2} + z_{power}) \sqrt{\left(\frac{1}{n} + \frac{1}{K-1}\right) s_{\Delta}^2} \approx 2.8016 \times \text{SE}_{\Delta}$$
* **Empirical Signal Ceiling**:
  $$ConflictRate = \frac{\text{conflicted\_groups}}{\text{total\_groups}}, \quad \text{Ceiling} = \min\left(1.0, \max\left(0.50, 1.0 - 0.5 \cdot ConflictRate\right)\right)$$
* **Stage 5 Mismatch Audit**:
  * KS, Anderson-Darling, Wasserstein, PSI, and $\chi^2$ with Benjamini-Hochberg FDR at $p < 0.01$.
  * Target correlation $|r| > 0.98$ triggers automatic quarantine for suspected leakage.
* **Stacking Overfit Gate**:
  * Vetoes ensemble if $M < 3$ and improvement $> \max(0.15, 5 \cdot \text{spread}(base))$.
