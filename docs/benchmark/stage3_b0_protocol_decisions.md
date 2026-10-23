# Stage 3 B0 evaluation protocol decision record

Status: **draft, blocked by exact unresolved decisions** (2026-10-23). This is a source-level review packet. It is neither an independently frozen protocol nor authority to access datasets or execute benchmarks.

## Primary metadata recovered without dataset rows

The [OpenML task API](https://docs.openml.org/reference/tasks/) reports the following for the exact B0 task IDs. The SHA-256 values below identify the raw JSON metadata responses observed on 2026-10-23; they are **not dataset content hashes** or split-file hashes.

| Task | Task metadata | Dataset metadata | Procedure | OpenML evaluation measure |
|---|---|---|---|---|
| credit-g, 168757, 31/v1, `class` | [task JSON](https://www.openml.org/api/v1/json/task/168757), `85d7f40ac2abb0693d6ce7e9c17f142e0f8cacc1a20a76694b3d3623b24b360e` | [dataset JSON](https://www.openml.org/api/v1/json/data/31), `0a42592519aeb3f473eac041a5b65c9054d46cf94665c489386dbe3371348f6a` | procedure 1, crossvalidation, 1 repeat, 10 folds, stratified | predictive_accuracy |
| covertype, 7593, 1596/v4, `class` | [task JSON](https://www.openml.org/api/v1/json/task/7593), `70f36bdf86a13b97b7c488d654a3e09ec881e1c6751649e86b49cb15fc6a4775` | [dataset JSON](https://www.openml.org/api/v1/json/data/1596), `ad626c4d13a55b46cc8da522dc917a62542a30ed3572217e1e779c95219abd04` | procedure 1, crossvalidation, 1 repeat, 10 folds, stratified | no measure in response |
| california_housing, 362423, 43939/v1, `median_house_value` | [task JSON](https://www.openml.org/api/v1/json/task/362423), `cdd1a20e903a367a351fb30ad604d050dfeab291c202b87e5f87b0857dc252f1` | [dataset JSON](https://www.openml.org/api/v1/json/data/43939), `052a47b7b2af4590868110ca747ceb7e2abed197dd43e65f433a659fbf56b373` | procedure 1, crossvalidation, 1 repeat, 10 folds; stratification unspecified | mean_absolute_error |

Each task response names an OpenML split ARFF URL. Those split artifacts and their row memberships were **not fetched**. The observation establishes a declared fold count, not verified fold labels, row assignments, or artifact integrity. The dataset API lists `Public`, `Public`, and `public` respectively as license metadata; this is not a rights review or admission decision.

[AMLB v2.1.7 config](https://raw.githubusercontent.com/openml/automlbenchmark/v2.1.7/resources/config.yaml) at tag commit `73823c55d8674761aab25520a75cbeea065ca124` (config SHA-256 `7a7c6fe7ac4b5697f7919aaac830a5e4e1c65f98919f1690fd7c7e6815fb3d48`) defaults to ten folds and primary metrics AUC for binary classification, log loss for multiclass classification, and RMSE for regression. AMLB's [benchmark definition](https://openml.github.io/automlbenchmark/docs/extending/benchmark/) says OpenML task definitions provide the splits; its [reproduction guidance](https://openml.github.io/automlbenchmark/docs/using/reproducing/) says the splits are supplied by OpenML rather than generated from framework seeds. AMLB v2.1.7 is a **reference**, not an approved version for this B0 pilot.

## Exact decisions required before freeze

1. **Official split artifact:** Under separately authorized access, identify and hash each task's split artifact, verify repeat/fold labels and complete membership, then pin those digests. The metadata's ten-fold declaration alone cannot validate fold identities or row assignments.
2. **Primary metric policy:** B0 specifies ROC-AUC, log loss, and MAE. The OpenML credit-g task reports predictive accuracy, covertype supplies no evaluation measure, and AMLB v2.1.7 defaults to RMSE for regression. Decide whether B0 is an explicitly modified AMLB protocol with MAE, or change the research question through a separately approved protocol revision. No silent override is permitted.
3. **Resource and seed policy:** Set and approve actual per-fold/per-task time, memory, cores, fit limits, seed derivation, and hardware parity. Existing Stage 3 dry-run ceilings and historical three-hour AMLB runs are different contexts; neither selects the pilot budget. AMLB's default seed is `auto`.
4. **Comparator versions and configurations:** Pin framework and dependency versions, VIXANA Core/Semantic portfolio snapshots, tuned Random Forest search specification, and allowed preprocessing. The current registry names comparators but not executable builds.
5. **Failure and analysis rules:** Decide whether any failed-run imputation is appropriate for analysis while retaining Stage 3's explicit failure receipts; precommit complete-slot reporting, metric recomputation, uncertainty, paired comparison, and multiple-comparison rules.
6. **Governance:** Record owner/science review decisions and later separate dataset rights/admission and protected execution approvals. A complete draft may become `PROTOCOL_READY_FOR_INDEPENDENT_REVIEW`; it is not independently frozen or scientifically accepted until that review occurs.

The canonical no-plan protocol draft lives in `tools/release_engineering/stage3_benchmark_protocol.py`. Its SHA-256 identity is `3d880c6c946fef3151a3ebdde5a1558bb97ff0e3c3dd784643619170cd590cb0`, with status `PROTOCOL_BLOCKED_BY_EXACT_UNRESOLVED_DECISIONS` and 23 explicit unresolved entries. This digest identifies a **blocked draft**. It does not bless its unresolved fields or authorize a physical fit.
