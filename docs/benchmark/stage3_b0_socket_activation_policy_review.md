# Stage 3 B0 socket activation SELinux review

Status: **Stage 2 socket-only no-fit qualification passed under the approved `sock_file write` grant. The direct Stage 3 B0 Gate 6 protected path remains unqualified.** `PHYSICAL_FIT_AUTHORITY=0` and `SCIENTIFIC_EXECUTION=NOT_PERFORMED`.

## Observed evidence

With the owner-approved `bind`, `create`, and `setopt` permissions installed, systemd PID 1 failed to start `vixana-stage2-local-broker.socket` at 14:46:24 EEST. The fresh AVC denied `init_t` `{ add_name }` on a `vixana_stage2_runtime_t:dir` while naming `local-broker.sock`. The socket and service stayed inactive. The owner restored the original policy package (SHA-256 `6e40e4dc4a3cb135a313412d069643642fc266313d3f084aee38eaa703137964`) and removed both temporary systemd drop-ins. Readback showed SELinux Enforcing, `RefuseManualStart=yes`, `Delegate=no`, `ProtectControlGroups=yes`, empty capability sets, `NoNewPrivileges=yes`, and inactive units.

The socket unit has `ListenStream=/run/vixana-stage2/local-broker.sock`, `SocketGroup=vixana-stage2-read`, `SocketMode=0660`, and `RemoveOnStop=yes`. The expected path label is `vixana_stage2_runtime_t`. The installed Fedora policy currently gives `init_t` directory `write` through the enabled `init_create_dirs` conditional, but not `add_name`; it provides no matching socket-file creation, attribute-change, or unlink grant for this Vixana type. These are policy observations, not proof that every proposed permission will be exercised.

## Exact proposed additional delta

```selinux
allow init_t vixana_stage2_runtime_t:dir { add_name remove_name };
allow init_t vixana_stage2_runtime_t:sock_file { create setattr unlink };
allow init_t vixana_stage2_broker_t:unix_stream_socket listen;
```

`add_name` is supported by the fresh AVC. `sock_file create` is expected for the filesystem socket; `setattr` is expected for `SocketGroup`/`SocketMode`; `listen` is expected for `ListenStream`; `remove_name` and `unlink` are expected for `RemoveOnStop`. The latter five permissions are **inferences** from the unit configuration and require owner review. The proposal changes no type attributes, process transitions, capabilities, systemd settings, or SELinux mode.

The owner explicitly approved the three rules above in this conversation on 2026-10-26, acknowledging the observed/inferred distinction and SELinux type scope. Source commit `395bc90eb1b2e68d54bd29e9e92eed7bb96d569f` freezes the complete rule set. The committed source SHA-256 is `91c621b2220ebe2d324f983fac11cb8968f60ef8b55bc24acf03b37ac5d70303`; the rebuilt package SHA-256 is `94d15a2e5f7d4719b633b227d88a36486b5d082ed9ea1c5414978e769cc48be7`.

## Bounded retry outcome

The owner ran the frozen qualification script from the main repository. It installed the rebuilt package, and active `sesearch` readback showed the approved grants. Systemd created the socket with owner `root`, group `vixana-stage2-read`, mode `0660`, and label `system_u:object_r:vixana_stage2_runtime_t:s0`. The fresh audit interval then showed `avc: denied { write }` for PID 1, source `init_t`, target `vixana_stage2_runtime_t`, class `sock_file`, name `local-broker.sock`, audit `1793016246.616:4498` at 15:04:06 EEST. The script stopped qualification immediately and reported `ROLLBACK_VERIFIED`.

Independent unprivileged readback confirmed SELinux Enforcing, both units inactive, the socket path and temporary drop-ins absent, `RefuseManualStart=yes`, `Delegate=no`, `ProtectControlGroups=yes`, empty capability sets, and `NoNewPrivileges=yes`. The owner-run script preserved baseline material at `/var/lib/vixana-stage2/phase-b-socket-retry-20261026T120309Z`. Its root-owned backup contents have not been independently read. The exact terminal evidence and status are recorded in [`stage3_b0_protected_host_socket_qualification.json`](stage3_b0_protected_host_socket_qualification.json). The [first-fit preflight](stage3_b0_core_first_fit_final_preflight.json) remains blocked.

No downstream broker, cgroup, credential, serialization, or watchdog qualification was run after that AVC. The owner later made the separate `write` decision recorded below.

## Owner-approved `sock_file write` retry

The owner subsequently approved exactly `allow init_t vixana_stage2_runtime_t:sock_file write;` for bounded no-fit qualification. Commit `cdbd8ef0e796b96be2cb98c9dcc9af9eeed38aff` adds only that line to the previously reviewed policy. The new source SHA-256 is `996f9bc89f447a14d01397277eb44444af485b3e8bb5a9be452f25ebde19a33e`; the rebuilt package SHA-256 is `80aadaafb9ec460badf6e92cb720fa4764944613cba7b107b3dff8bc613d3292`.

The first owner-run script was edited by the assistant while Bash was reading it. It failed with a parse error after backup, reported no socket activation, and verified rollback. This was an execution mistake, not a SELinux qualification result. Its exact log is preserved in the ignored artifact directory.

The owner then hash-verified an immutable script (SHA-256 `45d008cc3a6b901be8b44550a93b688c107074d5278f481273ad8f45d0f0f63c`) and ran it. The installed module listing showed `400 vixana_stage2 pp`; active `sesearch` showed the approved socket rules including `sock_file { create setattr unlink write }`. Systemd created the socket with owner `root`, group `vixana-stage2-read`, mode `0660`, and label `system_u:object_r:vixana_stage2_runtime_t:s0`. The fresh AVC search returned `<no matches>`. The script reported `SOCKET_QUALIFICATION_PASS_NO_FIT` and `ROLLBACK_VERIFIED`; the owner command returned `qualification_rc=0`.

Independent unprivileged readback after the run confirmed SELinux Enforcing, both units inactive, no socket path or temporary drop-ins, the original service capability and cgroup settings, and no active `init_t` socket-file `write` grant. The root-owned backup path reported by the script is `/var/lib/vixana-stage2/phase-b-sock-write-20261026T122112Z`. The broker process, delegated cgroup, worker credentials, serialization, watchdog, and cleanup remain **unqualified** until separate bounded no-fit probes actually pass. Socket success grants no fitting authority.

## Installed broker configuration check

The owner ran bounded read-only root commands against `/etc/vixana-stage2/broker.json`. The file is root-owned, mode `0600`, SHA-256 `c97491ff2b8bbcc1d11d7d4fef13c324bc6ce28a6b30253062af981d7c9675ab`, with `activation_enabled=False` and inactive schema `vixana.stage2.native-fedora-deployment/1`. The local broker entrypoint requires a distinct native active schema. Changing only the Boolean would fail its parser. The installed bytes were not copied, so other validation conditions remain untested.

No broker activation was attempted after this finding. The protected cgroup, worker identity, serialization, watchdog, and process cleanup probes were not run. The host remained at the restored baseline. [The activation check](stage3_b0_protected_broker_activation_check.json) records the owner observation and its limits. Subsequent [path analysis](stage3_b0_protected_path_decision.json) found that the Stage 2 local broker is an inert `PARK_FROZEN_FOLD` adapter and is not called by the B0 Mainline/Gate 6 worker path. The [first-fit preflight](stage3_b0_core_first_fit_final_preflight.json) now identifies the direct protected Gate 6 path as unqualified. Activating the Stage 2 broker is a separate decision and grants no fitting authority.

SELinux type grants are not path-scoped: these rules would let `init_t` perform the named operations on any object of the corresponding Vixana-specific type. That is the security impact to review. A narrower design would need a distinct socket directory/file type and a separate policy/unit proposal.

## Procedure used for this retry

1. Verify the installed baseline module, unit properties, labels, account identities, package hashes, and protected directory state. Capture originals and a fresh audit timestamp.
2. Compile the exact reviewed source and compare the compiled package hash with the approved candidate. Install only that package. Keep SELinux Enforcing.
3. Apply only the previously approved, exact service and socket qualification drop-ins. Start the socket with an external timeout and verify the label, ownership, mode, unit state, and fresh AVCs. Stop immediately on an unexpected denial or property mismatch.
4. If the socket passes, run separately bounded harmless no-fit probes for broker domain, delegated controllers, memory/swap/CPU/pids, worker credentials, cgroup tamper resistance, serial locking, stale state, watchdog, and descendant cleanup.
5. Stop the units, remove temporary drop-ins, reload systemd, restore the original policy package, and verify inactive baseline state if any qualification check fails. Preserve audit and journal evidence.

This proposal does not authorize model fitting, preprocessing fitting, benchmark execution, dataset admission, or a real Gate 6 workload authorization. Passing socket creation would be only the first protected-host check.
