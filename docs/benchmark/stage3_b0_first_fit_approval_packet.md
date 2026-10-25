# VIXANA V6 Stage 3 B0 — First-Fit Approval Packet

**Status:** `RECOMMENDATION_UNAPPROVED` / `BLOCKED_FIRST_FIT_AUTHORIZATION`
**Physical fit authority:** `0`
**Scientific execution:** `NOT_PERFORMED`

This packet is a concrete review surface for the owner and independent Science
reviewer. It does not grant dataset admission, protected execution authority,
or permission to run a fit. The machine-readable preflight is
[`stage3_b0_first_fit_preflight.json`](stage3_b0_first_fit_preflight.json).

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

The first step is a separately authorized engineering smoke gate, such as one
task and one fold for Core and Tuned RF. It is an engineering capability check,
not a scientific comparison against established AutoML systems. After runtime
qualification and approvals, the complete B0 pilot may use the four A
candidates across all three tasks and ten official outer folds. H2O, GAMA, and
Semantic remain explicit later candidates and are not silently deleted.

## 4. Core, loader, resource, and reproducibility policy proposals

- **Core:** raw source-ordered DataFrame as primary; one declared inner
  validation partition for selection; optional preprocessing search mode must
  be selected before B0 and cannot be chosen after outcomes.
- **Engineering smoke option:** one task, one fold, Core plus Tuned RF, 300
  seconds per fold, 4 GiB, two cores, serial isolated processes. This produces
  diagnostic capability evidence only.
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
6. A separate protected execution authorization naming the exact approved plan,
   task, comparator, fold envelope, environment, budget, and authority scope.

No synthetic fixture, local signature, or draft approval field can satisfy these
requirements.

## 7. Approval fields

| Decision | Required value | Current value |
|---|---|---|
| Owner protocol decision | Signed owner reference bound to packet digest | `PENDING` |
| Independent Science decision | Signed Science reference bound to packet digest | `PENDING` |
| Dataset rights/admission | Formal admission evidence for all three tasks | `PENDING` |
| Runtime capability | Selected-build evidence for each included comparator | `PENDING` |
| Protected execution authority | Separate authority scoped to the exact first fit | `PENDING` |
| Protocol status | `READY_FOR_INDEPENDENT_REVIEW` only after actual prerequisites | `BLOCKED_FIRST_FIT_AUTHORIZATION` |

## 8. Exact blockers to the first engineering fit

The deterministic preflight reports six blockers: metric/positive-class
approval; selected comparator runtime and objective capability; resource and
seed policy; formal rights/admission; protected execution authority; and owner
plus independent Science approvals. Physical fit authority remains zero.

## 9. Exact blockers to the full B0 pilot

The full pilot additionally requires complete runtime/build qualification for
each included comparator, approved complete-slot and failure/statistical rules,
paired prediction custody and independent scoring under the selected builds,
formal admission of every task, and a separate protected authorization for the
full predeclared slot matrix.
