# G6-S24C-PRE13 managed outcome forensic trace (before source edits)

## Authority and domains

`physical_fit_provenance.py` writes a real `STARTED` before estimator `.fit()`. A worker `FINISHED` has `COMPLETED` or `FAILED`; a verified test parent may write `FAULT_INJECTED_TERMINAL` only for test-only direct fits. This proves physical execution, not Gate6 acceptance. `Gate6ReceiptKind.FIT_ATTEMPT_STARTED` binds the managed launch; `FIT_ATTEMPT_FINISHED` is the authoritative managed terminal receipt. `AttemptOutcome` defines `STARTED`, `COMPLETED`, `FIT_FAILED`, `TIMED_OUT`, `CANCELLED`, `RESOURCE_LIMIT_EXCEEDED`, `INTEGRITY_FAILED`, and `WORKER_LAUNCH_FAILED`.

| Gate6 attempt outcome | With real physical STARTED | Outcome domain |
|---|---|---|
| `COMPLETED` | Success-compatible only with physical `FINISHED=COMPLETED` | SUCCESS_COMPATIBLE |
| `FIT_FAILED` | Non-success; compatible with physical `FINISHED=FAILED`, or a verified missing FINISHED after crash | MANAGED_FAILURE / FAULT_TERMINAL |
| `TIMED_OUT` | Non-success; compatible with physical failure or verified missing FINISHED | MANAGED_FAILURE / FAULT_TERMINAL |
| `CANCELLED` | Non-success; compatible with physical failure or verified missing FINISHED | MANAGED_FAILURE / FAULT_TERMINAL |
| `RESOURCE_LIMIT_EXCEEDED` | Non-success; compatible with physical failure or verified missing FINISHED | MANAGED_FAILURE / FAULT_TERMINAL |
| `INTEGRITY_FAILED` | Non-success; compatible with physical failure or verified missing FINISHED; physical COMPLETED may mean post-fit custody failed but must never count as a clean success | INTEGRITY_FAILURE / FAULT_TERMINAL |
| `WORKER_LAUNCH_FAILED` | A real physical STARTED contradicts a claimed launch failure | INTEGRITY_FAILURE |
| `STARTED` | Not a terminal outcome | UNRESOLVED |
| Missing terminal receipt | No authoritative completion | UNRESOLVED |

Physical `FINISHED=FAULT_INJECTED_TERMINAL` is test-only, never a worker-completed managed fit. A managed physical `FINISHED=FAILED` paired with Gate6 `COMPLETED` is contradictory and fails closed. A managed physical `FINISHED=COMPLETED` paired with any non-success Gate6 terminal remains a physical fit but is not a clean managed completion. A missing worker FINISHED plus a verified non-success Gate6 terminal is a fault terminal. A missing worker FINISHED plus Gate6 COMPLETED is unresolved.

## Existing readers and failure

`census_physical_fits` scans Gate6 ledger receipt wrappers, proof files, physical STARTED/FINISHED and model artifacts. It currently checks only existence of the managed terminal for a fit with physical FINISHED, then increments `completed` directly from the physical record. This accepts physical COMPLETED + Gate6 INTEGRITY_FAILED with zero defects. `build_physical_fit_census_v1` calls this scanner and builds rows from the physical outcome, so two independent scans reproduce the same wrong success. The immutable PRE12 stop evidence is `backend/outputs/successor_preparation/pre12/pre12_security_review_stop.json`.

## Contract decision

The census `/1.0` serialized fields already require zero `unresolved`, `duplicates` and `unprovenanced` for acceptance; `fits[].terminal_outcome` is the qualification classification, with physical STARTED/FINISHED preserved as bound references. Reconciliation can classify a managed mismatch as failed plus a census defect, and no new required serialized field is needed. That enforces intended success semantics for previously contradictory evidence. Preserve census `/1.0`, qualification `/2.0`, scientific spec `/2.0` and freeze `/2.0`. Do not mutate PRE12 artifacts.
