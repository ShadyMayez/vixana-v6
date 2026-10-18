# R30 continuation — three integrated capability batches, still partial

Starting HEAD: `dc3442cbe36a8e0e8c0f0053b2c93945b069953e` (standalone `main`).
Source integration HEAD: `75a7b5b`; the following documentation commit records
this handoff and current register. The final evidence receipt records its full
ending HEAD/tree without a self-referential commit claim.

## Integrated capabilities

| Capability | New repository behavior | Integration | Limits / next dependency |
|---|---|---|---|
| R16 release custody | Disposable transfer, policy application, independent readback, freshness/revocation/nonce interface, documentary account review and OS denial fixture | `ce9a265` — 8 modules, 3 test files and provenance/README | Historical source pin; no production trust adapter, privileged invocation, accounts or release selection |
| R17/R18 dependency qualification tooling | Attested declaration inventory and offline transitive graph, extras/markers, conflicts/missing metadata, metadata hashes and target Python checks | `77197f5` — existing audit extended, closure module, dependency declaration, tests/report | Observed metadata only; no dependency install, approved lock or native ABI claim |
| G2 offline materials consistency | Versioned materials/1 validation with source/wheel identities, exact wheel inventory and no-follow bounded reads | `75a7b5b` — verifier, 17-test suite, report | Python-only source digest; no build, image availability, signed release acceptance or production runtime |

Thirteen previously unresolved artifacts are newly integrated (2 exact, 11
adapted), and four older R16 variants have behavior-backed supersessions.
Twenty-one previously unresolved IDs received integration, supersession or
specific partial-review findings: the 17 mapped IDs plus REC-1484, REC-1622,
REC-1743 and REC-1748. REC-1567's mapping was refreshed because its existing
audit module was extended. This is artifact accounting, not 21 product features.

The full register contains 2,605 unique IDs: 1,413 already in Git, 11 exact
integrations, 27 adapted integrations, 6 verified supersessions, 3 security
blocks, 1 Science block, 1 historical nonreusable item, and **1,143 unresolved**.
**304 accepted-labeled IDs remain unresolved** (was 308). See
`R30_CONTINUATION_SOURCE_GIT_MAPPING.csv` for original paths/SHA-256,
destinations, Git blobs, full source commit identities, result hashes and tests.
The generator rehashed all 1,191 eligible historical origins successfully.
No original catalog ID was removed or declared obsolete to reduce the count.

Previously missing approved work recovered here is the R16 corrected freshness
and policy/readback dependency chain, including its inherited synthetic tests.
Historical R16 behavior differences were reviewed directly: expiry/revocation,
nonce binding, single-use state, before-create/copy/policy revalidation replace
stale-permit behavior. Dependency option-line parsing and exhausted-generator
counting defects were fixed. G2 silent source-symlink omission and extra-wheel
acceptance were replaced by explicit refusal, retaining historical digest
identity for regular Python source. These are tooling changes, not changes to
R29 scientific semantics.

## Validation and independent source availability

The safe combined gate passed in both normal and optimized Python:
**189 passed, 1 skipped, 130 subtests passed**. It includes all `test_r30_*.py`,
R29 scientific admission and the detached materializer (49 internal cases).
The single R29 import-allowlist test intentionally delegates to its isolated
runner; this session does not claim it ran. Normal-mode XML reports 320 cases
because it includes the 130 subtests. All zero-failure XML receipts are in the
ignored evidence directory.

The 61 new capability tests additionally passed in both modes (21 subtests,
no skips) from a read-only export of committed source, in a Bubblewrap filesystem
with neither `.codex` nor the original checkout mounted. Only `/usr`, system
libraries, installed Python test dependencies, disposable `/tmp`, `/proc`,
`/dev`, the source export and an evidence output mount were supplied; networking
was unshared. The export is disposable ignored evidence inside this repository,
not a second development project. No test depends on historical archives.
This establishes scoped tracked-source test independence with supplied
dependencies; it is not full application clean-checkout/build reproducibility.
No Ubuntu image, wheel installation, UI build or production runtime was run.

The first sandboxed R16 mount probe failed when NETLINK_ROUTE namespace setup
was denied. Its approved outside-sandbox rerun passed. This failure was not
converted into an OS-denial pass or silently skipped. The broad tests produce
known duplicate-ZIP-fixture warnings, a fork/multithread warning from the old
materializer fixture, and the expected optimized-pytest warning.

Tracked source/tool scans found no `.codex` reference in the recovered modules.
The broader recovery packager and deployment README mention historical archives
for provenance; this is distinct from an ordinary test dependency. No claim of
whole-repository dependency closure is made.

## Preservation and review

All 859 pre-existing untracked paths remain untracked. This is path-membership
preservation, not a fresh read/hash of private contents. `backend/automl/v6` has
no change from the starting HEAD or accepted R29 baseline. Git remains standalone
with common directory `.git`. Only explicitly reviewed files were staged.
No private inventories, historical archives, keys, datasets, ledgers or OCI
binaries are included in the evidence ZIP. No remote push occurred.

Review skill result: the three bounded batches match their source-recovery
scope and package boundaries; normal/optimized and isolated tests pass. The
larger owner objective remains materially incomplete. Production readiness is
not established: external trust adapters, real host custody, approved runtime
imports and independent Science qualification remain absent. The existing
R11 in-place transaction and proposed R28 ledger launcher blocks remain binding.

## Resume without rediscovery

1. Use the full register's **1,143** unresolved rows as the queue. Largest
   families: Early V6 373; G2 269; pre-R12 Stage 2 232; R19 63; D3 51.
   Continue accepted-labeled rows first by joining the original reconciliation's
   `Science Status`, not by searching the word ACCEPTED in paths.
2. REC-1622 is only partly ported: its two graph tests are now owned by the
   repository; source-channel and owner-proposal assertions remain. The file
   `/home/shady/.codex/vixana-r18-host-preparation-20261017/r18_source_channel.py`
   exists but is absent from the 2,605-ID catalog. Qualify its source origin,
   source-write safety and prior approval before recovering this complete
   capability. Never silently add an invented catalog identity. REC-1595
   preflight and REC-1620/1621 import review/preflight remain separate reviews.
3. REC-1484's materials assertions are recovered; the authority/broker/collector/
   CLI cases are not. Their original fixture REC-1344 imports authority,
   crypto, runtime, storage, jobs, collectors and brokers and issues grants.
   Do not use that fixture for ordinary inert tests. Review REC-1314/1320/1340,
   1351/1362/1364/1387/1442/1446/1448/1464/1465/1532 and test IDs
   REC-1470/1482/1484/1498 as a dependency and approval family.
4. Local-product additions REC-0175/0184/0265/0344/0473/0488/0933/1007 remain
   unqualified. Licensing imports crypto; CLI tests instantiate real historical
   authority fixtures. Later completion proofs require explicit version and
   approval comparison. Do not infer production acceptance from test counts.
5. REC-1743 is a pure documentary validator pinned to historical Git `6aa5827`
   and the R22 image. REC-1748 computes pre-R29 reference identities from
   `185f2ad` and four module hashes, not current engine execution. Their origins
   were rehashed and read; reconcile useful historical assertions with current
   custody/scientific interfaces before porting REC-1750. Do not relabel the
   old expected values as current scientific truth.
6. Early V6 controller/modeling/provenance families and the remaining alleged
   supersessions still require interface/behavior comparison against R29, with
   Science decisions for semantic changes. No controller/authority/worker
   runtime import was authorized by this recovery. R25's canonical container
   run still needs its independent acknowledgment and fresh owner window.

Reproduce the safe gate with:
`python -m pytest -q tests/v6/test_r30_*.py tests/v6/test_r29_scientific_admission.py tests/v6/test_isolated_materializer.py`
and repeat with `python -O`. Working user namespaces are required for the
synthetic Bubblewrap tests. Origin rehashing uses `scripts/recovery/build_r30_register.py`
with the original reconciliation, current decisions, read-only historical root
and baseline `f624a5a8d7247b741ed6757d573b2f00f6ff07a1`.

The comprehensive ZIP is
`artifacts/r30/VIXANA_R30_CAPABILITY_CONTINUATION_PARTIAL_20261018.zip`.
Its receipt binds starting/ending commits, source integration parent/tree
identities, preservation scope, test observations and remaining counts. Its
manifest hashes every payload; the existing `package_r30_consolidated.py --verify`
command independently checks member inventory, types, hashes and ZIP integrity.
R30 remains **partial**; substantial eligible engineering remains unreviewed.

## Subsequent deep-recovery continuation

The next pass is recorded in `R30_DEEP_RECOVERY_HANDOFF.md`: R18's missing
source channel, G2 proof structure/diagnostics, current metric regressions and
R24 documentary checks are integrated. The current register has 1,135 unresolved
IDs, including 302 accepted-labeled rows. Counts and gates above remain the
historical snapshot of this earlier continuation.
