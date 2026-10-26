# Stage 3 B0 engineering smoke — Option B scope delta

**Decision status:** `PROPOSED_PENDING_AUDITABLE_OWNER_DECISION`
**Fit authority:** `PHYSICAL_FIT_AUTHORITY=0`
**Execution status:** `NOT_PERFORMED`

This is a review delta, not an authorization or an edit to the current
machine-readable smoke plan. A solo owner may decide the bounded engineering
scope; that does not constitute scientific validation, dataset admission, or
Gate 6 authority. Independent Science review remains required before scientific
claims or full B0. The current plan remains Option A, Core plus Tuned RF, digest
`629137085a56c148ed3e3eb165dca6fe5d2f8893c8c433edc0efbd8760cad5d`.

## Proposed delta

| Field | Current Option A | Proposed Option B |
|---|---|---|
| Task | credit-g, OpenML task 168757 / dataset 31 | unchanged |
| Evaluation | official repeat 0 / fold 0; 900 train / 100 held out | unchanged |
| Comparator slots | VIXANA Core and Tuned RF | VIXANA Core only |
| Primary metric | ROC-AUC, maximize | unchanged |
| Class contract | source order `good,bad`; proposed positive class `bad` | unchanged |
| Root seed | pending Owner approval | pending Owner approval |
| Resource policy | proposed 2 CPU, 4096 MiB, 300 seconds; owner decision pending | remains a proposal; bind the exact registered Gate 6 policy digest |
| Retry/stopping | one attempt, no automatic retry proposed | unchanged unless explicitly reapproved |

One Core comparator/fold slot follows Core Mainline's 17 registered fit
coordinates, including internal search and locked refit. This proposal is not a
single estimator fit. The owner must explicitly accept that workload meaning;
otherwise the Core algorithm/plan must be separately revised and reviewed
before authorization.

## Effect of narrowing

Option B removes the Tuned RF slot and therefore removes its current eager
`pip` bootstrap and NumPy compatibility qualification from this first smoke.
It does not resolve Core source-candidate review, Core adapter objective-flow
qualification, exact dependency/source closure review, formal dataset rights
and admission, an auditable Owner scope decision, approved root seed or resource
policy, protected-host qualification, registered Gate 6 workload authority,
held-out prediction custody, independent scoring, or a complete terminal
receipt. No current gate becomes ready merely by selecting Option B.

The current Core candidate identity binds the source closure and separate
25-package `core_execution` lock for review. The locked no-fit observation now
verifies Mainline import, construction of four Core adapters with explicit seed
and thread limits, and the ROC-AUC scorer kernel against a synthetic sklearn
reference. It does not qualify full worker objective flow, genuine predictions,
or the protected host.
The frozen historical source pin and current Option A plan remain unchanged.

## Decisions to record

1. Independent Science: approve or reject narrowing the engineering smoke to
   one Core comparator/fold slot, including the 17-coordinate Mainline meaning.
2. Owner: approve or reject the same scope and identify the exact approved root
   seed, resource policy, stopping rule, and budget ceiling.
3. Data rights/admission authority: admit credit-g for the named use before
   any dataset-content access.
4. Gate 6 Owner/Security: qualify the protected host and register/authorize the
   exact workload only after all preceding evidence and decisions exist.

Until owner decision, admission, host qualification, and Gate 6 authorization
are recorded, do not mutate the authoritative plan, create a real
`B0CoreHandoff`, launch a worker, or claim an engineering result.
