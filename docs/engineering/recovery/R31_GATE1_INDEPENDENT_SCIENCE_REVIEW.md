# R31 Gate 1 — independent Science review packet

**Decision requested:** approve or reject one import-only attempt for the
corrected proposal SHA-256
`1812670127b8f4ca09cde74e54fa9694792f29f2549107394aebb95e9d6aca32`.
The earlier `f724bb6428f0d5bce86444fa29b2778c89795a9748658618cab1d3e29908bcc2`
proposal was superseded after a review fix and **must not be approved or run**.
The project owner has stated intent to authorize Gate 1 after an independent
Science decision, but has not supplied the separate final authorization. The
current state is **PENDING**. No real controller import has occurred.

The exact machine-readable review input is
`R31_GATE1_SCIENCE_PACKET.json` (SHA-256
`6d2a4fbb48422e855e22dbbd3caae79d1b5bcd9101e0ec04ef058603fe926ba6`).
It contains every source and launcher file hash, interpreter and dependency
identity, 20 per-attempt receipt/log hashes, kernel denial observations,
limits, prohibitions and the final evidence ZIP hash. Rebuild and check it
with `python -m scripts.recovery.build_r31_gate1_packet --check`. The full
approved readable-path inventory is in the proposal JSON at
`artifacts/r31/controller-qualification/final-52da078/proposal.json`.

## Exact proposed operation

One fresh process under `/usr/bin/bwrap` imports exactly
`backend.automl.v6.bounded_improvement_controller`. The child checks the
pinned source hashes before and after, installs CPU, address-space, FD and
core limits, observes read-only-root denial, installs the fixed x86_64
seccomp filter, Python import allowlist and audit hook, and then performs
the single import. It records imported V6 module names and refuses a closure
different from the 11 approved potential-eager modules. The parent enforces
a six-second wall clock and 64-KiB combined output cap and writes a bounded
receipt. A repository-wide create-only reservation keyed by the proposal
digest spends the one attempt before launch; a failure is not retried.

Source commit `52da078484c4ee8b865fb5b4ea71d201c5213c57`, tree
`fd05010649409e67df3a755d2e5930547d28ca41`, pins 13 source files:
the 11 V6 module closure plus `backend/__init__.py` and
`backend/automl/__init__.py`. The accepted R29 V6 bytes are unchanged. The
controller module SHA-256 is
`c328c69c7aea555e398adc74c3873eae33f8e8df24804e5d9e27c2e82715edf6`;
trial authority is
`be78d33581c9722bd1c7ef095621f787496a13365b25c1c894d300cf57ad5c29`.
The other exact hashes are in the packet, not inferred from file names.

The executing parent launcher
`tools/recovery/controller_sandbox.py` has SHA-256
`06c913517301acb897e8d3a2837982328074e6a9a1aa203008832a8b5ef0c376`;
the child has
`9ef89fb18ed34613742eeb172da0d1b26b4975c74a3f36f6e93bd0cbfed902b1`.
Three additional helper file hashes are in the packet. Bubblewrap's binary
SHA-256 is
`6da06f152b0865172d73348c34cb88487c326ce2f21cd980fc25ff10c4dbcdfb`.
The launcher checks that its pinned source commit remains an ancestor of
the current HEAD and that each current launcher file equals its committed,
approved bytes. Later documentation commits do not silently alter this
execution identity.

The runtime is a read-only 2,495-entry subset of pinned Ubuntu 24.04.5 OCI
archive SHA-256
`4a94dd4007932bf2d9fd11f0b4054756e2227f4d084c498799ce8e1275a875a6`.
Its manifest SHA-256 is
`f050aeea01bbfcafbd928bb735b08c8ccad2a108c2a722a23502f053c2e2c68e`;
the wheelhouse SHA-256 is
`4a105fad656e7d6f6688cfa5687653dc656a674ad92c9a6227ff7614f8ad9065`.
Interpreter `/usr/bin/python3.12` is Python 3.12.3, SHA-256
`e50d468e8b0adfb05733f5b87b3cff34829c4a8c1aea50c865aa8bdfe4bb150f`.
The only selected third-party Python package is RFC 8785 0.1.4; its nine
installed file hashes, including metadata, are in the packet. NumPy and the
old V6 image source are absent from this controller runtime.

## Isolation evidence to assess

The final `qualification.json` SHA-256 is
`f49f4116c7157b120e34a1a532c6450a0b224dadb2910cb6c5a78b0d7521b780`.
All 10 fixed synthetic modes passed in both normal and optimized Python,
each in a fresh process. Direct libc syscall probes observed `EPERM` for
socket/socketpair, fork/clone3, execve, unshare/setns and writable open;
an absent private host path returned `ENOENT`. Read-only root write returned
`EROFS`. Import/audit refusal, memory, FD, CPU, six-second wall-clock,
closed-stdio wall-clock and output-limit probes passed. Every attempt's
stdout, stderr and receipt is included in the verified 117-member ZIP at
`artifacts/r31/VIXANA_R31_CONTROLLER_QUALIFICATION_PARTIAL_FINAL_20261018.zip`,
SHA-256
`908f5e0e910c2bc3b3df03b836026847bddf208547ec378bef73c76d01fb6d50`.
Verify with `python -m scripts.recovery.package_r31_evidence --verify PATH`.

The evidence supports the tested synthetic denials. It is **not** a complete
native syscall trace, a proof that no deferred controller path can touch
authority state, or an independent review of Bubblewrap/kernel behavior.
Python audit hooks are supplemental to the OS controls. In particular,
`GLOBAL_TRIAL_AUTHORITY` is a lazy proxy: first delegated attribute access
could construct historical authority state. The proposed Gate 1 code must
not reflect on, serialize or access that proxy. The controller's deferred
`compute_metric_score` import is outside the gate. Unexpected import or
access fails the attempt; the allowlist must not be expanded during the run.

**Prohibited:** controller construction; any controller method call;
coordinator/modeling imports; lazy authority proxy access; key or ledger
access; genuine token issue/verification; fit; worker/service/child launch;
real dataset use; child filesystem writes; networking; release activation;
and the separately gated R25 canonical-container experiment. Gate 1 approval
does not grant Gate 2 construction or Gate 3 non-fitting methods.

## Reviewer decision to record

An independent Science reviewer should inspect the exact packet, proposal,
source closure and isolation receipts, then record **approve** or **reject**
for this digest and import-only scope, with their name, decision ID, date and
reason. If a runtime/source/launcher identity or requested operation changes,
reject this packet and require a new proposal and synthetic qualification.
The reviewer should explicitly address the lazy authority proxy, dynamic
import limits and the difference between observed syscall refusals and full
native behavior proof. No synthetic or project-owner approval may substitute
for the independent Science decision.

After that decision, the owner must separately authorize the same digest and
scope. The launcher's decision parser expects an attributable Science reviewer
and ID, a distinct owner and ID, `approved: true`, gate
`GATE_1_IMPORT_ONLY`, and the exact scope string
`single controller import; no construction or method calls`. These fields
are a technical input check, **not** authentication of the people named in
the record. Verify the two decisions' provenance before creating a runnable
record or invoking `gate1`. This packet intentionally contains no approving
decision record and is not itself executable authorization.
