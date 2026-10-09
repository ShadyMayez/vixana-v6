# Science continuation verification and merge-readiness review

STEP_ID: `VIXANA_V6_SCIENCE_CODEX_CONTINUATION1`
Date: 2026-10-09 (Africa/Cairo)
Scope: read-only source/evidence inspection, safe tests, and two new Science review contracts. No learner fit, dataset download, graph rewrite, Modeling edit, merge, or push.

## Source and concurrent-work preflight

Science branch `v6/science`, HEAD `cffcc103100eca4cc8a951be6e3f5194dcc23491`; Modeling branch `v6/automl-next`, HEAD `9977e1848273f2bbf3dc949b57845e4b9f647a97`. Science had numerous pre-existing untracked source/tests and no tracked modifications; Modeling had pre-existing modifications to `backend/automl/v6/v6_mainline.py`, `v6_mainline_contracts.py`, and `tests/v6/test_v6_mainline_core.py`, plus untracked work. No active pytest, implementation agent, Git mutation, or writer for the new review paths was observed at preflight. This process check cannot prove that another editor will never write later.

The remediated typed adapter, hardened consumer, sentinel, no-fit bridge, resource sandbox and tests are physically in Science. The authentic `ModelingExecutor`, `modeling_worker_child`, preprocessing compiler/executor, ModelingProgram, registry, candidate manifest and recipe registry are physically in the separate Modeling checkout. The Science bridge pins their checkout HEAD, manifest bytes and loaded module hashes. The sandbox's normal probe limit is measured baseline plus 512 MiB; 64 MiB is only the deliberately small OOM test cap.

The no-fit bridge compiles a genuine typed `ModelingProgram` and records guarded feature views without dispatching a learner. The sandbox runs fixed harmless probes. The authentic Modeling child still has no non-fitting attestation interface. Native categorical missing/literal-value conflation, full-fidelity preprocessing, authentic worker admission, original physical-row HR1, global graph completeness, formal SCT-01 and production admission remain blocked.

## Independent tests at this source state

Bytecode and pytest cache were disabled; no test in these selections invokes `ModelingExecutor.fit`, learner prediction, OOF scoring or a dataset download. `PreprocessingExecutor.fit` appears in synthetic fold-local and defect-reproduction tests and is not learner fitting.

1. `PYTHONDONTWRITEBYTECODE=1 pytest -q -p no:cacheprovider --basetemp /tmp/vixana-science-continuation-r1 tests/v6/test_science_r5_1_typed_ast_trust_anchor_hr2.py tests/v6/test_science_r5_1_synthetic_consumer_requalification1.py tests/v6/test_science_r5_1_runtime_sentinel_guard_hr1.py tests/v6/test_science_r5_1_runtime_sentinel_remediation1.py tests/v6/test_science_r5_1_bounded_execution_readiness1.py tests/v6/test_science_r5_1_execution_bridge_no_fit1.py tests/v6/test_science_r5_1_resource_sandbox_remediation1.py` — **138 collected, 137 passed, 1 failed, 0 skipped**. Failure: `test_bounded_finite_memory_allocation_and_oom_kill` received fail-closed `UNVERIFIED` rather than `OOM_KILLED` because cgroup/systemd OOM evidence was unavailable in that invocation.
2. Five additional bounded 80 MiB allocation probes against a 64 MiB temporary cgroup cap each reported `OOM_KILLED`, process exit 137, clean scope termination and `memory.events.oom_kill=1`. These are independent observations, not a repair of the intermittent evidence race.
3. `PYTHONDONTWRITEBYTECODE=1 pytest -q -p no:cacheprovider --basetemp /tmp/vixana-science-oom-recheck-r1 tests/v6/test_science_r5_1_resource_sandbox_remediation1.py::test_bounded_finite_memory_allocation_and_oom_kill` — **1 collected, 1 passed, 0 skipped**. The earlier failure remains material.
4. `PYTHONDONTWRITEBYTECODE=1 pytest -q -p no:cacheprovider --basetemp /tmp/vixana-science-continuation-r2 scripts/successor_preparation/science_r5_1_typed_ast_adapter_trust_anchor_remediation1/test_adapter.py tests/v6/test_physical_row_canonical_remediation1.py` — **60 collected, 60 passed, 0 skipped**. The canonicalization cases are synthetic fixtures; they do not validate the historical global physical-row graph.

The passing native-defect tests in `test_science_r5_1_bounded_execution_readiness1.py` and `test_science_r5_1_runtime_sentinel_guard_hr1.py` intentionally demonstrate categorical collisions in the native executor. They are evidence of a blocker, not of a fix. The intermittent OOM classification is a newly confirmed verification weakness; no production implementation was changed in this step.

## Scientific dataset and merge decisions

The companion [dataset eligibility contract](science_codex_continuation1_dataset_eligibility.md) requires source/label custody, task/schema evidence, reserved-evaluation isolation, family and exact-row overlap checks, and explicit `UNVERIFIED` for missing evidence. Scoped accepted relations are DID 11 = DID 41077 by counted canonical-row multiset and DID 327 as a counted proper subset of DID 17. Neither relation certifies the global graph. Protected DID 50 was not read.

The companion [merge acceptance checklist](science_codex_continuation1_merge_acceptance.md) identifies Science packages, current source hashes, frozen Modeling binding values, historical evidence, absolute checkout dependencies, negative controls, and post-merge test gates. It does not perform or authorize a merge. The other AutoML workflow owns that integration.

## Next small Science engineering milestone

Propose a separately authorized **sandbox OOM evidence-retention fix**: hold an opened cgroup `memory.events` descriptor before releasing the worker, record initial/final kernel counters across scope teardown, add a bounded child/grandchild allocation challenge, and test repeated OOM classification under scheduler load. Fail closed when counters remain unavailable. This directly addresses the reproduced `UNVERIFIED` race without changing Modeling, fitting a learner, or acquiring data. Do not begin it under this review authorization.

## Final readback after the Science review commit

The separate AutoML workflow advanced Modeling HEAD to `0548b6c05ed7624205c170946d30dfc50270ab85` while this review was finishing. The pinned Modeling executor, child worker, preprocessing executor, candidate manifest and recipe registry byte hashes still match the preflight values. However, the Science bridge's actual `verify_modeling_runtime_source_identity()` now returns `False`: `Modeling git HEAD 0548b6c... != expected 9977e184...`. The expanded tests above ran before this concurrent commit and do **not** certify the final cross-repository state. No Science code or Modeling state was changed to accommodate it. Rebinding the frozen HEAD needs its own source review and authorization; do not update the constant just to regain a passing test.

`SCIENCE_CODEX_CONTINUATION = STOPPED_CONCURRENCY_OR_SOURCE_CONFLICT`

Preserved: `MODELING_R5_1 = FROZEN`; `SCIENCE_CONSUMER_QUALIFICATION = PARTIAL`; `NATIVE_PREPROCESSING_EXECUTOR_FULL_FIDELITY = BLOCKED`; `AUTHENTIC_LEARNER_WORKER_INTERFACE = BLOCKED`; `LEARNER_FITS = 0`; `OOF_SCORES = 0`; `SCIENTIFIC_PHYSICAL_ROW_HR1 = NOT_ACCEPTED`; `AUTHORITATIVE_PHYSICAL_GRAPH_UPDATED = NO`; `PRODUCTION_INTEGRATION = NOT_AUTHORIZED`.
