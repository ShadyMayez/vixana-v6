# G6-S24C-PRE10 FINAL SCIENTIFIC SPECIFICATION CONTRACT REMEDIATION REPORT

## A. Status

`STEP_STATUS: PASS`; `FINAL_CLASSIFICATION: FINAL_SCIENTIFIC_SPECIFICATION_CONTRACT_REMEDIATED`. This is contract remediation only. No final scientific experiment instance or S24C freeze exists.

## B. Root Cause

`EXECUTION_SPEC_ROLE`: the unchanged successor execution specification v3 defines worker, model, fit, context and authorization-facing execution fields. `LEGACY_EXPERIMENT_SPEC_ROLE`: the unchanged Gate 6 `ExperimentSpecification` binds broad experiment identity, manifests, policy identities and one statistical-plan digest. Neither has first-class successor arm/lifecycle/fallback, complete custody and qualification references, or explicit statistical semantics. The failed S24C report remains the causal predecessor.

## C. Architecture

`FINAL_SCIENTIFIC_SPEC_SCHEMA: vixana.v6.final-scientific-experiment-specification/1.0`; `EXECUTION_SPEC_SCHEMA: vixana.v6.successor-execution-spec/3.0`; `AUTHORIZATION_SCHEMA: vixana.v6.successor-workload-authorization/2.0`; `SEPARATION_CONFIRMED: YES`. The new schema and freeze-record contract live in `backend/automl/v6/final_scientific_specification.py`. Historical parsers and scientific implementations were not edited.

## D. Legacy Compatibility

The existing `ExperimentSpecification`, successor execution v3, authorization v2, and pre-registration V2 contracts retain their schema and behavior. Relevant existing tests passed. Historical Q1-R8 and earlier evidence was read but not modified.

## E. Scientific Specification Fields

The strict schema has required sections for experiment, population, custody, arms, lifecycle, search, routing, feature identity, model and generation, fallback, materialization, pre-registration, runtime, execution/authority schemas, resource, statistics and missingness. Every section is mandatory and exact. Synthetic `DEVELOPMENT_TEST` is the only instance constructed in PRE10; final `FROZEN_SCIENTIFIC_SPEC` remains future work.

## F. Field Classification

The production `scientific_field_classifications()` function covers all 155 leaf fields, including nested artifact reference fields. Category assignment is exhaustive and checked by a test. The table below lists every leaf:

| Field | Classification |
|---|---|
| `schema_version` | `EXECUTION_CONTRACT_BINDING` |
| `artifact_classification` | `OPERATIONAL_NON_TREATMENT` |
| `experiment.experiment_id` | `SCIENTIFIC_TREATMENT` |
| `experiment.tier` | `SCIENTIFIC_TREATMENT` |
| `experiment.domain` | `SCIENTIFIC_TREATMENT` |
| `experiment.protocol_version` | `SCIENTIFIC_TREATMENT` |
| `experiment.primary_comparison_id` | `SCIENTIFIC_TREATMENT` |
| `population.roster_id` | `SCIENTIFIC_POPULATION` |
| `population.roster_digest` | `SCIENTIFIC_POPULATION` |
| `population.roster_artifact.schema_version` | `SCIENTIFIC_POPULATION` |
| `population.roster_artifact.path` | `SCIENTIFIC_POPULATION` |
| `population.roster_artifact.canonical_digest` | `SCIENTIFIC_POPULATION` |
| `population.roster_artifact.raw_sha256` | `SCIENTIFIC_POPULATION` |
| `population.ordered_task_ids[]` | `SCIENTIFIC_POPULATION` |
| `population.planned_task_count` | `SCIENTIFIC_POPULATION` |
| `custody.source_kind` | `SCIENTIFIC_POPULATION` |
| `custody.split_protocol_id` | `SCIENTIFIC_POPULATION` |
| `custody.outer_repeat` | `SCIENTIFIC_POPULATION` |
| `custody.outer_fold` | `SCIENTIFIC_POPULATION` |
| `custody.inner_train_fraction` | `SCIENTIFIC_POPULATION` |
| `custody.inner_test_fraction` | `SCIENTIFIC_POPULATION` |
| `custody.inner_split_method` | `SCIENTIFIC_POPULATION` |
| `custody.inner_seed` | `SCIENTIFIC_POPULATION` |
| `custody.entries[].task_id` | `SCIENTIFIC_POPULATION` |
| `custody.entries[].snapshot_manifest_digest` | `SCIENTIFIC_POPULATION` |
| `custody.entries[].task_manifest_digest` | `SCIENTIFIC_POPULATION` |
| `custody.entries[].role_assignment_digest` | `SCIENTIFIC_POPULATION` |
| `custody.entries[].split_manifest_digest` | `SCIENTIFIC_POPULATION` |
| `custody.entries[].source_arff_sha256` | `SCIENTIFIC_POPULATION` |
| `arms.control_arm_identity` | `SCIENTIFIC_TREATMENT` |
| `arms.treatment_arm_identity` | `SCIENTIFIC_TREATMENT` |
| `arms.primary_comparison` | `SCIENTIFIC_TREATMENT` |
| `lifecycle.stages[]` | `SCIENTIFIC_TREATMENT` |
| `lifecycle.promotion_forbidden_inventions[]` | `SCIENTIFIC_TREATMENT` |
| `search.evaluated_program_k` | `SCIENTIFIC_TREATMENT` |
| `search.logical_request_max` | `SCIENTIFIC_TREATMENT` |
| `search.physical_send_max` | `SCIENTIFIC_TREATMENT` |
| `search.repair_request_max` | `SCIENTIFIC_TREATMENT` |
| `search.context_budget_tokens` | `SCIENTIFIC_TREATMENT` |
| `search.unused_authority_nontransferable` | `SCIENTIFIC_TREATMENT` |
| `search.authority_nonreclaimable_after_send` | `SCIENTIFIC_TREATMENT` |
| `routing.context_projection.schema_version` | `SCIENTIFIC_TREATMENT` |
| `routing.context_projection.path` | `SCIENTIFIC_TREATMENT` |
| `routing.context_projection.canonical_digest` | `SCIENTIFIC_TREATMENT` |
| `routing.context_projection.raw_sha256` | `SCIENTIFIC_TREATMENT` |
| `routing.routing_identity` | `SCIENTIFIC_TREATMENT` |
| `routing.model_admissible_task_ids[]` | `SCIENTIFIC_TREATMENT` |
| `routing.context_fallback_task_ids[]` | `SCIENTIFIC_TREATMENT` |
| `routing.prompt_payload_graph_identity` | `SCIENTIFIC_TREATMENT` |
| `feature_identity.schema_version` | `SCIENTIFIC_TREATMENT` |
| `feature_identity.attestation.schema_version` | `SCIENTIFIC_TREATMENT` |
| `feature_identity.attestation.path` | `SCIENTIFIC_TREATMENT` |
| `feature_identity.attestation.canonical_digest` | `SCIENTIFIC_TREATMENT` |
| `feature_identity.attestation.raw_sha256` | `SCIENTIFIC_TREATMENT` |
| `feature_identity.tasks_checked` | `SCIENTIFIC_TREATMENT` |
| `feature_identity.features_checked` | `SCIENTIFIC_TREATMENT` |
| `feature_identity.collision_counts.source` | `SCIENTIFIC_TREATMENT` |
| `feature_identity.collision_counts.display` | `SCIENTIFIC_TREATMENT` |
| `feature_identity.collision_counts.execution` | `SCIENTIFIC_TREATMENT` |
| `feature_identity.collision_counts.storage` | `SCIENTIFIC_TREATMENT` |
| `feature_identity.collision_counts.ambiguous_reference` | `SCIENTIFIC_TREATMENT` |
| `model.name` | `SCIENTIFIC_TREATMENT` |
| `model.digest` | `SCIENTIFIC_TREATMENT` |
| `model.metadata_identity` | `SCIENTIFIC_TREATMENT` |
| `model.runtime_bundle_identity` | `SCIENTIFIC_TREATMENT` |
| `model.server_version` | `SCIENTIFIC_TREATMENT` |
| `model.external_attestor_identity` | `SCIENTIFIC_TREATMENT` |
| `model.readiness_policy_identity` | `SCIENTIFIC_TREATMENT` |
| `model.generation_semantics_schema` | `SCIENTIFIC_TREATMENT` |
| `model.generation_semantics_identity` | `SCIENTIFIC_TREATMENT` |
| `model.generation_semantics_artifact.schema_version` | `SCIENTIFIC_TREATMENT` |
| `model.generation_semantics_artifact.path` | `SCIENTIFIC_TREATMENT` |
| `model.generation_semantics_artifact.canonical_digest` | `SCIENTIFIC_TREATMENT` |
| `model.generation_semantics_artifact.raw_sha256` | `SCIENTIFIC_TREATMENT` |
| `model.generation_options.seed` | `SCIENTIFIC_TREATMENT` |
| `model.generation_options.num_ctx` | `SCIENTIFIC_TREATMENT` |
| `model.generation_options.num_predict` | `SCIENTIFIC_TREATMENT` |
| `model.generation_options.temperature` | `SCIENTIFIC_TREATMENT` |
| `model.generation_options.top_p` | `SCIENTIFIC_TREATMENT` |
| `model.generation_options.top_k` | `SCIENTIFIC_TREATMENT` |
| `model.generation_options.stream` | `SCIENTIFIC_TREATMENT` |
| `model.generation_options.format_schema_digest` | `SCIENTIFIC_TREATMENT` |
| `model.identity_bound_omitted_behavior_count` | `SCIENTIFIC_TREATMENT` |
| `model.unbound_behaviors[]` | `SCIENTIFIC_TREATMENT` |
| `fallback.arm2` | `SCIENTIFIC_TREATMENT` |
| `fallback.arm3[]` | `SCIENTIFIC_TREATMENT` |
| `fallback.operational_failure` | `SCIENTIFIC_TREATMENT` |
| `fallback.feature_collision` | `SCIENTIFIC_TREATMENT` |
| `fallback.unknown_reference` | `SCIENTIFIC_TREATMENT` |
| `materialization.inventory.schema_version` | `EVIDENCE_BINDING` |
| `materialization.inventory.path` | `EVIDENCE_BINDING` |
| `materialization.inventory.canonical_digest` | `EVIDENCE_BINDING` |
| `materialization.inventory.raw_sha256` | `EVIDENCE_BINDING` |
| `materialization.classification` | `EVIDENCE_BINDING` |
| `materialization.parity_attestation_inventory_digest` | `EVIDENCE_BINDING` |
| `materialization.parity_checker_identity` | `EVIDENCE_BINDING` |
| `materialization.source_kind` | `EVIDENCE_BINDING` |
| `materialization.execution_representation` | `EVIDENCE_BINDING` |
| `materialization.materializer_identity` | `EVIDENCE_BINDING` |
| `pre_registration.request.schema_version` | `EVIDENCE_BINDING` |
| `pre_registration.request.path` | `EVIDENCE_BINDING` |
| `pre_registration.request.canonical_digest` | `EVIDENCE_BINDING` |
| `pre_registration.request.raw_sha256` | `EVIDENCE_BINDING` |
| `pre_registration.result.schema_version` | `EVIDENCE_BINDING` |
| `pre_registration.result.path` | `EVIDENCE_BINDING` |
| `pre_registration.result.canonical_digest` | `EVIDENCE_BINDING` |
| `pre_registration.result.raw_sha256` | `EVIDENCE_BINDING` |
| `pre_registration.result_status` | `EVIDENCE_BINDING` |
| `runtime.source_manifest_schema` | `QUALIFIED_RUNTIME_BINDING` |
| `runtime.source_identity` | `QUALIFIED_RUNTIME_BINDING` |
| `runtime.source_file_count` | `QUALIFIED_RUNTIME_BINDING` |
| `runtime.qualification.schema_version` | `QUALIFIED_RUNTIME_BINDING` |
| `runtime.qualification.path` | `QUALIFIED_RUNTIME_BINDING` |
| `runtime.qualification.canonical_digest` | `QUALIFIED_RUNTIME_BINDING` |
| `runtime.qualification.raw_sha256` | `QUALIFIED_RUNTIME_BINDING` |
| `contracts.execution_spec_schema` | `EXECUTION_CONTRACT_BINDING` |
| `contracts.authorization_schema` | `EXECUTION_CONTRACT_BINDING` |
| `resource.binding.schema_version` | `EXECUTION_CONTRACT_BINDING` |
| `resource.binding.path` | `EXECUTION_CONTRACT_BINDING` |
| `resource.binding.canonical_digest` | `EXECUTION_CONTRACT_BINDING` |
| `resource.binding.raw_sha256` | `EXECUTION_CONTRACT_BINDING` |
| `resource.worker_policy_digest` | `EXECUTION_CONTRACT_BINDING` |
| `resource.input_materialization_ceiling_bytes` | `EXECUTION_CONTRACT_BINDING` |
| `resource.control_bundle_ceiling_bytes` | `EXECUTION_CONTRACT_BINDING` |
| `resource.worker_residual_ceiling_bytes` | `EXECUTION_CONTRACT_BINDING` |
| `resource.model_artifact_ceiling_bytes` | `EXECUTION_CONTRACT_BINDING` |
| `resource.worker_memory_ceiling_bytes` | `EXECUTION_CONTRACT_BINDING` |
| `resource.worker_watchdog_seconds` | `EXECUTION_CONTRACT_BINDING` |
| `resource.model_request_timeout_seconds` | `EXECUTION_CONTRACT_BINDING` |
| `statistics.statistical_plan_digest` | `SCIENTIFIC_EVALUATION` |
| `statistics.evaluator` | `SCIENTIFIC_EVALUATION` |
| `statistics.evaluator_version` | `SCIENTIFIC_EVALUATION` |
| `statistics.evaluator_identity` | `SCIENTIFIC_EVALUATION` |
| `statistics.aggregation` | `SCIENTIFIC_EVALUATION` |
| `statistics.aggregation_identity` | `SCIENTIFIC_EVALUATION` |
| `statistics.effect_scale` | `SCIENTIFIC_EVALUATION` |
| `statistics.effect_scale_identity` | `SCIENTIFIC_EVALUATION` |
| `statistics.null_direction` | `SCIENTIFIC_EVALUATION` |
| `statistics.alternative` | `SCIENTIFIC_EVALUATION` |
| `statistics.null_threshold` | `SCIENTIFIC_EVALUATION` |
| `statistics.alpha` | `SCIENTIFIC_EVALUATION` |
| `statistics.practical_threshold` | `SCIENTIFIC_EVALUATION` |
| `statistics.power` | `SCIENTIFIC_EVALUATION` |
| `statistics.planning_standard_deviation` | `SCIENTIFIC_EVALUATION` |
| `statistics.planning_target_effect` | `SCIENTIFIC_EVALUATION` |
| `statistics.planned_n` | `SCIENTIFIC_EVALUATION` |
| `statistics.metric_scorer_identity` | `SCIENTIFIC_EVALUATION` |
| `statistics.task_effect_builder_identity` | `SCIENTIFIC_EVALUATION` |
| `statistics.aggregation_implementation_identity` | `SCIENTIFIC_EVALUATION` |
| `statistics.power_planner_identity` | `SCIENTIFIC_EVALUATION` |
| `missingness.missing_preregistered_task` | `SCIENTIFIC_EVALUATION` |
| `missingness.complete_case_rescue` | `SCIENTIFIC_EVALUATION` |
| `missingness.n57_rescue` | `SCIENTIFIC_EVALUATION` |
| `missingness.zero_between_task_variance` | `SCIENTIFIC_EVALUATION` |
| `missingness.alternate_confirmatory_test` | `SCIENTIFIC_EVALUATION` |

## G. Population / Custody / Split Contract

Roster ID, canonical/raw roster artifact identity, exact ordered task IDs and planned N are first class. Each ordered task binds snapshot, task, role-assignment, split and custody ARFF identities. The parser fixes the approved nested split protocol semantics; the root verifier checks roster, context and inventory agreement. A final frozen instance requires N=58.

## H. Treatment / Lifecycle Contract

Control, treatment and Arm3−Arm2 comparison are explicit. The ordered Search → shortlist → Promotion → recipe → locked refit → frozen artifact → terminal lifecycle and the four Promotion prohibitions are strict enum-like values, not free-form text.

## I. Search / Routing Contract

K, logical/physical/repair limits, context budget, nontransferability and nonreclamation are explicit. Model-admissible and context-fallback task sets partition the roster. Context and all prompt hashes are bound through the final projection reference and derived graph identity.

## J. Model / Generation Contract

The model, metadata, bundle, server version, external attestor, stable readiness policy and generation-semantics artifact are explicit. Seed, context, output length, temperature, sampling, stream and structured-format digest are cross-checked against the sealed generation artifact. The B inventory count is 22 and the C inventory is empty. No PID, boot ID, process start time, receipt timestamp or receipt age is part of the scientific schema.

## K. Fallback Contract

Arm2 deterministic cap and the two Arm3 fallbacks are enumerated. Operational failure stops outside scientific fallback; collisions stop for review; unknown references invalidate before AST acceptance. `FALLBACK_MODEL_SYNTAX_SEMANTICS` is rejected.

## L. Materialization / Pre-Registration Bindings

The exact Inventory V2, parity inventory, checker, materializer, custody ARFF source and derived Arrow representation are bound. Request/result V2 each have schema, path, canonical and raw identity. The root verifier checks request/result linkage and parity against inventory and qualification.

## M. Runtime / Execution / Authority Bindings

The source manifest schema, source digest, file count and final qualification canonical/raw identity are explicit. The root verifier checks the qualification state and its context, inventory, feature, pre-registration, resource, model and execution/authority contract links. Execution v3 and authorization v2 remain separate.

## N. Resource Contract

The canonical prospective resource binding and worker-policy digest are explicit. Input, control, residual, artifact, memory, watchdog and model-timeout values are checked against the bound policy artifact. CPU/thread/batch/reserve/memory-mode settings are transitively bound by the verified complete worker-policy digest. PRE10 selected no resource values.

## O. Statistical Contract

First-class fields include `PAIRED_TASK_MEAN_T`, `UNWEIGHTED_TASK_MEAN`, `SYMMETRIC_RELATIVE_EFFECT/v1`, the null mean effect ≤0, one-sided superiority, null threshold 0, alpha, practical threshold, power, planning SD, planning effect and planned N. Evaluator version and exact evaluator, metric scorer, TaskEffectBuilder, aggregation, effect-scale and power-planner digests are required. The parser checks planned N against the roster and keeps null and practical thresholds distinct. PRE10 did not select or seal their real final values.

## P. Missingness / Assumption Contract

Missing preregistered task evidence means `INCOMPLETE`; complete-case and N57 rescue are forbidden; zero between-task variance means `METHOD_ASSUMPTIONS_UNSATISFIED`; alternate confirmatory testing is forbidden. These are strict structured fields.

## Q. Canonicalization

The parser rejects missing/unknown nested fields, wrong types, wrong schema/enums, duplicate JSON keys, nonfinite values and mutable `latest` references. Canonical bytes use the existing RFC 8785 mechanism, independent of input object key order. Bound artifact reads require confined relative paths, matching raw SHA-256, schema and canonical digest.

## R. Treatment Projection

`scientific_treatment_digest()` hashes the entire validated scientific specification. This explicit complete-spec projection ensures no treatment-defining field is omitted; any valid field mutation changes the identity and invalid changes are rejected. Only synthetic fixtures were digested; no real final treatment digest was created.

## S. Synthetic Complete-Spec Test

A synthetic `DEVELOPMENT_TEST` specification with experiment ID `synthetic_pre10` exercised every section through the production parser, canonicalizer and evidence verifier. A separate synthetic ID exercised the sealed Q1-R8 artifact shapes read-only. Neither is a real S24C specification.

## T. Negative Matrix

The table-driven suite individually mutated 55 contract fields, including the required population, custody, treatment, budget, routing, model, runtime, pre-registration, resource, statistical and missingness fields. Each mutation was rejected or changed both spec and complete-spec treatment identities. Additional tests reject missing/unknown fields, JSON duplicate keys, nonfinite values, unsafe paths, raw/canonical mismatch and freeze-record substitutions.

## U. Cross-Field Consistency

Parser checks: roster/task count, custody order, routing partition, statistical N, arm comparison, lifecycle, generation and resource ranges. Root verifier checks: roster custody graph, context routing/prompt graph, inventory provenance/parity, pre-registration request/result, final qualification, worker resource policy, model generation artifact and contract schema support. Synthetic mismatches and existing Q1-R8 evidence were exercised.

## V. Freeze Record Contract

`vixana.v6.s24c-scientific-freeze-record/1.0` strictly binds final scientific specification canonical/raw identity, treatment digest, runtime source and qualification, pre-registration request/result, experiment ID, an operational UTC timestamp, a structured transition chain and explicit freeze/authority/commitment/canary/execution booleans. The binding verifier rejects substitutions. No real freeze record was created.

## W. Scientific Behavior Preservation

`SCIENTIFIC_TREATMENT_BEHAVIOR_CHANGED: NO`; `STATISTICAL_METHOD_CHANGED: NO`; `DATASET_POPULATION_CHANGED: NO`. Production changes are isolated to the new contract module. Prompt, grammar, routing, generation request, fallback implementation, split generation, materialization, learner, evaluator, metric, TaskEffectBuilder, aggregation, power planner and numeric resource policy were untouched.

## X. Security

Manual source review and dynamic tests found `REACHABLE_HIGH_OR_BLOCKER_FINDINGS: 0`. Schema downgrades, legacy/new confusion, unknown-field and duplicate-key smuggling, nonfinite numbers, path traversal/symlinks, digest substitution, treatment-projection omission, roster/split mismatch, pre-registration and qualification substitution, statistical N mismatch and mutable `latest` references are rejected by the contract and artifact-read boundary. Local trusted custody remains the existing trust assumption.

## Y. Tests

`tests/v6/test_s24c_pre10_scientific_contract.py`: 64 passed. Focused legacy/successor group: 356 passed. Full `tests/v6`: 1511 passed (364.22 seconds). `compileall`: PASS. `git diff --check`: PASS. Ruff, flake8, pylint, mypy, pyright, bandit, semgrep and pyflakes CLIs were unavailable.

## Z. Failed S24C Disposition

`FAILED_CLASSIFICATION: SCIENTIFIC_SPECIFICATION_SCHEMA_INCOMPLETE`; `FAILED_REPORT_MODIFIED: NO`. The failed report remains at `docs/architecture/v6/audits/g6_s24c_final_scientific_freeze_blocked_schema.md` with raw SHA-256 `20bb58e26aab06f55dba6bcbe3ec3fe1d8b94b55b0e7bf9bcddf4940ee00e59a`.

## AA. Runtime Transition

`OLD_RUNTIME: 2413a59edbc0316df597d4ae820f4f77df23b38e4699df3607811ba686bec021` (76 files); `NEW_RUNTIME: 8b8357e4442e98ca20eb5f274156497f44240b117f14bc909a0cdf866c605f1a`; `NEW_FILE_COUNT: 77`; `TRANSITION_RECORD_DIGEST: de7d796e4f06212cad1f761a4950267975b502db64884d0b839d4d8e4ecd1dfa`. Q1-R8 remains historically qualified and is not invalidated. A new Q1 qualification is required for the changed source. Sealed records: `backend/outputs/successor_preparation/pre10/post_pre10_runtime_source_manifest.json` (raw SHA-256 `471591bfafec5cb9866d852e43aa50cc6eec1397f3b0e8db302a83bb0c1ca861`) and `backend/outputs/successor_preparation/pre10/runtime_transition.json` (raw SHA-256 `28fc4fad31c5b217093a025f51d40706b7cfe9dd024052b3045e818820ecba74`).

## AB. Side Effects

Live model requests, confirmatory fits, development fits, evaluator invocations, new confirmatory metric/task effect/comparison evidence, real workload authorizations, scientific commitments, real final specifications, real final treatment digests, S24C freeze records, canary starts and V4 modifications: **0** each. Synthetic in-memory fixtures and read-only Q1-R8 evidence checks only.

## AC. Readiness

`READY_TO_RESTART_FINAL_RUNTIME_QUALIFICATION: YES` after human review; `READY_FOR_S24C_FREEZE: NO`. The new source needs a fresh Q1 qualification.

## AD. Stop

`NEXT_STEP_STARTED: NO`; `STOP_MARKER: READY_FOR_HUMAN_REVIEW`.
