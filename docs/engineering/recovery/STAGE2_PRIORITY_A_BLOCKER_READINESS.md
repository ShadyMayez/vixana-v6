# Stage 2 Priority A broker/custody blocker readiness

Date: 2026-10-18

Original disposition: `BLOCKED_MISSING_DEPLOYED_BROKER_ADAPTER`

Implementation outcome (2026-10-19): commit `1a55866` closes the source gap with
an inactive, non-launching adapter, pinned-public-key verifier and distinct
protected journal. Current engineering status is
`IMPLEMENTED_SYNTHETICALLY_VERIFIED`; deployed authentication and protected
custody remain unqualified. The non-executable readiness manifest is
`STAGE2_PRIORITY_A_QUALIFICATION_READINESS.json`.

Safe integration follow-up (2026-10-19): commit `cabe531` requires a committed
launch observation before protected collector custody, preserves cancellation
as a request rather than terminal proof, and durably binds inert terminal and
resource identities. This does not collect host facts or reduce the deployed
qualification requirements.

Inactive deployment follow-up (2026-10-19): commit `d3f1196` adds the service
entry point, detached signer boundary, strict deployment configuration, split
offline/live preflight contract and allowlisted identity-manifest generator.
The original implementation blocker is closed. No service was activated and no
protected host path was inspected. The remaining state is
`DEPLOYMENT_INFRASTRUCTURE_IMPLEMENTED_OWNER_INPUTS_REQUIRED`.

Ubuntu target follow-up (2026-10-19): commit `bd9eac9` fixes the planned target
contract to a dedicated Ubuntu 24.04 LTS VM and adds disabled-by-default service
and socket renderings, systemd descriptor adoption, tmpfiles metadata, Ubuntu/VM
preflight checks and expanded expected-versus-observed manifest identities. No
VM or live deployment path was accessed; the selected target is not observed
deployment evidence and no prior sandbox is treated as equivalent.

Option A policy follow-up (2026-10-19): commit `6b4a684` records owner approval
for the restricted root broker and root-owned journal architecture, proposes the
exact account/unit/path names for decision, hardens the zero-capability service
profile, and adds a canonical inactive configuration template. All non-root
numeric identities, key bytes and VM observations remain unresolved.

This record is a non-executable engineering baseline. It is not a live
qualification proposal, an activation decision, an attempt reservation or an
authorization to access credentials, protected journals or workers.

## Original demonstrated blocker (closed)

At baseline commit `39dda07`, the repository did not contain a deployed Stage 2 adapter that joined
kernel peer identity, production signature verification, protected durable
reservation custody and post-commit dispatch.

The source evidence is direct:

- `stage2_broker_plan.py` describes itself as planning only. It fixes paths,
  identities and command bytes, but has no runner, socket, key reader, verifier
  or submission API. `test_r30_broker_plan.py` asserts the operational APIs are
  absent.
- `stage2_protocol.py` validates a caller-supplied UID and structural signature
  encoding. Its only cryptographic implementation is `SyntheticPeerVerifier`,
  which returns `authenticated=False`.
- `stage2_offline_session.py` has no socket or service adapter and forces every
  result to `authenticated=False` and `execution_authorized=False`.
- `DurableJournal` is explicitly a disposable synthetic fixture, not the fixed
  protected journal at `/var/lib/vixana-stage2/runs/broker.jsonl`.
- `stage2_supervisor_gate.py` does perform `SO_PEERCRED`, Ed25519 operations,
  cgroup readback and fsynced evidence, but only for a one-use pre-fit child gate.
  It does not accept or verify the root-broker wire schema, own reservations or
  dispatch a broker launch.

Owner authorization alone could not produce genuine Priority A evidence at that
baseline. The implementation gap was subsequently closed by the accepted
commits recorded above; deployed evidence remains future work.

## Frozen baseline identities

Baseline commit: `39dda077b4b01f1d698438abd22486896221ed45`

Baseline tree: `afa7c0aec5361f5ff4c73dd4d7c3797262271b91`

These identities describe the blocker only. They are not an execution proposal
and consume no attempt.

| Committed path | Git blob | SHA-256 |
|---|---|---|
| `tools/release_engineering/stage2_broker_plan.py` | `dd13dfc017b04ba4e081a63650ee5b3c4f293bdc` | `edbe1d9f138ae439a4b663d58a7d9d812495d7ef7c0ad154ae5a1ae53e387aca` |
| `tools/release_engineering/stage2_protocol.py` | `32b6d726a065e1af04491e12c46406ffa52b7339` | `7683ff4d8333d4dad4415f7bd56b43fb4b41ff4e70471198e3be7dbdc52cd6ee` |
| `tools/release_engineering/stage2_journal.py` | `cc2b5975717f88ae94cb7c017337c13451c17d3e` | `15967b5f37982c96068bdb7fef8e2cebb2481f212a9f2d430426b4d9d3b8ce84` |
| `tools/release_engineering/stage2_offline_session.py` | `2f191684d0188eedf7d45804209cc654a0042e89` | `9c5fdb7f0ebb488b652166d0a2248801ba08b9f81c178fc77b5952daa0c27c4c` |
| `tools/release_engineering/stage2_resource_profile.py` | `d01e9a87e33bea078f6308f7f6e48ef268d5e7ba` | `80829bbb89215484398cf8cac480e1aa744a18463254772307854d25677ca859` |
| `backend/automl/v6/stage2_supervisor_gate.py` | `df1502f327a1b95ac4fe916940f08f24d4939ae7` | `773c2e50cd91aa2c639d30a0925302dba0c63e2533f400b5e9fe25db41a81f28` |

Preserved regression evidence is bound by these committed test blobs:

| Test path | Git blob | SHA-256 |
|---|---|---|
| `tests/v6/test_r30_broker_plan.py` | `f184f65a68e0a2fb1d04aba94c199d92328d2283` | `aede54e66a958277da408b22c93c73fad671d5aa9014a45174ef459a3f91e9f1` |
| `tests/v6/test_r30_stage2_protocol.py` | `7b59127dcc5dcb15fc747c8dc6975b947c3bcb95` | `6f2d3553d1501a8e25ec107fc33cfc8c38e21187eab149a2f13186c7dc03430b` |
| `tests/v6/test_stage2_integration_completion.py` | `e8eb4c65b2a4f88557d2bb5257244cb38e6d99fa` | `d5e063a0e06873b49b6e9dc575c76d60a3792b7d6471b550f5104f5b2432637d` |

## Reusable implementations

- `FrozenBrokerPolicy`, fixed paths, unit names, gate sockets, worker command and
  resource values remain the declarative deployment contract.
- The bounded canonical wire codec, exact field sets, TTL checks, immutable
  request identities and launch bindings are reusable.
- `validate_transcript` and `OfflineJournal` provide the pure reservation state
  machine: reserve, arm, observe, ingest/cancel, global replay refusal and a
  maximum of three spent slots.
- `DurableJournal` supplies tested fsync/anchor/crash concepts for adaptation,
  but cannot be renamed or deployed as protected custody without stronger path,
  ownership, append and recovery guarantees.
- `OfflineBrokerSession` supplies identity/evidence orchestration useful as a
  pure core, but its unauthenticated result contract must remain unchanged.
- `OneUsePrefitGate` supplies reviewed patterns for Unix peer credentials,
  public-key verification, cgroup readback and write-before-arm evidence. It is
  not itself the broker.

## Smallest missing deployed adapter

The next implementation should add one operational boundary without changing
accepted R29 scientific semantics or importing the controller/coordinator.

### Ownership and interfaces

1. Add `tools/release_engineering/stage2_broker_adapter.py` as the only AF_UNIX
   service and dispatch boundary. It must expose a bounded `serve_one()` or
   equivalent that:
   - accepts exactly one framed request;
   - obtains `(pid, uid, gid)` only through kernel `SO_PEERCRED`;
   - invokes the production verifier and pure structural validator;
   - commits the state transition through the protected journal;
   - invokes an injected fixed dispatch interface only after durable commit; and
   - returns a canonical receipt that binds peer, request, journal transition and
     dispatch identity.
2. Extend `stage2_protocol.py` with a production `Ed25519PeerVerifier` that owns
   only a pinned public key. `verify(envelope, peer_credentials, policy, now_ms)`
   must verify the signature over canonical unsigned bytes and return an
   authenticated identity bound to the observed supervisor UID/GID. It must not
   read a private key, mint a token or infer activation.
3. Extend `stage2_journal.py` with a distinct `ProtectedBrokerJournal`; do not
   relabel `DurableJournal`. It must use the fixed policy path, directory-FD and
   `O_NOFOLLOW` traversal, exact owner/group/mode checks, a single-writer lock,
   bounded canonical records, append plus file fsync, independently durable
   commit watermark/anchor, directory fsync, and fail-closed recovery.
4. Keep `stage2_broker_plan.py` declarative. Add only policy fields that cannot
   be independently supplied safely, such as the fixed broker socket and
   expected broker/supervisor identities. Activation must remain false until a
   later source-reviewed decision.
5. Keep the request signer outside the broker. A future authorized supervisor
   may use a protected one-run Ed25519 private seed; the broker receives only the
   pinned public key and signed envelope.

The dispatch interface must accept only the already constructed fixed command
and frozen identities. It must have no caller-controlled executable, arguments,
UID, path, resource value or environment. Safe tests inject a non-launching spy;
the operational implementation may bind systemd dispatch only under separate
authorization.

### Required transition and failure semantics

- Parse, framing, schema, TTL, peer, signature, policy or identity failure:
  append nothing, dispatch nothing and return no authority-bearing receipt.
- A nonce, token or run/fold slot becomes spent only through a durably committed
  reservation, and stays spent after cancellation, dispatch failure or restart.
- The reservation record and commit watermark must be fsynced before dispatch is
  callable. A crash before commit cannot dispatch; a crash after commit recovers
  the reservation as spent and never auto-retries.
- Recovery may roll forward only one fully valid record whose predecessor equals
  the durable watermark. Truncation, reordering, rechaining, multiple-record
  divergence, metadata mismatch or simultaneous writer causes startup refusal.
- Dispatch failure must durably append one terminal `LAUNCH_FAILED` transition.
  Successful dispatch must append one identity-bound `LAUNCH_OBSERVED`
  transition before later collector events. Exactly one terminal transition is
  permitted; terminal state is immutable.
- Receipts must bind schema, baseline/deployment manifest, request digest,
  peer PID/UID/GID, run/fold, nonce, token, pre/post journal tails and counts,
  transition, boot identity and dispatch identity. A receipt is operational
  evidence, not Science acceptance.
- No failure path retries, deletes, truncates or overwrites preserved evidence.

## Acceptance tests for the future implementation

### Safe tests before protected authorization

- Static import guard: no controller, coordinator, modeling or fitting import.
- Real Unix socket in a disposable directory: kernel `SO_PEERCRED` must be used;
  caller-supplied PID/UID/GID fields must be ignored or rejected.
- Synthetic Ed25519 keypair: valid signature succeeds; wrong key, altered byte,
  malformed signature, wrong UID/GID, expiry and schema substitution fail before
  mutation.
- Disposable protected-journal analogue: exact mode/owner checks, symlink and
  hardlink refusal, concurrent writer refusal, bounded reads and canonical bytes.
- Injected fault at every write/fsync/rename/watermark boundary, followed by a
  fresh-process recovery assertion.
- Dispatch spy proves it cannot be called before durable reservation and is never
  called on refusal. Crash-after-commit proves the reservation remains spent and
  is not dispatched automatically on restart.
- Replay matrix for nonce, token, run/fold, request and terminal state; each
  rejection preserves prior bytes and counts.
- Safe regressions retain the existing normal and optimized Stage 2 suites and
  R31 consumed-gate protections.

### Separately authorized protected qualification

Only after the adapter source and safe tests are accepted, freeze a new proposal.
That future one-attempt qualification requires:

- the exact committed adapter tree, deployed manifest, interpreter/dependency
  identities and service configuration;
- a dedicated broker process and distinct non-root supervisor identity on Linux
  with AF_UNIX, `SO_PEERCRED`, cgroup v2 and systemd available;
- an owner-provisioned one-run private signing seed with fixed ownership/mode and
  a separately pinned public key; no secret bytes in evidence;
- the fixed broker socket plus the protected journal parent and journal, with
  preflight owner/group/mode/mount/symlink checks;
- one signed `PARK_FROZEN_FOLD` request using an inert, non-fitting dispatch
  recorder—not a worker—and negative replay of the same envelope;
- an injected service termination after journal fsync and before watermark, then
  one restart proving deterministic recovery and permanent replay rejection;
- preserved raw request/response bytes, peer credential observation, journal and
  watermark hashes/counts/tails, fsync phase receipts, restart result and service
  logs, all copied read-only after completion; and
- zero automatic retry. Any ambiguity consumes the attempt and preserves the
  entire failed state for review.

This future operation needs explicit owner authorization for the exact digest,
protected key provisioning, broker service execution and protected journal
mutation. It does not need or permit a genuine token, worker, controller,
coordinator, dataset or fit.

## Remaining Stage 2 dependencies

After Priority A implementation and qualification: genuine collector/kernel and
resource evidence; approved dataset/source/target/split custody; separately
authorized non-fitting 32-module coordinator-boundary qualification; authentic
full-OOF provenance plus the legacy-admission decision; and consolidated
independent Science review (unless separately amended by the owner).

## Immediate next action

The exact Option A policy, original VM provisioning packet, Fedora amendment 2
and release archive amendment 3 are owner-approved. All three authorization
hashes passed, and `USTAR_FIXED_V1` was independently reconstructed in memory
from the frozen Git blobs with exactly 21 regular-file members, 221696 bytes and
SHA-256 `754fbfdad45ec72a88168c8069a95837682ce3b0b01c5dfa47c20bc3ca358cc7`.

Execution stopped before the first host mutation. At the mandatory boundary,
`MemAvailable` was 2859008000 bytes, 5730926592 bytes below the unchanged
8589934592-byte gate, and no local controlling-TTY administrative session was
available. The root filesystem capacity gate passed at that observation, but
later transaction and growth gates were not evaluated after the mandatory stop.
The archive was not materialized or transferred; no package, libvirt, storage,
network, VM, guest, credential, service or protected-journal mutation occurred.
The owner must first make sufficient memory available without automated process
termination and begin a fresh bounded attempt from a local terminal authenticated
with `sudo -v`. No archive amendment is needed if every approved identity remains
unchanged.
