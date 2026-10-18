# R30 offline broker lifecycle and custody integration

The owner authorized source integration and synthetic operation, not a broker
activation or a trusted verifier. The repository now composes exact historical
wire-field contracts with a bounded offline reservation transcript and complete
fold-evidence validation. `OfflineBrokerSession` processes framed park/control/
recovery messages against independently supplied fold expectations, then connects
collector arm, process observation, terminal evidence, copied artifact receipts
and accepted R29 prediction semantics. Its response is always unauthenticated,
non-authorizing and not Science acceptance. There is no runner or live adapter.

## Historical source and approval

REC-2238/2239/2240/2241 were rehashed and compared again. REC-2241 supplies the
latest reviewed strict park/control/recovery/launch wire fields, frozen policy
binding, UID observation checks, TTLs and signature encoding. All crypto calls
are omitted, and APIs explicitly say `validate_*_structure`, never `verify` a
signature. The launch structure additionally binds an independently supplied
expected run ID. A policy's `enabled` field cannot activate these offline tools.

REC-2269's signed-park builder supplies the unsigned field construction and
bounded worker-request byte digest; `build_park_payload` returns no signature.
REC-2276/2282 and tests REC-2493/2494 supply single-use reservation, attempt cap,
framing, duplicate-key refusal, chain and torn-record principles. REC-2282's
journal sections add prelaunch collector arm, boot/source/run deadlines,
process observation, terminal/collector digest pins and no-retry recovery. Only
those read/append/reserve/arm/observe/control/recovery and framing sections are
recovered; host checks, syscall/service operations and real durability remain
unresolved. No historical module was imported. Precise origins/hashes and result
Git identities are in the subsystem mapping; every whole artifact stays partial.

The 612 source-operation authority matrix and next-decision evidence already
reviewed in R30_STAGE2_CAPABILITY_RECOVERY.md call that candidate native-blocked.
The later 634 collector NEXT_DECISION/README still requests qualification.
Neither a catalog ACCEPTED label nor these historical proposals authorizes live
signature verification, journal mutation, root execution or worker launch.

## Recovered behavior and deliberate adaptations

- `stage2_protocol.py`: bounded one-frame UTF-8 JSON codec, duplicate fields,
  nonfinite values, malformed types and extra/missing fields refused; canonical
  unsigned identity preserved; explicit clock/peer inputs; fixed TTL and scope
  checks. Supplied peer UIDs and opaque signatures are not authenticated.
- `stage2_journal.py`: complete offline immutable-byte transcript with bounded
  readback, exact event fields, parent hashes and independent tail/count anchor.
  Reservation precedes arm, arm precedes observation and observation precedes
  ingest. Global nonce/token/fold reuse and attempts beyond three refuse. One run,
  monotonic arm times, shared boot/source/deadline, unique invocation and PID/start
  pairs prevent cross-fold reuse. Cancellation spends its slot permanently.
- `stage2_offline_session.py`: combines request and independent expected run,
  fold, worker request, source, dependency and authorization-digest pins; collector
  completeness further binds candidate/task and launch identity. Ingest compares
  terminal arm/deadline to the transcript and records terminal/collector identities
  only after all checks pass. Failed requests leave the previous byte snapshot
  untouched. Recovery is read-only and idempotent and never retries a worker.

The transcript is a **new offline format**, not a drop-in production journal or
an assertion of byte compatibility with historical journal files. Controls after
terminal cancellation/ingest are conservatively refused; historical repeated
cancel/cleanup-after-cancel behavior is outside this offline model. No filesystem
append, locking, fsync, recovery-from-host-crash or true append-only storage is
claimed. Immutable bytes mean caller mutation cannot change an existing snapshot;
an attacker able to replace both bytes and the independent anchor remains outside
its integrity claim. No hash chain authenticates its author.

## Tests and review

Tests cover complete one-fold and three-fold request-to-evidence paths, actual
disposable custody copy with simulated UID metadata, malformed framing/schema/
identity/TTL, replay and slot conservation, cancellation/no retry, terminal and
class-order contradictions, torn/truncated/reordered/rechained transcripts,
independent anchors, cross-fold process reuse and time reversal. A fresh-process
allowlist prevents all operational V6 imports. Existing custody tests exercise
real temporary file collisions, symlinks, partial writes and rollback; they do
not prove cross-UID ownership.

Review found and fixed three cross-fold gaps before commit: standalone mixed-run
reservations, reused process identity, and arm time before run origin. Dedicated
regressions exercise each. Live authorization verification remains deliberately
absent: a separately reviewed genuine public-key verifier, authenticated peer,
protected durable write-before-launch journal and current activation decision are
required. Implementing a successful digest check as an authority substitute would
violate this boundary. Complete host broker/collector subsystems remain open;
the connected offline workflow is implemented and exercised here.
