# Stage 3 B0 direct protected path decision

The owner-approved socket test passed and restored the host baseline. `PHYSICAL_FIT_AUTHORITY=0`; `SCIENTIFIC_EXECUTION=NOT_PERFORMED`. This note records the route correction needed before any further Phase B host change.

## Installed configuration and proposed delta

The owner's bounded read-only command reported `/etc/vixana-stage2/broker.json` as root:root `0600`, SHA-256 `c97491ff2b8bbcc1d11d7d4fef13c324bc6ce28a6b30253062af981d7c9675ab`, schema `vixana.stage2.native-fedora-deployment/1`, `activation_enabled=false`, service `vixana-stage2-broker.service`, socket `/run/vixana-stage2/broker.sock`, and worker UID/GID `61002`. The full file bytes were not provided. Other native active validation conditions were not tested.

There is **no valid one-field activation delta**. `NativeActiveDeploymentConfig.from_bytes` requires a different schema and exact canonical bytes. `derive_native_active_configuration` also adds the inactive-byte hash, `PARK_FROZEN_FOLD` operation, local service/socket identities, three fold digests, and a recomputed activation digest. The needed fold digests and exact inactive bytes have not been supplied for a reviewed active artifact. Installing one would expand Stage 2 broker availability and allow its authenticated reservation and journal path, but its dispatcher records only inert intents and cannot launch a worker. This is not a B0 fitting path.

## Stage 3 B0 path and current limits

`V6MainlineOrchestrator.run_pipeline` requires a registered Gate 6 handoff and uses `ScriptedSubprocessCoordinator`. Its protected resource code is `CgroupV2Attempt` plus `Gate6SlotReservation`. The B0 source path has no call to the Stage 2 local broker. Thus the inactive Stage 2 file is **not** the current causal B0 blocker. The source-pinned [route record](stage3_b0_protected_path_decision.json) and [preflight](stage3_b0_core_first_fit_final_preflight.json) preserve this distinction.

The socket test does not establish that a direct Gate 6 protected manager is installed or exercised. `CgroupV2Attempt` sets `memory.max`, `memory.swap.max=0`, `memory.oom.group=1`, and `cpu.max`, and observes `pids.peak`; it does **not** set `pids.max`. The current product code therefore cannot establish protected process-count enforcement. Protected credential drop, serial exclusion, whole-slot watchdog, and descendant cleanup have not been tested on this host. The disposable user-slice tests are not substitutes for protected-host evidence.

## Qualification procedure gate

An immediately executable **direct Gate 6** owner script would need a reviewed, root-controlled no-fit launcher and source closure, an exact delegated cgroup parent and service identity, a bounded process-count policy, and fail-closed cleanup. None of these is established by activating the Stage 2 broker or by the previously approved temporary drop-ins on its fixed service. Running a root process from the writable checkout or changing that service's `ExecStart` would introduce unreviewed authority. For that reason no privileged owner-execution script or administrator activation command is supplied as if it were qualified.

The next concrete engineering task is to build a dedicated, inert Gate 6 protected-host probe with a root-controlled package, exact transient or installed unit settings, a proposed probe-only `pids.max`, independent per-check and whole-run timeouts, and rollback verification. Review its source/package hashes and security impact with the owner before running it. The procedure must stop on unexpected AVCs, privilege retention, limit mismatch, or cleanup failure and restore the host baseline. Separate dataset admission, Science review, owner fit approval, and genuine Gate 6 workload registration remain mandatory for any later Core fit.

## Verification limits

The focused native active, local candidate, disposable resource, and B0 preflight suite passed: 31 tests, 8 skipped, 23 subtests. The eight skipped bridge cases need ignored wheel fixtures absent from the main checkout. A broader run including `test_v6_mainline_core.py` had eight failures: its older fixtures call `run_pipeline` without the registered production Gate 6 handoff required by the current source, and fail at that guard. No model fitting occurred in those failures. This test drift is separate from the protected-host gap and was not repaired by weakening authority.
