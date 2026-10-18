# Inert commercial contracts and observations

`contracts.py` is byte-identical to the G2 remediation contracts (REC-1350,
SHA-256 `5ea485158e4a7e837be16c182a0ad06ac52b2336fae5caa5c01ffeaeff41eabc`).
It retains all earlier G2 contracts and adds `AuthorityCompletionProofV1`.
Canonical JSON, strict decoding and typed records use only the standard
library. A plan grants no execution permission. A parsed proof validates
structure only; its signature is opaque and may be empty.

`doctor.py` provides read-only host observations with explicit unknown states.
It opens no socket, runs no command, and never authorizes execution. A socket
entry or mount option does not establish liveness or containment. Neither
module imports authority, crypto, broker, worker, ledger or product runtime.

Run `python -m pytest tests/v6/test_r30_commercial_contracts.py tests/v6/test_r30_commercial_diagnostics.py`
and repeat with `python -O`. See
`docs/engineering/recovery/R30_G2_INERT_DIAGNOSTICS_RECOVERY.md` for source
lineage, reporting corrections and remaining operational dependencies.
