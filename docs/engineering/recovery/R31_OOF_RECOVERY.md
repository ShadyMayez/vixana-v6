# R31 complete offline out-of-fold replay diagnostic

`tools/recovery/historical_replay.py` now reconstructs a candidate's full OOF
prediction array from supplied fold evidence, instead of checking isolated folds
only. It verifies expected fold inventory, exact development-row coverage,
common evaluation identity and the existing current-metric fold diagnostics,
then scores the reconstructed arrays through unchanged accepted
`metric_contract.validate_metric_input` / `independent_score`.

This is executed pure numerical/contract code. Controller, coordinator,
empirical_evidence, trial_authority, workers and historical modules are never
imported. No extracted protected AST is executed and no V6 source is changed.
The user's explicit source-integration scope supplies the architectural plan:
recover complete offline replay with strict identity, preserve R29 arithmetic,
and leave live scientific admission separately gated. Review found the scoped
implementation conforms to that plan; live authenticity and admission remain
unimplemented, not inferred from passing tests.

## Source comparison and provenance

Original archive members were read and their full bytes rehashed successfully:

| ID | Original SHA-256 | Recovery scope |
|---|---|---|
| REC-0042 | `f8aceff1200e167af4a27399a2379da26c7e9f855006dbdf7b5ac5f4a133c943` | Historical coordinator row-list hashing, reused by fold diagnostics |
| REC-0045 | `2c78b2a3c8c0ae8c6f7d91dfd2fc4dd54837c1a638844c355219483b203b5b34` | Historical fold-to-development-row reconstruction, full OOF scoring and dispersion comparison, adapted with current protections |

Paths are unchanged from the complete R30 register. REC-0042 is the coordinator
member in `VIXANA_V6_D3_CONTROLLER_EXECUTION_TRUTH_CLOSURE1.tar.gz`; REC-0045 is
the empirical-evidence member in
`VIXANA_V6_D3_EXECUTION_TRUTH_ADVERSARIAL_CORRECTION2.tar.gz`. Both reside under
`codex-vixana-review-20261013/history/ARCHIVES` in the read-only historical root.
Their complete original paths remain in the register; no new catalog identity
is invented. Both IDs remain partial/unresolved because coordinator execution,
evidence ledgers, real fit provenance and scientific admission are not recovered
by this pure diagnostic.

Accepted current `backend/automl/v6/empirical_evidence.py` SHA-256:
`165b9b8abb7dbf0f3f3d687f265b7f45ad19bec01fe9e7d8fa73ec8821e0f6f4`.
Its verifier was inspected as source, not imported. Compared with D3, R29 adds
supported schema/completed status, common identity/class ordering, unique fold
identity, full classification probability vectors, leakage/target alignment,
finite claims and stored-discrepancy consistency. The new diagnostic retains
these protections, including probability-matrix validation for **schema 1.1
accuracy**, even though the general metric scorer also supports label vectors.
D3's skipped failed records do not become silent omissions here.

The scalar arithmetic is current R29 metric arithmetic. The reconstructed OOF
metric is calculated from the full arrays, never the mean of fold scores.
Dispersion uses the same NumPy sample-first rule as current empirical replay,
with the existing historical population fallback when its claim matches within
tolerance. The result names the selected convention. Unlike the existing
verifier's zeroed fallback discrepancy, this diagnostic retains the actual
absolute population discrepancy; it does not hide a small nonzero difference.
This difference is reporting, not a change to accepted science.

## API and external expectations

Call `recheck_archived_oof(records, ...)` with explicit keyword arguments:

- `development_rows` and `development_targets`: unique string row IDs and
  aligned JSON targets. Target equality preserves primitive types.
- `expected_identity`: exactly the fields in `OOF_IDENTITY_FIELDS`—experiment,
  step, fixture, candidate ID/digest, learner, task, metric, schema and class order.
- `expected_source_digest`, `expected_dependency_digest`, `expected_split_digest`:
  caller-supplied lowercase SHA-256 identities.
- `fold_manifest`: one entry per expected fold with `fold_idx`,
  `complete_payload_digest`, those three external digests, and exact ordered
  `train_row_ids` / `val_row_ids`.
- `metric_direction`, `claimed_oof_metric`, `claimed_fold_std`, and optional
  nonnegative finite `tolerance` (default 1e-6).

The empirical record formats **do not embed source/dependency/split digests**.
The separate manifest binds those external assertions to each complete supplied
record digest. It checks consistency with the caller's expected values, not the
origin or truth of those assertions. Someone able to replace the bundle and its
expectations can make new self-consistent claims. The result explicitly reports
`provenance_origin='caller_supplied_unauthenticated_manifest'`,
`authenticated=False`, and `current_admission=False`.

Schema 1.0 remains an explicit historical diagnostic input. For classification,
its expected class order is supplied externally, as in the existing single-fold
interface. No implicit schema upgrade, historical numerical defect emulation or
current admission occurs. Mixed schema input is refused. An independent current
Science acceptance and authenticated external provenance remain necessary.

The manifest adds stricter offline completeness boundaries: missing/unexpected
or duplicate fold IDs; repeated request IDs, worker-request digests or opaque
token IDs; cross-source/dependency/split assertions; split row changes; duplicate
validation coverage; unknown development rows; and training rows outside the
supplied development population all refuse. Training sets need not be exact
complements, allowing the caller's declared split policy; that policy's
legitimacy is not inferred. Current per-fold hashing/leakage/target checks remain.

Structural, identity and scientific-input failures raise
`HistoricalEvidenceError`. Numerical claim mismatches produce a diagnostic with
`within_tolerance=False`, preserving detailed discrepancies and original inputs.
Results include ordered fold diagnostics, reconstructed-array digest and complete
input digest. Fold delivery order cannot change the receipt; supplied development
row order remains authoritative. These hashes are consistency commitments only.

## Validation

`tests/v6/test_r30_historical_replay.py`: **43 tests, 71 subtests pass** in normal
and optimized Python. This includes the prior 22 tests and 21 new OOF tests.
Optimized mode produces pytest's expected warning; no skip was added.

New tests execute actual repository-owned code over synthetic records. They
cover reconstructed RMSE distinct from mean fold RMSE, delivery-order invariance,
sample/population dispersion, legacy non-admission, missing/duplicate/unexpected
folds, cross-candidate/run/task/schema identity, external source/dependency/split
substitution, uncovered and duplicate rows, target/split/leakage errors,
request/token reuse, unbound receipt tampering against complete-payload pins,
malformed contracts, unsuccessful numeric claims, terminal failures, truncated
vectors, class ordering and validly hashed invalid probabilities.

A fresh-process test executes real classification OOF reconstruction with an
allowlist of only nine inert V6 modules: package, authorization, canonical,
contracts, lineage, metric_registry, policies, metric_contract and
prediction_contracts. It refuses every other V6 import. This demonstrates the
scoped test import boundary, not kernel isolation or controller qualification.
Supported-runtime and isolated committed-source integration results are reported
by the parent session's final receipts; these targeted host results alone do not
establish Ubuntu/Python 3.12 readiness.
