---
name: wp1-attack-findings
description: Two P0 breaches found by the independent runtime attack on WP1 governance signing
metadata: 
  node_type: memory
  type: project
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# WP1 independent runtime attack

## STATUS after WP1-TRUST-ANCHOR-002 (2026-08-09): **A1 CLOSED · A2 OPEN (owner WP7)**
Re-attack: **24 attacks executed, 1 breach** — the breach is A2, by design.

**A1 closed structurally, proven exercised.** `SignedPayload.public_key` was *deleted* and
replaced by `evaluator_key_id`; `verify_payload()` now resolves the key from a trusted registry
(`VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH`) and returns a `VerificationResult` with reason codes.
The forged-key attack reached the `verify_returned` stage and was refused with **exactly
`UNKNOWN_KEY_ID`** — not an incidental failure. A `CONTROL` attack (genuine sign→verify →
`VERIFIED`) runs first, so a broken fixture can no longer masquerade as 24 repels.

**A2 remains open and the suite stays RED because of it.** The agent-context probe emitted
`PROBE:IMPORTED` → `PROBE:SIGN_ATTEMPTED` → `PROBE:SIGNED`: it reached the signer and got a
valid signature. **Do not soften the suite to green.** Exit 1 here is the correct state until
WP7 closes it; a green suite would be the false-pass failure this audit exists to prevent.

Mitigations that DID land: `sandbox_executor.py` now strips both governance env vars from Stage 4
child processes (agent-generated code no longer receives the signing key path), and
`sign_payload()` requires an explicit capability token — defence in depth, **not** closure.

**Gate rule: no new agent code may be added until WP7 closes A2.**

Note: the Codex MCP connection dropped mid-dispatch on this work order, but the work had already
landed on disk. Verified entirely from bytes and re-run locally — there was no Codex report at all.

**Regression after A1/A2: `16 failed / 767 passed / 1 skipped` (37m08s).** The failing set is
**byte-identical** to the pre-fix baseline — zero new, zero fixed. Passed rose 758 → 767, exactly
the 9 added tests (21 in `test_governance_runtime_identity.py`, was 12). **WP1 introduced no
regressions.** This comparison IS a measured before/after, unlike the earlier 16-failure
attribution (see the caveat in [[wp0-audit]]).

---
## Original findings (2026-08-09, pre-fix)

`docs/wp1_independent_runtime_attack.py` — written by Claude, not by the implementer of
`backend/governance/`. WP0's audit attacked the *library*; this attacks the *runtime boundary*
that actually signs production payloads. **18 attacks, 16 repelled, 2 breached.**

## BREACH A1 (P0) — the runtime has NO TRUST ANCHOR
`backend/governance/signer.py:111` `verify_payload()` reads the public key **out of the
`SignedPayload` it is handed** (`:117`). Nothing pins it to a registry.

Attack: sign the same canonical bytes with a freshly generated attacker keypair, ship the
attacker's public key in the `SignedPayload` → **`verify_payload()` returns True.**

So `verify_payload` proves only "these bytes were signed by whoever supplied this key" —
that is not authentication. The WP0 validator had a `key_registry` keyed by
`evaluator_key_id`; the runtime path dropped it. **This voids the receipt-trust claim.**
Fix: verification must resolve the key from a trusted registry by key id, never from the payload.

## BREACH A2 (P0) — no caller-identity gate on the signer
Attack: a subprocess declaring an agent context imported `backend.governance.signer` and
**obtained a valid signature**.

Static absence of agent importers is evidence about today's tree only. `sign_payload()` has no
caller-identity check, so signer unreachability is a **convention, not an enforced control**.
An agent-reachable signer voids P1 authority separation entirely.

## Regression baseline (2026-08-09) — 16 failed / 758 passed / 1 skipped, 36m31s
Command: `backend/.venv312/bin/python -m pytest tests/backend -q` (project venv, no ephemeral env).

**None of the 16 are attributable to WP1**, established by blast radius rather than a before/after
run: `backend/governance/*` is imported only by its own test; `ensemble_selector.py` and
`requirements.txt` changes are purely additive; the pack docs are read only by `identity.py`.
The single at-risk failure — `test_v6_governance_core.py::…::test_denial_is_recorded`, the only
failing test touching the one file WP1 edited — was **proven timestamp-independent** (see T-006):
`has_been_evaluated` matches on `request_key` alone and never reads a timestamp.

**Honest gap:** there is no pre-WP1 pass/fail baseline, because collection was blocked by the
`Tuple` NameError until it was fixed. The conclusion rests on blast-radius analysis, not on a
measured before/after. A clean baseline worktree was attempted and abandoned — commit `08c8966`
lacks the ~3.5 GB of untracked runtime modules, so it produces false failures.

Slowest two dominate the wall clock: `test_all_dev_rows_used_in_nested_cv` 1004 s and
`test_full_v5_pipeline_fast_run` 507 s — 69% of the run. `pytest-xdist` is NOT installed;
8 cores available, so the suite is single-core by default.
Several failures depend on a live Ollama (`OllamaBrain: all models failed`) — environment-
dependent, not deterministic logic failures.

## Why A2 cannot be fixed in-process (verified 2026-08-09)
**Agents run IN-PROCESS.** `CloudResearchAgent` is instantiated inside `V5Pipeline.__init__`
(`backend/brain/v5/v5_pipeline.py:131-135`); neither `cloud_research_agent.py` nor
`adversarial_self_chat_skill.py` uses `subprocess`/`multiprocessing`. Agent code therefore
shares the interpreter with the signer.

Consequence: **every in-process control is bypassable** — a capability object, an env check, or
import discipline can all be defeated by code in the same interpreter, which can read
`os.environ`, import the module, or open the key file directly. A2 needs a **process boundary**.

**Minimum that fails closed without becoming WP7:** a signer subprocess holding the key, launched
with `VIXANA_GOVERNANCE_SIGNING_KEY_PATH` set, while the agent-hosting parent process never has
it. The existing fail-closed-on-missing-env behaviour already works (attack A7 repelled), and
`backend/brain/v5/sandbox_executor.py:138-143` **already runs a resource-limited subprocess with
explicit `env=` control** — so the machinery exists and does not need inventing. Full process
isolation (mounts, network, IPC, label-blindness) stays deferred to WP7.

## Repelled (16) — genuinely solid
Schema-invalid payloads never reach a signature (float-seconds, integer-seconds, nanoseconds,
malformed/short/long/uppercase/non-hex digests, unprefixed and wrong-prefix `bld_` ids, missing
required field); `canonicalize()` itself gates rather than deferring to `sign_payload()`;
post-signature tampering rejected; sole-`rfc8785`-importer invariant holds; fail-closed with no
path leak when the key env var is unset.

## Method note — this suite initially produced a FALSE PASS, twice
First run: A1 aborted because the fixture didn't match the real schema. Second run: aborted on
the `^bld_` id pattern. Both times the harness reported "repelled" and the suite exited 0.
**An attack that cannot construct its own fixture is not a passing attack.** Now hard-fails as
`A1 NOT EXERCISED` if it aborts early — the same failure mode as the pack's original Test
Vector 2b, reproduced in my own test. Verify that attacks execute, not merely that they exit 0.

See [[wp0-audit]], [[decisions]], [[tickets]].
