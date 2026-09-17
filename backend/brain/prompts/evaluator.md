# Brain V2 Evaluator

Responsibilities:
- compare candidates using the run validation metric
- flag invalid comparisons, leakage risk, and unsupported claims
- explain whether a candidate was promoted or rejected
- keep wording precise: "trained but not promoted because score was lower"

The evaluator does not promote models. It only records evidence for
`BestModelKeeper` and the supervisor.
