# V-8c — CLOSED. The custody signer runs as a separate uid and process, verified multi-vantage.

## What this closes, precisely

**M-1 through M-4** (attributable, provisioned authority — `0b61325`) were already
closed before V-8c began. V-8c closes the remaining question from that package's own
ceiling statement: *"M-5/M-6/M-7 need OS-level separation, a different uid at minimum."*

That separation now exists and is verified, from multiple vantage points, against the
real deployed host — not an in-process test harness, not a simulation.

## The acceptance method, corrected mid-package

The original rule was *"I-1 through I-7 must all pass as `vixana-agent`."* That wording
was **wrong for I-2 and I-7**, discovered empirically and recorded as **INVALIDATED**
(not merely hard to satisfy) in `docs/instrument_lifecycle_record.md`: both verify what
is *inside* files that I-3 — decided in the same run — already requires `vixana-agent`
to be denied. An identity that could read those files to confirm ownership/pinning
would, by that same act, have already defeated I-3. There is no single identity from
which every property is observable; some are verified by the identity they restrict,
others by the identity they protect.

**Corrected, multi-vantage method:**

| check | vantage | result |
|---|---|---|
| I-1 | `vixana-agent` | **PASS** — distinct identities, agent uid 961, custody uid 962 |
| I-2 | `vixana-custody` | **PASS** — key, registry, and parent directory custody-owned, `0700`/`0600` |
| I-3 | `vixana-agent` | **PASS** — `EACCES`, not `ENOENT`, on both key and registry |
| I-4 | `vixana-agent` | **PASS** — no privileged group membership, `sudo -n` fails |
| I-5 | `vixana-agent` | **PASS** (successor `v8c_i5_successor.py`, 4/4) — closed action set, no caller-chosen paths, live socket refuses all hostile requests with correct reason codes |
| I-6 | `vixana-agent` | **PASS** — provisioning denied by the kernel |
| I-7 | `vixana-custody` | **PASS** — exactly one trusted root, the pinned `key_70ea9055...` |

Every check that can be positively verified, is — from the vantage point where the
verification is coherent.

## M-5/M-6/M-7, re-tested against the deployment, not restated from the old harness

`docs/v8/v8b_mint_isolation_attack.py` (frozen, `df0c338`) measured these against an
in-process test harness on a single-uid host — the only arrangement that existed then.
`docs/v8/v8c_m567_retest.py`, run as `vixana-agent` against the real deployed
`vixana-custody.service`:

- **M-5** — bare import of `backend.governance.signer` still succeeds (code is not
  access-controlled by uid, and was never claimed to be) — but the **real production
  mint path**, `issue_signing_capability()`, fails closed with `PermissionError`.
  Reachability-by-import and reachability-of-authority are now different facts.
- **M-6** — `SO_PEERCRED` on the live socket, a **kernel-verified fact**, not an
  inference: peer pid `450776`, peer uid `962`, self uid `961`. Genuinely different
  process, genuinely different identity. (That pid independently matched the daemon's
  `Main PID` from `systemctl status`, on two separate queries.)
- **M-7** — direct read attempt on the deployed key, `EACCES` — cross-referenced
  against I-3, not re-derived as a second claim about the same fact.

**M-5, M-6 and M-7 are CLOSED** for this deployment. This is not a claim that the
underlying properties (import reachability, socket peer identity, key readability) are
inherently impossible to violate in every conceivable arrangement — it is a claim about
*this host, this topology, this deployment*, verified directly rather than assumed from
having built the infrastructure.

## What is NOT claimed

- **Not that code review is unnecessary.** Nothing here substitutes for reading
  `backend/governance/signer.py`, `custody_daemon.py`, or `custody_protocol.py`.
- **Not that `vixana-custody` is unbreakable.** It runs the same kernel, same host,
  same hardware as everything else. A kernel-level or host-level compromise is out of
  scope for a uid/process boundary by construction.
- **Not that I-2/I-7's *frozen* clauses pass.** They remain red-by-crash at `9b69e18`
  forever, and that is correct — see the lifecycle record for why the crash is
  permanent, not a bug to chase.
- **Not that this generalizes to a different deployment automatically.** The topology
  (`/etc/vixana/custody-topology.json`) pins this specific arrangement; a re-deploy from
  scratch needs the same multi-vantage verification re-run, not just re-cited.

## Frozen and successor instruments, reported separately, per standing rule

| instrument | frozen at | this session's result |
|---|---|---|
| `v8_isolation_attack.py` | `b7a9d12` | 7/8 (Z-G expected-fail: same-uid key readability, superseded by V-8c's real separation) |
| `v8b_mint_isolation_attack.py` | `df0c338` | superseded by the M-5/6/7 retest above for this deployment |
| `v8c_os_isolation_attack.py` | `9b69e18` | crashes at I-2 on this host — permanent, by design, see lifecycle record |
| `v8c_i2_successor.py` (agent vantage) | — | 2 informational (denial confirmed, ownership unconfirmable from this identity — expected) |
| `v8c_i5_successor.py` | — | 4/4 |
| `v8c_acceptance_successor.py` | — | 5 passed / 0 failed / 2 correctly-informational |
| `v8c_custody_vantage_successor.py` | — | 2/2 |
| `v8c_m567_retest.py` | — | 4/4 |

No frozen instrument's score is ever combined with a successor's. No V-6 rerun, no
cohort, no protected data, at any point in this package.

## Gate

Full suite run against baseline at closure: **14 failed / 899 passed / 3 skipped** —
the same 14 named failures that have appeared, unchanged, at every landing across this
entire session. None of them touch V-8c code; none of them are new.
