# PRE1-R: classification of the 25 PRE1 V6 test failures

Baseline: `main@bad6037afa9bbc2a3a859e3c3e169b45b30c9e0e`, provisional PRE1
runtime identity `c3ee32fe8630b8987b8cb4f20b19879ad672c462c74534fe320790355ef7c703`.
This table records the failure before any PRE1-R test migration. It is an
engineering review; it changes no historical artifact or scientific contract.

Codes: A = stale fixture expectation; B = intentional contract migration;
C = real production regression; D = historical artifact expectation that must
remain unchanged; E = test bug.

| # | Test | Failure | Production path exercised | Class | Reason |
|---|---|---|---|---|---|
| 1 | `test_gate6_s18b_r_durability.py::test_n64_zero_execution_state` | Global TaskEffect count 85, expected 1 | Historical output inventory, not runtime code | E | The unscoped `backend/outputs/**` glob includes later V3/V4 campaigns; N64-specific zero execution must be checked within N64 identity. Preserve the original N64 closure. |
| 2 | `test_gate6_s18b_r_durability.py::test_post_repair_source_identity` | Current source hash differs from S18B fixed hash | `gate6_orchestration.get_current_source_identity` | A | S18B's historical hash is a time-specific sentinel, not the present mutable source identity. Preserve the S18B record. |
| 3 | `test_gate6_s18c_authorizations.py::test_zero_n64_execution_invariants` | Global TaskEffect count 85, expected 1 | Historical output inventory, not runtime code | E | The global glob counts later experiments as N64 evidence. Preserve N64 closure and scope the assertion. |
| 4 | `test_gate6_s18c_r_audit.py::test_frozen_canonical_identities` | Current source hash outside old S18C/S19A set | `gate6_orchestration.get_current_source_identity` | A | Frozen design/roster/policy identities still have historical assertions; only the live source identity assertion became time-stale. |
| 5 | `test_gate6_s18c_r_audit.py::test_zero_n64_execution_invariants` | Global non-Task15 TaskEffect count 82, expected 0 | Historical output inventory, not runtime code | E | Later campaign outputs are unrelated to N64 execution; the glob lacks experiment identity confinement. |
| 6 | `test_gate6_s19a_observability.py::test_tier_c_isolation_and_source_staleness` | Global TaskEffect count 85, expected 1 | Historical output inventory, not runtime code | E | Later campaigns invalidate a global artifact-count proxy for the closed N64 state. |
| 7 | `test_gate6_s20c_operational.py::test_s20c_source_identity_exact` | Current source hash outside historical S20C list | `gate6_orchestration.get_current_source_identity` | A | The hard-coded hashes identify past repairs, not the current source generation. |
| 8 | `test_gate6_v4_implementation.py::test_7_worker_reconstruction_small_numeric` | `/2.0` requires Arrow manifest | `worker_reconstruction.WorkerControlReferenceBundle` | B | Historical ARFF fixture omitted its legacy `/1.0` schema. |
| 9 | `test_gate6_v4_implementation.py::test_8_worker_reconstruction_mixed_numeric_categorical` | `/2.0` requires Arrow manifest | `worker_reconstruction.WorkerControlReferenceBundle` | B | Same legacy ARFF fixture migration. |
| 10 | `test_gate6_v4_implementation.py::test_9_worker_reconstruction_missing_values` | `/2.0` requires Arrow manifest | `worker_reconstruction.WorkerControlReferenceBundle` | B | Same legacy ARFF fixture migration. |
| 11 | `test_gate6_v4_implementation.py::test_10_worker_reconstruction_high_dimensional` | `/2.0` requires Arrow manifest | `worker_reconstruction.WorkerControlReferenceBundle` | B | Same legacy ARFF fixture migration. |
| 12 | `test_gate6_v4_implementation.py::test_11_worker_reconstruction_feature_program_ast` | `/2.0` requires Arrow manifest | `worker_reconstruction.WorkerControlReferenceBundle` | B | Same legacy ARFF fixture migration. |
| 13 | `test_gate6_v4_implementation.py::test_12_worker_reconstruction_locked_refit_outer` | `/2.0` requires Arrow manifest | `worker_reconstruction.WorkerControlReferenceBundle` | B | Historical outer-refit fixture uses ARFF and raw row IDs; it is explicitly legacy. |
| 14 | `test_gate6_v4_implementation.py::test_13_worker_reconstruction_classification_class_order` | `/2.0` requires Arrow manifest | `worker_reconstruction.WorkerControlReferenceBundle` | B | Same legacy ARFF fixture migration. |
| 15 | `test_gate6_v4_implementation.py::test_15_worker_reconstruction_exact_sha256_parity` | `/2.0` requires Arrow manifest | `worker_reconstruction.WorkerControlReferenceBundle` | B | Same legacy ARFF fixture migration. |
| 16 | `test_gate6_worker.py::test_coordinator_verifies_artifact_digest_matches_child` | Commitment authorization absent from accepted registry | `gate6_authority.can_continue_commitment`, `gate6_worker.execute` | B | Real-fit helper injected a scripted authorization and mutated private maps instead of public registration. |
| 17 | `test_gate6_worker.py::test_coordinator_accepts_valid_reload_verification_record` | Same registry refusal | Same | B | Same helper contract migration. |
| 18 | `test_gate6_worker.py::test_coordinator_rejects_child_reload_deserialize_failure` | Same registry refusal | Same | B | Same helper contract migration. |
| 19 | `test_gate6_worker.py::test_coordinator_rejects_child_reload_prediction_mismatch` | Same registry refusal | Same | B | Same helper contract migration. |
| 20 | `test_gate6_worker.py::test_coordinator_rejects_child_reload_class_order_mismatch` | Same registry refusal | Same | B | Same helper contract migration. |
| 21 | `test_gate6_worker.py::test_coordinator_records_unreached_milestones_as_none` | Same registry refusal | Same | B | Same helper contract migration. |
| 22 | `test_gate6_worker.py::test_coordinator_distinguishes_learner_failure_from_coordinator_failure` | Same registry refusal | Same | B | Same helper contract migration. |
| 23 | `test_gate6_worker.py::test_coordinator_dispatches_real_fit_child_when_mode_is_real_fit` | Same registry refusal | Same | B | Same helper contract migration. |
| 24 | `test_gate6_worker.py::test_durability_and_restart_preserve_real_fit_status_faithfully` | Same registry refusal | Same | B | Same helper contract migration. |
| 25 | `test_gate6_worker.py::test_coordinator_strips_hook_before_child_launch` | Same registry refusal | Same | B | Same helper contract migration. |

The historical identity and closure values remain valid as historical facts.
No row above justifies relaxing successor `/2.0` reconstruction or allowing a
forged/unregistered real-fit commitment.
