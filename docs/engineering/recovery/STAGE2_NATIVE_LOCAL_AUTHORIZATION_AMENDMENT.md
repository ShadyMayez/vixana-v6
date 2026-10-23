# VIXANA V6 — Native Local Authorization Candidate

Status: `CANDIDATE_PREPARATION_ONLY__REVIEW_AND_AUTHORIZATION_REQUIRED`

This document describes the candidate architecture requested after cancelling
the external Ed25519 signer requirement. It is a new source candidate in an
isolated development worktree. The frozen release, historical Ed25519 packets,
and installed inactive system are unchanged.

## Contract

The candidate broker uses `LOCAL_ROOT_POLICY_PEER` authorization:

1. A root-controlled policy binds the operator UID/GID, source manifest,
   dependency lock, deployed interpreter, activation digest, fold plans and
   fixed release paths.
2. The broker accepts only an AF_UNIX stream and obtains `SO_PEERCRED` from the
   kernel. Request fields cannot supply the peer identity.
3. A root-owned one-time authorization record binds one operation, one policy
   identity, one expiry and one attempt. The request carries the exact record
   identity and all source/activation digests.
4. A root-created authorization record carries canonical `issued_at_ms` and
   `expires_at_ms` values, with `0 < expires_at_ms - issued_at_ms <= 60,000`.
   The verifier and ledger reject expired or future-dated records. A durable
   ledger transitions `AVAILABLE → PENDING → CONSUMED` under an
   exclusive file lock. Production state is fixed at
   `/var/lib/vixana-stage2/authorization`; every directory and regular file is
   opened relative to descriptor-validated, no-follow directory handles, with
   root ownership, exact modes, one-link checks, bounded reads, fsync and
   directory synchronization. `PENDING` is a fail-closed interruption state
   and cannot be retried automatically.
5. The existing protected journal and inert dispatcher remain the custody
   boundary. Preparation tests record at most one inert dispatch; no worker is
   launched and no protected service is activated.

The local candidate has no public-key field and never reads the existing PEM
files. The historical `ED25519_PINNED_PUBLIC_KEY` verifier remains available
for old packets and audit replay.

Before loading the local authorization or opening the protected journal, the
local entrypoint performs the mandatory local live preflight. It rehashes the
configured source manifest, dependency manifest and interpreter, checks the
exact source-bound local systemd service/socket and tmpfiles identities, checks
the applicable activation digest and fragment paths, and requires the
supervisor public-key path to remain absent. Any missing, replaced or mismatched
artifact refuses activation.

The production policy loader uses only the fixed
`/etc/vixana-stage2/local-authorization.json` record. It traverses
`/etc/vixana-stage2` component-by-component with `O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC`,
validates root ownership, `0700`/`0600` modes, regular-file type, link count and
bounded canonical bytes from the same open descriptor. The candidate deployment
is explicit and mutually distinct from the historical units:
`vixana-stage2-local-broker.service`,
`vixana-stage2-local-broker.socket`, and
`/run/vixana-stage2/local-broker.sock`. There is no mode fallback and the
historical service/socket remain unchanged.

## Security boundary

Preserved guarantees include fixed source and dependency identity, kernel
peer-credential checks, separate service identities, exact operation and path
bindings, SELinux/systemd boundaries, durable journal ordering, one-time
attempt accounting and fail-closed replay/crash behavior.

The removed external signature no longer proves that an approval came from an
independent owner-controlled signer. A privileged-host compromise can forge or
replace the root policy, impersonate the configured operator, or alter the
local ledger. The candidate must therefore be accepted under a revised threat
model with this loss stated explicitly; it cannot claim cryptographic owner
approval or equivalent compromise resistance.

## Qualification status

The candidate supports focused offline verification of valid and invalid peer
identities, source substitution, operation substitution, authorization replay,
record and ledger path substitution, metadata/link-count rejection, concurrent
consumption, interruption/corruption fail-closed behavior, and inert dispatch.
It does not authorize genuine A–F
qualification. Before protected execution, an owner must approve this revised
security contract and an exact execution scope. Gates B–F retain their existing
dependency order and cannot be marked genuine without their upstream receipts.

## Revised acceptance criteria and qualification handoff

The local candidate is acceptable for source-level security review only when
all of the following remain true: the policy and authorization record are
root-owned and descriptor-validated; peer identity comes only from kernel
`SO_PEERCRED`; request, source, dependency, activation and operation digests
match exactly; the ledger is one-time and durable; `PENDING`, corruption,
replacement and uncertainty stop closed; the dispatcher cannot launch a worker;
and no interactive UID, environment variable, request field or historical
Ed25519 packet can authorize the local path. These criteria deliberately do
not include independent cryptographic proof of owner approval.

The shortest genuine qualification sequence is dependency ordered:

| Gate | Prerequisites | Required evidence and stop condition |
|---|---|---|
| A — local broker | Accepted committed candidate, inactive installation receipt, revised security decision | Root-policy custody, kernel peer credentials, exact request bindings, durable journal/replay and one inert dispatch. Stop on any identity, path, journal or ledger mismatch. |
| B — worker/collector | Accepted A and a separately authorized protected scope | Kernel process identity, cgroup/resource limits, collector custody and terminal receipt. Stop on escape, counter disagreement, timeout or uncertain cleanup. |
| C — dataset custody | Accepted A and owner-approved source rights/admission scope | Exact source/target bytes, rights, split/fold commitments and quarantine evidence. Stop before download or admission on any digest or rights mismatch. |
| D — coordinator | Accepted A and C, plus separate coordinator authorization | Protected coordinator identity, budget conservation and refusal evidence. Stop on eager import, budget drift or unauthorized execution. |
| E — OOF/fitting | Accepted A–D, dataset and fit-specific authorization; physical-fit authority remains zero until explicitly granted | Authentic OOF, provenance, numerical replay and metric evidence. Synthetic or inert rehearsals do not qualify. |
| F — Science exit | Accepted genuine A–E receipts | Independent Science review and explicit Stage 2 acceptance or rejection. No self-issued acceptance. |

No gate is inherited automatically, and no later gate may mint tokens, acquire
datasets, launch workers or fit models under an earlier decision. The local
candidate is therefore `QUALIFICATION_READY__NOT_AUTHORIZED`, not
`STAGE2_ACCEPTED`.

## Verification disposition

The optimized-mode warning is the expected pytest warning that Python `-O`
disables bare `assert` statements; the selected candidate tests use framework
assertions and the warning is retained in the evidence. The one deliberate
deselection is the allowlisted-manifest test: it intentionally compares a
working source file with `HEAD`, so it must remain excluded while this
candidate is uncommitted. Running it directly fails closed with
`deployment source differs from committed bytes`, which confirms the release
integrity boundary rather than a candidate defect.

## Review identities

The worktree source identity and file hashes are reported with the focused test
results. No commit, merge, installation, activation, dataset access, token
consumption, physical fit, or remote push is performed by this candidate pass.

