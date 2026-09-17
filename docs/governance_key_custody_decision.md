# Key custody — design ruling

**Owner-ruled 2026-08-15, before implementation.** Answering this inside a wiring order would
have answered it by accident.

## 1. Explicit init. Auto-generation does not survive contact with production.

Silent minting means signing material is created as a **side effect of a run**, with nothing
recording that it happened or which run did it. For a system whose entire claim is attributable
evidence, **the identity that signs the evidence must not appear by accident.**

- `_private_key()`'s auto-generation in `signer.py:126-129` **stays as-is for tests** — it is what
  makes fixtures cheap and it is not being changed.
- The **production path requires the key to already exist** and fails if it does not.

⛔ **This is not softening the guard.** It is a second, stricter precondition in front of it.
Constraint 1 holds: `_validate_confirmation_signing_configuration` is untouched, and nothing
mints a key to satisfy it.

## 2. One init step produces BOTH halves.

`signer.py` today is asymmetric: the private key auto-generates when absent
(`_private_key`), the trusted-keys registry does **not** — it must already exist, be readable,
be a JSON object, and every entry must satisfy `derive_evaluator_key_id(pub) == key_id`
(`signer.py:140-186`).

So an operator who sets both variables gets a key minted silently, then a hard failure on the
registry. **The init step creates both**, the registry containing the local public key.

> **A file that must exist but is created by nothing is exactly the gap A-0b describes,
> reproduced one layer down.** One init producing both halves means the asymmetry stops
> existing rather than being documented around.

## 3. Outside the repo, outside any container-copied path, ONE IDENTITY PER HOST.

**Not per worktree.** The identity is the **evaluator's**, not the checkout's. A worktree is a
working copy, not a separate signing authority.

If worktrees held separate keys, evidence produced in one would be unverifiable in another and
the registry would need every worktree's key — **turning a governance boundary into a bookkeeping
artifact.** Three worktrees exist on this host right now.

The key must **survive a container rebuild**, which means a **mounted path, not an image path**.

## 4. Rotation — DEFERRED, and the deferral is a decision

> **Rotation is additive-only by construction. No revocation and no expiry exists. This is a
> DECISION, not an omission.**

`derive_evaluator_key_id` means a new key yields a new id, so adding one to the registry leaves
old signatures verifiable. Nothing in `signer.py` removes or expires an entry.

⛔ Written down because an unstated rotation story is the same shape as an unstated custody
story — it would reproduce A-0b a third time.

## The package this rules

Explicit init producing key **and** registry · documented operator configuration · deployment
surface · this deferral recorded. **Acceptance: a real run past `v5_pipeline.py:230` with no
pytest involved.** Constraint 1 holds throughout — the guard itself is untouched.
