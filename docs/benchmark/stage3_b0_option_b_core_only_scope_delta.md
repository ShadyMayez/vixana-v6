# Stage 3 B0 engineering smoke — Option B scope delta

**Decision status:** `OWNER_APPROVED_SCOPE_PENDING_SEED_AND_GATES`
**Fit authority:** `PHYSICAL_FIT_AUTHORITY=0`
**Execution status:** `NOT_PERFORMED`

The owner approved this bounded Core-only engineering scope. The machine-readable
smoke plan now records that decision and its digest `0fa9ad3daa05b57ec25c6b09bbad3b7edef70fc8f727165148ed7c8c1bd419ab`. This decision does
not constitute scientific validation, dataset admission, or Gate 6 authority.
Independent Science review remains required before scientific claims or full B0.

## Approved scope

| Field | Approved engineering-smoke value |
|---|---|---|
| Task | credit-g, OpenML task 168757 / dataset 31 |
| Evaluation | official repeat 0 / fold 0; 900 train / 100 held out |
| Comparator | VIXANA Core only |
| Metric and class | ROC-AUC maximize; source order `good,bad`; positive class `bad`, probability column 1 |
| Input | raw source-ordered DataFrame; declared single-inner-validation selection |
| Root seed | unselected; owner must record before authorization |
| Resource ceiling | proposed 2 CPU, 4096 MiB, 300 seconds per slot; exact registered Gate 6 policy pending |
| Retry/stopping | one attempt; no automatic retries or post-hoc budget extensions |

One Core comparator/fold slot follows Core Mainline's 17 registered fit
coordinates, including internal search and locked refit. This approved scope
is not a single estimator fit; it covers the full registered Mainline slot.

## Effect of narrowing

Option B removes the Tuned RF slot and therefore removes its current eager
`pip` bootstrap and NumPy compatibility qualification from this first smoke.
It does not resolve Core source-candidate review, Core adapter objective-flow
qualification, exact dependency/source closure review, formal dataset rights
and admission, approved root seed and registered resource
policy, protected-host qualification, registered Gate 6 workload authority,
held-out prediction custody, independent scoring, or a complete terminal
receipt. The owner-scope gate is recorded as approved; all technical, dataset,
seed, host, and Gate 6 gates remain blocked.

The current Core candidate identity binds the source closure and separate
25-package `core_execution` lock for review. The locked no-fit observation now
verifies Mainline import, construction of four Core adapters with explicit seed
and thread limits, and the ROC-AUC scorer kernel against a synthetic sklearn
reference. It does not qualify full worker objective flow, genuine predictions,
or the protected host.
The frozen historical source pin remains unchanged. The authoritative smoke
plan is now the owner-approved Core-only scope.

## Remaining decisions

1. Owner: select and record the exact root seed before authorization. The
   proposed resource limits still need a registered Gate 6 policy digest.
2. Data rights/admission authority: formally admit credit-g and record the
   applicable attribution/use terms before any new dataset-content access.
3. Engineering/Gate 6 Owner/Security: complete objective-flow verification,
   resolve the delegated-controller failure, authorize and run the exact bounded
   no-fit host qualification, and register/authorize the exact workload only
   after admission and seed/resource records exist.
4. Independent Science: review before scientific interpretation or the full B0
   pilot; no Science signature is required merely to label this result
   engineering-only.

Scope decision is recorded, but until seed, admission, host qualification, and
Gate 6 authorization are complete, do not create a real `B0CoreHandoff`, launch
a worker, or claim an engineering result.
