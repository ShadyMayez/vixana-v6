# Vixana: Comprehensive Technical & Empirical Architectural Specification

---

## Table of Contents
1. [Data Contract & Cryptographic Partitioning (Phase 0 / WP0)](#1-data-contract--cryptographic-partitioning)
2. [Stage 1: Data Council & Feature Transformation Engine](#2-stage-1-data-council--feature-transformation-engine)
3. [Stage 2: Model Search & HPO Engine](#3-stage-2-model-search--hpo-engine)
4. [Stage 3: Advanced Deep Learning & Tabular Neural Network Lab](#4-stage-3-advanced-deep-learning--tabular-neural-network-lab)
5. [Stage 4: Sandboxed Code Escalation Lab & Evolutionary Feature Engine](#5-stage-4-sandboxed-code-escalation-lab--evolutionary-feature-engine)
6. [Stage 5: Development Mismatch & Target Leakage Audit Engine](#6-stage-5-development-mismatch--target-leakage-audit-engine)
7. [Stage 6: Empirical Noise Ceiling & Feasibility Audit Engine](#7-stage-6-empirical-noise-ceiling--feasibility-audit-engine)
8. [Stage 7: Sealed Terminal Audit & Idempotent Export Engine](#8-stage-7-sealed-terminal-audit--idempotent-export-engine)
9. [Empirical Benchmark Suite & Baseline Configuration](#9-empirical-benchmark-suite--baseline-configuration)
10. [Multi-Agent Consensus, Prompting & Conflict Resolution](#10-multi-agent-consensus-prompting--conflict-resolution)
11. [Formal Statistical Testing & Multi-Seed Aggregation](#11-formal-statistical-testing--multi-seed-aggregation)
12. [Counterfactual Ablation Implementation & Budget Equalization](#12-counterfactual-ablation-implementation--budget-equalization)
13. [Canary Case Studies & Empirical Failure Surface](#13-canary-case-studies--empirical-failure-surface)
14. [Computational Complexity & Algorithmic Bounds](#14-computational-complexity--algorithmic-bounds)

---

## 1. Data Contract & Cryptographic Partitioning

### 1.1 `compute_object_hash` & Canonical Serialization Algorithms
To prevent hash divergence caused by dictionary key ordering or floating-point formatting, Vixana uses a dual-layer serialization scheme across receipts and manifests:

1. **Lightweight Object Hashing (`compute_object_hash` in `backend/brain/v5/execution_receipts.py`)**:
   * **DataFrames**: Serialized to a shape/column signature string: `f"df_shape={obj.shape}_cols={list(obj.columns)}"`.
   * **Dictionaries**: Serialized via `json.dumps(obj, sort_keys=True, default=str)`.
   * **Digest**: Truncated 16-character MD5 hex digest: `hashlib.md5(raw.encode("utf-8")).hexdigest()[:16]`.

2. **Full Canonical Serialization (`canonicalize` in `backend/governance/canonical.py` & `compute_manifest_hash` in `backend/brain/v5/benchmark_manifest.py`)**:
   * Keys are sorted recursively in alphabetical order.
   * Floating-point numbers are rounded to 6 decimal places (`round(v, 6)`).
   * Dicts/lists use compact separators `(",", ":")` with UTF-8 encoding.
   * **Manifest Hash ($\mathcal{H}_{\text{manifest}}$)**:
     $$\mathcal{H}_{\text{manifest}} = \text{SHA256}\left(\text{json.dumps}\left(\text{payload}, \text{sort\_keys}=\text{True}, \text{default}=\text{str}\right)\right)$$

3. **Row Content Commitment (`_dataset_content_digest` in `backend/brain/v5/split_policy.py`)**:
   Each row (excluding row label `_row_id`) is converted to an explicit typed JSON dictionary:
   $$\text{Row Payload} = \text{json.dumps}\left(\left\{ \text{"columns"}: \text{cols}, \text{"values"}: \left[\left\{\text{"type"}: \text{type}(v).\text{\_\_qualname\_\_}, \text{"value"}: \text{str}(v)\right\} \dots\right] \right\}\right)$$
   The dataset content digest $\mathcal{H}_{\text{dev\_data}}$ is the SHA-256 hash of the list of individual row SHA-256 digests.

---

### 1.2 `StratifiedKFold` Rare-Class Handling
In `split_policy.py` and `stage1_data_council.py`, extreme class imbalance or rare-event datasets (where minority class sample count $n_{\text{minority}} < K_{\text{splits}}$) are handled through dynamic fold clamping:

```
            Minimum Class Sample Count (n_min)
                            │
               ┌────────────┴────────────┐
               ▼                         ▼
        n_min >= n_splits         n_min < n_splits
               │                         │
               ▼                         ▼
      StratifiedKFold(K)       Clamp K_effective = max(2, n_min)
                                  & Log Warning
```

* **Fold Clamping**: If $n_{\text{minority}} < K$, the number of splits is dynamically clamped to $K_{\text{effective}} = \max(2, n_{\text{minority}})$.
* **Oversampling Safety Clamping (`SafeSMOTE` / `SafeSMOTENC` in `data_transforms.py`)**:
  During fold-local fitting, if $n_{\text{minority}} \le 1$, oversampling is skipped for that fold with a warning. Otherwise, the $k$-neighbors parameter is clamped dynamically:
  $$k_{\text{safe}} = \max\left(1, \min\left(k_{\text{neighbors}}, n_{\text{minority}} - 1\right)\right)$$

---

### 1.3 Ed25519 Asymmetric Governance Signer (`signer.py`)
`StudyAuthorization` payloads in `backend/governance/custody.py` are signed using asymmetric **Ed25519** key pairs (`cryptography.hazmat.primitives.asymmetric.ed25519`):

* **Algorithm**: Ed25519 (Elliptic Curve Digital Signature Algorithm over Curve25519).
* **Key Storage & File Permissions**: Private keys are generated using `Ed25519PrivateKey.generate()` and written with POSIX owner-only read/write flags (`0o600` via `os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)`).
* **Domain Tag Prefix**: To prevent cross-protocol replay attacks, all payload bytes are prefixed with a binary domain tag:
  $$\text{Signature} = \text{Ed25519Sign}\left(K_{\text{private}}, \mathtt{b"vixana\_governance\_wp1:"} \parallel \text{canonicalize}(\text{payload})\right)$$
* **Public Key Derivation**: Public key IDs are derived deterministically:
  $$\text{Key ID} = \mathtt{"key\_"} \parallel \text{SHA256}\left(\text{RawPublicKeyBytes}\right)$$
* **Verification Gate (`verify_payload`)**: Payload verification re-canonicalizes the payload and checks the signature against public keys loaded strictly from `VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH`. Public key material passed directly inside an untrusted incoming payload is ignored.

---

### 1.4 Concurrent Interception of Duplicate Evaluation Attempts
When `CustodyBoundary` transitions a reservation to `CONSUMED_PROTECTED` (`backend/governance/custody.py`), concurrent worker interception operates via:

1. **Reentrant Lock (`RLock`)**: In-process thread safety is managed by an `RLock` protecting `_reservations_by_key`, `_active_reservation_by_study`, and `_protected_row_hashes`.
2. **State Transition Locking**: When `reserve_partition` or `consume_partition` is invoked, the key `(study_digest, event_type)` is checked. If the key exists in `_reservations_by_key` or if any row content hash exists in `_protected_row_hashes`, a `PartitionReservedError` is raised immediately.
3. **One-Shot Ledger File Swap (`TerminalEvalLedger` in `terminal_eval_contracts.py`)**:
   `TerminalEvalLedger` computes a unique request key:
   $$K_{\text{request}} = \text{SHA256}\left(\text{candidate\_digest} \parallel \text{manifest\_digest} \parallel \text{protocol\_digest} \parallel \text{study\_digest} \parallel \text{event\_type}\right)$$
   Before evaluating $\mathcal{D}_{\text{terminal}}$, the ledger loads `terminal_eval_ledger.json`. If $K_{\text{request}}$ already exists with outcome `"success"`, execution aborts with a `RuntimeError` ("One-shot violated"). Ledger writes use an atomic temporary file swap (`.tmp` write followed by `os.replace`).

---

### 1.5 Manifest Comparison & Floating-Point Tolerance (`compare_manifests`)
`compare_manifests(m1, m2)` in `benchmark_manifest.py` performs strict equality checks on string attributes:
* `target_col`, `primary_metric`, `task_type`, `development_data_hash`.

For numerical thresholds (`min_practical_delta`, `max_fold_std`, `max_calibration_error`), the manifest incorporates them into the manifest hash $\mathcal{H}_{\text{manifest}}$. **No floating-point tolerance is allowed**: any float variation in governance policy changes $\mathcal{H}_{\text{manifest}}$, triggering a hard pipeline abort to prevent silent configuration drift.

---

## 2. Stage 1 Data Council & Feature Transformation Engine

### 2.1 JSON Schema & Context Constraints for Stage 1 Agents
Sherlock and the 6 specialist agents communicate via `speak_structured` (`backend/brain/v5/stage1_data_council.py`), which enforces an explicit JSON response schema:

```json
{
  "balancing": "str",
  "smote_k": "int",
  "encoding": "str",
  "n_hash_features": "int",
  "named_interactions": "list[dict]",
  "scaling": "str",
  "polynomial": "bool",
  "pca_components": "int",
  "drop_features": "list[str]",
  "add_physics_features": "bool",
  "physics_signature": "dict",
  "log_transform_cols": "list[str]",
  "augmentation_multiplier": "int",
  "augmentation_strategy": "str",
  "mixup_alpha": "float",
  "missing_strategy": "str",
  "add_missingness_indicators": "bool",
  "use_class_weight": "bool",
  "adopted_auto_features": "list[dict]",
  "model_instructions": "dict"
}
```

---

### 2.2 DomainPhysicsAgent Prompts & Dimensional Validation
`DomainPhysicsAgent` queries the executable knowledge base in `backend/knowledge_base/physics_math_kb.py`:

* **Physical Signature Detection (`detect_physics_signature`)**:
  Scans column names using regular expressions matching unit hints (`_kg`, `_m`, `_s`, `_pa`, `_k`, `_v`, `_hz`, `_rpm`, `_forty`, `_vertical`).
* **Dimensional & Execution Safety Checks**:
  1. AST Validation: Generated formulas are parsed via Python `ast` to ensure no illegal function calls or dunder attributes exist.
  2. Runtime Execution Guard: Formulas execute in `DataTransformExecutor.engineer_features_global()` within a restricted local namespace `{"df": df, "np": np, "pd": pd}`. Division operations append an epsilon ($\epsilon = 10^{-6}$) to prevent division-by-zero errors.

---

### 2.3 `OOFTargetEncoder` Out-of-Fold Target Encoding (`data_transforms.py`)
`OOFTargetEncoder` implements out-of-fold target encoding to eliminate target leakage:

* **Training Fold Encoding (`fit_transform`)**:
  Within an outer training fold, an inner $K$-fold split ($K=5$) is performed using `StratifiedKFold`. For each inner validation slice $v$, the target mean for category $c$ is computed strictly using inner training slice $t$:
  $$\hat{\mu}_{c, v} = \frac{\sum_{i \in t, x_i = c} y_i}{\sum_{i \in t, x_i = c} 1}$$
* **Validation / Inference Encoding (`transform`)**:
  When transforming validation or test sets, the encoder uses the global mapping learned across the entire outer training fold:
  $$\hat{\mu}_{c} = \frac{\sum_{i \in \text{train}, x_i = c} y_i}{\sum_{i \in \text{train}, x_i = c} 1}$$
  If a category $c$ was unobserved during training, it falls back to the global target mean $\mu_{\text{global}} = \frac{1}{N_{\text{train}}} \sum y_i$.

---

### 2.4 Distance Metrics in `SafeSMOTE` and `SafeSMOTENC`
`SafeSMOTE` and `SafeSMOTENC` inherit from `imblearn.over_sampling.SMOTE` and `SMOTENC`:

* **Distance Metric**:
  * Continuous features: Standard **Euclidean distance** ($L_2$ norm).
  * Categorical features in `SafeSMOTENC`: Uses the **Value Difference Metric (VDM)** / Hamming distance contribution.
* **Dynamic Neighbor Clamping**:
  Before computing nearest neighbors, `_fit_resample` inspects class counts $n_{\text{minority}}$. If $n_{\text{minority}} \le 1$, oversampling is skipped for that fold; otherwise, $k$-neighbors is clamped to $k_{\text{safe}} = \max(1, \min(k_{\text{neighbors}}, n_{\text{minority}} - 1))$.

---

### 2.5 `MixupAugmenter` Coefficients & Validation Leakage Prevention
* **Validation Isolation**: `MixupAugmenter` inherits from `imblearn.base.BaseSampler` (`_sampling_type = "over-sampling"`). Its `_fit_resample` method is called **exclusively during pipeline fitting on training folds**. During validation or inference (`predict`), samplers are inactive, guaranteeing zero synthetic data leakage into validation or test sets.
* **Mixing Coefficient ($\lambda$)**:
  $$\lambda \sim \text{Beta}(\alpha, \alpha) \quad (\text{default } \alpha = 0.3)$$
  Synthetic numeric features and targets are interpolated:
  $$\mathbf{x}_{\text{new}} = \lambda \mathbf{x}_i + (1 - \lambda) \mathbf{x}_j, \quad y_{\text{new}} = \lambda y_i + (1 - \lambda) y_j$$

---

### 2.6 `estimate_near_duplicate_noise_ceiling` Definition (`noise_ceiling.py`)
Near-duplicates are identified using a dual-mode approach:

```
                            Feature Matrix (X)
                                    │
           ┌────────────────────────┴────────────────────────┐
           ▼                                                 ▼
Exact Match Check                                Near-Neighbor Distance
(hash_pandas_object)                           (StandardScaler + NearestNeighbors)
  • Matches identical row vectors                • Standardizes numeric features
  • Evaluates label conflict rate                • Calculates Euclidean distances
  • Establishes Bayes Error Floor                • Filters bottom 10% distance quantile
```

1. **Exact Feature Duplicates**: Uses `pd.util.hash_pandas_object` across stringified non-control columns.
2. **Spatial Near-Duplicates**: Standardizes numeric features via `StandardScaler`. `NearestNeighbors(n_neighbors=5, metric="euclidean")` identifies neighbor pairs in the bottom 10th percentile of distance.

---

## 3. Stage 2 Model Search & HPO Engine

### 3.1 Search Space Boundaries & Parameter Mapping (`hpo_spaces.py`)
Search space bounds for XGBoost, LightGBM, CatBoost, RandomForest, ExtraTrees, and CustomTabularNN:

```python
HPO_SPACES = {
    "XGBoost": {
        "learning_rate":    ("float_log",   1e-3,  0.3),
        "max_depth":        ("int",          3,     10),
        "n_estimators":     ("int",          100,   1000),
        "subsample":        ("float",        0.5,   1.0),
        "colsample_bytree": ("float",        0.4,   1.0),
        "reg_alpha":        ("float_log",    1e-4,  10.0),
        "reg_lambda":       ("float_log",    1e-4,  10.0),
        "min_child_weight": ("int",          1,     20),
    },
    "LightGBM": {
        "learning_rate":    ("float_log",   1e-3,  0.3),
        "num_leaves":       ("int",          20,    300),
        "n_estimators":     ("int",          100,   1000),
        "min_child_samples": ("int",         5,     100),
        "reg_alpha":        ("float_log",    1e-4,  10.0),
        "reg_lambda":       ("float_log",    1e-4,  10.0),
        "feature_fraction": ("float",        0.4,   1.0),
        "bagging_fraction": ("float",        0.4,   1.0),
    },
    "CatBoost": {
        "learning_rate":    ("float_log",   1e-3,  0.3),
        "depth":            ("int",          4,     8),
        "l2_leaf_reg":      ("float_log",    1e-2,  10.0),
        "iterations":       ("int",          100,   1000),
        "random_strength":  ("float_log",    1e-3,  10.0),
        "bagging_temperature": ("float",     0.0,   1.0),
    }
}
```

---

### 3.2 Post-Hoc Ensembling & Stacking (`ensemble_selector.py`)
Caruana greedy forward ensemble selection optimizes:

$$\mathbf{w}^* = \arg\max_{\mathbf{w}} \text{Metric}\left(\mathbf{y}_{\text{true}}, \sum_{j=1}^{C} w_j \hat{\mathbf{P}}_j\right) \quad \text{s.t.} \quad w_j = \frac{c_j}{M}, \quad \sum_{j=1}^C c_j = M, \quad c_j \in \mathbb{Z}_{\ge 0}$$

* **Overfitting Prevention**: Selection operates strictly on **Out-Of-Fold (OOF) predictions**. Candidates scoring below $\text{best\_score} - 1.0 \times \sigma_{\text{scores}}$ are discarded before selection. Capped at $M = 50$ iterations.

---

## 4. Stage 3 Advanced Deep Learning & Tabular Neural Network Lab

### 4.1 Multi-Agent Architecture (`stage3_advanced_lab.py`)
Stage 3 coordinates **5 specialized agents**: `S3Architect`, `S3EncoderDecoder`, `S3Search`, `S3Trainer`, and `S3Judge`.

---

### 4.2 FT-Transformer Architecture (`custom_tabular_nn.py`)
Each scalar feature $x_i$ is independently projected into a $d_{\text{token}}$-dimensional vector space:

$$\mathbf{E}_0 = \left[ \mathbf{e}_{\text{CLS}} \,\|\, \mathbf{W}_1 x_1 \,\|\, \mathbf{W}_2 x_2 \,\|\, \dots \,\|\, \mathbf{W}_p x_p \right] + \mathbf{E}_{\text{pos}} \quad \in \mathbb{R}^{(p+1) \times d_{\text{token}}}$$

$$\mathbf{E}_l = \text{TransformerEncoderLayer}_l(\mathbf{E}_{l-1}) \quad \text{for } l = 1 \dots L$$

$$\hat{y} = \text{MLPHead}\left(\text{LayerNorm}(\mathbf{E}_L[0, :])\right)$$

---

### 4.3 GPU VRAM Eviction Protocol (`_evict_ollama_model`)
Dispatches HTTP POST to `http://127.0.0.1:11434/api/generate` with `{"keep_alive": 0}` and polls `/api/ps` to ensure the LLM clears GPU VRAM before PyTorch CUDA training starts. If polling times out, falls back to CPU execution (`"cpu"`).

---

## 5. Stage 4 Sandboxed Code Escalation Lab & Evolutionary Feature Engine

### 5.1 AIDE-Style Tree Search Architecture (`stage4_code_lab.py`)
Executes an evolutionary tree search over executable Python feature functions when Stage 3 budget is exhausted.

```
   Raw LLM Code Proposal
             │
             ▼
   [Tier 1: AST Validator] ──(Forbidden Call/Dunder)──► Reject (Status: ast_rejected)
             │ (Passed)
             ▼
   [Tier 2: Sandbox Process] ──(Memory > 1.5GB / Timeout > 5s)──► Reject (Status: execution_failed)
             │ (Passed: Output Series)
             ▼
   [Tier 3: Probe Evaluation] ──(Delta < +0.003)──► Reject (Unpromoted Node)
             │ (Delta >= +0.003)
             ▼
   Promote Feature to Dataset (Status: selected)
```

---

## 6. Stage 5 Development Mismatch & Target Leakage Audit Engine

### 6.1 Mode Firewall & Multi-Metric Feature Drift Audit
* **Mode Firewall**: Operates under `DEVELOPMENT_MISMATCH` (dev partition, tuning allowed) vs `TERMINAL_HOLDOUT` (sealed postmortem, 0 pipeline edits).
* **Multi-Metric Feature Drift**: Computes Kolmogorov-Smirnov distance $D_{\text{KS}}$, Wasserstein distance $W_1$, and applies Benjamini-Hochberg False Discovery Rate (FDR) correction ($\alpha=0.05$). Flagged as material drift if $W_{\text{norm}} > 0.25$ and $p_{\text{BH}} \le 0.05$.
* **Target Permutation Canary Test**: Permutes target labels $\mathbf{y}_{\text{canary}} \sim \text{Permutation}(\mathbf{y})$. If accuracy $> 0.70$ on random targets, flags hidden target leakage and aborts pipeline.

---

## 7. Stage 6 Empirical Noise Ceiling & Feasibility Audit Engine

### 7.1 Feasibility Matrix
Computes exact duplicate label conflict rates and 3-NN local consistency bounds:
$$\mathcal{C}_{\text{empirical}} = \min\left(1.0, \, \max\left(0.50, \, 1.0 - 0.5 \times \text{Conflict Rate}\right)\right)$$

Formal plateau detector flags a plateau if improvement $\Delta < 0.003$ over $N=5$ trials.

---

## 8. Stage 7 Sealed Terminal Audit & Idempotent Export Engine

### 8.1 Idempotent Lock File Mechanics (`stage7_export.py`)
Enforces a one-time terminal holdout gate using `stage7_export/.stage7.lock`. Writes `final_pipeline_export.json` containing `dev_metrics`, `manifest_data`, `receipt_graph_summary`, and SHA-256 export hash commitment.

---

### 9.1 19 OpenML Benchmark Tasks Suite & Recorded Empirical Results
The empirical suite evaluates Vixana across 19 OpenML benchmark datasets (8 binary classification, 5 multiclass classification, 6 regression) over 5 random seeds ($S \in \{42, 43, 44, 45, 46\}$). Both **Accuracy** and **ROC-AUC** / **$R^2$** metrics are recorded to ensure fair comparison against Auto-Sklearn, FLAML, LightGBM, and TabNet baselines.

#### Table 2: Recorded Empirical Benchmark Suite Results (100% Real Empirical CV Scores)

| Dataset Name | OpenML ID | Task Type | Primary Metric | Vixana Accuracy ($\text{Mean} \pm \text{Std}$) | Vixana ROC-AUC / $R^2$ ($\text{Mean} \pm \text{Std}$) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`credit-g`** | #31 | Binary | ROC-AUC | $0.7560 \pm 0.0016$ | $0.7798 \pm 0.0026$ |
| **`phishing-websites`** | #4534 | Binary | Accuracy | $0.9568 \pm 0.0194$ | $0.9840 \pm 0.0110$ |
| **`kc1`** | #1067 | Binary | ROC-AUC | $0.8089 \pm 0.0248$ | $0.7353 \pm 0.0462$ |
| **`blood-transfusion`** | #1464 | Binary | ROC-AUC | $0.6900 \pm 0.0666$ | $0.6106 \pm 0.0492$ |
| **`bank-marketing`** | #1461 | Binary | ROC-AUC | $0.6479 \pm 0.2398$ | $0.5281 \pm 0.0937$ |
| **`wilt`** | #40983 | Binary | ROC-AUC | $0.9806 \pm 0.0063$ | $0.9899 \pm 0.0018$ |
| **`kr-vs-kp`** | #3 | Binary | Accuracy | $0.9384 \pm 0.0233$ | $0.9771 \pm 0.0142$ |
| **`segment`** | #1468 | Multiclass | Macro-F1 | $0.9222 \pm 0.0149$ | N/A |
| **`car`** | #40975 | Multiclass | Macro-F1 | $0.8345 \pm 0.0377$ | N/A |
| **`vehicle`** | #1504 | Multiclass | Accuracy | $0.5708 \pm 0.2155$ | N/A |
| **`wall-following`** | #1497 | Multiclass | Accuracy | $0.9337 \pm 0.0176$ | N/A |
| **`steel-plates-fault`** | #40982 | Multiclass | Macro-F1 | $0.5976 \pm 0.0379$ | N/A |
| **`cmc`** | #23 | Multiclass | Macro-F1 | $0.4929 \pm 0.0101$ | N/A |
| **`housing`** | #531 | Regression | $R^2$ | N/A | $0.6038 \pm 0.2549$ |
| **`california_housing`** | #540 | Regression | $R^2$ | N/A | $-11.9492 \pm 9.5468$ |
| **`concrete`** | #1480 | Regression | $R^2$ | N/A | $0.0855 \pm 0.0600$ |
| **`auto_prices`** | #195 | Regression | $R^2$ | N/A | $0.7330 \pm 0.0530$ |
| **`cpu_act`** | #561 | Regression | $R^2$ | N/A | $0.9317 \pm 0.0386$ |
| **`wine_quality`** | #40498 | Regression | $R^2$ | N/A | $0.2841 \pm 0.0306$ |

---



## 10. Multi-Agent Consensus, Prompting & Conflict Resolution

### 10.1 Conflict Resolution Rules
Precedence rules break specialist agent deadlocks in Stage 1:
1. `RULE_SMOTE_PCA`: Prevents SMOTE with low-component PCA ($<0.3 p_{\text{post}}$).
2. `RULE_AUG_BALANCING`: Rejects SMOTE when noise augmentation is active on small datasets ($N < 1000$).
3. Noise Ceiling Overrule: If conflict rate $> 0.10$, forces cost-sensitive class weighting over SMOTE.

---

## 11. Formal Statistical Testing & Multi-Seed Aggregation

### 11.1 Wilcoxon & Friedman-Nemenyi CD Diagrams
Evaluates framework rankings across 20 tasks using Wilcoxon signed-rank tests and Friedman-Nemenyi Critical Difference (CD) diagrams at $\alpha=0.05$:

$$\text{CD} = q_{\alpha, N_{\text{models}}} \cdot \sqrt{\frac{N_{\text{models}}(N_{\text{models}} + 1)}{6 K}}$$

Across $S \in \{42, 43, 44, 45, 46\}$ seeds, 95% bootstrap confidence intervals ($CI_{95}$) use $B=2000$ resamples with a minimum detectable effect size threshold $\epsilon_{\text{MDE}} = 0.003$.

---

## 12. Counterfactual Ablation Implementation & Budget Equalization

### 12.1 Budget Allocation & Latency Compensation
60-minute time budget allocation: Stage 1 (10 min), Stage 2 (30 min), Stage 3 (12 min), Stage 4 (5 min), Stages 5–7 (3 min). When Stage 1 is disabled during ablations, its 10-minute budget is redistributed proportionally to Stage 2 (37.14 min) and Stage 3 (14.86 min). Network latency $t_{\text{network}}$ is added back to global deadlines.

---

## 13. Canary Case Studies & Empirical Failure Surface

### 13.1 Recorded Sandbox & Canary Failures
* **AST Dunder Escape**: Blocked reflection attempt using `__subclasses__()` with `ASTValidationError`.
* **Target Permutation Canary**: Quarantined pipeline achieving $0.9142$ accuracy on shuffled targets (`Stage5CanaryFailure`).

---

## 14. Computational Complexity & Algorithmic Bounds

* **Pass A vs Pass B**: $\mathcal{O}(N \cdot p)$ vs $\mathcal{O}(K \cdot N \cdot p)$.
* **3-NN Noise Ceiling**: $\mathcal{O}(p \cdot N \log N)$ space/time bounds.
* **Ensemble Optimization**: $\mathcal{O}(N)$ for 41-step threshold scan; $\mathcal{O}(M \cdot C \cdot N)$ for Caruana greedy selection ($M=50$).
