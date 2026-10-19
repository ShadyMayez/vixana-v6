# Vixana V6 Stage 2 A–F engineering and acceptance matrix

Date: 2026-10-19
Disposition: `SAFE_ENGINEERING_COMPLETE_FOR_THIS_PASS__GENUINE_STAGE2_NOT_ACCEPTED`

This is the single authoritative matrix for the consolidated A–F safe-engineering
pass. It does not authorize a VM start, protected service, dataset admission,
worker or coordinator execution, token issuance, physical fit, or scientific
acceptance. Accepted R29 source was not modified and consumed R31 Gates 1–3 were
not repeated.

## Frozen identities and present baseline

- Accepted R29 scientific baseline: `f624a5a8d7247b741ed6757d573b2f00f6ff07a1`.
- Frozen Stage 2 release source: `1451210414604b9c47a9645818e24062f67c8c71`.
- Deterministic archive: `USTAR_FIXED_V1`, SHA-256
  `754fbfdad45ec72a88168c8069a95837682ce3b0b01c5dfa47c20bc3ca358cc7`,
  exactly 21 regular-file members.
- Provisioning packet, Amendment 2 and Amendment 3 raw SHA-256 values reverified:
  `27a7f9e9fcbdafb170c1763019c402743b2873c45d2239836e44d7ce8c7e23ff`,
  `bc6501e3e219cb65c2c345b59e8d64ec3e1482949f4145cdcbbdc26799b60a9a`,
  and `912036926a45b1d436a714953bdf22edb6fd725281786f2b781d0b619e579b32`.
- Stage 3 trust-boundary commits `20de7f2860a23086b825c1dd2dd25cf53ee3e627`
  and `ecdbdf3d31e4609db974d15b1f7c649a55e7df39` are ancestors of this pass.
- Safe-engineering commits: `126ab049321b95141d0ea76119760680daadfed4` and
  collector-cycle hardening `5db2fb809f0bb077deecfe4f60e8b0347a9abef8`.
- Fit-authority reconciliation: `7e0783ccbc7c8bd9dafa9afd4669eb46397f6567`.

Amendment 3 authorization was independently separated from its specification.
The active owner-channel history contains the exact decision
`AUTHORIZE_PRIORITY_A_RELEASE_ARCHIVE_AMENDMENT_3` bound to raw SHA-256
`912036926a45b1d436a714953bdf22edb6fd725281786f2b781d0b619e579b32`.
Commit `c1bb0022b7c5d6fb5efc84371fc46b2f8eca5cb0` is only a secondary
agent-authored attribution and cannot prove the owner message by itself. Because
the primary transcript is not a cryptographically exportable repository record,
the evidence package records `SESSION_PRIMARY_OBSERVED_NOT_INDEPENDENTLY_EXPORTABLE`
and infers no operational permission. In any case, Amendment 3 covers the old
21-file archive and not the corrections in this campaign.

## Qualification and dependency matrix

| Priority | Safe engineering / verification | Genuine qualification | Independent acceptance | Exact remaining blocker and authority |
|---|---|---|---|---|
| **A — broker infrastructure** | Broker, AF_UNIX peer/signature contracts, durable journal, inert dispatch, disabled units and Option A policy already exist. This pass adds fail-closed seven-role offline bundle verification, exact source/dependency manifest construction and no-overwrite verified staging of all 21 archive members. Synthetic adversarial tests pass. | **Not run.** The Ubuntu VM remains unprovisioned. At observation, `MemAvailable=2392383488` bytes, below the mandatory `8589934592`; swap was not counted. | None | Amendment 3's direct session decision is not independently exportable, and its old archive omits this pass. Owner must approve a new exact release/transfer identity. When RAM and all other gates pass, provisioning may then use only that identity. Protected broker activation and qualification remain later authority. |
| **B — worker/kernel/collector** | Collector resource evidence schema v2 now binds root PID/start time, parent identity, complete descendant chains, one cgroup, CPU/memory counters and peak consistency. PID reuse, escape, cgroup substitution, missing evidence, replay and receipt forgery are synthetically refused. | **Not run.** No worker, process substitute outside tests, protected collector or cgroup workload was launched. | None | Requires accepted A plus a frozen protected B procedure and owner authorization for genuine kernel/cgroup/terminal observations. |
| **C — dataset custody** | Existing source/target/split commitments, disjoint protected rows, fold coverage, replay and leakage refusal are synthetically verified. The B0 registry records exact metadata-only candidates and leaves hashes null and status `UNADMITTED`. | **Not run.** No real dataset was downloaded, opened, transformed or admitted. | None | Owner must approve source rights and exact acquisition/custody scope for each task before bytes are obtained. |
| **D — coordinator** | Static committed-source analysis and inert bridge contracts cover the 32-module boundary, identity propagation, budget conservation and refusal semantics. No protected runtime import is used by the new benchmark layer. | **Not run.** Static reachability is not runtime qualification. | None | Requires accepted A/C and separate non-fitting protected coordinator proposal/authorization. R31 cannot be replayed for this. |
| **E — OOF/replay/legacy** | Existing tests cover fold membership/coverage, class ordering, probability validity, constant predictions, R² scale, undefined ROC-AUC, provenance, numerical replay and metric-version separation. | **Not run.** Synthetic predictions are not authentic OOF evidence. | None | Requires admitted datasets, authorized fits and a recorded owner/Science decision for legacy `metric/1.0`; no silent reinterpretation under `metric/2.0`. |
| **F — consolidated Science exit** | This matrix separates implementation, static/synthetic proof, genuine qualification and acceptance. Historical R29/R31 identities are preserved. | Cannot precede genuine A–E evidence. | **Not accepted.** Codex cannot self-issue independent Science approval. | Commission independent Science review after genuine receipts exist; the reviewer must explicitly accept or reject the source-backed exit criteria. |

Dependency path: `A deployed custody → B genuine execution evidence`; `C authentic
custody → D protected non-fitting authority → E authentic OOF/replay`; genuine
`A–E receipts → F independent Science decision → Stage 3 live authorization`.
Safe work on C/D/E and Stage 3 contracts is independent of the present A memory
blocker and is complete for this bounded pass.

## Root-cause corrections

1. **Offline release gap:** archive verification previously stopped before safe
   extraction and could not prove the complete Amendment-2-plus-3 transfer set.
   `stage2_release_install.py` now verifies seven unique artifact roles through a
   pinned directory descriptor, rejects links/extras/tampering, constructs strict
   manifests and stages exact verified bytes only into an existing empty directory.
   It never deletes, overwrites, restores owners, installs or starts services.
2. **Collector evidence gap:** a root PID/start time and a cgroup string did not
   establish descendant custody or real resource-counter coherence. Schema v2 now
   requires a complete rooted process graph and validates cgroup and counters.
3. **Stage 3 readiness gap:** no single pure contract described the three pilot
   tasks, comparator allowlist, normalized budgets, failures and the historical
   72-fit conflict. The new metadata-only module has no network, process, model or
   protected runtime imports and refuses any live flags.
4. **Fit-authority ambiguity:** `ecdbdf3` correctly added candidate × trials ×
   folds accounting but introduced a proposal ceiling of 48 without authority in
   the R29 scientific contract. Static verification establishes
   `MAX_EXPERIMENT_FITS=24`, `MAX_FITS_PER_TRIAL=1`, and an empty
   `AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT`. The per-task proposal ceiling is now
   24 and current physical-fit authority is explicitly zero.

The corrections in commits `126ab049321b95141d0ea76119760680daadfed4`,
`5db2fb809f0bb077deecfe4f60e8b0347a9abef8`, and
`7e0783ccbc7c8bd9dafa9afd4669eb46397f6567` are not
members of the already frozen `1451210` archive. They are reviewed local
engineering input to a future release identity; the accepted archive was not
silently changed, and deploying these bytes requires a new exact release/transfer
authorization.

## Stage 3 metadata-only handoff

The prospective, unadmitted B0 registry is:

| Family | OpenML dataset/version | OpenML task / official split | Target | Metric |
|---|---|---|---|---|
| Binary | `credit-g` 31/v1 | 168757 | `class` | ROC-AUC |
| Multiclass | `covertype` 1596/v4 | 7593 | `class` | log loss |
| Regression | `california_housing` 43939/v1 | 362423 | `median_house_value` | MAE |

The comparison allowlist is VIXANA Core, VIXANA Semantic, tuned random forest,
AutoGluon, FLAML, H2O AutoML and GAMA. Fairness contracts bind task/split,
metric, seed, CPU, RAM, time and failure accounting. These are interface names,
not installed or qualified competitors. The historical campaign is now recorded
accurately as `8 candidates × 3 folds = 24` primitive fits per dataset and
`24 × 3 tasks = 72` campaign fits. Twenty-four is the maximum proposal envelope
for each separately authorized experiment; it is not an execution grant. Current
physical-fit authority is zero, so all 72 are refused. No substitute budget is
approved.

The dry-run ladder now records B0 (3 tasks), B1 (19 development/ablation tasks),
B2 (up to 50 historical AutoGluon tasks), and B3 (prospective OpenML suites 271
and 269, historical combined target 104). Every phase is
`UNADMITTED_PLANNING_ONLY` and performs no source resolution or fitting.

Live Stage 3 requires formal Stage 2 acceptance, authentic dataset admission,
pinned competitor environments, a budget at or below all V6 ceilings, authorized
signers/tokens and a separately signed execution proposal.

## Safe verification

The inspected bounded selection ran in normal and optimized Python:

- normal: **371 passed, 1 skipped, 737 subtests passed**, 26.91 s pytest / 28.34 s wall;
- optimized: **371 passed, 1 skipped, 737 subtests passed**, 24.82 s pytest / 26.87 s wall;
- optimized mode emitted the expected single Pytest warning that test-module
  `assert` statements are disabled under `-O`; all selected tests use framework
  assertions for their checks.

The selection covers broker security, durable ordering/recovery, deployment,
release archive/install, collector custody, dataset governance, R30 replay and
protocol evidence, R31 preauthorization/static boundaries, terminal evidence and
Stage 3 proposal/benchmark contracts. No consumed or protected entrypoint ran.
The single skip is exactly
`test_r29_scientific_admission.py:254: module allowlist is asserted in the isolated R29 runner`.
Antigravity's reported 267/266/767 totals had no raw command/log in the inspected
archive, so those counts were not adopted. The underlying `ecdbdf3` diff and its
candidate × trials × folds assertions were independently inspected and preserved.

## Installed development tooling

- RTK 1.0.1, source tag v1.0.1 / commit
  `4ef8730cf3a0dea11c8d64a9b90bc0616fe52100`, user binary only. Global Codex
  integration was backed up first. The small Git-status comparison measured 0%
  reduction, so no savings claim is made; raw evidence remains authoritative.
- Sema 0.9.0, commit `f4dede4bdc57b7b315c3edebcdbdbfee93d5637e`, isolated
  `uv` environment with `mcp<2` compatibility constraint. Its local sanitized
  index contains only approved tracked source/tests/docs; 89 files and 884 chunks,
  peak index RSS 1,015,444 KiB. No service remains active.
- Codex Token Saver 0.1.0, commit
  `41e0815520e294c74f9ce9f33b6aaddc71f0407e`, installed only as a user skill;
  repository and global Vixana instructions were preserved. Discovery begins in
  a new Codex session. No global defaults or external provider were enabled.

## Exact owner decisions still needed

There is no safe-engineering approval loop left in this pass. The next decisions
occur only at real authority boundaries:

1. Approve a new deterministic release/archive and transfer identity containing
   the safe-engineering and fit-authority commits. Amendment 3 cannot silently
   cover bytes absent from its frozen archive.
2. When the host independently satisfies all resource and identity gates, execute
   only the amended bounded VM provisioning and inactive installation scope. A
   failed gate means stop, not substitution or cleanup.
3. After inactive installation evidence is reviewed, authorize a frozen genuine A
   broker qualification. B/D/E protected scopes remain separately authorized.
4. Approve source rights and custody for each selected real dataset before any
   download. Later approve the fit budget and legacy-admission disposition.
5. Commission the independent Science decision only after genuine A–E evidence.
