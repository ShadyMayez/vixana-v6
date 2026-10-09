# Foundation 5.10 — evidence repair and 1,000-example corpus preparation

Status: preparation implemented; candidate acquisition/construction and main training NOT started.
Authorization: user requested evidence-gap fixes and preparation on 2026-10-01. No authorization to merge, create GGUF, replace Ollama, deploy, or launch the main fine-tune.

## Scope and count convention

The planning target is **1,000 training records**, provisionally 800 proposal examples and 200 genuine validator-correction trajectories. Validation and held-out records are additional and family-disjoint. This follows the phase-three research handoff; it is not a claim that 1,000 independent empirical experiments already exist. Report records, dataset families, original empirical runs, configurations and derived corrections separately. Do not pad if fewer qualify.

Prefer verified diversity to 30,000 templated copies. Neither 1,000 nor 30,000 is intrinsically optimal for Qwen2.5-Coder-3B-Instruct. LIMA demonstrates the usefulness of 1,000 curated examples on a different, much larger model; it does not establish a Vixana optimum. Data-diversity research supports evaluating both quality and coverage. Sources: https://arxiv.org/abs/2305.11206 and https://arxiv.org/abs/2311.14736.

## Changes made now

- `modeling_evaluation_evidence.py`: strict production parsing/validation, explicit case task/survivors, bounded correction callbacks with real feedback, attempt receipts, measured versus unmeasured metrics, descriptive learner/survivor distributions, protocol-matched comparisons without default percentages.
- `evaluate_finetuned_adapter_5_9.py`: uses that engine; requires explicit case-context and fresh output paths before loading GPU dependencies. Rejects writes inside frozen input folders. No fallback task type or global survivor list. SHA-bound adapter identity, pinned local tokenizer files, local-only loading, GPU cleanup on execution failure. Schema 2.0 deliberately uses null for unmeasured fields. Callers must supply the new keyword arguments; a zero-argument invocation no longer runs/overwrites historical evidence.
- `modeling_corpus_preflight.py`: real validator target checks and rejection-feedback replay; frozen-family-map enforcement; content scans; normalized duplicate/conflicting-target detection; separate configuration diversity from seeds/IDs; reproducible 500-record training-only inspection selection; full correction chat rendering; untruncated token census helper.
- Foundation-5.9 report mirrors: correct the first survivor row from archived raw output, withdraw unmatched baseline percentages and unsupported scientific/recovery/collapse conclusions, and replace the obsolete merge/deploy recommendation with this corpus-first phase.

The corpus preflight is **not** the final independent verifier. It deliberately reports readiness NO and lists outstanding certifications. A content keyword scan cannot prove split custody; normalized exact deduplication cannot prove semantic novelty; a caller-supplied tokenizer cannot certify its own identity. No helper synthesizes missing OOF receipts, scores, licensing decisions or data.

## Historical evidence, precisely scoped

The frozen `held_out_evaluation.json` contains 16 archived responses. Offline replay, using each original prompt's explicit survivor list and the recorded task type, confirms 16 JSON/schema/first-round acceptances; learners 12 logistic / 3 CatBoost / 1 ridge; survivors 14 target encoder / 2 standard scaler. No inference or refitting was performed. See `docs/development/foundation-5-10-preparation/archived-response-replay.json`.

The old base summary describes one Ollama request with zero responses. It cannot be compared numerically to a 16-example Transformers/PEFT evaluation. Existing smoke/base artifacts lack matching protocol evidence, so both comparisons are NOT_COMPARABLE. Fresh matched baseline evaluation is a later separately authorized experiment.

Historical pre-training corpus custody audits remain distinct evidence. The adapter evaluator never measured complete scientific integrity, model-selection quality, or a correction loop. Those fields now remain unmeasured unless actual relevant evidence is acquired. The existing adapter is still an accepted controlled feasibility milestone.

## Corpus acquisition and admission protocol

1. Preserve dataset_v4 and every Foundation-5.9 artifact; use a new output root. Freeze the candidate family inventory, alias equivalence classes, split seed/map, source/run identity, rights decisions and code/environment hashes before selecting examples. Include derivatives and dataset versions in the same family; unknown aliases go to quarantine. The 278 source-manifest candidates are acquisition leads, not certified examples.
2. Reserve fresh held-out families before balancing. Never use their labels/results/prompts/targets for training, correction generation, hyperparameter decisions, checkpoint selection, or corpus quotas. Validation selects checkpoints; held-out does not. Previously inspected dataset_v4 families are a historical benchmark, not fresh unseen-family evidence.
3. Acquire original dataset/run/configuration artifacts with immutable URLs/IDs and file hashes. Resolve dataset/result licenses separately from repository licenses. Preserve upstream learner identity, effective hyperparameters, preprocessing, folds, seed, metric and wrapper/ensemble identity. No XGBoost→HistGradientBoosting, RandomForest→ExtraTrees, or analogous translations.
4. A bagged or wrapped upstream score remains attached to that exact system. To propose a standalone Vixana configuration or changed preprocessing/parameters, perform a newly authorized Vixana Complete-OOF run and record new evidence. Never reuse the old score for the changed configuration.
5. Each positive proposal must pass `parse_agent_proposal` and `ProposalValidator` with its real active survivors and task. Separately compile/materialize each legal learner × survivor × task combination against actual feature views and verify execution. Five learners are required; legal combinations come from current registry/compiler capabilities, not a hardcoded Cartesian product or survivor-name assumptions. Retain incompatibility reasons for excluded cells.
6. Complete-OOF evidence must bind development row identities, disjoint train/validation fold membership, exactly-once OOF coverage, class ordering, predictions, metric recomputation, learner/configuration/preprocessing digests, dataset fingerprint, environment and execution receipt. Fit preprocessing strictly inside training folds. Independent verification must recompute receipt/prediction hashes and scores; missing evidence quarantines a record.
7. Generate corrections only from training/development families. Preserve original invalid output, actual parser/validator feedback and corrected positive output. Reproduce the rejection and accepted correction; do not treat hard scientific stops as recoverable corrections. Render full multi-turn trajectories with the production chat template. Mask prompt/history tokens (including invalid assistant responses) so training loss applies to the corrected target only. Trainer masking changes and training are not part of this preparation.
8. Run exact and semantic deduplication before split release. The implemented preflight detects normalized prompt/target duplicates and conflicting targets, ignoring proposal IDs, prose and seeds for configuration diversity. Still required: alias-aware context equivalence, effective default-parameter equivalence, and near-duplicate review that cannot be evaded by names, tiny float changes or reordered prompts. Report discarded/quarantined counts and reasons. No held-out-driven rebalancing.
9. Run the content scan on every admitted prompt, target and invalid correction output; separately inspect structured evidence paths and lineage for custody leakage. The scanner's lack of a keyword match is not a zero-leakage certificate.
10. Census every complete rendered record using the exact Qwen2.5-Coder-3B-Instruct tokenizer with pinned tokenizer/config/chat-template hashes. Report prompt/history, target, full-sequence, split totals, quantiles, maxima and over-context counts. No silent truncation. Use training-only token counts for schedule/budget planning.

## Candidate record interface for the preflight

Each candidate has `example_id`, canonical `dataset_family`, `split` (`train`, `validation`, `held_out`), `task_type`, original `prompt`, serialized canonical `target`, and actual `active_survivor_ids`. `provenance` includes `source`, `source_run_id`, `configuration_sha256`; these are mandatory identifiers, not proof of provenance by themselves. Independent empirical receipts are retained separately and must resolve those identities.

A correction adds `correction.invalid_response`, `correction.expected_rejection_code`, and the exact `correction.feedback` from the real validator. `training_messages(record)` constructs the entire trajectory. `audit_records(records, family_splits=frozen_map)` performs deterministic admission checks. `sample_training_for_review(records)` returns 500 complete stratified training records and their full messages; it never fills a shortfall from validation or held-out. These library functions do not fit, acquire data or train an LLM.

## Human-review package required before any main fine-tune

- Exact train/validation/held-out counts; unique family, source/run and configuration counts.
- Provenance/source, task, learner, survivor, learner × survivor × task and hyperparameter distributions; per-family concentration and seed-only variation counts.
- Correction/rejection-code distributions; original-invalid/feedback/corrected-positive replay receipts.
- Semantic duplicate and quarantine statistics with reasons; no concealed dropped failures.
- Exact tokenizer census; family lists and frozen split/alias map; SHA-256 manifest covering records, evidence, configs, tokenizer and source code.
- Independent production-validator, execution compatibility, Complete-OOF, provenance and leakage certificates, each bound to the exact corpus manifest. No builder-generated PASS field substitutes for independent recomputation.
- At least 500 complete, reproducibly stratified training examples, including full provenance references and correction history. Keep held-out content sealed; report its predeclared aggregate counts only after the corpus is frozen, without feedback into balancing.

Corpus readiness and model superiority are separate gates. The machine-readable status uses `READY_FOR_1K_CORPUS_HUMAN_REVIEW`, not the contradictory 30k marker. Human approval remains required even if automated gates pass.

## Later model-improvement experiment — not started

Predeclare a family-grouped development learning curve at 250, 500 and 1,000 training examples, retaining genuinely different empirical cases instead of seed or wording copies. Compare matching proposal/correction mixtures and report both a fixed-token-budget comparison and the selected training schedules to expose compute confounding. Use validation families for all model/configuration selection; do not repeatedly inspect held-out to decide corpus size.

After a later explicit training/evaluation authorization, compare the untuned base, frozen 5.9 adapter and selected new adapter with identical prompts, test cases, quantization, tokenizer, generation/correction budgets and production validator. Report per-task and per-family results, invalid output, correction success and exhaustion, latency, executable compatibility, and true Complete-OOF predictive utility against the deterministic search baseline under matched search budgets. Include seeds and family-level uncertainty; 16 correlated records are not 16 independent datasets.

Predeclare numerical success/non-regression thresholds and statistical power from development evidence before unsealing the fresh held-out families. No threshold may be chosen after seeing those outcomes. Require improved predictive utility without unacceptable validity/reliability regressions before claiming the model is better. If the evidence does not establish improvement, keep the baseline; add genuinely missing data only if the development learning curve justifies it. Thirty thousand equally diverse, verified examples might help; neither count guarantees superiority.

## Current stop state

```text
CORPUS_PREPARATION_IMPLEMENTED: YES
CORPUS_CONSTRUCTION_STARTED: NO
READY_FOR_1K_CORPUS_HUMAN_REVIEW: NO
MAIN_FINE_TUNING_STARTED: NO
MODEL_MERGED: NO
GGUF_CREATED: NO
OLLAMA_MODEL_REPLACED: NO
STOP_MARKER: READY_FOR_HUMAN_REVIEW
```
