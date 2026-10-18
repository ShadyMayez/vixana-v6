# Inert commercial wire contracts

`contracts.py` is a byte-exact copy of the G2 synthetic handoff's versioned data contracts (SHA-256 `7e3f62e8a2603852b064f0c49b61d6309f7e0c5e0e1d4002a51d26451438119b`). It depends only on the Python standard library. The module defines canonical JSON, strict decoding, resource bounds and typed plan/observation/receipt records. It does not instantiate an authority, broker, worker, ledger, key or runtime.

This repository integration is limited to inert contract construction and validation. A `CommercialExecutionPlanV1` value, including its syntactically supported operation names, grants no execution permission. The module is not connected to the product API or a release profile. The later local-product variant adds `AuthorityCompletionProofV1`; that addition and the operational commercial modules remain outside this batch pending their own compatibility and Science review.

Run the repository-owned regression with `python -m unittest discover -s tests/v6 -p test_r30_commercial_contracts.py -v` and repeat with `python -O`.
