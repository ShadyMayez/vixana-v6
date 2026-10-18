# R30 connected subsystem continuation — partial

Starting standalone `main` HEAD `8857ab642b96dbcee21b4eb41b04da6bc938618f`, tree
`b04216448702dc19df4cd914a3b3195caccf86d8`, matched the owner handoff exactly.
Source/test/export integration HEAD: `d834e22138b8ab1f4c4b82f1d50a5718b3c78b24`.
The following accounting commit records this handoff; the final ZIP receipt binds
its full ending HEAD/tree, parents and changed-file hashes without self-reference.

## Implemented capability groups

| Group | Local commit | Actual behavior and boundary |
|---|---|---|
| Offline broker and custody/evidence lifecycle | `fa8852d` | Strict framed request/control/recovery/launch contracts, unsigned request construction, bounded immutable-byte journal, reserve/arm/observe/ingest or cancellation, anchored no-retry recovery. Complete three-fold synthetic workflow connects independent expected identities, copied artifact receipts and accepted R29 vector semantics. No live authority, service, durable journal or worker. |
| Commercial wire/authority separation | `5d7e351` | Bounded UTF-8 entitlement codec preserving historical unsigned/canonical bytes, strict types and grant/plan/proof/hybrid refusals. Signatures remain opaque; no active/grace or cryptographic authentication decision. |
| Historical replay diagnostics and precise controller proposal | `6a2b9a3` | Actual schema 1.0/1.1 archival digest checks, explicit uncovered fields, full-payload identity, historical row hashes, current R29 metric replay, row/target/leakage/class checks and mismatch diagnostics. No automatic schema upgrade, authentic evidence admission or controller import. |
| Committed-source independence | `d834e22` | Existing exporter gains `--suite subsystem`; no archive dependence for ordinary tests. |

New source is `tools/release_engineering/stage2_protocol.py`, `stage2_journal.py`,
`stage2_offline_session.py`, `stage2_evidence.py` and
`tools/recovery/historical_replay.py`. The existing entitlement model was extended.
New suites are `test_r30_stage2_protocol.py`, `test_r30_stage2_evidence.py` and
`test_r30_historical_replay.py`; entitlement coverage was expanded. Detailed source
and review limits are in the broker, collector, entitlement and replay/controller
continuation reports. This is substantial connected offline engineering, not
operational completion of the historical broker or collector.

## Accounting and source review

Nineteen original IDs received specific findings:
REC-0042/0045/0488/1007/1091/2238/2239/2240/2241/2269/2276/2282/2293/2346/2347/
2349/2350/2493/2494. All 2,605 original IDs remain. Counts remain **1,132 unresolved**
and **302 originally ACCEPTED-labeled unresolved**, joined by actual Science
Status. This pass does not pretend an offline subset completes an artifact that
also contains signing, privileged journal or runtime behavior.

Unchanged full accounting: 1,413 already in Git; 13 exact and 34 adapted whole-
artifact integrations; 8 verified supersessions; 3 security blocks; 1 Science
block; 1 historical nonreusable item; 1,132 unresolved. No new supplemental IDs
or broad supersessions were invented. Existing supplemental discoveries remain.
The builder rehashed all 1,191 eligible historical origins. The new mapping binds
reviewed origin hashes, result bytes/blobs/commits, test coverage and limitations;
partial result mappings remain distinct from full integration dispositions.

## Scientific progress and remaining admission boundary

A fold's request, terminal observation and response must agree on independently
supplied run/candidate/fold/task/request/source/dependency/authorization/launch/
boot identities. Exact artifact inventory, byte count and digest must agree with
its custody receipt. Unchanged R29 prediction validation then rejects invalid
probabilities, class ordering or vectors even when every byte hash matches.
Terminal counters, status and deadlines must be complete and mutually consistent.
These are checks of supplied claims, not proof those claims came from a worker.

The D3 historical digest excludes raw row lists, worker receipt, artifact path
and discrepancy; row-hash strings are included. The diagnostic makes that scope
visible, binds the entire supplied record separately, and checks row lists using
the exact historical coordinator JSON hashing. Schema 1.0 classification needs
explicit external class order. Current-metric mismatches are reported without
rewriting historical values or weakening accepted schema 1.1. Full OOF coverage,
legacy coordinator adapters and authentic replay remain open.

## Ten distinct Stage 2 gates

| Gate | Current evidence | Still required |
|---|---|---|
| Accepted scientific source | R29 unchanged; actual numerical/vector regressions | Independent acceptance for any scientific semantic change |
| Controller import | Exact 11-module source hashes and import-time analysis | Science/owner Gate 1 approval and qualified isolated runner |
| Controller construction | Exact zero-fit constructor proposal, explicit in-memory ledger/adapter | Separate Gate 2 approval including ephemeral random-secret construction |
| Non-fitting methods | Exact initialize/refusal/halt proposal; no execution | Gate 3 approval; later ranking/cache/coordinator separately reviewed |
| Broker/authority | Offline structure, identity, refusal and transcript lifecycle | Genuine verifier, authenticated peer, protected durable write-before-launch custody |
| Collector/executor | Complete offline attribution and terminal/prediction consistency | Genuine kernel/process/resource evidence, worker boundary and collector durability |
| Provenance/replay | Historical identity and current numerical diagnostic | Authentic source/target/split provenance, full OOF and compatibility decision |
| Dataset custody | Synthetic row/target/leakage and vector checks | Approved actual intake/split custody and pipeline evidence |
| Supported runtime / non-fitting integration | Host 3.14 isolated component suite; partial actual 3.12 checks | Ubuntu image/dependency qualification and real controller-to-boundary gate |
| Independent Science exit | No new exit acceptance | Consolidated independent decision across all applicable gates |

The smallest next execution is precisely specified in
`R30_REPLAY_CONTROLLER_CONTINUATION.md`: import the pinned 11-module closure;
construct explicit zero-budget controller/ledger/simulated adapter; then only
empty-token and protected-row refusal, zero-budget refusal, initialize, repeated-
initialize refusal, pre-proposal halt and in-memory chain/conservation checks.
These are three separately authorized gates, none executed here. The lazy authority
global is never touched. The real adapter constructor's two
in-memory random secrets must be explicitly accepted, not logged or confused
with genuine signing-key access. Initialization's narrative is not split validation.

The evidence includes syntax-only compiled proposal snippets and exact candidate
host interpreter/rfc8785 hashes. These host candidates do not qualify Ubuntu or
OS isolation. The final runner still needs reviewed syscall denial, protected-path
absence, resource limits and module allowlist. The coordinator's larger 32-module
closure and executor remain separate. R25 retains distinct human acknowledgment
and fresh owner-window requirements; R11/R28 security blocks remain binding.

## Validation and Python compatibility

Final full safe gate, normal and optimized Python: **366 passed, 1 skipped,
586 subtests** each. This is 69 additional tests and 307 additional subtests over
the preceding 297/279 baseline. XML records 953 cases including subtests and skip.
The sole existing R29 import-allowlist skip delegates to its separate runner,
which was not executed here. Fresh guards for new numerical/vector and wire paths
ran in both modes. Warnings remain known duplicate-ZIP fixtures and old detached-
materializer fork/thread warnings; optimized Python adds its expected pytest warning.

Read-only committed export at `d834e22`: **77 passed, 333 subtests, no skips** in
each mode, 410 XML cases. Its 73 exported files match committed bytes. The suite
includes all 69 added tests plus eight earlier entitlement tests. Bubblewrap
exposes read-only source and installed dependencies, system Python/libraries,
disposable tmp/dev/proc and a separate writable results mount; networking is
unshared. Probe confirms `.codex` and original checkout absent and source writes
fail with EROFS. This demonstrates scoped component source independence with
supplied dependencies, not full product or dependency-build reproducibility.

Python **3.12.13** actually ran **38 tests** in normal and optimized modes:
17 entitlement, 8 broker planning and 13 artifact custody. Additional 3.12 wire
construction/framing and reservation/recovery smoke checks pass in both modes,
using only the installed pure-Python rfc8785 dependency via an explicit path.
All new utility syntax compiled under 3.12 without executing protected code.
The bare 3.12 environment lacks pytest, NumPy and rfc8785; nothing was installed.
The numerical/collector suites were not executed under 3.12, and no Ubuntu image
or native ABI qualification is claimed. Log paths record this partial scope.

A development combined test run caught six failures during the row-hash checker
and fixture update: placeholders had not yet been replaced with the actual
historical hash. Fixtures were corrected and final normal/optimized/export gates
pass. Review also caught cross-fold process reuse, backward arm times and mixed-run
standalone journals; fixes have direct adversarial tests. No environment skip was
substituted for successful qualification.

## Preservation, reproduction and continuation

All **859** pre-existing untracked paths remain untracked; private contents were
not read or rehashed. Protected `backend/automl/v6` is byte-identical to starting
HEAD and accepted R29 baseline. Git remains standalone with common directory
`.git`. Named staging and local commits only; no push, fit, real dataset, genuine
key/token/ledger operation, protected module import, service or privileged install.
Successful custody fixtures simulate UID metadata while actual disposable copying
runs. They do not demonstrate true cross-UID custody. Offline transcript updates
are atomic byte snapshots, not durable OS journal operations.

Run the full normal/optimized gate as in the previous handoff. Reproduce source
independence with a fresh ignored output directory:

```sh
python scripts/recovery/verify_r30_deep_export.py --suite subsystem --output artifacts/r30/subsystem-reproduction --dependencies /home/shady/.local/lib/python3.14/site-packages
```

Next eligible work: qualify genuine broker verifier and peer/receipt interfaces,
terminal failure/cancellation and shortened-deadline evidence schemas, authentic
journal persistence and crash durability under disposable boundaries, remaining
legacy/full-OOF compatibility, and the precise proposed controller gates once
independent Science and owner authorize them. Continue the 1,132-row backlog by
actual acceptance scope; no previous full artifact is silently declared obsolete.

Comprehensive evidence ZIP:
`artifacts/r30/VIXANA_R30_SUBSYSTEM_CONTINUATION_PARTIAL_20261018.zip`.
It includes committed source/tests/reports/register/mapping, public source export,
normal/optimized/isolated and 3.12 receipts, commit/tree/file hashes, preservation
summary and SHA-256 inventory. It excludes original archive bytes, raw private
path inventories, genuine keys/tokens/ledgers/datasets and OCI binaries. Verify
with `python scripts/recovery/package_r30_consolidated.py --verify PATH_TO_ZIP`.
R30 and Stage 2 remain **partial**.
