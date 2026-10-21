# Stage 2 native Fedora A–F engineering matrix

Recorded: 2026-10-21 (Africa/Cairo)

Disposition: `NATIVE_SAFE_ENGINEERING_COMPLETE__GENUINE_ACCEPTANCE_NOT_GRANTED`

| Priority | Native safe engineering | Genuine qualification | Independent acceptance | Remaining boundary |
|---|---|---|---|---|
| A — broker | Versioned native config, inactive hardened units, root custody design, AF_UNIX/Ed25519 reuse, durable journal/replay contracts, SELinux source and installation packet. | Not run. No installation, broker process or protected journal. | None. | Approve exact inactive installation, review measurements, then separately authorize activation/qualification. |
| B — worker/collector | Existing systemd scope plan, cgroup-v2 pre-fit readback and collector schema integrated with native policy; adversarial synthetic tests cover substitution, escape, PID reuse, OOM/cancellation/terminal disagreements. | Not run. No genuine protected worker. | None. | Approve and perform a bounded non-fitting kernel qualification after A. |
| C — datasets | Existing rights, identity, split, fold, leakage and replay contracts retained. Three Stage 3 tasks remain metadata-only. | Not run; no dataset bytes accessed. | None. | Approve source rights and custody per dataset. |
| D — coordinator | Existing 32-module static/inert authority, budget and refusal contracts retained; deployment wording is architecture-neutral. | Not run; R31 is not repeated. | None. | Approve a native non-fitting coordinator qualification after A/C prerequisites. |
| E — OOF/replay | Existing OOF, class/probability, metric, replay, selection and legacy-admission tests retained. Physical-fit cap remains zero. | Not run; synthetic predictions are not authentic OOF evidence. | None. | Dataset, fit, token/budget and protected-execution approvals. |
| F — Science exit | Native-versus-VM guarantee comparison and consolidated evidence interface prepared. | Cannot precede genuine A–E. | Not accepted. | Independent Science must accept or reject the weaker same-host threat boundary. |

Stage 3 remains blocked on formal Stage 2 A–F acceptance. The proposed tasks are
OpenML credit-g 31/v1 task 168757, covertype 1596/v4 task 7593, and
california_housing 43939/v1 task 362423. They remain `UNADMITTED` and no
72-fit campaign is authorized.

## Engineering verification boundary

The reviewed normal and optimized gates each passed 382 tests and 745 subtests.
One kernel-peer test was skipped because the configured non-root supervisor
identity does not exist before privileged installation. Seven cases were
deliberately deselected: six tests launch genuine systemd user scopes and are
outside the approved safe-engineering boundary, while the immutable Amendment 4
loader test rejects the packet's four preserved hard links. Its historical
SHA-256 remains independently verified as
`f07dd7cc7b4b3d6dc332fc33697fa6ab3d64b01bdf0a059d0b86a6712e05ad60`;
the links were not removed or rewritten.

Fedora systemd 259 accepted disposable offline copies of the exact service,
socket and aggregate-slice bytes after replacing only the intentionally
uninstalled Python executable path. The SELinux module compiled and packaged
offline, but it was not installed or enforced against a Vixana process. A
read-only/non-privileged user-scope availability probe could not connect because
this tool session has no user bus environment. Consequently, no genuine cgroup
limit, SELinux, service, broker, worker or coordinator qualification is claimed.

The resource envelope remains a proposal: 768 MiB per worker, 1 GiB aggregate,
2 GiB host reserve, 3 GiB pre-execution `MemAvailable`, 8 GiB free disk,
`MemorySwapMax=0`, `CPUQuota=100%`, one ML thread, and `TasksMax=16`.
Passing measurements do not approve or activate that envelope.
