# VIXANA V6 Stage 3 B0 — First-Fit Decision Sheet

**State:** engineering-smoke scope approved; authorization gates remain blocked; `PHYSICAL_FIT_AUTHORITY = 0`.

## Proposed scientific decisions

- credit-g: ROC-AUC, maximize; source class order `good,bad`; proposed positive
  class `bad` and probability column 1.
- covertype: log loss, minimize; preserve all seven source-ordered columns.
- California Housing: MAE, minimize.
- Core starts with raw source-ordered features and its declared single-inner-
  validation selector. Any alternative preprocessing mode must be selected
  before B0.
- Semantic is excluded from the initial primary B0.
- Proposed engineering smoke: Core only, one credit-g fold, covering the 17
  registered Core fit coordinates. The owner approved this bounded
  engineering scope without making a scientific claim; the full B0 pilot and
  scientific interpretation still require independent Science review.

The metric, class, selection, and comparator recommendations for scientific B0
remain unapproved. The owner approved this narrower engineering-smoke scope;
the root seed remains unset, and this decision does not approve scientific
claims or the full B0 protocol.

## Required external decisions

1. Independent Science metric, eligibility, class-probability, Core-selection,
   and exclusion review.
2. Owner root-seed selection before authorization. The Core-only scope is
   approved; proposed resource limits are 2 CPU, 4096 MiB, and 300 seconds per
   complete slot, one attempt, pending registered Gate 6 policy.
3. Formal rights/admission authority for credit-g before any content access.
4. Registered Gate 6 resource policy and protected execution authority for the
   named task, comparator, fold, and budget.
5. Reconcile the current Core source with the frozen candidate identity;
   complete a pinned production import closure; review Tuned RF bootstrap
   changes separately and keep runtime package installation disabled.

## Exact engineering-smoke request

The owner approved this engineering-only scope. This decision does not admit
the dataset or authorize Gate 6 execution:

- task 168757 / dataset 31 (`credit-g`), official repeat 0 / fold 0;
- VIXANA Core only, one isolated slot; the slot comprises 17 registered Core
  fit coordinates;
- 2 CPU cores, 4096 MiB, 300 seconds per comparator/fold;
- one attempt, no automatic retry;
- approved root seed recorded before launch;
- Core raw preprocessing and single-inner-validation selection;
- ROC-AUC with `bad` positive and source probability order `good,bad`;
- independent held-out prediction custody, scorer recomputation, and terminal
  success/failure receipt required for every slot.

The exact machine-readable plan is
[`stage3_b0_credit_g_engineering_smoke.json`](stage3_b0_credit_g_engineering_smoke.json),
digest `0fa9ad3daa05b57ec25c6b09bbad3b7edef70fc8f727165148ed7c8c1bd419ab`.
Approval of this smoke is not approval of the three-task scientific B0 pilot.

## One next step

After the owner records the seed, data admission is complete,
the protected host is qualified, and Gate 6 registers matching resource and
authority records, perform **one protected credit-g fold-0 Core smoke attempt** through the existing custody → worker → adapter → held-out prediction
→ independent scorer → receipt path; stop and report the first terminal result.

## Core execution bridge status

- Bridge: `SOURCE_LEVEL_CONTRACT_BOUND_PRODUCTION_HANDOFF_PENDING`.
- Synthetic path: complete through custody, independent ROC-AUC, and an
  incomplete development receipt; `physical_fit_authority=0`.
- Production path: `V6MainlineOrchestrator.run_pipeline` requires a registered
  Gate 6 handoff and routes planned fits through
  `ScriptedSubprocessCoordinator` and the protected worker boundary. Current
  tests exercise durable test-only registrations with a synthetic no-fit
  coordinator; they are not evidence of a real fit.
- Runtime evidence: the five historical logs from 20261025c/20261025d remain
  absent. Fresh replacements were generated on 2026-10-26 in
  `artifacts/stage3_b0_runtime_qualification_20261026/logs/`; report digest
  is recorded in `stage3_b0_runner_import_observations.json`. Six import probes
  ran with a no-network bubblewrap namespace against CPython
  3.11.15. The 44-package Core and 32-package Tuned RF runner closures match
  their pinned package versions; OpenML 0.13.1 and liac-arff 2.5.0 were rebuilt
  twice from their pinned source archives and both wheel hashes matched the
  source-build record. The pinned pylocks and manifests were not changed.
- Fresh outcomes: Mainline imports successfully in a no-network bubblewrap
  process under the existing 25-package `core_execution` lock, with no OpenML
  import, data access, fit, prediction, or worker. The separate 44-package
  comparator runner remains too narrow for Mainline: its import probe stops
  at missing `rfc8785`. Bind the correct full scope into a newly reviewed Core
  source candidate before runtime claims or execution. The OpenML loader
  diagnostic separately fails direct import at removed `np.sctypes`; its
  scoped compatibility importer succeeds and restores NumPy state. See
  [`stage3_b0_core_mainline_import_observation.json`](stage3_b0_core_mainline_import_observation.json).
  Tuned RF direct import also fails at `np.sctypes`. Its `sctypes` and
  `sctypes` plus `np.NaN` probes both stop earlier than the historical claims:
  AMLB import requires `pip`, which is absent from the pinned 32-package
  runner closure. The tested Tuned RF adapter itself was restored byte-for-byte
  from AMLB commit `73823c55d8674761aab25520a75cbeea065ca124` and matches its
  manifest hash. AMLB's pinned `amlb/utils/modules.py` eagerly imports pip
  although `pip_install()` has no callers in the pinned source tree. The
  exact fail-closed proposal is
  [`stage3_b0_tuned_rf_no_pip_bootstrap.patch`](stage3_b0_tuned_rf_no_pip_bootstrap.patch),
  SHA-256 `88ae2f0e032886553813eea9d23ff99c23fcb83bf3d93eec1845d07429383b37`;
  it is not applied to the source snapshot and does not qualify Tuned RF.
  Under the locked 25-package Core execution scope, all four actual Core
  adapter constructors initialize with explicit seed/thread inputs and no fit;
  the Mainline ROC-AUC kernel matches a direct sklearn reference on a synthetic
  `good,bad` fixture. Full worker-to-objective flow, benchmark data access,
  benchmark prediction, worker launch, and fit remain unverified.
- Source identity: frozen candidate snapshot commit
  `88614807c1b4deda62b6d312170715924f0bbc6f` contains the pinned source hash
  exactly. The current Core adapter hash is
  `ae64f990d7df57802ed48eb32df6f5813b28f08c71a3b9b85c6f501bd771d1ef`, while
  its candidate manifest pins `3db6b6911060655b20fb222ed70c4bc672eb7a904b14f81cdcc464041370455d`.
  The drift follows committed production Gate 6 handoff and protected-worker
  changes; it is intentional evolution, not accidental corruption. Keep the
  historical candidate pin unchanged. The new no-fit source identity is
  [`stage3_b0_core_production_candidate.json`](stage3_b0_core_production_candidate.json);
  it is review-required and does not establish runtime qualification.
- Remaining decisions: formal dataset admission, approved root seed, Science,
  owner, protected host qualification, and Gate 6 authorization. The proposed
  owner-approved authoritative smoke plan contains Core only. Tuned RF remains
  a candidate for later protocols, not this smoke.
- Host boundary follow-up: the owner-provided disposable probe record reports
  a writable bind destination with a read-only host cgroup mount, but fails
  closed because `cpu` was absent from `cgroup.subtree_control`. Child-cgroup
  controls and ancestor/sibling write rejection were not reached; raw host logs
  are not in custody. Owner/security must resolve delegation and authorize any
  revised probe before protected execution can be qualified.
- Gate 6 software update: the protected boundary now enables only available,
  missing `cpu`, `memory`, and `pids` controllers in the exact protected
  delegated parent and requires readback. Unprotected construction performs
  no parent write. Temporary-file regression tests pass; this does not emulate
  kernel cgroup behavior or qualify the host. Owner/security review packet:
  [`stage3_b0_gate6_delegated_controller_review.md`](stage3_b0_gate6_delegated_controller_review.md).

## First-fit route decision

- **Owner-approved Option B — Core only:** the machine-readable plan now binds
  this one-fold engineering scope and excludes Tuned RF from this smoke. It
  retains Core source identity review, full objective-flow qualification,
  dataset admission, protected-host qualification, Gate 6 registration,
  held-out custody, and scoring blockers. The seed remains unset.
- Tuned RF remains a candidate for a later protocol. This scope decision does
  not approve scientific B0 or make a comparative-performance claim.

## Option B scope delta — owner-approved engineering-only scope

The exact review delta is recorded in
[`stage3_b0_option_b_core_only_scope_delta.md`](stage3_b0_option_b_core_only_scope_delta.md).
The owner approved removing the Tuned RF comparator slot for this engineering
smoke while retaining
credit-g task 168757 / dataset 31, official repeat 0 / fold 0, ROC-AUC
maximize, source class order `good,bad`, and proposed positive class `bad`.
The machine-readable plan records the owner decision at the current digest.

For clarity, one Core comparator/fold slot runs the registered Core Mainline
plan of 17 planned fit coordinates (search and locked refit); it is not one
single estimator fit. The owner accepted this meaning and scope for engineering
diagnostics only. The root seed
and concrete resource-policy digest remain pending and are never supplied by
fallback defaults.
## Current runtime records

- Runtime qualification: `stage3_b0_runtime_qualification.json`, digest
  `6cedecf83ac0001b17f8b1de95edd4e80fa7bbc84f10c6eaa8b2dfb5c2b8f1bd`.
- First-fit preflight: `stage3_b0_first_fit_preflight.json`, digest
  `12b86d3f78cb7e273abbc77c68be06600d5d4d557657eca218dc0ba637702017`.
- Protected execution preflight: `stage3_b0_protected_execution_preflight.json`,
  digest `1803bf41b6249f44fce1211151a0eb30d6e5d106116005e544af0334823addc6`.
- The earlier bridge preflight is preserved at digest
  `482746b122642429ebb5006c47eb5faac0bbfc21d2db4b2c9adb79ac690bf25f` as
  historical evidence. Its embedded protected-resource source hash predates
  the controller fix; it is not the active current preflight.

The current Core production candidate identity is recorded at
`stage3_b0_core_production_candidate.json` with digest
`7b8a746cebcd8e8daabd0cb95eaafecc26eaaa379f9ace49c5bc12e11a8da60e`.
It binds the 25-package Core execution scope and 40-file source closure. Its
status remains identity-bound and review-required. The locked no-fit probe
verifies adapter construction and the synthetic scorer kernel, but it does not
qualify full worker/objective flow or a protected host. The source-level Gate 6 bridge exists, but the proposed resource policy, root
seed, protected host boundary, rights/admission, Science and owner approvals,
and genuine registered workload authorization are still unresolved. The local
broker socket's historical SELinux creation denial remains unresolved.
