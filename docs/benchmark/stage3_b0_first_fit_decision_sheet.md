# VIXANA V6 Stage 3 B0 — First-Fit Decision Sheet

**State:** proposed and blocked; `PHYSICAL_FIT_AUTHORITY = 0`.

## Proposed scientific decisions

- credit-g: ROC-AUC, maximize; source class order `good,bad`; proposed positive
  class `bad` and probability column 1.
- covertype: log loss, minimize; preserve all seven source-ordered columns.
- California Housing: MAE, minimize.
- Core starts with raw source-ordered features and its declared single-inner-
  validation selector. Any alternative preprocessing mode must be selected
  before B0.
- Semantic is excluded from the initial primary B0.
- Core and Tuned RF receive the first engineering smoke; the full Core/Tuned
  RF/FLAML/AutoGluon B0 pilot follows separate qualification.

These are recommendations for independent Science review, not approvals.

## Required external decisions

1. Independent Science metric, eligibility, class-probability, Core-selection,
   and exclusion review.
2. Owner approval of the exact credit-g fold-0 smoke packet and the root seed.
3. Formal rights/admission authority for credit-g before any content access.
4. Registered Gate 6 resource policy and protected execution authority for the
   named task, comparator, fold, and budget.
5. Tuned RF bootstrap and compatibility decision after the fresh import probes
   stop because the pinned runner closure does not contain `pip`; no unreviewed
   dependency or compatibility change.

## Exact engineering-smoke request

Approve only this proposed envelope, after the decisions above are recorded:

- task 168757 / dataset 31 (`credit-g`), official repeat 0 / fold 0;
- VIXANA Core and Tuned RF, one isolated comparator process at a time;
- 2 CPU cores, 4096 MiB, 300 seconds per comparator/fold;
- one attempt, no automatic retry;
- approved root seed recorded before launch;
- Core raw preprocessing and single-inner-validation selection;
- ROC-AUC with `bad` positive and source probability order `good,bad`;
- independent held-out prediction custody, scorer recomputation, and terminal
  success/failure receipt required for every slot.

The exact machine-readable plan is
[`stage3_b0_credit_g_engineering_smoke.json`](stage3_b0_credit_g_engineering_smoke.json),
digest `629137085a56c148ed3e3eb165dca6fe5d2f8893c8c433edc0efbd8760cad5d`.
Approval of this smoke is not approval of the three-task scientific B0 pilot.

## One next step

After owner and Science sign the exact packet and Gate 6 registers the matching
resource/authority records, perform **one protected credit-g fold-0 Core smoke
attempt** through the existing custody → worker → adapter → held-out prediction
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
  `83ce13cc6ebbc0eafd28470cc53550417b044c082d2130ff5d4f36b0a66f7699`.
  All five imports ran with a no-network bubblewrap namespace against CPython
  3.11.15. The 44-package Core and 32-package Tuned RF runner closures match
  their pinned package versions; OpenML 0.13.1 and liac-arff 2.5.0 were rebuilt
  twice from their pinned source archives and both wheel hashes matched the
  source-build record. The pinned pylocks and manifests were not changed.
- Fresh outcomes: Core direct OpenML import fails at removed `np.sctypes`; the
  existing scoped Core shim imports OpenML 0.13.1 and restores NumPy state.
  Tuned RF direct import also fails at `np.sctypes`. Its `sctypes` and
  `sctypes` plus `np.NaN` probes both stop earlier than the historical claims:
  AMLB import requires `pip`, which is absent from the pinned 32-package
  runner closure. The tested Tuned RF adapter itself was restored byte-for-byte
  from AMLB commit `73823c55d8674761aab25520a75cbeea065ca124` and matches its
  manifest hash. No objective flow, adapter initialization, data access,
  prediction, worker, or fit was attempted.
- Source identity: the current Core adapter hash is
  `6212c05f4a37895c09eb07fb9ce00b0947e76c605733b47952acc0d50abd54ca`, while
  its candidate manifest pins `3db6b6911060655b20fb222ed70c4bc672eb7a904b14f81cdcc464041370455d`.
  That Core candidate must be reconciled and requalified before runtime claims
  apply to the current source.
- Remaining decisions: formal dataset admission, approved root seed, Science,
  owner, protected host qualification, and Gate 6 authorization. The proposed
  smoke still includes both comparators; owner and Science must decide whether
  that scope remains appropriate given the missing Tuned RF `pip` bootstrap
  dependency. Do not silently remove Tuned RF from the plan.
- Host boundary follow-up: the owner-provided disposable probe record reports
  a writable bind destination with a read-only host cgroup mount, but fails
  closed because `cpu` was absent from `cgroup.subtree_control`. Child-cgroup
  controls and ancestor/sibling write rejection were not reached; raw host logs
  are not in custody. Owner/security must resolve delegation and authorize any
  revised probe before protected execution can be qualified.
- Final preflight: `stage3_b0_core_first_fit_final_preflight.json`, digest
  `c2fbf3fc81f49a6be5307f0c44fc62d2886b43fa75458ad4ed07628ab1692c45`.

## Current runtime records

- Runtime qualification: `stage3_b0_runtime_qualification.json`, digest
  `a773d8dd3d685dce2e2413d58c2f7f147f96064afcd3a01a5462755678e13d3d`.
- First-fit preflight: `stage3_b0_first_fit_preflight.json`, digest
  `3a90dfec47a0aa88f43b93c3f1fb9b78576205091b1be86787f3ed7351a6b56f`.
- Protected execution preflight: `stage3_b0_protected_execution_preflight.json`,
  digest `26287cbc2a060a7db66717a97b78f7c3a4ba86bddd32eddea4d16b7c98128139`.

The source-level Gate 6 bridge exists, but the proposed resource policy, root
seed, protected host boundary, rights/admission, Science and owner approvals,
and genuine registered workload authorization are still unresolved. The local
broker socket's historical SELinux creation denial remains unresolved.
