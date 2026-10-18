# R31 Gate 1 — residual risk assessment for independent Science

Reviewed proposal SHA-256:
`1812670127b8f4ca09cde74e54fa9694792f29f2549107394aebb95e9d6aca32`.
This assessment adds no execution authority and changes no source, launcher,
runtime or proposal byte in the frozen Gate 1 package. The independently
checked 2,610-member byte bundle and the direct paths are in
`R31_GATE1_REVIEWER_BYTE_ACCESS.md`. Human Science approval and the owner's
separate final authorization are **pending**. No real controller import,
construction or method call was made for this assessment.

## 1. Successful real import path remains unobserved

The 20 passing synthetic attempts exercise the runtime, guards, refusals and
resource limits, but all have `actual_controller_import: false`. The
`import_refusal` mode rejects the `backend` parent before any V6 byte is
evaluated. The `inert` mode imports RFC 8785 only. Thus no synthetic result
establishes that the real 11-module closure can import successfully under the
allowlist, audit hook, CPU/AS/FD limits and seccomp filter. Static source
inventory, hashes and manual review narrow the proposed path but cannot
replace the actual observation. A Gate 1 attempt, if later authorized, may
fail; its create-only reservation permits no automatic retry or live
allowlist expansion. This remains an explicit Science decision risk, not an
implicit passing runtime test.

## 2. Concurrent writers and time of check versus time of use

The parent verifies the ignored frozen package, runtime manifest and
committed launcher before launch. The child verifies source hashes before and
after its fixed mode. The parent verifies the package again after process
exit. These checks detect persistent drift at their sample times. They do
**not** provide an atomic snapshot across the interval. `--ro-bind` makes
the child's mount read-only from inside its mount namespace; it does not
stop a host process with write access to the backing inodes from modifying
or replacing package/runtime files. A writer could alter bytes after a check
and restore them before the next, or race a path resolution before Bubblewrap
binds it. A hash match after exit does not prove that every byte evaluated
between the checks matched the approved file. Git ancestry and clean tracked
source are separate observations and do not lock ignored runtime/package
paths. The one-attempt reservation limits retries; it does not close this
race.

The proposal therefore assumes that the host account and other principals
with write access to the frozen package, runtime root and launcher paths are
trusted and quiescent for the execution window. This trust assumption must be
explicit in a Science decision. If the reviewer requires resistance to an
adversarial concurrent writer, **do not approve this proposal as sufficient**:
an independently qualified sealed snapshot or writer exclusion mechanism,
plus a new execution proposal digest and applicable synthetic qualification,
is required. No such mechanism is claimed here. A future authorized attempt
must recheck all pinned bytes and recorded human decisions immediately before
launch and retain pre/post receipts, while acknowledging the residual gap.

## 3. Absolute `sitecustomize.py` symlink

The exact Ubuntu runtime manifest contains
`usr/lib/python3.12/sitecustomize.py` as a symlink whose literal target is
`/etc/python3.12/sitecustomize.py`. The manifest and 2,610-member review
bundle preserve the symlink as a symlink; its target is **not** read through
on the host. The selected runtime root has no
`etc/python3.12/sitecustomize.py` member. Under the proposed Bubblewrap
`--ro-bind <runtime> /` root, an absolute `/etc/...` lookup is in that
sandbox root, with no host `/etc` bind. The fixed child command uses
`python3.12 -I -S -B`; `-S` disables normal `site` initialization and hence
normal `sitecustomize` loading. A supplemental inert probe using the same
selected runtime root and `-I -S -B`, with no source or launcher mount and no
controller import, observed `no_site=1`, `isolated=1`, the exact link target,
and `target_exists=False` inside the namespace. This probe does not prove all
possible import-time behavior or replace the fixed Gate 1 qualification.
The [inert probe receipt](/home/shady/Vixana-V6-automl/artifacts/r31/gate1-risk-assessment/sitecustomize-probe.json)
records the exact command and output (SHA-256
`6534d617d2cb345ba01606f10d47fa55b4045ef0d48c9960cd552a634e7722a2`).

The archive still has a **host extraction hazard**: a generic extractor may
materialize the absolute symlink, and later host traversal of it may resolve
against host `/etc`. Review the bundle with
`python -m scripts.recovery.package_r31_science_review --verify PATH`, which
reads tar members and link metadata without extracting. Do not extract the
bundle onto the host or follow that link outside a separately reviewed
isolated root. The independent reviewer should decide whether the observed
in-sandbox dangling target, startup flags and extraction rule sufficiently
bound this risk; a changed runtime link or target changes the execution
identity and requires a new proposal and qualification.

## Safe-gate count reconciliation

The earlier R31 packet handoff reported **417 passed, 1 skipped, 769
subtests** for `test_r30_*.py`, `test_r31_*.py`, R29 scientific admission and
the isolated materializer. The later **389 passed, 1 skipped, 625 subtests**
used the same selection **without** `test_r31_*.py`; it was a narrower test
command, not a deleted suite. Those four R31 files account for 30 tests and
144 subtests in the combined selection. Two R30 Git-preservation tests and
three R30 import-surface tests were added after the 417-test handoff.
Repeating the full selection with those additions passed in normal and
optimized Python: **422 passed, 1 skipped, 769 subtests** per mode. No test
coverage reduction is evidenced by these counts; the intentional R29 skip
remains an isolated-runner delegation.

## Exact remaining decision requirements

An independently attributable **human Science reviewer** must record approve
or reject for the identical proposal digest and **one fresh-process import of
`backend.automl.v6.bounded_improvement_controller` only**. The record needs
reviewer identity, decision ID/location, date, scope and reasoning, including
explicit treatment of the three risks above, the lazy authority proxy,
import-time side effects, OS isolation limitations and lack of complete native
syscall tracing. Verify the provenance of that human record outside the
launcher's JSON parser. Name and ID fields alone authenticate nobody.

Only after genuine Science approval is verified should the project owner be
asked for a **separate final authorization** naming the same frozen digest,
one-attempt import-only scope, owner identity, date and decision ID/location.
Verify its provenance independently too. A rejection, changed execution
scope or changed execution-relevant byte requires a new review; changed bytes
also require a new proposal digest and applicable synthetic qualification.
Neither decision grants controller construction, method calls, coordinator or
modeling imports, authority proxy access, token operations, fit, worker
launch, real data/key/ledger access or R25 execution. Gate 2 and Gate 3 need
their own proposals and approvals.
