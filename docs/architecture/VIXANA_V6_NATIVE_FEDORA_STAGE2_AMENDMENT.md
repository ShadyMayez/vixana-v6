# Vixana V6 Stage 2 native Fedora architecture amendment

Status: **OWNER-APPROVED FOR SAFE ENGINEERING; PRIVILEGED INSTALLATION AND
PROTECTED EXECUTION NOT AUTHORIZED**

Architecture ID: `VIXANA_V6_STAGE2_NATIVE_FEDORA_1`

Owner decision: `APPROVE_STAGE2_NATIVE_FEDORA_ARCHITECTURE`

Recorded: 2026-10-21 (Africa/Cairo)

This amendment replaces the prospective Ubuntu VM deployment architecture for
new Stage 2 work. It does not alter or invalidate historical VM packets,
Amendments 2–4, blocked-attempt evidence, accepted R29 scientific source, or
consumed R31 Gates 1–3. Those records remain byte-identical historical evidence.

## Native trust architecture

The Vixana CLI/coordinator remains non-privileged. A dedicated non-root
supervisor submits signed requests across the existing AF_UNIX boundary. The
root-controlled broker verifies both `SO_PEERCRED` and a pinned Ed25519 public
key, durably reserves authority before dispatch, and retains replay/spent-attempt
state in a root-owned journal. Workers run as a distinct locked identity in
systemd-managed cgroup-v2 scopes. The existing collector binds PID/start-time,
rooted descendants, cgroup identity, resource counters and terminal evidence to
the reserved attempt.

The safe-engineering configuration and checked-in units remain deliberately
inactive: `RefuseManualStart=yes`, no `[Install]` section, no `--activate`
argument, empty capability sets, `NoNewPrivileges=yes`, AF_UNIX-only address
families and no IP access. Safe engineering does not create accounts, install
files, reload systemd, load SELinux policy, start services, create a protected
journal, launch a genuine worker, issue a token or fit a model.

## Native resource proposal

The old 8 GiB `MemAvailable` rule remains a historical VM-start gate and is not
reused here. The initial native proposal reuses already engineered Stage 2
limits:

- worker `MemoryMax`: 768 MiB;
- aggregate memory ceiling: 1 GiB;
- host reserve outside the aggregate: 2 GiB;
- proposed pre-execution `MemAvailable` floor: 3 GiB;
- `MemorySwapMax=0`; swap never satisfies physical-memory availability;
- `CPUQuota=100%`, one ML thread and `TasksMax=16`;
- proposed free-disk floor: 8 GiB.

These numbers are `OWNER_APPROVAL_REQUIRED`, not execution authority. The current
host observation passes the proposed arithmetic and exposes `cpu`, `memory` and
`pids` controllers, but a genuine protected scope has not been launched and the
limits have not received independent security/science acceptance.

## VM versus native guarantees

| Guarantee | Ubuntu VM plan | Native Fedora design | Status |
|---|---|---|---|
| Broker/worker Unix identity separation | Inside guest | Dedicated host identities | Preserved after privileged installation |
| Root-owned journal and broker authority | Guest root | Host root plus SELinux type | Preserved in design; uninstalled |
| Signed AF_UNIX requests and `SO_PEERCRED` | Guest socket | Host socket | Preserved in code |
| Durable reserve-before-dispatch and replay refusal | Guest filesystem | Host local filesystem | Preserved in code; protected storage uncreated |
| CPU, memory, swap and PID enforcement | Guest plus cgroup | Host cgroup v2 scopes | Preserved in design; genuine enforcement unqualified |
| PID/start-time, descendant and cgroup evidence | Guest kernel | Host kernel | Preserved in collector schema |
| Network isolation | Detached virtual NIC | `PrivateNetwork=yes`, AF_UNIX restriction, `IPAddressDeny=any`, SELinux no-network policy | Similar for Vixana units; host kernel/root remains trusted |
| Filesystem isolation from host applications | Guest disks | DAC, systemd sandboxing and SELinux labels on the same host filesystem | Weaker |
| Host-root compromise containment | Guest boundary adds separation | Host root can inspect/change all native processes and files | Not reproduced |
| Kernel compromise containment | Separate guest kernel from ordinary host processes | All Vixana components share the Fedora kernel | Not reproduced |
| Resource failure blast radius | VM envelope plus guest cgroups | Native cgroup scopes with host reserve | Weaker until measured qualification |
| Rollback | VM images and network removal | Versioned files, labels, identities and inactive units | Different; requires exact privileged procedure |

The native design is not represented as equivalent to a VM against malicious or
compromised host root, kernel, systemd, SELinux policy, or equally privileged
host services. Independent Science must explicitly accept this revised threat
model before Stage 2 exit.

## Authority boundaries

Architecture and safe engineering are approved. The following remain separate:

1. `AUTHORIZE_STAGE2_NATIVE_FEDORA_INACTIVE_INSTALLATION_1` for exact privileged
   account, filesystem, SELinux and inactive-systemd changes.
2. A production public-key/configuration identity freeze.
3. Protected broker activation and genuine Priority A qualification.
4. Genuine worker/kernel Priority B qualification.
5. Per-dataset source-rights and custody decisions for Priority C.
6. Non-fitting coordinator qualification for Priority D.
7. Fit/token/budget authorization for authentic Priority E evidence.
8. Independent Science acceptance for Priority F.

Physical-fit authority remains zero. No consumed R31 gate may be repeated.
