# R31 controller import boundary and continued recovery — partial

Latest reviewer packet and safe continuation:
`R31_GATE1_PACKET_HANDOFF.md`. Its corrected proposal digest supersedes the
earlier development packet; no Gate 1 import has occurred.

Starting standalone `main` commit `b9b30c7f1c370cca7c872be265614dcb8ff1e145`
(tree `833709270089603b768b6b018b0d2066c925179c`). Source integration
commit `e2ead50e91d15d3ef4a93138e52299dfdf10b58e`, tree
`a48cd34687c096db5613d9873943947972ea7b37`. Review then found a Gate 1
HEAD check that would reject the documentary descendant commit despite exact
source bytes. Commit `52da078484c4ee8b865fb5b4ea71d201c5213c57` fixes
this while preserving ancestry and byte checks. The subsequent accounting
commit records this handoff, mapping and register. No remote push occurred.

## Actual outcome and execution boundary

The fixed Ubuntu 24.04.5/Python 3.12.3 controller environment has been
materialized from the rehashed R21 OCI archive, with only `rfc8785` as its
third-party Python dependency. An independent fixed source export contains
the accepted R29 controller's 11 potential-eager V6 modules and no earlier
engine. The committed launcher, interpreter, Bubblewrap binary, runtime
manifest, source bytes, limits and import allowlist are bound in the create-only
proposal `artifacts/r31/controller-qualification/final-52da078/proposal.json`:

`1812670127b8f4ca09cde74e54fa9694792f29f2549107394aebb95e9d6aca32`

All **20 synthetic attempts passed** (10 fixed modes in normal and optimized
Python). Direct kernel probes observed `EPERM` for network, process, namespace
and writable-open syscalls; the read-only root returned `EROFS`; a private
host path was absent. Separate probes exercised an exact import allowlist,
Python audit restrictions, address-space, FD, CPU, wall-clock and bounded
output controls. The closed-stdio sleeper specifically verified that the
parent watchdog remains active after both pipes close. Every attempt has
individually hashed stdout/stderr, a receipt and pre/post package readback;
`qualification.json` is cross-checked against the exact 20 receipts and logs.
This is observed denial for those probes, not a complete native syscall trace.

**Gate 1 real controller import was not executed.** No exact-manifest live
Independent Science decision and distinct owner decision were supplied for
this proposal. The launcher requires both recorded attributions, matching
proposal digest, committed current source/launcher, fresh qualification
readback and a repository-wide create-only spent marker before a single
import attempt. A local JSON decision record alone is not a signature or
proof of authentic human attribution; decision provenance must be reviewed
outside this technical parser. No file in this evidence pack purports to be
that approval. Gate 2 construction and Gate 3 selected method calls remain
separate, unimplemented execution gates. No controller/coordinator/authority/
worker import, token action, fit, host ledger or real dataset access occurred.

| Gate | Demonstrated here | Status |
|---|---|---|
| Controller source and dependency identity | Exact committed 11-module closure, R21 Ubuntu interpreter and RFC 8785 runtime; no protected source changes | Pinned for this proposal |
| OS and synthetic runner controls | 20 normal/optimized fixed probes with fresh processes and package readback | Qualified for observed synthetic behaviors |
| Gate 1 controller import | No real protected import; exact Science and owner live decisions absent | Awaiting those decisions for the frozen digest |
| Gate 2 constructor | No constructor or ephemeral adapter secrets created | Separate review/authorization required |
| Gate 3 non-fitting methods | No method calls | Separate review/authorization required |
| Coordinator, worker, R25 container | No execution | Independently gated; R25 human acknowledgment/window unchanged |

## Substantive repository integration

The same source commit adds the R31 offline Stage 2 terminal classifier and
connects its shortened deadline to the existing session/journal. The whole-run
deadline can shorten a later fold's 60-second window; the third-fold test
actually ingests a terminal record with this shorter deadline. Null telemetry,
OOM precedence, conflicting exits, cancellation binding and identities are
explicitly classified without asserting host authenticity or authorizing a
retry. See `R31_COLLECTOR_CONTINUATION.md`.

The historical replay diagnostic now reconstructs declared OOF arrays across
folds and rechecks them using current R29 pure numerical contracts. It checks
external row/target/split identity, complete coverage, fold consistency,
leakage and class order while preserving historical 1.0/1.1 digest spelling.
The result remains diagnostic and never sets current scientific admission.
See `R31_OOF_RECOVERY.md`. No protected V6 semantic source was edited.

`R31_SOURCE_GIT_MAPPING.csv` binds all 17 initial source-commit paths and the
two corrected result bytes to their Git
blobs and SHA-256 values, identifying which are adapted from the original
catalog. REC-0042/0045/2293/2493/2494 retain partial unresolved decisions;
their original hashes were reverified. The generator rehashed all **1,191**
eligible historical origins and retained all **2,605** catalog IDs:
1,413 already in Git, 13 exact and 34 adapted integrations, 8 verified
supersessions, 3 security blocks, 1 Science block, 1 historical nonreusable
item and **1,132 unresolved**. The 302 originally accepted-labeled open IDs
remain open. These are artifact dispositions, not runtime approval.

## Test evidence and source independence

The combined safe gate (`test_r30_*.py`, `test_r31_*.py`, R29 scientific
admission and detached materializer) passed in normal and optimized host
Python: **414 passed, 1 skipped, 769 subtests** in each mode. Existing fixture
ZIP/fork warnings and optimized pytest's assertion warning remain. The
intentional R29 import-allowlist skip delegates to its separate runner and
was not silently counted as execution here.

The selected numerical/replay/collector modules also ran directly under the
materialized Ubuntu Python 3.12 runtime, using standard-library `unittest`
without installing pytest: **107 tests, 1 existing skip** in each mode. A
committed-source export of 543 regular files was mounted read-only, with
network unshared and neither `.codex` nor the original checkout visible.
The separate scientific runtime includes pinned NumPy and RFC 8785. Its first
Bubblewrap invocation failed before Python because the minimal runtime lacked
an empty `/dev` mountpoint. That failure is retained; the disposable ignored
scientific root gained only an empty `/dev` directory and manifest entry, after
which normal/optimized runs and the read-only probe passed. No package was
installed on the host. These are scoped component tests, not full Ubuntu app
build, complete dependency closure or authorized controller execution.

The ZIP `artifacts/r31/VIXANA_R31_CONTROLLER_QUALIFICATION_PARTIAL_FINAL_20261018.zip`
contains the committed changes, updated register, source/Git mapping, package
proposal and 20 synthetic receipts/logs, Ubuntu and host test logs, source
export/runtime manifests, execution classifications and SHA-256 manifest. It
excludes raw private inventories, original archives, OCI binaries, keys,
datasets and ledgers. The ZIP receipt binds the final accounting HEAD/tree
without a self-referential commit claim. R30 remains **partial**; Stage 2 exit
is not established.

Git remained standalone with common directory `.git`. The 859 untracked paths
counted at the starting HEAD were not staged, reset or cleaned; path contents
were not re-read for preservation claims. Staging named only reviewed R31 and
register files. The earlier R11 in-place transaction and R28 ledger launcher
blocks remain in force. Continue the 1,132 unresolved original rows by actual
approval scope and behavior, especially the accepted-labeled 302, without
copying the old controller, authority, worker or scientific modules wholesale.
