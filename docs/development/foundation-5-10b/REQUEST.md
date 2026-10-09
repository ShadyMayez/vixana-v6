The Foundation-5.10 package is a **strong verified pilot corpus**, but it is **not yet the corpus I would use for the main fine-tuning run**. The evidence is substantially stronger now: the package reports 1,335 records across 28 families, 1,295 complete OOF evaluations, and 28 independent refits; the supplied verification output also shows successful refits across binary, multiclass, and regression learner/recipe combinations. :chatgpt-content-reference{index="0"}

The earlier tokenizer, OOF-content, and duplicate failures are acceptable only if they were actually corrected and the **final frozen corpus passes from a clean rerun without those exceptions**. The sklearn messages shown are deprecation warnings, not evidence failures.

Give Antigravity this next:

```text
APPROVAL / NEXT MILESTONE

Foundation-5.10 is APPROVED as a VERIFIED PILOT CORPUS.

It is NOT approved as the final main fine-tuning corpus.

Do NOT start the main QLoRA fine-tuning yet.

We originally established that the production fine-tuning corpus needs substantially
more genuine dataset/model diversity. The current corpus contains:

- 1,000 training examples
- 140 validation examples
- 195 held-out examples
- 28 total dataset families
- 21 training families
- 1,295 independently verified Complete-OOF evaluations
- 1,135 distinct empirical parents

This is excellent for validating the corpus architecture, but it is still too
concentrated for the final production training objective.

BEGIN:

STEP_ID:
V6-MODELING-FOUNDATION-5.10B

TITLE:
Large-Scale Independently Verified Empirical Corpus Expansion

GOAL:

Expand the verified Foundation-5.10 methodology into the production-scale corpus.

TARGET:

Aim for >= 30,000 high-quality training examples, but QUALITY AND INDEPENDENT
EMPIRICAL NOVELTY take priority over reaching an arbitrary row count.

Do NOT manufacture 30,000 examples by changing seeds, IDs, rationale text,
proposal IDs, formatting, or duplicating configurations.

A record counts as novel only when it adds meaningful empirical information.

DATA ACQUISITION:

Continue acquiring genuine tabular tasks from the approved external sources and
the already-inspected/cloned AutoML benchmark repositories.

Use the existing OpenML / TabArena / TabRepo evidence acquisition architecture,
plus additional admissible datasets discovered through those sources.

Do not import external model scores as Vixana scores.

For admitted examples:

    external dataset
        ↓
    Vixana dataset/profile construction
        ↓
    real preprocessing survivor
        ↓
    real Vixana learner + hyperparameters
        ↓
    actual inner-CV execution
        ↓
    complete OOF reconstruction
        ↓
    independently verified metric
        ↓
    production ModelingAgentPromptCompiler
        ↓
    ProposalValidator-certified target
        ↓
    training example

REQUIRED DIVERSITY:

Target >= 100 genuinely independent TRAINING dataset families if acquisition
permits it.

Prefer 120–160+ total families across train/validation/held-out.

Maintain substantial representation of:

- binary classification
- multiclass classification
- regression

Maintain all executable Vixana learners:

- logistic_regression
- ridge_regression
- catboost
- extra_trees
- hist_gradient_boosting

Maintain all scientifically compatible preprocessing survivors.

Do NOT fill structurally incompatible learner × survivor cells merely to make
the matrix look balanced.

HYPERPARAMETER DIVERSITY:

Within every learner, deliberately cover the usable hyperparameter space.

Do not allow thousands of records to collapse onto a few configurations.

Report:

- unique canonical configurations
- configurations per learner
- parameter-value distributions
- learner × survivor matrix
- learner × task-type matrix
- survivor × task-type matrix
- dataset-family × learner coverage

EMPIRICAL TARGET QUALITY:

TYPE_A examples must come from genuinely executed Vixana Complete-OOF evidence.

Do not train the model merely to output any validator-valid proposal.

Where multiple evaluated candidates exist for a context, preserve enough
empirical information to teach the proposer which trials are useful to explore,
while NEVER exposing outer_eval.

Targets remain proposals, not oracle claims.

TYPE_B CORRECTIONS:

Generate correction examples only from genuine ProposalValidator failures.

Preserve:

invalid proposal
→ exact validator feedback
→ corrected proposal
→ successful ProposalValidator result

Do not fabricate arbitrary correction text.

TYPE_B must remain a minority/supporting component rather than overwhelming
the empirical proposal corpus.

DEDUPLICATION:

Deduplicate by scientific semantics, not text.

Changing any of the following MUST NOT create a new training example:

- proposal_id
- rationale
- display name
- formatting
- JSON key order
- random identifier
- prose wording

Detect near-duplicates at:

1. source dataset/content level
2. dataset-family level
3. model configuration level
4. preprocessing recipe level
5. prompt/context level
6. final training-example level

SPLIT CUSTODY:

Split by dataset family BEFORE rendering training examples.

A dataset family or known alias/dependency may occur in exactly one of:

TRAIN
VALIDATION
HELD_OUT_TEST

Held-out data must never influence:

- target selection
- hyperparameter selection
- corpus balancing
- correction generation
- training
- checkpoint selection

INDEPENDENT VERIFICATION:

Continue the strong Foundation-5.10 verification standard.

Every admitted empirical parent must have:

- exact source identity
- source/content hash
- dataset fingerprint
- recipe identity
- learner configuration
- fold manifest
- OOF prediction artifact
- metric
- evaluation digest
- verification receipt

Randomly independently rerun a substantial stratified sample of model
configurations from raw data.

Require numerical reproduction within the established tolerance.

Before freezing the new corpus, execute the ENTIRE acquisition → render →
verification pipeline from a clean state.

THE FINAL RUN MUST COMPLETE WITH ZERO UNHANDLED TRACEBACKS.

The earlier development failures involving:

- empty assistant tokenization
- Complete-OOF mismatch
- semantic duplicate detection

must have regression tests proving they cannot silently enter the final corpus.

TOKENIZATION:

Use exactly:

Qwen/Qwen2.5-Coder-3B-Instruct

No training example may be silently truncated.

Keep max sequence length <= 2048 unless we explicitly approve changing the
training context.

HUMAN REVIEW:

Before ANY main fine-tuning, produce:

CORPUS_PRODUCTION_HUMAN_REVIEW_1000.jsonl

containing 1,000 COMPLETE, untruncated, reproducibly stratified examples.

The sample must cover:

- every learner
- every compatible survivor
- every task type
- Type A proposals
- Type B corrections
- hyperparameter extremes
- multiple dataset families
- difficult/edge cases

Also produce:

CORPUS_PRODUCTION_STATISTICS.json
CORPUS_PRODUCTION_DIVERSITY_AUDIT.json
CORPUS_PRODUCTION_PROVENANCE.json
CORPUS_PRODUCTION_DEDUPLICATION.json
CORPUS_PRODUCTION_TOKEN_CENSUS.json
CORPUS_PRODUCTION_VERIFICATION.json
CORPUS_PRODUCTION_REFIT_VERIFICATION.json
CORPUS_PRODUCTION_QUARANTINE.jsonl
CORPUS_PRODUCTION_SHA256_MANIFEST.json

REPORT EXACTLY:

RAW_DATASETS_DISCOVERED
DATASETS_ACCEPTED
DATASETS_QUARANTINED

TOTAL_EXAMPLES
TRAIN_EXAMPLES
VALIDATION_EXAMPLES
HELD_OUT_EXAMPLES

TRAIN_DATASET_FAMILIES
VALIDATION_DATASET_FAMILIES
HELD_OUT_DATASET_FAMILIES

TYPE_A_COUNT
TYPE_B_COUNT

COMPLETE_OOF_EVALUATIONS
DISTINCT_EMPIRICAL_PARENTS
UNIQUE_CANONICAL_CONFIGURATIONS

INDEPENDENT_REFITS_EXECUTED
INDEPENDENT_REFITS_PASSED

SEMANTIC_DUPLICATES_REMOVED
KNOWN_DATASET_ALIASES_REMOVED

LEARNER_DISTRIBUTION
SURVIVOR_DISTRIBUTION
TASK_TYPE_DISTRIBUTION
LEARNER_X_SURVIVOR_MATRIX
LEARNER_X_TASK_MATRIX

TOKEN_P50
TOKEN_P95
TOKEN_P99
TOKEN_MAX
TRUNCATION_COUNT

VALIDATOR_ACCEPTANCE_RATE
OUTER_EVAL_LEAKAGE_COUNT
HARD_SCIENTIFIC_VIOLATIONS

Do not hide acquisition failures or quarantine reasons.

IMPORTANT:

30,000 is a TARGET, not permission to lower evidence quality.

If only 12,000 genuinely novel, independently defensible examples can be
constructed, stop at 12,000 and report that truthfully.

10,000 scientifically independent examples are more valuable to us than
30,000 duplicated/synthetic examples.

ABSOLUTELY DO NOT:

- start main QLoRA training
- train an adapter
- merge an adapter
- create GGUF
- quantize the trained model
- replace the Ollama model
- use outer_eval
- fabricate empirical scores
- duplicate examples to reach the target

At completion:

READY_FOR_PRODUCTION_CORPUS_HUMAN_REVIEW: YES/NO
MAIN_FINE_TUNING_STARTED: NO
MODEL_MERGED: NO
GGUF_CREATED: NO
OLLAMA_MODEL_REPLACED: NO
STOP_MARKER: READY_FOR_HUMAN_REVIEW

Stop there and return the complete report plus the 1,000-example human-review
sample.

Do not begin production fine-tuning until explicit human approval.
```

This keeps the **1,335-example Foundation-5.10 corpus as proof that the acquisition/verification machinery works**, then scales that machinery rather than simply multiplying the existing examples.