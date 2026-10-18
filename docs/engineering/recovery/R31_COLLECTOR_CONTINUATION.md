# R31 collector terminal outcomes and shortened deadlines

`tools/release_engineering/stage2_terminal.py` adds actual repository-owned
classification of supplied terminal observations, including failure,
cancellation and incomplete capture. It has no engine import or host adapter.
`stage2_evidence.verify_fold_evidence` gains an optional independently supplied
`TerminalWindow`; existing callers retain their strict 60-second behavior.

A `TerminalWindow` binds the run start, arm time and run deadline. The latter is
exactly run start plus 210 seconds; the fold deadline is arm plus 60 seconds.
The effective deadline is their minimum. Arming at or after the run deadline is
refused. A final fold armed with only ten seconds left therefore has ten seconds,
not another full minute. The optional window connects this actual calculation
to unchanged R29 prediction validation; no copied source fragment executes.

`AttemptIdentity` binds run, candidate, fold, task, request, source, dependencies,
authorization digest, invocation and boot. Terminal observations have an exact
versioned schema and integer counters; explicitly unavailable counters are null.
A missing field is malformed. An unavailable observation stays uncertain, while
affirmative aggregate OOM takes priority over worker OOM and incomplete capture,
matching the historical conservative classification principle. Remaining
processes, conflicting success/exit claims and premature timeout claims do not
become success. Observations after the effective deadline are late.

Cancellation uses a separate versioned receipt bound to an independent
`CancellationExpectation` (nonce, cancellation request digest and timestamp).
The full attempt identity must also match. A request is not proof of completed
cancellation: `CANCELLED_REPORTED_NO_RETRY` additionally requires a matching
terminal cancellation report, complete counters and zero descendants. A request
racing with a success report can remain success-consistent. No cancellation is
sent and no process is terminated. This schema addresses already armed attempts;
unlaunched reservation cancellation remains the broker journal's separate path.

Every result states authentication, execution, scientific acceptance and retry
authorization are false. `SUCCESS_TERMINAL_CONSISTENT` describes only supplied
terminal observations; it does not authenticate a service, validate predictions
or qualify live custody. The separate prediction verifier checks actual byte and
vector consistency, still without authentication or Science acceptance.

## Source and approval comparison

Original records rehashed against archive member bytes in this pass:

| Original | SHA-256 | Review and resulting disposition |
|---|---|---|
| REC-2293 | `f77c823d910ff6507ac52caf91d2446ad7a01a8b09bd2f88cc43753f3d53874f` | `make_terminal_record` reviewed directly: minimum fold/run deadline, incomplete capture and aggregate/worker OOM precedence adapted into independent offline contracts. Partial recovery; root readers, cgroup/resource envelope, protected unit capture, publisher, boot/PID custody and collector IPC remain open. |
| REC-2238 | `e7479ffbe987f8991112283c3f9e2e93ce97506ee4bf53eb8b2fe33f31ec9d0d` | Signed request verifier reviewed; exact UID, plan/source/dependency, TTL and signature verification remain distinct from collector consistency. No new authentication recovery claim. |
| REC-2239 | `dcea326d68e27211f07c42e03bb1f0964856746435448c3a79e4c9c01e73713d` | Same signed-request scope reviewed; variant remains individually unresolved. |
| REC-2240 | `ee6a03ad66bd1a284282c4e6445fbaa28d1e67817d5b94dc1e3a91415ec74263` | Same signed-request scope reviewed; no whole-module supersession claim. |
| REC-2241 | `ac134ee003da65ca45e1496c340a2fb98c21091f4d0fa135618c982d3c7b4396` | Existing inert planning/protocol recovery retained; authentic signature and protected peer scope remain separate. |
| REC-2493 | `b57fdbb2ac504fb7d840ec40c5249a706bd8b3694d24d0a010596cb0f107a43a` | Full six-test file read: Ed25519 fixtures, root broker/journal imports and dormant activation checks do not authorize operational import. Existing inert assertions retained; no invented complete recovery. |
| REC-2494 | `23b9d496dfdfff0a5dab02754e567c12f1dee6df1a1f83496dea474994696ea1` | Full file read; journal reservation adds token ID to earlier fixture. This delta is not a collector signature or terminal-authenticity test. Remains partial. |

REC-2293's `VIXANA_V6_STAGE2_BROKER_MEDIATED_CUSTODY_634_SCIENCE_HANDOFF.zip`
`evidence/NEXT_DECISION.md` was read again. It identifies a source proposal with
host isolation unverified, terminal reliability unqualified, resource topology
unratified and native execution unauthorized. The current owner's R30/R31
request authorizes repository engineering and these synthetic integrations;
it does not supply real host or controller execution acceptance. No historical
module, crypto fixture, authority proxy, service, worker or controller was
imported for these changes.

## Validation scope

`tests/v6/test_r31_stage2_terminal.py` exercises real implementation on synthetic
records: all identity fields, null telemetry, missing/unknown fields, malformed
integer types, affirmative OOM precedence, conflicting exit states, exact and
shortened deadlines, cancellation binding and causal order. A fresh subprocess
refuses every V6 import while loading the terminal classifier. The shortened
prediction test runs the existing accepted R29 vector validator, not a mock.
No test collects host terminal evidence, verifies peer credentials, authenticates
signatures, exercises a persistent journal or runs genuine fitting.

Targeted normal and optimized tests are recorded in the session's aggregate
receipts. REC-2293 remains unresolved with this additional explicit result
mapping; no original catalog ID is removed or classified complete because a
new diagnostic schema exists.
