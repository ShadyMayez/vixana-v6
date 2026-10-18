# R30 deep recovery — four capability groups, still partial

Starting standalone `main` HEAD:
`48ceea295b4008fec558a0f770d0a2754093435c`, tree
`e088b894e6be80bf952a94c0706ec36333e08ded`.
Source integration HEAD: `7c90a9891b9e7f30a67c6139de01b82a47a874cb`.
The subsequent accounting commit includes this handoff and export runner;
the final ZIP receipt binds its full ending HEAD/tree without self-reference.

## Repository capabilities recovered

| Group | Local source commit | Behavior and limits |
|---|---|---|
| R18 source channel | `17061f6` | Attested minimal commit/tree/blob channel; create-only private temporary destination, no-follow/FD writes, object readback, excluded refs/history/untracked files. REC-1622's remaining assertions complete; no host installation or release selection. |
| G2 inert contracts and diagnostics | `3c2f748` | Exact later completion-proof structure; adapted read-only doctor with corrected socket, mount and quota reporting. No cryptographic authentication, authority issuance or runtime admission. |
| Scientific regressions and lineage | `5fd1516` | 17 recovered numerical assertions against unchanged R29 plus an eight-module import guard. Two old metric modules behaviorally superseded; coordinator adapters and legacy replay remain unqualified. |
| R24 historical reference checks | `7c90a98` | Historical document validator, explicit source-byte reference verification and 13 tests. Old Git/image/errno values stay historical; no current runtime result or execution permit. |

Source/tests newly integrated are `tools/release_engineering/source_channel.py`,
`vixana_commercial/doctor.py`, `tools/recovery/r24_document_validator.py`,
`tools/recovery/r24_reference.py`, four `test_r30_*.py` files (source_channel,
commercial_diagnostics, metric_regressions, r24_documentary), and three public
support fixtures in `tests/v6/fixtures/r30`. Existing commercial contracts gain
only the 25-line proof class. The new export runner is
`scripts/recovery/verify_r30_deep_export.py`. Detailed group reports in this
folder explain original approvals, exact changes and limits.

## Accounting and provenance

All **2,605 original IDs remain**. The register now contains 1,413 already in
Git, 12 exact integrations, 32 adapted integrations, 8 verified supersessions,
3 security blocks, 1 Science block, 1 historical nonreusable item, and
**1,135 unresolved**. **302 originally accepted-labeled IDs remain unresolved**
(was 304), joined by the catalog's `Science Status` field.

This pass reviewed 41 original records, newly integrated six (REC-0344, 1350,
1622, 1743, 1748, 1750), and verified two supersessions (REC-2100/2101).
REC-1349's earlier exact whole-file mapping changes to adapted because its exact
prefix now has the later proof extension. REC-2347 is only partly ported and
remains unresolved; its numerical test result is nevertheless Git-bound in the
mapping. Other reviewed records retain specific unresolved findings, not a
blanket operational rejection or invented obsolescence.

`R30_DEEP_RECOVERY_SOURCE_GIT_MAPPING.csv` binds reviewed original paths/hashes,
result paths/hashes, Git blobs/full commits and test coverage.
`R30_SUPPLEMENTAL_DISCOVERIES.json` separately records R30-SUP-0001 (omitted R18
source channel) and R30-SUP-0002/0003/0004 (public R18/R24 support fixtures).
These four identities do not inflate or replace the original catalog.
The register generator rehashed all 1,191 eligible historical origins; a
separate source inventory rehashed the 41 specifically reviewed originals.
R24's four historical source pins were also verified by reading Git blobs at
`185f2ad`, without importing them or equating them to R29.

## Validation and source independence

Full safe gate, both normal and optimized Python:
**250 passed, 1 skipped, 161 subtests passed**. The gate includes every
`test_r30_*.py`, R29 scientific admission and detached materializer tests.
The one intentional R29 import-allowlist skip delegates to its separate runner;
that runner was not run here. The new metric guard did run in its own fresh
process. XML records 412 cases including subtests and the skipped case.

The 61 newly added tests also pass in both modes from a read-only export of
committed source: **61 passed, 31 subtests, no skips** per mode. Bubblewrap mounts
49 committed files, `/usr`, system libraries, installed Python test dependencies,
a writable results directory, disposable `/tmp`, `/dev` and `/proc`; networking
is unshared. The source mount is separate from the writable results mount.
A probe confirms the source is read-only and neither `.codex` nor the original
checkout is visible. The export lives in ignored repository evidence storage,
not another persistent development tree. Export file hashes bind the exact
source tested at `7c90a98`; later accounting does not change those test/source
bytes. This demonstrates scoped source independence with supplied dependencies,
not a full product build, dependency installation, Ubuntu image or runtime gate.

The ordinary gate emits the known duplicate-ZIP-fixture warnings and old
materializer fork/multithread warnings; optimized mode adds pytest's expected
assertion warning. No new environment skip was accepted. During development,
the R24 guard test initially used the release-engine RuntimeError guard instead
of the historical ValueError contract; it was corrected to the explicit
reference guard. The initial export path list included an absent tests package
initializer; the runner now exports only existing tracked files. Final receipts
have zero errors/failures in all six targeted/full/export XML reports.

Reproduce the full gate:

```sh
python -m pytest -q tests/v6/test_r30_*.py tests/v6/test_r29_scientific_admission.py tests/v6/test_isolated_materializer.py
python -O -m pytest -q tests/v6/test_r30_*.py tests/v6/test_r29_scientific_admission.py tests/v6/test_isolated_materializer.py
```

Reproduce the scoped export with an unused output directory and the installed
Python dependency directory (must contain pytest, NumPy and RFC 8785):

```sh
python scripts/recovery/verify_r30_deep_export.py --output artifacts/r30/deep-export-reproduction --dependencies /home/shady/.local/lib/python3.14/site-packages
```

Working unprivileged Bubblewrap namespaces are required. The tests use standard
Git, the supplied Python libraries and the existing synthetic release fixtures.

## Review and preservation

Review skill, scoped to the owner's inert integration plan: the four recovered
units match their declared interfaces and package boundaries; errors/refusals,
create-only preservation and unknown diagnostic states have targeted coverage.
Earlier protected code and release engineering are reused, not replaced.
Production qualification remains absent by design: external trust adapters,
real custody, runtime import/execution and scientific source-change approval
are separate requirements. No newly discovered unresolved issue prevents the
scoped inert integrations; the larger recovery assignment remains incomplete.

All **859** pre-existing untracked paths remain untracked. This is preservation
of path membership, not re-reading or hashing private contents. Protected
`backend/automl/v6` is unchanged from both the starting HEAD and accepted R29.
Git remains standalone (`.git` common directory). Staging named only reviewed
files. No push, fit, real dataset/key/ledger access, genuine token activity,
service start, privileged installation or release activation occurred.

## Resume without rediscovery

1. REC-1622 is complete; R30-SUP-0001 now has owned source. REC-1595/1621 host
   preflight still need current custody/interface qualification. REC-1620's old
   fixed import matrix must be reconciled with current static boundaries, not
   executed as an import permit.
2. Continue G2 pure helper extraction from the reviewed family. REC-1344's
   integration fixture remains forbidden here. REC-1484's non-materials cases,
   proof authenticity, broker finalization, services, durable storage and worker
   execution remain unqualified. Local CLI `fit --dry-run --file` still performs
   input intake; it is not inert merely because of the flag. Licensing's pure
   entitlement model is a candidate for separation from its crypto verifier.
3. REC-1091 and REC-2346 overlap but are not full duplicates: Early V6 additionally
   asserts the coordinator ascending-sort source fragment. Their extracted
   SearchBudget/ranking execution requires separate boundary qualification.
   REC-2347's remaining legacy/coordinator assertions and REC-2349/2350 are still
   open. Do not reintroduce historical numerical defects or execute extracted
   protected source as an import workaround.
4. The two metric source variants REC-2100/2101 are resolved by actual R29 API,
   arithmetic and admission comparison. Other alleged supersessions remain
   individual behavior reviews. Use the full 1,135-row unresolved queue,
   prioritizing the 302 accepted-labeled rows by their actual approval scope.
5. R24 documentation is recovered for archival review only. R25 still needs a
   distinct independent human review and fresh owner execution window. R11
   in-place transaction and R28 ledger-launcher security blocks remain binding.
   Stage 2 exit still needs current runtime/host custody and independent Science
   qualification, alongside substantial unresolved engineering recovery.

Comprehensive evidence ZIP:
`artifacts/r30/VIXANA_R30_DEEP_RECOVERY_PARTIAL_20261018.zip`.
It contains committed changes, public tracked test-source export, exact mappings,
logs/XML, Git and preservation summaries, reference-pin check and SHA-256
manifest. It excludes raw private path inventories, original archives, keys,
datasets, ledgers and OCI binaries. Verify with
`python scripts/recovery/package_r30_consolidated.py --verify PATH_TO_ZIP`.
R30 remains **partial**.

## Subsequent capability continuation

`R30_CAPABILITY_CONTINUATION_HANDOFF.md` records the next source integration:
bounded artifact intake, fixed broker planning, entitlement contracts, controller
qualification inventory and a synthetic intake-to-prediction-validation path.
The current register has 1,132 unresolved IDs (302 accepted-labeled); figures
above remain the prior historical snapshot.
