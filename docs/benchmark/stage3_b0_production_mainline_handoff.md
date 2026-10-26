# Stage 3 B0 Core production handoff source remediation

This milestone repairs production Mainline source for the proposed credit-g
OpenML task 168757, repeat 0, fold 0 engineering attempt. It issued no owner
or Science approval, admitted no dataset, created no protected authorization,
launched no broker or worker, fitted no estimator or preprocessing program,
and produced no genuine prediction or score. `PHYSICAL_FIT_AUTHORITY=0`.
The deterministic first-fit preflight is
[`stage3_b0_core_first_fit_final_preflight.json`](stage3_b0_core_first_fit_final_preflight.json);
its current digest is recorded in that JSON. Subsequent no-fit resource work is
documented in [`stage3_b0_resource_enforcement_qualification.md`](stage3_b0_resource_enforcement_qualification.md).

## Gate 6 authority

`V6MainlineOrchestrator.run_pipeline` now requires an externally supplied
`ExperimentSpecification`, base `ExecutionAuthorization`,
`WorkloadAuthorization`, `ExecutionCommitment`, and a
`ScriptedSubprocessCoordinator` backed by `Gate6ExecutionAuthority`. It never
creates an authority, commitment, resource policy, or receipt ledger. Before
intake, it checks the run, task, source, split, resource policy, base decision,
exact planned fits, and durable ordered registration receipts. Gate 6's
`register_execution_commitment` remains the controlled registration method;
Mainline consumes that record. A private-map-only insertion, in-memory test
fixture, consumed or quarantined attempt, or closed/expired batch fails before
preprocessing or worker request construction. The worker coordinator repeats
the registered fit and request checks before subprocess launch.
The B0 handoff additionally requires an explicit expiry bound into its digest;
Mainline checks it against the current wall clock before intake.

The B0 specification must bind the external seed, resource, positive-class,
dataset-admission, official-split, handoff and worker identities. Those
approval digests are required inputs; none are generated here. Source checks
and digest equality do not themselves establish the issuers' authenticity.
The existing `LOCAL_ROOT_POLICY_PEER` broker remains untouched. Its protected
host qualification and execution binding must be demonstrated separately.

## Policy and seed

The engineering plan proposes a 2-core, 4096-MiB, 300-second batch ceiling.
The B0 handoff validates the identity of the separately registered policy; it
does not itself impose those three values. Registration and review must verify
them against the plan. The handoff requires OS-enforced process-tree memory control, cross-process serial
Mainline execution, no retry fits, and one planned attempt for each of the 17
Core V1 coordinates. The approved `ResourceExecutionPolicy` digest is used
unchanged by Mainline, Gate 6 and the worker; the real request thread count
equals that policy's thread count. Gate 6 records a `ResourceObservation` for
each attempt, and Mainline rejects an observation exceeding the approved
time or memory ceiling. The batch clock now starts before intake; the 17
per-attempt ceilings plus finalization reserve must fit within the total, and
every fit must preserve ceilings for all remaining fits. The 20-second test
ceiling cannot fund 17 attempts under the 300-second proposal. A 14-second
uniform allocation is proposed for approval, not approved. Kernel cgroup
controls and accounting are implemented and exercised only with disposable
no-fit probes; protected host enforcement remains unqualified.

The B0 slot seed is the first four bytes, interpreted big-endian, of SHA-256
over canonical compact ASCII JSON of
`["vixana-b0/credit-g-slot-seed/1",168757,"VIXANA_CORE",0,0,root_seed]`.
This is an explicit versioned encoding of the proposed domain-separated
derivation; the exact rule itself remains subject to Science/owner approval.
The owner selected root seed 42 for the engineering smoke; its derived slot
seed is 999734655. The handoff binds the derived seed to the
official slot, the nested split's inner seed, every planned fit, adapter
configuration, worker request, finalist configuration and metric evidence.
Core's static feature-program generation has no random seed. Passing a seed
to scikit-learn/CatBoost and controlling thread environment variables does
not establish bitwise reproducibility across hosts or library builds.

## Held-out export

The locked finalist refit still trains only on outer-training rows and predicts
on the ordered outer-evaluation rows. B0 requires outer-evaluation targets to
be masked as `None` at Mainline intake; it returns no outer metric and marks
`independent_metric_pending`. The held-out truth must reach the independent
scorer through its own authenticated custody path. Classification labels in the worker
input retain source values (`good`,`bad`). When an estimator's native
probability order differs, the real child maps columns by class identity to
the requested source order before serialization and repeats the mapping on
reload verification. A class-domain mismatch fails.

The final Mainline result now carries `outer_prediction_block` and
`outer_prediction_export` only after a completed real-worker result with a
physical worker identity, matching Gate 6 start/finish receipts in the durable
ledger, verified model and prediction artifact bytes, passed reload check,
matching input bundle and exact train/evaluation rows, authorized seed and
configuration, `good,bad` probability columns and `bad` as positive class.
The export records task, comparator, metric, finalist, authorization,
commitment, worker, resource, row and artifact identities. It carries no
held-out labels or scores. The independent truth custodian and scorer remain
separate; the existing synthetic B0 custody module cannot promote fixtures
to a real result.

`pending_core_prediction_references` maps a worker export into the existing
v1/v2 receipt evidence keys while leaving dataset admission, split admission
and independent metric recomputation absent. It cannot form a successful
receipt by itself. The historical comparator candidate source pin remains
the frozen earlier snapshot; the new preflight separately hashes the revised
production Mainline, Gate 6, worker, export and receipt source.

## Evidence and remaining gates

- `SOURCE_IMPLEMENTED`: production handoff and worker contracts are changed.
- `NON_FIT_INTEGRATION_TESTED`: no-fit tests exercise refusal, request
  construction, class mapping and prediction validation.
- `SOURCE_IMPLEMENTED`: the worker now requires and verifies cgroup v2 CPU,
  memory and pids controls, kernel observations and complete tree cleanup.
- `NON_FIT_CGROUP_V2_EXERCISED`: bounded disposable probes observed OOM,
  CPU throttling, timeout, task peaks, cleanup and cross-process locking.
- `PROTECTED_HOST_UNVERIFIED`: the inactive installed broker still has a
  historical SELinux socket-create denial; its unit has no cgroup delegation.
  No protected broker or worker has been launched to qualify the new path.
- `REAL_FIT_NOT_PERFORMED`, `SCIENCE_APPROVAL_PENDING`,
  `PHYSICAL_FIT_AUTHORITY_ZERO`: there is no empirical outcome.

Formal dataset rights/admission, source-label and positive-class decision,
raw Core preprocessing and single-inner-partition eligibility, exact 300-second fit allocation, resource enforcement/hardware parity,
failure policy, Science review, owner approval, registered Gate 6 authority,
and broker host qualification remain pending. The first fit, if later
authorized, is an engineering capability check and cannot support a
superiority claim.

The next action toward that attempt is a separately authorized protected-host
qualification of the `LOCAL_ROOT_POLICY_PEER` broker socket and enforceable
resource boundary, recording a real readiness result without running Core.
