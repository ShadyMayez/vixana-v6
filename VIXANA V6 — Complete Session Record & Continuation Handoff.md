# VIXANA V6 — COMPLETE SESSION RECORD & CONTINUATION HANDOFF

**Document purpose:** Permanent handoff record for continuing Vixana V6 in a new ChatGPT/Antigravity session.

**State date:** September 30, 2026

**Primary repository used by Antigravity:**  
`~/Vixana-V6-automl`

**Working branch reported during development:**  
`v6/automl-next`

---

# 1. PURPOSE OF THIS DOCUMENT

This document records the major architecture decisions, experiments, failures, corrections, verification gates, fine-tuning work, dataset evolution, and current state reached during this ChatGPT session.

It is intended to be sufficient context for a completely new ChatGPT session.

Important distinction:

- Information labeled as an Antigravity result was reported by Antigravity and pasted into this conversation.
- This document does not independently inspect the local repository.
- Do not silently assume a reported experiment completed unless completion was explicitly reported.
- Preserve historical artifacts rather than rewriting history.

---

# 2. THE MOST IMPORTANT ARCHITECTURAL DISTINCTION

Vixana has TWO different systems that must never be confused.

## A. OFFLINE DEVELOPMENT / TRAINING

This includes:

- developing Vixana itself;
- building the Modeling Qwen;
- building fine-tuning corpora;
- QLoRA;
- shadow evaluation;
- prompt development;
- external AutoML evidence collection;
- validator-correction datasets;
- testing;
- benchmarking;
- model deployment.

This work happens during Vixana development.

It does **NOT** happen whenever a Vixana user uploads a dataset.

## B. NORMAL VIXANA AUTOML RUNTIME

Once Vixana is deployed, a user uploads a dataset and Vixana uses the already-trained Modeling/Data agents.

There is:

**NO per-user fine-tuning.**

There is:

**NO QLoRA training for every uploaded dataset.**

There is:

**NO rebuilding the Modeling Qwen every time.**

The fine-tuned Qwen is a component of Vixana, not a training job performed for each AutoML request.

---

# 3. FINAL USER-FACING VIXANA RUNTIME ARCHITECTURE

The intended runtime pipeline is:

```text
VIXANA V6 — USER RUNTIME PIPELINE

1. USER INPUT
   │
   ├── Dataset
   ├── Target column
   └── Optional constraints
       ├── time
       ├── RAM
       ├── CPU
       └── metric
   │
   ▼
2. DATA INTAKE + SAFETY
   │
   ├── Schema validation
   ├── Dataset integrity
   ├── Leakage checks
   └── Train/evaluation custody
   │
   ▼
3. DATASET PROFILER
   │
   ├── Column types
   ├── Missingness
   ├── Cardinality
   ├── Distributions
   ├── Skew / quantiles
   ├── Target properties
   ├── Dataset size
   └── Memory / representation estimates
   │
   ▼
   DatasetProcessingProfile
   │
   ▼
4. DATA / PREPROCESSING QWEN
   │
   ├── Reads sanitized dataset profile
   ├── Reads task type
   ├── Reads resource budget
   ├── Reads allowed preprocessing operators
   └── Proposes bounded PreprocessingPrograms
   │
   │
   │ QWEN PROPOSES ONLY.
   │ IT DOES NOT EXECUTE PYTHON.
   ▼
5. PREPROCESSING COMPILER / SAFETY GATE
   │
   ├── Registered operator?
   ├── Correct types?
   ├── Correct ordering?
   ├── Memory safe?
   ├── Leakage safe?
   ├── Resource safe?
   └── Deterministic?
   │
   ├── invalid → reject + record reason
   │
   └── valid
       ▼
6. SAFE PREPROCESSING EXECUTION
   │
   ├── Fold-local fitting
   ├── Imputation
   ├── Scaling
   ├── Encoding
   ├── Dimensionality operations
   └── Feature lineage
   │
   ▼
7. PREPROCESSING OOF EXPERIMENTS
   │
   ├── Candidate A
   ├── Candidate B
   ├── Candidate C
   ├── ...
   │
   ├── OOF evidence
   ├── Probe models
   ├── Resource cost
   └── Failure evidence
   │
   ▼
8. PREPROCESSING SURVIVOR SET
   │
   ▼
9. FINE-TUNED MODELING QWEN
   │
   ├── DatasetProcessingProfile
   ├── Preprocessing survivors
   ├── Task / metric
   ├── Learner capabilities
   ├── Hyperparameter contracts
   └── Resource limits
   │
   │
   │ QWEN PROPOSES ONLY.
   │ IT DOES NOT RANK OR EXECUTE MODELS.
   ▼
10. MODELING COMPILER
    │
    ├── Learner registered?
    ├── Task compatible?
    ├── Sparse/dense compatible?
    ├── Hyperparameters legal?
    ├── Resource safe?
    ├── Probability support?
    ├── Seed valid?
    └── Preprocessing identity valid?
    │
    ├── invalid → reject + record
    │
    └── valid
        ▼
11. SAFE MODEL EXECUTION
    │
    ├── Isolated fitting
    ├── Deterministic seeds
    ├── Thread controls
    ├── Memory limits
    ├── Prediction validation
    ├── Serialization
    └── Artifact lineage
    │
    ▼
12. JOINT AUTOML SEARCH
    │
    │ preprocessing
    │      ×
    │ model
    │      ×
    │ hyperparameters
    │
    ├── Inner-CV / OOF evaluation
    ├── Bounded HPO
    ├── Failure recording
    ├── Resource recording
    └── Metric evidence
    │
    ▼
13. MODEL EXPERIMENT LEDGER
    │
    ├── Tried candidates
    ├── Failures
    ├── Successful candidates
    ├── OOF scores
    ├── Runtime telemetry
    ├── Resource telemetry
    └── Exact identities
    │
    ▼
14. FINALIST SELECTION
    │
    ├── Empirical OOF evidence
    ├── Stability
    ├── Resource constraints
    └── Deterministic ranking
    │
    ▼
15. OPTIONAL ADVANCED AUTOML
    │
    ├── Bagging
    ├── OOF ensembles
    ├── Stacking
    └── Weighted ensembles
    │
    ▼
16. WINNING PIPELINE
    │
    ├── FrozenPreprocessingRecipe
    ├── FrozenModelingRecipe
    ├── Exact hyperparameters
    ├── Exact seeds
    └── Feature/model lineage
    │
    ▼
17. LOCKED FINAL REFIT
    │
    │ Rebuild exact winner on permitted training data.
    │
    │ NO MORE:
    │ ✗ LLM modifications
    │ ✗ searching
    │ ✗ HPO
    │ ✗ preprocessing changes
    │
    ▼
18. DEPLOYMENT / INFERENCE BUNDLE
    │
    ├── preprocessing pipeline
    ├── trained model / ensemble
    ├── schema
    ├── class ordering
    ├── feature lineage
    ├── model configuration
    ├── cryptographic identities
    └── inference metadata
    │
    ▼
19. USER PROVIDES NEW ROWS
    │
    raw data
      ↓
    frozen preprocessing
      ↓
    trained model
      ↓
    predictions
    │
    ▼
20. FINAL USER OUTPUT
    │
    ├── Best trained pipeline
    ├── Predictions
    ├── Validation / OOF performance
    ├── Selected preprocessing
    ├── Selected model
    ├── Hyperparameters
    ├── Feature lineage
    ├── Runtime/resource information
    ├── Reproducibility information
    ├── Deployable model bundle
    └── Human-readable AutoML report
```

Again:

**Fine-tuning is not inside this per-dataset runtime pipeline.**

---

# 4. CORE AGENT AUTHORITY LAW

The central architectural law established during this session is:

```text
AGENT PROPOSES
      ↓
DETERMINISTIC SYSTEM VALIDATES
      ↓
DETERMINISTIC SYSTEM EXECUTES
      ↓
EMPIRICAL OOF EVIDENCE DECIDES
```

The LLM is never authoritative.

It has:

- no arbitrary Python execution;
- no worker-process authority;
- no ranking authority;
- no metric authority;
- no complexity authority;
- no outer-evaluation access;
- no permission to bypass the compiler;
- no permission to silently alter parameter constraints.

---

# 5. VERIFICATION AND RECOVERY POLICY

This was explicitly added because of the question:

> What happens if something illegal/unverified appears? Does it loop?

The answer became a formal architecture.

## Class 1 — Recoverable Agent Proposal Failure

Examples:

- malformed schema;
- invalid learner;
- invalid hyperparameter;
- out-of-range parameter;
- unknown survivor;
- malformed proposal.

Behavior:

```text
Proposal
   ↓
Validator
   ↓
Rejected
   ↓
Structured AgentProposalFeedback
   ↓
Qwen correction attempt
```

Maximum correction rounds:

**3**

There is never an infinite correction loop.

There is also:

**NO SILENT CLIPPING.**

If Qwen proposes an illegal value, Vixana rejects it instead of secretly changing it.

---

## Class 2 — Recoverable Model/Runtime Failure

Examples:

- worker crash;
- OOM;
- timeout;
- serialization failure;
- prediction-contract failure.

Behavior:

- record failure;
- deterministic fallback where allowed;
- or skip candidate;
- continue search safely.

---

## Class 3 — HARD SCIENTIFIC STOP

Examples:

- outer-evaluation leakage;
- split-custody violation;
- incomplete OOF coverage;
- duplicate/missing OOF rows;
- digest corruption;
- evidence identity corruption.

Behavior:

```text
HARD SCIENTIFIC STOP
        ↓
IMMEDIATE TERMINATION
```

There is:

- no retry;
- no agent correction;
- no fallback;
- no attempt to “repair” scientific-integrity violations.

---

# 6. MODELING FOUNDATION 3

Foundation-3 established deterministic modeling search.

Important architecture:

## Dual identities

### candidate_digest

Identifies the proposal semantics.

Includes concepts such as:

- preprocessing identity;
- learner;
- hyperparameters;
- seed;
- task/output contract.

It deliberately does not identify the evaluation environment.

### evaluation_digest

Identifies the actual empirical experiment.

Includes:

- candidate_digest;
- dataset fingerprint;
- outer-train fingerprint;
- exact inner-CV manifest;
- metric contract;
- evaluation protocol.

Deduplication therefore uses:

**evaluation_digest**

not candidate_digest alone.

This prevents two evaluations under different data partitions or metrics from being incorrectly treated as identical.

---

## Complete OOF

Primary selection is based on reconstructed complete OOF predictions covering every permitted outer-train row.

Required:

- 100% coverage;
- no duplicates;
- no missing rows.

Incomplete OOF evidence fails closed.

---

## Deterministic ranking

The ranking cascade became:

1. primary complete-OOF metric;
2. fold metric standard deviation;
3. server-declared static complexity;
4. candidate digest lexicographic tie-break.

Measured runtime/RSS does not determine scientific ranking.

---

## Search/refit separation

Search finishes first.

Then the selected result becomes an immutable:

`FrozenModelingRecipe`

Only afterward may locked refit happen.

Outer evaluation remains quarantined from search.

Reported verification:

- Foundation-3 dedicated tests: 26/26
- Regression baseline at that point: 193/193

Human architectural review subsequently accepted Foundation-3.

---

# 7. MODELING FOUNDATION 4

Foundation-4 formalized the LLM boundary before connecting a real Qwen model.

Major components:

## ModelingAgentProposal

Closed schema.

Allowed proposal concepts:

- proposal_id;
- learner_id;
- preprocessing_program_id;
- hyperparameters;
- limited metadata such as seed/rationale/round.

Unauthorized fields fail closed.

Examples of fields the agent cannot control:

- declared_complexity;
- evaluation_digest;
- candidate_digest;
- cv_score;
- execution code.

---

## Server-side complexity authority

The agent cannot declare its own complexity.

Complexity is computed deterministically by Vixana.

---

## AgentProposalLedger

Append-only history of:

- accepted proposals;
- rejected proposals;
- reasons;
- correction trajectories.

This was also identified as useful future fine-tuning evidence.

---

## Information quarantine

The ModelingAgentContext must not expose:

- outer_eval;
- holdout labels;
- raw split arrays;
- unsafe row identities;
- filesystem paths.

Reported result:

- 30/30 dedicated gates passed.
- Full baseline: 223/223.

At this stage:

- Modeling LLM integrated: NO
- Qwen loaded: NO

This was intentional.

---

# 8. FOUNDATION 5 — REAL MODEL INTEGRATION

The chosen model became fixed.

## ONLY MODEL TO USE

Runtime Ollama model:

`qwen2.5-coder:3b-instruct-q4_K_M`

Reported size:

~1.9 GB

Reported Ollama digest:

`f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`

For QLoRA training, the trainable Hugging Face counterpart is:

`Qwen/Qwen2.5-Coder-3B-Instruct`

Earlier discussion considered Qwen3 4B as an alternate.

That idea was later rejected by user decision.

**Do not switch to Qwen3.**

---

# 9. FOUNDATION 5.2 — DETERMINISTIC PROMPT PROTOCOL

Protocol:

`vixana.v6.modeling-agent-prompt/1.0`

Properties:

- deterministic prompt compilation;
- canonical ordering;
- no timestamps/UUID contamination;
- no system-state leakage;
- sanitized context;
- survivor contracts;
- learner bounds;
- structured previous-round feedback;
- prompt SHA-256 identity;
- no outer_eval;
- no filesystem paths;
- no runtime telemetry;
- no STUB learners.

Hard scientific stop feedback cannot be converted into a correction prompt.

Reported results:

- dedicated protocol gates: 33/33;
- regression: 311/311.

No Qwen inference was performed in this milestone.

---

# 10. FOUNDATION 5.3 — OLLAMA TRANSPORT

Implemented reported component:

`ollama_qwen_client.py`

Key rules:

- local loopback only;
- `127.0.0.1`, `localhost`, or `::1`;
- no remote arbitrary Ollama host;
- no subprocess;
- no shell;
- no automatic model pull;
- exact model identity verification.

Runtime discovery used Ollama endpoints including:

- `/api/version`
- `/api/tags`
- `/api/show`

Generation uses server-owned parameters.

Initial generation policy:

```text
temperature = 0.0
top_p = 1.0
seed = 42
stream = false
num_predict = bounded
JSON output mode
```

Truth-first reproducibility rule:

Do not claim guaranteed bitwise identical LLM generation across all hardware.

Instead record:

- runtime identity;
- prompt digest;
- generation configuration;
- raw-response digest.

Reported verification:

- 41/41 hermetic tests;
- 2/2 live Ollama tests;
- 352/352 regression suite.

---

# 11. FOUNDATION 5.4 — REAL QWEN PROPOSAL PROVIDER

Implemented reported component:

`qwen_modeling_proposal_provider.py`

Pipeline:

```text
ModelingAgentContext
      ↓
ModelingAgentPromptCompiler
      ↓
OllamaQwenClient
      ↓
raw untrusted response
      ↓
ProposalValidator
      ↓
accepted/rejected proposal
```

Foundation-4 `ProposalValidator` remained the only semantic authority.

Maximum correction rounds:

**3**

Semantic duplicates were detected independently of rationale/proposal ID.

Reported results:

- 55/55 dedicated gates;
- 1/1 live Qwen provider test;
- 407/407 regression suite.

At this point:

- real Qwen proposals: YES;
- Qwen search authority: NONE;
- Qwen execution authority: NONE;
- AutoML search using Qwen: not yet enabled.

---

# 12. GPU POLICY

User made an explicit project decision:

**LLM inference and fine-tuning should run on the GPU whenever this development path is being executed.**

Target hardware reported:

**NVIDIA GeForce GTX 1650 — 4 GB VRAM**

Reported GPU verification:

- Ollama model: 100% GPU;
- approximately 2,389 MiB VRAM during inference;
- GPU utilization observed;
- CUDA available;
- PyTorch environment:
  `2.6.0+cu124`;
- CUDA device capability reported `(7,5)`.

Training policy:

**Zero CPU model offload.**

CPU can naturally perform normal orchestration/data loading, but model-layer offloading from GPU to CPU was explicitly not desired for these QLoRA experiments.

---

# 13. ORIGINAL UNTUNED QWEN BASELINE

Before fine-tuning, the raw Qwen model was evaluated against Vixana's strict proposal protocol.

Reported baseline:

```text
Proposal validity rate:       0.0%
Validator acceptance rate:    0.0%
Correction exhaustion rate:   100.0%
Hard scientific violations:   0
Outer-eval leakage:            0
Generation speed:              ~60.39 tokens/sec
GPU memory:                    ~2,389 MiB
```

Interpretation reached in this session:

The general Qwen model could generate text/code but did not yet reliably understand:

- Vixana's closed proposal grammar;
- valid learner IDs;
- preprocessing survivor IDs;
- exact hyperparameter contracts;
- correction protocol.

This became the empirical motivation for fine-tuning.

---

# 14. FINE-TUNING DATA STRATEGY — IMPORTANT CORRECTION

Initially there was discussion of generating training examples from Vixana's own experiments.

The user rejected relying on this alone because:

> We do not yet know whether Vixana itself is good enough to serve as the teacher.

This led to a major strategy change.

The corpus should combine:

1. independent external empirical AutoML evidence;
2. Vixana execution used as a verification/bridge mechanism;
3. deterministic validator correction trajectories.

Vixana must not simply teach itself arbitrary opinions.

---

# 15. FOUNDATION 5.6A — EXTERNAL AUTOML EVIDENCE AUDIT

Antigravity reported inspecting:

- OpenML;
- TabRepo / TabArena;
- HPO-B;
- YAHPO Gym;
- AutoML Benchmark;
- ASlib.

Primary sources selected:

## OpenML

Useful for genuine runs containing:

- datasets;
- algorithms;
- configurations;
- metrics;
- task diversity.

## TabRepo / TabArena

Useful for:

- tabular benchmark results;
- HPO configurations;
- CatBoost;
- ExtraTrees;
- empirical performance evidence.

Antigravity reported that substantial external evidence existed, including more than 150,000 OpenML runs matching Vixana learners and a very large TabRepo evaluation corpus.

Treat these counts as **Antigravity-reported findings**, not independent verification performed by this ChatGPT document.

---

# 16. ANTI-SUBSTITUTION LAW

A critical law was established.

External algorithms must never be silently renamed as Vixana algorithms.

Examples:

```text
xgboost       ≠ hist_gradient_boosting
lightgbm      ≠ hist_gradient_boosting
random_forest ≠ extra_trees
```

Only exact compatible mappings may become positive targets.

Vixana executable learners at this stage:

```text
logistic_regression
ridge_regression
catboost
extra_trees
hist_gradient_boosting
```

Unsupported algorithms are evidence for quarantine/audit, not silently transformed targets.

---

# 17. FOUNDATION 5.6B — FIRST CONVERTED CORPUS

The first conversion corpus was intentionally small.

Reported accepted examples:

```text
Total accepted:      48
Train:               30
Validation:          11
Held-out test:        7
```

Evidence mixture:

```text
External empirical: 15
Vixana bridge:       12
Validator correction: 21
```

Target validation rate:

**100%**

Reported token maximum:

**1773**

No 2048-token truncation.

This dataset was enough for a smoke experiment.

It was explicitly recognized as **not sufficient for a serious final production fine-tune**.

---

# 18. FOUNDATION 5.7 — FIRST GPU QLORA EXPERIMENT

This was the first real proof that fine-tuning could improve Vixana proposal behavior.

Model:

`Qwen/Qwen2.5-Coder-3B-Instruct`

Training technique:

- 4-bit NF4;
- double quantization;
- QLoRA;
- LoRA r = 8;
- alpha = 16;
- seven projection matrices.

Reported trainable parameters:

`14,966,784 / 1,713,639,424`

approximately:

`0.8734%`

Reported peak VRAM:

`3,292.1 MB`

Reported zero CPU model offload.

Loss:

```text
Step 1:  1.4307
Step 12: 0.5898
Step 25: 0.3242

Validation loss: 0.3534
```

Held-out test:

```text
6 / 7 accepted
= 85.71% validator acceptance

1 / 7 failed
= malformed/repetition issue
```

Baseline had been 0%.

Therefore the smoke experiment provided evidence that the fine-tuning direction was useful.

However:

**7 held-out examples are far too few for a strong generalization claim.**

This result was treated as proof-of-concept, not final scientific validation.

---

# 19. MODE COLLAPSE DISCOVERED

Foundation-5.7 exposed an important problem:

Most successful held-out proposals selected CatBoost.

This suggested learner mode collapse.

The next corpus therefore needed deliberate learner and survivor diversity.

---

# 20. FOUNDATION 5.8 — LARGE CORPUS EXPANSION ATTEMPT

Antigravity generated a reported corpus containing:

```text
Total:       5,042
Train:       4,081
Validation:    508
Held-out:      453
```

Reported learner distribution:

```text
logistic_regression:      1,275
catboost:                 1,272
hist_gradient_boosting:   1,215
extra_trees:                741
ridge_regression:           539
```

Maximum learner share:

~25.29%

This fixed the obvious CatBoost distribution collapse.

Reported token corpus:

```text
Total corpus tokens:   8,551,017
Training tokens:       6,918,740
Max sequence:          1,813
2048 truncation:       0%
```

A 500-example human-review sample and 100 complete examples in the milestone report were requested.

This was important because automated validation alone was judged insufficient.

---

# 21. WHY 5,042 VALID EXAMPLES WERE STILL NOT AUTOMATICALLY TRUSTED

A key lesson from this session:

```text
ProposalValidator PASS
≠
Empirically good AutoML training example
```

The validator can prove things such as:

- legal schema;
- legal learner;
- legal survivor;
- legal hyperparameters.

It cannot automatically prove that the chosen configuration is scientifically good for that dataset.

Therefore the corpus needed stronger evidence provenance.

This caused additional review/remediation rather than immediately launching the final fine-tune.

---

# 22. DATASET_V4 — INDEPENDENTLY VERIFIED SMALL CORPUS

The remediation process eventually produced a much smaller but substantially more strictly verified corpus:

**dataset_v4**

Reported final distribution:

```json
{
  "total_examples": 160,
  "split_distribution": {
    "train": 122,
    "validation": 22,
    "held_out_test": 16
  },
  "type_distribution": {
    "TYPE_A_PROPOSAL": 80,
    "TYPE_B_CORRECTION": 80
  }
}
```

Learners:

```text
catboost:                  32
logistic_regression:       42
extra_trees:               32
hist_gradient_boosting:    32
ridge_regression:          22
```

Survivors:

```text
surv_std_scaler_imputer:              60
surv_target_encoder_minmax:           80
surv_native_categorical_passthrough:  20
```

All three survivor families are represented.

All five executable learners are represented.

---

# 23. DATASET_V4 LEARNER × SURVIVOR COVERAGE

Reported matrix:

```text
catboost
  std_scaler_imputer:             12
  native_categorical:             10
  target_encoder_minmax:          10

logistic_regression
  std_scaler_imputer:             16
  target_encoder_minmax:          26

extra_trees
  std_scaler_imputer:             12
  target_encoder_minmax:          20

hist_gradient_boosting
  target_encoder_minmax:          10
  std_scaler_imputer:             12
  native_categorical:             10

ridge_regression
  target_encoder_minmax:          14
  std_scaler_imputer:              8
```

Later handoff reported:

**12/12 intended learner × survivor bindings successfully executed real fit/predict verification.**

---

# 24. DATASET_V4 CORRECTION COVERAGE

The 80 Type-B examples cover failure classes including:

```text
STUB_LEARNER_NOT_AVAILABLE:       12
PARSE_OR_SCHEMA_ERROR:            23
UNKNOWN_PREPROCESSING_PROGRAM:    12
PARAMETER_BELOW_MIN:              11
INVALID_CHOICE:                    6
PARAMETER_ABOVE_MAX:              11
UNKNOWN_HYPERPARAMETER:            5
```

These examples are intended to teach Qwen not only to propose valid candidates but also to repair rejected proposals using Vixana's real structured feedback.

---

# 25. DATASET_V4 TOKENIZATION

Tokenizer:

`Qwen/Qwen2.5-Coder-3B-Instruct`

Reported census:

```text
Examples: 160

Training tokens:
207,248

Total corpus tokens:
272,100

Prompt:
mean 1562.2
p50 1546
p90 1645
p95 1655
p99 1659
max 1660

Assistant:
mean 138.5
p50 133
p90 169
p95 172
p99 179
max 181

Combined:
mean 1700.6
p50 1691
p90 1765
p95 1775
p99 1777
max 1779

Truncation at 2048:
0.0%
```

---

# 26. DATASET_V4 RELEASE-GATE RESULT

The later independent handoff reported that dataset_v4 passed its release gate.

Reported evidence:

- 160 total examples;
- 122 train;
- 22 validation;
- 16 held-out;
- 80 Type-A;
- 80 Type-B;
- 80/80 Type-B corrections independently checked against `ProposalValidator`;
- 80/80 Type-A scores checked bit-for-bit against genuine complete-OOF evidence;
- six unverified OpenML/dependent records isolated rather than admitted;
- zero split leakage;
- zero token truncation;
- 12/12 intended learner × survivor bindings physically executed;
- historical dataset_v2 and dataset_v3 preserved.

Result reported:

```text
FOUNDATION_5_9_AUTHORIZED: YES
BLOCKERS: 0
```

This authorization applied to the controlled Foundation-5.9 experiment.

---

# 27. IMPORTANT HISTORICAL CORPUS POLICY

Do not delete failed/intermediate corpora.

Keep:

- dataset_v2;
- dataset_v3;
- dataset_v4;
- quarantine records;
- rejected evidence;
- reports;
- manifests.

They document why later decisions were made.

Historical failures are scientific evidence.

---

# 28. FOUNDATION 5.9 — LAST REPORTED EXECUTION STATE

Foundation-5.9 was subsequently initiated.

Reported Git identity:

`9977e1848273f2bbf3dc949b57845e4b9f647a97`

Reported preflight:

- approved hashes rechecked;
- counts confirmed 122/22/16;
- NVIDIA GTX 1650 available;
- approximately 3,725.8 MB free VRAM;
- CUDA 12.4 environment;
- PyTorch `2.6.0+cu124`;
- no competing GPU processes;
- device `cuda:0`.

Frozen training configuration:

```text
4-bit NF4
double quantization
LoRA r = 8
LoRA alpha = 16
projection modules
sequence length = 2048
assistant-only loss masking
microbatch = 1
gradient accumulation = 2
epochs = 3
optimizer = PagedAdamW8bit
```

122 training examples × 3 epochs with the configured accumulation was reported as:

**183 optimizer steps**

Validation:

`validation.jsonl`

Held-out:

`held_out_test.jsonl`

Critical custody rule:

**held_out_test.jsonl must never enter training or checkpoint selection.**

Reported training script:

`qwen_qlora_trainer_5_9.py`

Reported evaluator:

`evaluate_finetuned_adapter_5_9.py`

The last explicit state supplied in this conversation was:

```text
GPU QLoRA training launched on cuda:0.
Waiting for training to complete.
```

Therefore a new session must:

**NOT assume Foundation-5.9 completed successfully.**

First inspect its actual artifacts/logs.

---

# 29. FOUNDATION-5.9 IS NOT THE FINAL LARGE-SCALE PRODUCTION FINE-TUNE

This distinction was made after discussing the size of dataset_v4.

dataset_v4 has:

```text
122 training rows
```

That is useful for:

- controlled validation;
- pipeline testing;
- schema behavior;
- correction behavior;
- confirming that fine-tuning improves the model.

It is not considered enough for the eventual robust production Modeling Qwen.

The next desired stage is a substantially larger independently verified corpus.

---

# 30. NEXT MAJOR CORPUS TARGET

The user requested:

**30,000+ high-quality independently verified examples**

before treating the next training run as the main large-scale fine-tune.

The corpus must increase:

- dataset diversity;
- model diversity;
- task diversity;
- preprocessing-survivor diversity;
- hyperparameter diversity;
- correction diversity;
- empirical evidence quality.

The goal is **not** to produce 30,000 arbitrary synthetically valid JSON records.

Quality is more important than raw count.

---

# 31. INTENDED SOURCES FOR THE 30K+ CORPUS

The agreed direction is to derive genuine evidence primarily from close AutoML/HPO references such as:

## External empirical evidence

- OpenML tasks;
- OpenML runs;
- OpenML flows;
- TabRepo;
- TabArena;
- compatible benchmark repositories inspected during Foundation-5.6A.

## Vixana bridge evaluation

External evidence can be translated into Vixana-native candidates only when mappings are legitimate.

Then Vixana can execute compatible candidates under its own:

- preprocessing contracts;
- complete OOF protocol;
- metric contract;
- split custody.

This produces Vixana-native empirical evidence.

## Validator correction trajectories

Real invalid proposals can be paired with:

- actual validator rejection;
- structured feedback;
- corrected legal proposal.

These provide Type-B correction training.

---

# 32. RULE FOR THE FUTURE 30K+ CORPUS

Never generate a target merely because it “looks reasonable.”

Every accepted training example needs evidence.

Possible evidence classes should remain explicit.

For example:

```text
TYPE_A:
Empirically supported proposal

TYPE_B:
Validator-backed correction trajectory
```

Potential future evidence subclasses should identify exactly where evidence originated.

Every record should preserve provenance.

---

# 33. WHAT COUNTS AS A GOOD TYPE-A EXAMPLE

A good Type-A example should have:

1. real dataset/task identity;
2. legitimate dataset profile;
3. valid preprocessing survivor;
4. exact Vixana learner mapping;
5. legal hyperparameters;
6. actual empirical execution evidence;
7. complete OOF reconstruction;
8. correct metric;
9. exact candidate identity;
10. provenance;
11. zero outer-evaluation leakage.

A validator PASS alone is insufficient.

---

# 34. WHAT COUNTS AS A GOOD TYPE-B EXAMPLE

A correction example should contain:

1. realistic context;
2. genuinely invalid proposal;
3. actual rejection from production `ProposalValidator`;
4. exact rejection code;
5. structured feedback;
6. corrected proposal;
7. corrected proposal passes production validator.

Do not fabricate a rejection code manually if the validator can generate it.

---

# 35. DATASET SPLIT LAW

Future fine-tuning datasets must be grouped by upstream dataset identity/family.

The same underlying dataset family must not appear across:

- training;
- validation;
- held-out test.

Otherwise the held-out test does not measure genuine dataset generalization.

Near-duplicate task variants should also be treated carefully.

---

# 36. HUMAN REVIEW GATE

Before a major fine-tuning run, automated tests are not enough.

A large stratified sample must be exposed for human review.

The review sample should span:

- all learners;
- all survivors;
- classification;
- regression;
- Type-A;
- Type-B;
- parameter boundaries;
- different dataset families;
- external sources.

The session explicitly required seeing a large sample before approving serious fine-tuning.

---

# 37. MAIN SCIENTIFIC QUESTION FOR EVERY FINE-TUNE

The question is not:

> Did training loss decrease?

The question is:

> Does the fine-tuned model produce better valid and empirically useful Vixana proposals on datasets it never saw during training?

Therefore evaluation must compare:

```text
BASE MODEL
vs
FINE-TUNED MODEL
```

on the exact same frozen held-out tasks.

---

# 38. REQUIRED POST-FINE-TUNING METRICS

At minimum compare:

- JSON grammar validity;
- schema conformance;
- validator acceptance rate;
- first-round acceptance rate;
- correction rate;
- correction exhaustion rate;
- duplicate proposal rate;
- learner diversity;
- survivor diversity;
- hyperparameter diversity;
- hard scientific stop violations;
- leakage violations.

But those measure agent behavior, not full AutoML quality.

The stronger downstream evaluation should also compare:

- resulting complete-OOF performance;
- performance versus deterministic candidate generator;
- proposal usefulness;
- candidate coverage;
- runtime/cost;
- failure rate;
- stability.

---

# 39. IMPORTANT BASELINE COMPARISONS

Future evaluation should preserve at least three conditions where practical:

```text
A. deterministic Vixana generator

B. untuned Qwen2.5-Coder-3B

C. fine-tuned Vixana Modeling Qwen
```

This shows whether the fine-tuned model actually adds value rather than merely learning the JSON grammar.

---

# 40. DO NOT OPTIMIZE AGAINST HELD-OUT RESULTS

Held-out test results are evaluation evidence.

They must not be fed back into:

- training;
- prompt selection;
- checkpoint selection;
- HPO;
- dataset target generation.

If they are repeatedly used to modify training, they cease to be a clean held-out test.

---

# 41. FINE-TUNING MODEL IDENTITY

Do not confuse these two representations.

## Ollama runtime

```text
qwen2.5-coder:3b-instruct-q4_K_M
```

This is the local quantized inference representation.

## QLoRA training base

```text
Qwen/Qwen2.5-Coder-3B-Instruct
```

This is the trainable base checkpoint.

QLoRA creates adapter weights against this base.

After validation, a later deployment process may create the appropriate inference representation.

Do not overwrite the trusted runtime model before validation.

---

# 42. DEPLOYMENT MUST BE A SEPARATE GATE

After successful training:

1. save adapter;
2. independently reload adapter;
3. evaluate held-out set;
4. compare against baseline;
5. inspect failures;
6. run Vixana regression suite;
7. human approval;
8. only then consider merge/export/quantization;
9. verify exported model again;
10. only then consider deployment into Ollama.

Do not automatically replace the working model because training finished.

---

# 43. WORKING CONTRACT WITH ANTIGRAVITY

The project used strict milestone execution.

Every major Antigravity prompt should contain:

```text
STEP_ID
scope
allowed files/actions
forbidden actions
verification requirements
required artifacts
success markers
STOP_MARKER
```

At the end of each milestone:

```text
STOP_MARKER:
READY_FOR_HUMAN_REVIEW
```

Antigravity should not automatically start the next milestone.

---

# 44. NO “SUCCESS BY REPORT” RULE

Do not approve a milestone only because Antigravity says:

```text
PASS
100% green
READY
```

Important stages should be supported by:

- exact artifacts;
- hashes;
- raw examples;
- tests;
- independent recomputation;
- provenance;
- human inspection.

This lesson became especially important during corpus construction.

---

# 45. DATASET QUALITY LESSONS FROM THIS SESSION

Several major lessons emerged.

## Lesson 1

Large corpus ≠ good corpus.

5,042 validator-valid examples still required deeper evidence inspection.

## Lesson 2

Small independently verified data can be more scientifically valuable than a large weakly verified corpus.

This motivated dataset_v4.

## Lesson 3

Validator validity and empirical quality are different dimensions.

## Lesson 4

External evidence should not be silently translated across algorithms.

## Lesson 5

Fine-tuning can create mode collapse.

Learner/survivor distribution must be monitored.

## Lesson 6

A held-out set must remain genuinely held out.

## Lesson 7

Fine-tuning should improve AutoML decisions, not merely JSON formatting.

---

# 46. HISTORICAL FAILURE / RECOVERY TIMELINE

Simplified progression:

```text
Untuned Qwen
    ↓
0% valid proposals
    ↓
Need fine-tuning confirmed
    ↓
Initial 48-example corpus
    ↓
GPU QLoRA smoke
    ↓
85.71% held-out acceptance
    ↓
BUT strong CatBoost tendency observed
    ↓
5,042-example corpus built
    ↓
Distribution improved
    ↓
BUT validity alone not enough to prove empirical quality
    ↓
Independent evidence remediation
    ↓
dataset_v4 = 160 heavily verified examples
    ↓
Independent release gate PASS
    ↓
Foundation-5.9 authorized
    ↓
Controlled GPU training launched
    ↓
Current result must be inspected
    ↓
Next ambition:
30,000+ independently verified diverse examples
    ↓
Human review
    ↓
Main large-scale QLoRA experiment
```

---

# 47. KNOWN dataset_v4 ARTIFACT HASHES FROM THE HANDOFF

The previous handoff recorded the following expected hashes:

```text
train.jsonl
e4f06bd38c9595cb394c7fd08c3fc6ee1516fcf95fbd37bc2e48bafbc3eb3ee9

validation.jsonl
76068c05df2e41bc41f6df0e512c52ad6027540d7f767dead304c5ca6d764ddb

held_out_test.jsonl
3e5e6876e44222ecb36aee4276108affbb8e7d36446dd9277b0330039e94c5c9

quarantine.jsonl
5b019e04c748ecb039e2f93902f1c41843d6a5bd5c2472b89d84637473e424de

CORPUS_V4_HUMAN_REVIEW_ALL_160.jsonl
2668f53229e2043c5db035163782ae829972ed558af6d891050bb2e85a491c1b

dataset_manifest.json
0fa478df3b7602beb5eb22bb5451191a2724d27fc2390d509fd646233769435f

dataset_statistics.json
6cb389c0d3a01de3fbab65fea432c74649e552db3a0d8a014ff0819c307580de

provenance_manifest.json
ed01b255343ad3bf6b60d25c10a4a3719f905f373f798e6610cb4aea2c9f6be7
```

These should be rechecked against the actual repository before relying on them.

---

# 48. CURRENT STATE FOR THE NEXT CHATGPT SESSION

The new session should begin from this state:

```text
PROJECT:
Vixana V6 AutoML

MODEL:
Qwen2.5-Coder-3B only

RUNTIME MODEL:
qwen2.5-coder:3b-instruct-q4_K_M

TRAINING BASE:
Qwen/Qwen2.5-Coder-3B-Instruct

GPU:
NVIDIA GTX 1650 4 GB

ARCHITECTURE:
Agent proposes.
Compiler validates.
Executor executes.
OOF evidence decides.

DATASET_V4:
Release-gate verified.

DATASET_V4 SIZE:
160 total
122 train
22 validation
16 held-out

TYPE_A:
80

TYPE_B:
80

FOUNDATION_5_9:
Authorized and reported as launched.

FOUNDATION_5_9 COMPLETION:
UNKNOWN FROM THE LAST MESSAGE IN THIS SESSION.
MUST BE CHECKED.

FINAL PRODUCTION-SCALE CORPUS:
NOT YET COMPLETE.

NEXT CORPUS TARGET:
30,000+ independently verified examples.

MAIN LARGE-SCALE PRODUCTION FINE-TUNE:
DO NOT ASSUME COMPLETED OR APPROVED.
```

---

# 49. FIRST ACTION IN THE NEXT SESSION

Before doing anything else, ask Antigravity to inspect Foundation-5.9 without mutating anything.

Determine:

```text
Did training finish?
Did it crash?
Which checkpoint won?
What was validation loss?
What was peak VRAM?
Was CPU offload truly zero?
Did the adapter save?
Can the adapter reload independently?
Was held_out_test untouched until final evaluation?
What are the held-out results?
How does it compare with the untuned baseline?
How does it compare with Foundation-5.7?
Were all regression tests still green?
```

Do not rerun training merely because its state is unknown.

Inspect first.

---

# 50. AFTER FOUNDATION-5.9 EVALUATION

The major next project should be the larger corpus.

Target:

**30,000+ independently verified high-quality examples**

with substantially more genuine dataset/model diversity than dataset_v4.

The corpus should be built and frozen first.

Then:

1. automated validation;
2. empirical evidence verification;
3. provenance verification;
4. split-leakage verification;
5. tokenization census;
6. learner/survivor diversity audit;
7. large human-review sample;
8. independent release gate;
9. explicit human approval.

Only then begin the main large-scale QLoRA run.

---

# 51. THINGS THE NEXT SESSION MUST NOT DO

Do not:

- fine-tune every time a Vixana user uploads data;
- give Qwen execution authority;
- give Qwen ranking authority;
- expose outer_eval to Qwen;
- allow infinite correction loops;
- silently clip illegal hyperparameters;
- treat validator PASS as proof of model quality;
- substitute XGBoost for HistGradientBoosting;
- substitute LightGBM for HistGradientBoosting;
- substitute RandomForest for ExtraTrees;
- use held-out data for training;
- delete historical rejected corpora;
- switch to Qwen3;
- assume Foundation-5.9 completed;
- overwrite the working Ollama model without deployment validation;
- start a 30k fine-tune before the 30k corpus itself passes review.

---

# 52. THINGS THE NEXT SESSION SHOULD PRESERVE

Preserve:

- deterministic identities;
- candidate/evaluation digest separation;
- complete OOF evidence;
- split custody;
- outer-evaluation quarantine;
- server-side complexity authority;
- three-round maximum correction;
- hard scientific stops;
- proposal ledger;
- failure evidence;
- exact seeds;
- feature lineage;
- preprocessing survivor identity;
- learner identity;
- corpus provenance;
- cryptographic hashes;
- dataset-family grouped splitting;
- GPU zero-model-offload policy;
- human review gates.

---

# 53. LONG-TERM GOAL

The purpose of the Modeling Qwen is not to replace empirical AutoML.

It should make the search smarter.

Its role is:

```text
Dataset facts
      +
surviving preprocessing strategies
      +
learner contracts
      +
resource constraints
      +
learned AutoML knowledge
      ↓
Qwen proposes promising bounded experiments
      ↓
Vixana validates them
      ↓
Vixana physically evaluates them
      ↓
OOF evidence decides
```

The desired benefit is reduced wasted search while retaining deterministic scientific authority.

---

# 54. FINAL PROJECT PRINCIPLE

The most important sentence to carry into future work is:

> **Qwen may suggest what Vixana should test. Qwen never gets to decide what is true.**

Truth comes from:

- deterministic validation;
- actual execution;
- complete OOF evidence;
- reproducible identities;
- split custody;
- independent verification.

---

# 55. NEW-SESSION STARTER

Paste the following at the beginning of a future ChatGPT session together with this document:

> We are continuing Vixana V6 from the attached session handoff. Treat the handoff as project history, but do not assume reported repository state is still true without checking Antigravity/repository evidence. The architecture is agent-proposes → deterministic-validation → deterministic-execution → complete-OOF-evidence-decides. Fine-tuning is offline Vixana development and is never performed for every user dataset. We use only Qwen2.5-Coder-3B for the Modeling Qwen. dataset_v4 passed its independent release gate with 160 examples (122 train / 22 validation / 16 held-out; 80 Type-A / 80 Type-B). Foundation-5.9 was authorized and the last reported state says its controlled GPU QLoRA training had launched on the GTX 1650, but this handoff does not contain a final completion result. First determine the exact Foundation-5.9 outcome without rerunning or mutating anything. After evaluating that experiment, the planned next major phase is constructing and independently verifying a genuinely diverse 30,000+ example corpus from external empirical AutoML evidence, Vixana complete-OOF bridge evaluations, and real ProposalValidator correction trajectories. Do not start the main large-scale fine-tune until that corpus passes automated, independent, and human review.

---

# END OF SESSION HANDOFF

**Historical session status:** CLOSED AFTER HANDOFF

**Continue from:** Foundation-5.9 result inspection → 30k+ corpus construction/verification → human approval → main large-scale GPU QLoRA.

**Do not restart the architecture from scratch.**