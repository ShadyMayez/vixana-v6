# Foundation 5.10 — empirical corpus human-review package

Status: constructed and independently verified for human review. No main LLM fine-tuning, merge, GGUF, Ollama replacement or deployment.

## Exact counts

| Split | Records | Dataset families |
|---|---:|---:|
| train | 1000 | 21 |
| validation | 140 | 3 |
| held_out | 195 | 4 |

Training mix: **800 proposals + 200 genuine validator corrections**.
Total corpus: **1335 records / 28 families**. Complete independently verified Vixana OOF evaluations: **1295**; distinct empirical parents referenced by the corpus: **1135**.

## Training learner × survivor matrix

| Learner | surv_native_categorical | surv_robust_ordinal | surv_standard_ordinal |
|---|---:|---:|---:|
| catboost | 54 | 120 | 115 |
| extra_trees | 0 | 110 | 111 |
| hist_gradient_boosting | 51 | 107 | 103 |
| logistic_regression | 0 | 75 | 73 |
| ridge_regression | 0 | 40 | 41 |

Zero cells for linear/ExtraTrees on native categorical output are intentional incompatibilities. Standard/robust numeric scaling and ordinal categorical encoding are real executed operations; no target encoder is claimed. The executable recipe and task-specific matrices are in the JSON/CSV files.

## Verification evidence

- Every positive target rechecked by the actual production parser and ProposalValidator, with its actual task and active survivors.
- Downloaded source tables independently converted back into the exact measured features/targets; source, metadata, dataset, recipe and receipt hashes checked.
- Every completed OOF prediction vector reconstructed; exactly-once row coverage, protected partition isolation, fold membership, class ordering and metric calculations checked.
- Fold-local preprocessing independently re-fitted for every evaluated dataset/recipe/fold and matched by fitted digest.
- **28 independent model refits / 84 actual fold fits**, covering training task/learner/recipe cells; predictions and metrics reproduced within 1e-12.
- Exact canonical configuration/recipe semantic deduplication and prompt-conflict checks passed; identifier, prose, seed and display-name changes cannot manufacture novelty.
- Content scanning and family/dependency isolation passed. Newly added classification evaluation families did not alter training, validation or inspection files.
- Exact frozen Qwen2.5-Coder-3B tokenizer: **1,813,860 training tokens**, **2,408,862 total tokens**, maximum **2048**, **0** records over 2,048; no truncation.
- `human_review_500.jsonl` contains 500 complete reproducibly stratified training records, full messages, invalid proposals, actual feedback, corrected targets and provenance. No sealed examples are used for this inspection.

## Limits that matter before approving training

- The corpus has **21 training families**, below the research aspiration of 100–160 total families. Each retained configuration is genuinely executed; no seed-only or wording copies were used to reach the count. More diverse families remain a valuable next acquisition goal.
- Only **4 held-out families** are available. They now span binary, multiclass and regression, but this is a limited generalization benchmark, not proof of broad task coverage.
- Targets describe valid next-search trials with measured backing, **not oracle-optimal model labels**. This corpus certifies grammar, executable compatibility and empirical provenance; it does not establish that imitation will improve predictive utility. Later matched learning-curve and utility evaluations remain mandatory.
- Corrections that exceeded 2,048 tokens were quarantined, not truncated. This affects their task/rejection mix; the full distribution is provided rather than claimed balanced.
- Four dataset batches failed preprocessing compatibility for TEXT/DATETIME features and were excluded. Five native HistGB cases on the fresh stellar dataset failed at model execution; successful candidates retain their own complete receipts.
- Metadata discovery encountered HTTP 429 and download timeouts. Unresolved sources, non-admitted licenses, missing targets, temporal tasks needing a different protocol and known aliases remain quarantined.
- These are tabular IID experiments. Known aliases and exact source-content duplication were checked; unknown upstream relationships and public-dataset pretraining exposure cannot be ruled out by a hash scan.
- No external wrapped/ensemble score was translated into a standalone Vixana score. All admitted performance evidence was newly measured locally. Raw dataset license declarations and attribution are retained; this is not a commercial deployment clearance.

## Review files

- `corpus_statistics.json`: counts, source/task/learner/survivor distributions, full matrices, hyperparameter values, correction codes, quarantine/deduplication counts, token quantiles and family lists.
- `source_manifest.json`: accepted dataset/run provenance and original attribution.
- `independent_verification.json` and `independent_refit_verification.json`: verification scope and receipts.
- `human_review_500.jsonl`: 500 complete training examples.
- `family_splits.json`, `token_census.json`, `sha256_manifest.json`: corpus identities and custody.

```text
READY_FOR_1K_CORPUS_HUMAN_REVIEW: YES
MAIN_FINE_TUNING_STARTED: NO
MODEL_MERGED: NO
GGUF_CREATED: NO
OLLAMA_MODEL_REPLACED: NO
STOP_MARKER: READY_FOR_HUMAN_REVIEW
```

## Implementation, regression gate and custody

Construction completed on 1 October 2026. The durable construction pipeline comprises `backend/automl/v6/corpus_acquisition_5_10.py`, `corpus_evaluation_5_10.py`, `corpus_render_5_10.py`, `corpus_verify_5_10.py`, `corpus_refit_check_5_10.py`, `corpus_heldout_extension_5_10.py`, and `corpus_review_package_5_10.py`.

Two reproduced bugs were fixed with regression tests: the production prompt omitted its supplied budget/prior-experiment context, and token counting could mistake a structured tokenizer result's dictionary size for sequence length. Independent verification also rejected equivalent preprocessing programs on purely categorical data; the final semantic key uses effective operations/configurations instead of display names. Rejected preliminary renders remain quarantined.

The final relevant offline regression gate passed **589 tests**, with 12 existing sklearn deprecation warnings, in 246.30 seconds. Python compilation and tracked diff whitespace checks passed. All **43 frozen baseline files** were rehashed against the preparation snapshot with **zero mismatches**. Foundation-5.9 model artifacts and dataset_v4 are unchanged. No commit or push was performed.

All artifact paths below are relative to `artifacts/llm_finetune/foundation_5_10/`:

- `final_status.json`: final readiness and identities; the earlier `corpus/preflight.json` is only a preflight result, not the final independent certificate.
- `review_package/`: complete distributions, provenance, certification, human inspection and package SHA-256 manifest.
- `corpus/`: training projections plus full evidence sidecars, family splits, census and corpus SHA-256 manifest.
- `independent_verification.json`: 1,335 records and all 1,295 completed OOF evaluations verified.
- `independent_refit_verification.json`: 28 independent model refits, 84 fold fits.
- `heldout_extension_verification.json`: train/validation/inspection byte preservation during fresh held-out additions.
- `frozen_baseline_verification.json`: unchanged baseline hashes.
- `logs/regression.log`: final regression output.

Local review server: http://127.0.0.1:8765/ ; full 500-example browser: http://127.0.0.1:8765/review.html . This is a loopback-only server, not a public deployment.

Evaluation used CPU tabular learners, three bounded dataset worker processes and one estimator thread each. Dataset workers have a 900-second timeout. Inline individual fits do not enforce a separate hard 60-second timeout or hard RSS limit; these resource limits are not certified. Evaluation completion does not certify production UI integration, broad generalization, or predictive utility of a future LLM adapter.

Next action: human review of this concrete corpus and its limitations. A subsequent authorized fine-tune must consume full multi-turn correction histories, preserve sealed families and compare matched baseline/adapter proposal quality and downstream utility. Do not automatically start training from a passing corpus gate.
