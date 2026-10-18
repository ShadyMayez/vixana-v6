# R31 Gate 1 — direct byte access for independent Science review

The corrected frozen proposal is SHA-256
`1812670127b8f4ca09cde74e54fa9694792f29f2549107394aebb95e9d6aca32`.
The [residual risk assessment](/home/shady/Vixana-V6-automl/docs/engineering/recovery/R31_GATE1_RESIDUAL_RISK_ASSESSMENT.md)
addresses the unobserved successful import path, concurrent-writer race,
absolute `sitecustomize.py` link and safe-gate count reconciliation.
The technical disposition is **EVIDENCE_CONSISTENT**: the 125-member evidence
ZIP passed integrity verification, its 124 payload hashes matched, the proposal
digest was recomputed, the submitted manifests are internally consistent, and
the 20 synthetic qualification attempts report passing results. This is **not
human Science approval**. Independent human Science approval and the separate
final owner authorization are both pending. Gate 1, Gate 2, and Gate 3 have
not run; do not create an approving decision record from this technical result.

The complete exact-byte review bundle is
[VIXANA_R31_GATE1_SCIENCE_REVIEW_BYTES_20261018.tar.gz](/home/shady/Vixana-V6-automl/artifacts/r31/VIXANA_R31_GATE1_SCIENCE_REVIEW_BYTES_20261018.tar.gz),
SHA-256 `10f20c47e9cc7b0f9ed245d757eff7c8138b8c102ea401ff805c618decbf142f`.
It contains 2,610 members including the 2,495 manifested runtime entries,
implicit ancestor directories, all 13 source files, five launcher/security
files, proposal, packet, and every synthetic receipt/log. Its own
`REVIEW_BYTES_MANIFEST.json` binds type, size and SHA-256 for every regular
member. Verify without extracting with:

```sh
python -m scripts.recovery.package_r31_science_review --verify artifacts/r31/VIXANA_R31_GATE1_SCIENCE_REVIEW_BYTES_20261018.tar.gz
```

The [machine-readable Science packet](/home/shady/Vixana-V6-automl/docs/engineering/recovery/R31_GATE1_SCIENCE_PACKET.json)
lists the file hashes, runtime identities, limits, prohibitions, and receipt
hashes. The [frozen proposal](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/proposal.json)
is the execution identity; the [synthetic qualification summary](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/qualification.json)
lists all 20 attempts. Source commit
`52da078484c4ee8b865fb5b4ea71d201c5213c57`, tree
`fd05010649409e67df3a755d2e5930547d28ca41`, pins the source bytes.
The frozen copy paths below refer to the ignored exact-byte package, rather
than inferring identity from current working files.

## Pinned source bytes

| File | Frozen copy |
|---|---|
| `backend/__init__.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/source/backend/__init__.py) |
| `backend/automl/__init__.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/source/backend/automl/__init__.py) |
| `backend/automl/v6/__init__.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/source/backend/automl/v6/__init__.py) |
| `authorization.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/source/backend/automl/v6/authorization.py) |
| `bounded_improvement_controller.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/source/backend/automl/v6/bounded_improvement_controller.py) |
| `canonical.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/source/backend/automl/v6/canonical.py) |
| `contracts.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/source/backend/automl/v6/contracts.py) |
| `decision_trace.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/source/backend/automl/v6/decision_trace.py) |
| `lineage.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/source/backend/automl/v6/lineage.py) |
| `metric_registry.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/source/backend/automl/v6/metric_registry.py) |
| `policies.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/source/backend/automl/v6/policies.py) |
| `scientific_integrity.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/source/backend/automl/v6/scientific_integrity.py) |
| `trial_authority.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/source/backend/automl/v6/trial_authority.py) |

## Runtime and launcher bytes

The [runtime manifest](/home/shady/Vixana-V6-automl/artifacts/r31/ubuntu-controller-runtime-final/R31_RUNTIME_MANIFEST.json)
enumerates the exact Ubuntu 24.04.5 runtime root. Its SHA-256 is
`f050aeea01bbfcafbd928bb735b08c8ccad2a108c2a722a23502f053c2e2c68e`.
The [Python 3.12.3 interpreter](/home/shady/Vixana-V6-automl/artifacts/r31/ubuntu-controller-runtime-final/usr/bin/python3.12)
has SHA-256 `e50d468e8b0adfb05733f5b87b3cff34829c4a8c1aea50c865aa8bdfe4bb150f`.
The runtime was derived from Ubuntu OCI SHA-256
`4a94dd4007932bf2d9fd11f0b4054756e2227f4d084c498799ce8e1275a875a6`;
the wheelhouse identity is
`4a105fad656e7d6f6688cfa5687653dc656a674ad92c9a6227ff7614f8ad9065`.
The bundle contains the actual selected runtime bytes and links, including
RFC 8785 0.1.4, rather than merely these origin digests.

| Launcher/security file | Frozen copy |
|---|---|
| `controller_sandbox.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/launcher/tools/recovery/controller_sandbox.py) |
| `controller_sandbox_child.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/launcher/tools/recovery/controller_sandbox_child.py) |
| `r31_runtime.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/launcher/tools/recovery/r31_runtime.py) |
| `r31_seccomp.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/launcher/tools/recovery/r31_seccomp.py) |
| `seccomp_exec_guard.py` | [open](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/launcher/deploy/stage2/seccomp_exec_guard.py) |

The [RFC 8785 implementation](/home/shady/Vixana-V6-automl/artifacts/r31/ubuntu-controller-runtime-final/opt/vixana/venv/lib/python3.12/site-packages/rfc8785/_impl.py),
[package initializer](/home/shady/Vixana-V6-automl/artifacts/r31/ubuntu-controller-runtime-final/opt/vixana/venv/lib/python3.12/site-packages/rfc8785/__init__.py),
and [distribution metadata](/home/shady/Vixana-V6-automl/artifacts/r31/ubuntu-controller-runtime-final/opt/vixana/venv/lib/python3.12/site-packages/rfc8785-0.1.4.dist-info/METADATA)
are directly readable. The other six installed file identities and paths
are in the Science packet and runtime manifest; all nine files are in the
bundle.

## Synthetic qualification receipts

Each entry links to a local frozen receipt. The corresponding `started.json`,
`stdout.log`, and `stderr.log` sit beside it and are also in the byte bundle.
These are synthetic launcher tests; none imported the real controller.

| Mode | Normal | Optimized |
|---|---|---|
| inert | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/inert-normal/receipt.json) | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/inert-optimized/receipt.json) |
| kernel | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/kernel-normal/receipt.json) | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/kernel-optimized/receipt.json) |
| import_refusal | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/import_refusal-normal/receipt.json) | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/import_refusal-optimized/receipt.json) |
| audit_refusal | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/audit_refusal-normal/receipt.json) | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/audit_refusal-optimized/receipt.json) |
| memory | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/memory-normal/receipt.json) | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/memory-optimized/receipt.json) |
| fds | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/fds-normal/receipt.json) | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/fds-optimized/receipt.json) |
| cpu | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/cpu-normal/receipt.json) | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/cpu-optimized/receipt.json) |
| wall | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/wall-normal/receipt.json) | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/wall-optimized/receipt.json) |
| closed_stdio_wall | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/closed_stdio_wall-normal/receipt.json) | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/closed_stdio_wall-optimized/receipt.json) |
| output | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/output-normal/receipt.json) | [receipt](/home/shady/Vixana-V6-automl/artifacts/r31/controller-qualification/final-52da078/attempts/output-optimized/receipt.json) |

## Requested independent review

Please inspect and record a human Science decision for this **identical**
proposal digest and one fresh-process controller import attempt only. In
particular, assess (1) the lazy `GLOBAL_TRIAL_AUTHORITY` proxy and whether any
import-time path can reach its delegated attributes, (2) import-time side
effects across all 13 pinned files and the RFC 8785 dependency, (3) mount,
namespace, seccomp, resource and audit-hook isolation implementation and its
limitations, and (4) the absence of complete native syscall tracing. The
observed denial probes support only their tested paths. The source's deferred
imports and dynamic behavior are outside a static inventory.

Record your own name, date, decision ID/location, reasoning, exact proposal
digest and import-only scope in an independently attributable Science record.
No launcher JSON field check authenticates your identity or approval. After a
genuine Science decision is received and its provenance verified, ask the
project owner for a distinct final authorization for the same frozen digest.
Neither decision authorizes controller construction, methods, coordinator or
modeling imports, authority access, token operations, fit, child launch, real
data/key/ledger access, writes, networking, release activation, or R25 work.
