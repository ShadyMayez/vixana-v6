# Offline Stage 2 evidence completeness and prediction consistency

`tools/release_engineering/stage2_evidence.py` owns a bounded offline fold-evidence
interface. It requires independently supplied expected run, candidate, fold,
task, request, source, dependency, authorization, invocation, boot and prediction
byte identities. Exactly one request receipt, terminal observation, response,
prediction artifact and custody receipt must agree. Missing or duplicate records,
unknown fields, cross-fold/run substitution, malformed types, contradictory
status/counters, nonzero OOM/descendants/exit status and invalid time order refuse
completion. Booleans cannot substitute for integer counters or folds.

The terminal record is a new explicit offline schema. Its declared arm time must
be positive, its fold window exactly 60 seconds, and the observation within that
window. This bounded schema does not represent historical shortened deadlines
at the end of the overall run. It validates supplied counter claims, not their
kernel provenance. It does not replace REC-2293's root terminal record or attest
process lifetime, resource limits, cgroup identity or boot authenticity.

Prediction bytes must match an independent expected digest and the response and
existing `COPIED_UNVERIFIED_SCIENCE` receipt, with exact inventory and byte count.
UTF-8 JSON rejects duplicate keys, nonfinite constants and unknown fields.
Unchanged R29 `prediction_contracts` then checks declared class order, probabilities
and decoded labels, or finite scalar regression vectors, against separately
supplied expected vectors. Numeric strings and booleans are refused by this
transport schema. Hash consistency alone never establishes prediction semantics
or authenticity of the expected values.

Success is explicitly `OFFLINE_CONSISTENT_UNAUTHENTICATED`, with authentication,
execution authorization and scientific acceptance all false. No real evidence
bundle was collected or processed. The interface performs no filesystem reads,
service calls, network access, cryptography, model fitting or worker launch.

## Original source and approval scope

The historical reference is REC-2293, original SHA-256
`f77c823d910ff6507ac52caf91d2446ad7a01a8b09bd2f88cc43753f3d53874f`, member
`candidate/backend/automl/v6/stage2_terminal_custody.py` in
`VIXANA_V6_STAGE2_BROKER_MEDIATED_CUSTODY_634_SCIENCE_HANDOFF.zip`.
Its complete source was inspected. The recovered principle is conservative
completeness and cross-record binding: missing or conflicting terminal evidence
never becomes success. Historical implementation separately reads root cgroups,
checks service/kernel identities, publishes privileged terminal files, reads
journals and invokes collector IPC. None of those functions is imported or
ported by this module. This is an adapted partial recovery with additional
explicit candidate/task/dependency/authorization/artifact identities, not a
verbatim historical collector or a complete REC-2293 disposition.

The archive's `evidence/NEXT_DECISION.md` labels the 634-file proposal host
isolation unverified, terminal reliability unqualified, resource topology
unratified and native execution unauthorized. Its `evidence/README.md` explicitly
denies live integration or native readiness acceptance. Those documentary limits
remain. Current owner authorization supports this synthetic/offline integration;
it does not retroactively approve the source proposal for operation.

## Validation and remaining work

`tests/v6/test_r30_stage2_evidence.py` covers all identity fields in all three
records, missing/duplicate/unknown entries, strict types, status and timing
conflicts, malformed JSON, artifact/receipt substitution, unchanged R29 vector
semantics and a real disposable custody-to-verifier path. The custody fixture
simulates UID metadata; copying and hashing run for real, with no cross-UID host
qualification claimed. A fresh process imports exactly the existing eight inert
V6 modules and refuses other V6 imports. Normal and optimized targeted tests
pass; aggregate receipts and exact counts are recorded in the session handoff.

Remaining operational work includes authentic protected collector observations,
PID/boot/cgroup lifetime, parent/leaf resource telemetry, host trust boundaries,
durable journal integrity and crash/recovery semantics, independent expected
vector provenance, real authorization verification, and independent Science
acceptance. The historical artifact remains unresolved with a specific partial
result mapping.
