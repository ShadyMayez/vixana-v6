# R30 — historical metric regressions against accepted R29

`test_r30_metric_regressions.py` recovers 17 numerical assertions from REC-2347
and adds a fresh-process import guard. It exercises the existing accepted R29
metric contract on synthetic arrays: constant predictions, scale-invariant R²,
constant targets, probability validation, undefined one-class AUC refusal,
unknown versions, metric direction, seven-metric primary/reference parity and
AUC tie permutation invariance. No engine source is changed. Both scorers are
called for positive numerical cases, rather than reimplementing their math.

Historical assertions called coordinator adapters. This port calls the pure
metric APIs and shared registry directly. It does not qualify coordinator
exception translation or legacy metric replay. REC-2347 therefore remains
**partially recovered/unresolved**, with the missing replay/adapter boundary
explicitly recorded. No AST-extracted controller code is executed.

The fresh subprocess blocks every V6 import except package initialization,
authorization data contracts, canonical, contracts, lineage, metric_registry,
policies and metric_contract. It checks the exact eight-module inventory. These
imports generate no fit, grant, token, dataset or ledger activity. NumPy and
RFC 8785 are supplied dependencies. This is an extension of scoped inert test
coverage, not a runtime import gate for coordinator/controller modules.

REC-2100 and REC-2101 are behavior-backed supersessions by accepted R29
`metric_contract.py` and `metric_registry.py` at `f624a5a8...`. Full source diffs
and AST comparison show identical MetricInput, require_version, label conversion,
finite-score check and both arithmetic implementations. Constants/directions
and the metric-version tie-policy mapping moved to the shared registry; public
imported names remain available. Input admission delegates the same task/metric
sets to stronger shared validation. The lineage JSON binds both original
hashes and current source hash. Existing R29 admission tests plus these recovered
numerical cases exercise the preserved behavior. No historical module replaces
R29, and supersession is not inferred from filenames or hash inequality.

Early V6 REC-1091 and pre-R12 REC-2346 were compared directly: both intentionally
reproduce A01–A03 legacy defects and execute extracted SearchBudget/controller
ranking code. REC-1091 additionally checks a coordinator ascending-sort source
fragment omitted in REC-2346; they are not wholesale duplicates. Their numerical
findings motivate the corrected current assertions, but their budget, ranking
and defective-legacy replay semantics remain unresolved pending an authorized
controller boundary. REC-2349 likewise imports controller/coordinator and trial
authority; REC-2350 includes controller initialization/evaluation and adapter
cache behavior. These source-level reviews did not run those files.

The historical scientific-closure PLAN, correction report and authorization map
submit corrected metrics for review and keep real training, ingestion and
benchmark execution blocked. Old proposed tie policy is not substituted for
accepted R29 truth. Current owner authority covers these inert tests; separate
Science source-change decisions remain required for semantic changes.
