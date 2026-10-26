# VIXANA V6 Stage 3 B0 — First-Fit Approval Packet

**Status:** `OWNER_SCOPE_APPROVED_GATES_PENDING` / `BLOCKED_FIRST_FIT_AUTHORIZATION`
**Physical fit authority:** `0`
**Scientific execution:** `NOT_PERFORMED`

This packet separates an owner-approved, one-fold **engineering smoke** from
scientific validation. The owner has decided the bounded engineering scope alone,
but that decision does not establish scientific validity, dataset rights,
protected execution authority, or permission to run a fit. Scientific B0 claims
still require independent Science review and a separately approved protocol.
The machine-readable preflight is
[`stage3_b0_first_fit_preflight.json`](stage3_b0_first_fit_preflight.json).
Its current digest is
`de617953fc2ebf06b9c34f001de4616da3dff51d5a5c8db451cb7cbe1670366a`.

The Core Mainline handoff contract has now been tightened in source and
synthetic tests. A current no-fit candidate identity binds the selected
25-package Core execution environment and its production source closure:
[`stage3_b0_core_production_candidate.json`](stage3_b0_core_production_candidate.json),
digest `7b8a746cebcd8e8daabd0cb95eaafecc26eaaa379f9ace49c5bc12e11a8da60e`.
The locked no-fit probe now instantiates the four actual Core learner adapters
and checks Mainline's ROC-AUC kernel against a direct sklearn reference using
synthetic class-ordered values. This verifies construction and score-kernel
behavior; it does not verify a model fit, genuine prediction, or full worker
objective flow. The authoritative plan now records the owner-approved Core-only
scope, documented in
[`stage3_b0_option_b_core_only_scope_delta.md`](stage3_b0_option_b_core_only_scope_delta.md)
and records the owner-approved scope. Independent Science review is required
before scientific claims or the full B0 protocol, not to label this bounded
result as an engineering smoke.

## 1. Verified evidence and source identity

The existing loader and fold evidence remains authoritative:

- Loader attestation digest: `43c147b5c1211771d3c84294ec52949e5f5a78e7c28057bc8913e4859c04a825`.
- Official content/fold correspondence digest: `58207315157aecd7a29bec4c41773180d39ec5a115cac6ab9188e437f11c0f75`.
- OpenML 0.13.1, AMLB source commit `73823c55d8674761aab25520a75cbeea065ca124`, and the pinned compatibility patch remain the observed loader boundary.
- The three official OpenML feature endpoints returned HTTP 200. The compact evidence digest is recorded in [`stage3_b0_feature_metadata.json`](stage3_b0_feature_metadata.json). The raw responses are ignored local evidence; they are not dataset-content downloads.

Feature binding verifies names, order, type, target exclusion, missing counts,
nominal domains, and the absence of ignore or row-identifier features. API
nominal-value ordering is retained as an observation; source ARFF order remains
the semantic order. The pinned AMLB accessor has no separate feature-metadata
fetch: it uses the OpenML dataset feature map, excludes declared ignore/row-ID
attributes, sorts nominal values, and identifies the target by target name.

Representation recommendation: use the source-ordered DataFrame as the primary
view, exclude the target by its pinned name and index, preserve missing values
until each predeclared comparator transformation, and permit an explicit
secondary array view only with the already observed float32 numeric conversion
and reversible target mapping. No representation change is approved here.

## 2. Metric and class decisions for review

| Task | Proposed primary metric | Direction | Class/probability contract |
|---|---|---|---|
| credit-g (OpenML task 168757, dataset 31) | ROC-AUC | Maximize | Source order `good,bad`; recommend `bad` as positive event and use probability column 1 |
| covertype (7593, 1596) | Log loss | Minimize | Seven source labels `1,2,3,4,5,6,7`; emit and score all columns in this order |
| california_housing (362423, 43939) | MAE | Minimize | Continuous prediction; retain 207 missing `total_bedrooms` values |

`bad` is recommended because it identifies the adverse credit outcome. The
recommendation is not approved. Core, AMLB adapters, prediction custody, and
independent scoring must bind the same source class order and reject a reversed,
missing, or unnormalized probability matrix. Search/optimization objective and
reported evaluation score are separate fields: objective arguments must be
metric-aligned, while every reported score is independently recomputed from
held-out custody predictions.

## 3. Comparator recommendation and staged scope

The seven candidates remain in the registry. This is a predeclared readiness
recommendation, not a post-hoc outcome selection.

| Class | Comparator | Recommendation |
|---|---|---|
| A — proceed toward capability verification | VIXANA Core | Source and no-fit adapter prepared; verify protected runtime capability and objective flow. |
| A — proceed toward capability verification | Tuned Random Forest | Scoped dependency closure and mapping prepared; verify selected runtime and stopping semantics. |
| A — proceed toward capability verification | FLAML | Scoped dependency closure and mapping prepared; verify native/runtime behavior and objective flow. |
| A — proceed toward capability verification | AutoGluon | Scoped dependency closure and mapping prepared; verify selected build, presets, and probability order. |
| B — additional evidence required | H2O AutoML | Isolated Java/native build, selected runtime, and family-level objective evidence remain unresolved. |
| B — additional evidence required | GAMA | Source-only dependency closure is blocked; isolated build and runtime evidence remain unresolved. |
| C — exclude initial primary pilot | VIXANA Semantic | Active deterministic B0 adapter is not implemented; preserve the shadow path for later controlled expansion. |

The approved first step is one Core-only engineering smoke on one official task
and fold, with the exact 17 Core fit coordinates recorded. The owner has recorded
the scope decision and selected root seed 42. This is an engineering capability check, not a
scientific comparison against established AutoML systems. The full B0 protocol
and any scientific interpretation remain subject to independent Science review. After runtime
qualification and approvals, the complete B0 pilot may use the four A
candidates across all three tasks and ten official outer folds. H2O, GAMA, and
Semantic remain explicit later candidates and are not silently deleted.

## 4. Core, loader, resource, and reproducibility policy proposals

- **Core:** raw source-ordered DataFrame as primary; one declared inner
  validation partition for selection; optional preprocessing search mode must
  be selected before B0 and cannot be chosen after outcomes.
- **Owner-approved Core engineering smoke:** credit-g task 168757 / dataset 31,
  repeat 0 / fold 0, one Core slot (17 registered fit coordinates), serial
  execution, one attempt, with proposed limits of 2 CPU, 4096 MiB, and 300
  seconds per complete slot. The scope and root seed 42 are approved; the
  proposed limits await registration as a Gate 6 resource policy. The result can
  support engineering capability diagnostics only.
- **Scientific B0 option:** three tasks × ten folds × four A candidates = 120
  slots; 1,800 seconds per fold, 16 GiB, four cores, serial slots or explicitly
  budgeted non-overlap; worst-case 240 CPU-hours before overhead. The owner and
  Science must choose and approve the ceiling.
- **Reproducibility:** common Linux x86_64 host class, isolated environment per
  comparator, immutable source/split/build/config digests, approved root seed,
  and deterministic seed derived from root seed, task, comparator, repeat, and
  fold.
- **Stopping and failures:** record framework stopping and all resource usage;
  no post-hoc extensions; one attempt by default; separately authorized retries
  are recorded; failed or timed-out slots remain failures and are never silently
  imputed; complete-slot reporting is mandatory.

These are alternatives for review. AMLB defaults are not treated as approved
research policy.

## 5. Proposed preregistered analysis

Independent ROC-AUC, log-loss, and MAE are recomputed from exact held-out
prediction custody. Every task/comparator/repeat/fold slot receives a result,
failure, timeout, invalid-output, or missing-receipt status. Comparisons are
paired on identical official outer folds; ten folds are not ten independent
datasets. Scores aggregate within task first, with fold values retained.

The owner and Science must choose uncertainty intervals, a practical-effect
threshold, a multiple-comparison rule, and a failure-sensitivity analysis.
Diagnostics from the engineering smoke gate stay separate from inferential
claims. Three tasks cannot establish broad superiority, LLM value, or general
AutoML conclusions.

## 6. Formal decisions still required

1. Science approval of metrics, the `bad` positive class recommendation, source
   class/probability order, and Core selection/preprocessing policy.
2. Owner and Science approval of the comparator set and the selected build and
   objective-flow evidence for every included comparator.
3. Dataset rights review and formal admission for the three OpenML sources.
4. Resource ceiling, hardware parity, seed, stopping, retry, and failure policy.
5. Verified runtime capability evidence, including protected worker boundary,
   custody, independent scoring, and failure receipts.
6. For the approved engineering smoke, formal dataset admission, a registered Gate 6 resource policy, protected-host
   qualification, and separate workload authorization naming the exact plan,
   task, comparator, fold, environment, budget, and scope remain required.
   Independent Science approval is required before scientific interpretation
   or the full B0 pilot.

No synthetic fixture, local signature, or draft approval field can satisfy these
requirements.

## 7. Approval fields

| Decision | Required value | Current value |
|---|---|---|
| Owner engineering-smoke scope | Owner decision bound to exact scope | `APPROVED_OPTION_B_CORE_ONLY`; root seed 42 |
| Owner scientific protocol decision | Signed owner reference bound to scientific packet digest | `PENDING` |
| Independent Science decision | Required before scientific B0 claims | `PENDING` (not required for engineering-only label) |
| Dataset rights/admission | Formal admission evidence for all three tasks | `PENDING` |
| Runtime capability | Selected-build evidence for each included comparator | `PENDING` |
| Protected execution authority | Separate authority scoped to the exact first fit | `PENDING` |
| Protocol status | `READY_FOR_INDEPENDENT_REVIEW` only after actual prerequisites | `BLOCKED_FIRST_FIT_AUTHORIZATION` |

## 8. Exact blockers to the first engineering fit

The refreshed deterministic preflight reports five engineering-smoke blockers:
Core runtime/objective-flow qualification, a registered resource policy, formal
dataset rights/admission, protected execution authority, and authenticated real
prediction/truth custody with independent scoring.
Science review is not required for the engineering-only label; it remains
required before scientific claims or the full B0 protocol. The owner has
recorded the scope and metric/class contract, while resource registration,
full runtime objective-flow qualification, admission, host qualification, and
Gate 6 workload authorization remain hard gates. Physical fit authority remains
zero.

## 9. Exact blockers to the full B0 pilot

The full pilot additionally requires complete runtime/build qualification for
each included comparator, approved complete-slot and failure/statistical rules,
paired prediction custody and independent scoring under the selected builds,
formal admission of every task, and a separate protected authorization for the
full predeclared slot matrix.

## 10. Current first-fit runtime qualification

The five historical logs remain absent from this checkout. Six fresh
import-only observations were custodied on 2026-10-26 under no-network
bubblewrap processes. Both source-built OpenML/liac-arff runner wheels were
rebuilt twice with matching recorded hashes; the pylocks and package versions
remain unchanged. The current [runner import observations](stage3_b0_runner_import_observations.json)
have digest `56408be620bb3820223e76a80c3f95d1c13a71e39264d16a315acb3332fd46a8`.

The current `V6MainlineOrchestrator` imports successfully without OpenML under
the separate, exact 25-package `core_execution` lock. This is module-startup
evidence only. The no-fit probe also constructs all four Core adapters and checks
Mainline's synthetic ROC-AUC kernel, but does not verify a real fit,
worker-to-objective delivery, or genuine prediction custody. The 44-package comparator runner is a narrower, distinct scope
and fails at missing `rfc8785`; the two scopes have not been silently merged.
The Mainline source hash differs from the frozen Core candidate pin because
committed production Gate 6 handoff and custody changes evolved after that
snapshot. Preserve the historical pin and review a new candidate identity; see
[Core source identity reconciliation](stage3_b0_core_source_identity_review.md)
and the [Core Mainline import observation](stage3_b0_core_mainline_import_observation.json).

The separate OpenML loader diagnostic still fails direct import on removed
`np.sctypes`; its scoped compatibility shim imports and restores NumPy state.
It is not injected into production Mainline. Tuned RF's pinned AMLB source
eagerly imports `pip`, which is absent from the exact 32-package closure, even
though the pinned source has no `pip_install()` callers. The proposed
fail-closed no-pip patch is review-only and has not been applied; Tuned RF
full worker objective flow remains unverified. No benchmark dataset content,
worker, fit, model-generated prediction, or benchmark score was accessed or
run.

Current records: runtime qualification digest
`6cedecf83ac0001b17f8b1de95edd4e80fa7bbc84f10c6eaa8b2dfb5c2b8f1bd`;
first-fit preflight digest
`de617953fc2ebf06b9c34f001de4616da3dff51d5a5c8db451cb7cbe1670366a`;
protected execution preflight digest
`3df990e239259945f66dae397bae2c88394461b528d7a3fe8ebb15b7f2c4ef5d`.
The first-fit smoke-plan digest remains
`30552c61ea0094dcd88cfc6b8b02bb8eb8cb9d22cb313d7a0570b12e7fa36905`.

## 11. Direct Gate 6 host probe follow-up

The owner-provided disposable mount-semantics record reports that the bind
destination was writable while the host cgroup mount was read-only, but the
transient unit exited at the delegated-controller check because
`cgroup.subtree_control` was empty. It did not reach child-cgroup or
ancestor/sibling-write checks. The raw execution log is absent, so this remains
reported host evidence, not independently revalidated qualification. Do not
retry with changed permissions or unit properties under the prior authorization;
owner/security review must resolve the delegation failure and authorize any
revised bounded probe. Details are recorded in
[`stage3_b0_direct_gate6_host_probe_approval.md`](stage3_b0_direct_gate6_host_probe_approval.md)
and the owner-provided
[`mount-semantics observation`](stage3_b0_direct_gate6_mount_semantics_evidence_20261026.md).

Historical notes state that Core imports only with a startup-only NumPy
`sctypes` shim and that Tuned RF remains blocked by its unapplied compatibility
patch and private scikit-learn API dependency. Those claims are not currently
log-custodied, and neither environment is fit-ready.

The owner-approved engineering smoke is one official credit-g fold
(`task=168757`, `dataset=31`, `repeat=0`, `fold=0`, 900 train rows, 100 held-out
rows) for Core only, covering all 17 registered Core fit coordinates. The
proposed envelope is 2 CPU, 4096 MiB, 300 seconds per complete slot, serial
execution, one attempt, no automatic retry, raw Core preprocessing, ROC-AUC,
source class order `good,bad`, and `bad` as the positive class. The owner selected
root seed 42 (derived slot seed 999734655). Dataset admission, complete
worker objective-flow qualification, protected-host qualification, registered
Gate 6 resource policy and workload authority, prediction custody, independent
scoring, and a terminal receipt remain required before any fit. This lane is
engineering-only and cannot establish scientific validity or comparative
performance.

The existing Gate 6 path is traced without constructing authority or launching
the worker. The current authoritative smoke plan now records the owner-approved Core-only
scope; its digest is `30552c61ea0094dcd88cfc6b8b02bb8eb8cb9d22cb313d7a0570b12e7fa36905`. Formal dataset
admission, a registered resource policy, real workload authorization, protected
custody, genuine held-out predictions, independent scoring, and runtime
receipts remain unresolved. Native Fedora and
SELinux qualification remains a separate deferred Stage 2 boundary.

## 12. Core first-fit execution-path completion

The Core-only bridge now binds a complete no-fit source contract and synthetic custody rehearsal.
The bridge binds the exact credit-g smoke-plan digest
`30552c61ea0094dcd88cfc6b8b02bb8eb8cb9d22cb313d7a0570b12e7fa36905`, the
Core B0 adapter, `TaskSpec` (`good,bad`, `bad` positive class), the existing
`V6MainlineOrchestrator.run_pipeline` integration point, the existing Gate 6
`RealWorkerFitRequest` contract, prediction/truth custody, independent
ROC-AUC recomputation, and terminal receipt handling. It creates no authority,
worker, token, model, prediction, or benchmark result.

The selected OpenML 0.13.1 / NumPy 2.3.5 defect is the upstream read of the
removed `np.sctypes` table at `openml/extensions/sklearn/extension.py:53`.
`tools/release_engineering/stage3_b0_core_runtime_compat.py` provides a
versioned, scoped legacy dtype table for import and read-only loader
initialization, then restores NumPy state. The sandbox log is recorded in
`artifacts/stage3_b0_runtime_qualification_20261025c/logs/core_scoped_overlay.log`.
The compatibility evidence digest is
`1cf7894fcfdfb72f1f3abc32d36ae456ab0463f65d2923abb23c97dac78a798d`.
The sandbox import result was `CORE_OPENML_SCOPED_IMPORT_OK 0.13.1 3.1.0`
and `CORE_OPENML_SCOPED_RESTORE_OK`. A second no-network sandbox check used the selected Core site and the
existing pinned credit-g source and official split without fitting: 1,000 rows,
source class order `good,bad`, 900/100 fold-zero membership, exact semantic
row hashes, and restored NumPy state. The read-only loader log SHA-256 is
`32edbcb5ec2ac09cee99b369326c815bf38bcb8f8532fc4a55a929df95b44357`.
Production loader operation and fitting remain unverified. The historical
loader log, selected runtime site, and its data-reading observations are absent
from this checkout; this milestone did not access dataset contents or treat
that historical loader record as freshly revalidated.

The deterministic synthetic rehearsal traversed plan identity, adapter,
no-fit worker interface, held-out prediction and truth custody, independent
ROC-AUC, reported-score comparison, and an incomplete development receipt.
It rejected missing seed, missing formal admission, missing Gate 6 authority,
non-ready protected host, budget mismatch, wrong class order, and terminal
success claims for failure/timeout evidence. Synthetic evidence remains
`SYNTHETIC_DEVELOPMENT_ONLY`, with physical fit authority zero.

The historical Core preflight at this stage had digest
`c2fbf3fc81f49a6be5307f0c44fc62d2886b43fa75458ad4ed07628ab1692c45`;
the current Core preflight is `stage3_b0_core_first_fit_final_preflight.json`.
It classifies synthetic contracts as `TECHNICALLY_COMPLETE_WITHIN_SCOPE`, overall status as `BLOCKED_FIRST_FIT_AUTHORIZATION`, and retains
`RUNTIME_VERIFICATION_PENDING`, `FORMAL_ADMISSION_PENDING`,
`SCIENCE_APPROVAL_PENDING`, `OWNER_APPROVAL_PENDING`,
`PROTECTED_HOST_QUALIFICATION_PENDING`, and
`PHYSICAL_FIT_AUTHORITY_ZERO`.

Historical source review found a production handoff that was subsequently repaired in commit `1a4c258`. At that time Mainline
currently inserts `WorkloadAuthorization` and `ExecutionCommitment` into Gate 6
private maps, uses a default 4-thread / 8-GiB / 600-second policy and a
4-thread worker request, uses fixed seed `20260922`, and returns
`outer_prediction_block=None`. Those behaviors cannot prove the proposed
2-core / 4096-MiB / 300-second ceiling, approved-root-seed lineage, registered
protected authority, or authenticated held-out prediction export. The bridge
therefore returns a source-level reference only, never a fit-ready dispatch.
The historical Priority A host attempt also failed before a broker request:
`systemd` in `init_t` was denied `{ create }` on the local broker Unix socket
at `/run/vixana-stage2/local-broker.sock`. A corrected protected host and
separately authorized qualification are required before this Core attempt.
