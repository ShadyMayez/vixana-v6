# PRE11 fit choke-point map

Forensic trace completed before PRE11 implementation. Q1-R9 remains a failed,
immutable historical attempt; its fit accounting is not amended.

| Path | Classification | Real backend fit boundary |
|---|---|---|
| `gate6_worker.py` → `gate6_real_worker_child.py` → one of four `learner_adapters.py` adapters | GATE6_MANAGED | LogisticRegression, Ridge, HistGradientBoosting, ExtraTrees, or CatBoost estimator `.fit()`; parent Gate6 ledger records launch, STARTED, and terminal FINISHED |
| `tests/v6/test_s24c_pre1_reconstruction.py` direct subprocess | INTENTIONAL_TEST_ONLY_DIRECT_CHILD | Real logistic regression through the worker child |
| `tests/v6/test_s24c_pre1_outer_isolation.py` direct outer subprocess | INTENTIONAL_TEST_ONLY_DIRECT_CHILD | Real logistic regression through the worker child, with synthetic frozen outer capability |
| `tests/v6/qualify_large_data.py` direct subprocess | INTENTIONAL_TEST_ONLY_DIRECT_CHILD | Real learner through the worker child when the manual development tool is run |
| `tests/v6/test_gate6_s20c_operational.py` regression adapter call | DIRECT_ADAPTER_TEST | Real CatBoost regressor `.fit()` in the test process |
| `tests/v6/test_gate6_worker.py` adapter unit calls | FAKE_OR_SCRIPTED_NO_REAL_FIT | Estimator classes are mocked; no real backend is constructed or fitted |
| `tests/v6/test_gate6_worker.py` in-process worker calls | FAKE_OR_SCRIPTED_NO_REAL_FIT | Explicit fake adapter resolver; its `.fit()` returns a fake object without a backend |
| `backend/automl/v6/coordinator.py` → `scripted.py` | FAKE_OR_SCRIPTED_NO_REAL_FIT | Scripted prediction receipt only; no estimator is constructed |
| `backend/automl/v6/tier_c_campaign.py` and `v6_mainline.py` | GATE6_MANAGED | Resolve adapter configuration in parent, then launch real fits through `gate6_worker.py` |

The four adapter classes contain five concrete estimator `.fit()` statements
because logistic regression has binary and regression branches. They are the
common real-backend choke points. The worker child has a separate common
`adapter.fit(bundle=...)` boundary for child-level provenance. No UNKNOWN
path remains in the current `backend/automl/v6/` and `tests/v6/` surface.

The Q1-R9 minimum count of 73 omitted at least the direct CatBoost adapter
test because its census was based on Gate6 ledgers and model-result paths.
PRE11 must count that test prospectively without rewriting Q1-R9.
