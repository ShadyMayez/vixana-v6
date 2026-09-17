# Operator setup — governance signing custody

**This document exists because it did not.** `V5Pipeline.run()` has refused to start since
`fcbfaf3` (2026-08-10) unless two environment variables are set, and until 2026-08-15 the only
things that set them were `tests/conftest.py` and four attack instruments. Production could not
start V5. See `docs/TICKET-A0-production-cannot-run-v5.md`.

## Two steps

```bash
# 1. configure — one identity per HOST, outside the repo
export VIXANA_GOVERNANCE_SIGNING_KEY_PATH="$HOME/.vixana/governance/signing.key"
export VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH="$HOME/.vixana/governance/trusted-keys.json"

# 2. initialise — ONCE, as the operator
python -m backend.governance.init_custody
```

Inspect without creating anything:

```bash
python -m backend.governance.init_custody --status
```

## What init does, and what it deliberately does not

**Creates both halves together.** `signer.py` is asymmetric: `_private_key()` mints a key when
the path is absent, while the trusted-key registry must already exist and is created by nothing.
Init writes both or neither — *a file that must exist but is created by nothing* is the same gap
one layer down.

**Reuses `register_local_development_key()`.** The key id is `derive_evaluator_key_id(pub)`, and
a second derivation of it would be the two-implementations defect this project has recorded
seven times. Init calls the same function the loader verifies against.

**Creates nothing implicitly.** `require_initialised_custody()` refuses when custody is absent
and mints nothing. Signing identity is an explicit operator act, never a side effect of a run.

**Is idempotent.** Re-running reports `created_key: false, created_registry: false` and reuses
existing material. It never overwrites a key — `signer.py` opens with `O_EXCL`.

## Permissions

The key is written `0600` and `signer.py:107-112` **refuses to load any key file with group or
other bits set**. If you copy custody between hosts, preserve the mode.

## Containers

Mount the custody directory; do not bake it into an image. A key on an image path does not
survive a rebuild, and a key copied into an image will usually arrive world-readable and be
refused on load.

## Rotation

**Additive-only by construction. There is no revocation and no expiry.**
`derive_evaluator_key_id` gives a new key a new id, so adding one leaves old signatures
verifiable. Nothing in `signer.py` removes or expires an entry.

⛔ **This is a decision, not an omission** — recorded at `docs/governance_key_custody_decision.md`
§4. An unstated rotation story is the same shape as the unstated custody story that caused this
document to be needed.

## ⛔ Residual gap — stated, not hidden

`require_initialised_custody()` is enforced by the **production runner**
(`backend/run_v5_production.py`). A caller that imports `V5Pipeline` directly and sets the two
variables to a fresh path will still get a key **silently minted** by `_private_key()`.

Closing that completely means changing `signer.py` so creation requires an explicit flag. That is
a governance-logic change which would regress every test relying on fixture auto-creation, so it
is **out of scope for this package and ticketed** rather than done quietly.
