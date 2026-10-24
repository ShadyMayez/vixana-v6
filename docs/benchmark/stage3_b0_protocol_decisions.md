# Stage 3 B0 evaluation protocol decision record

Status: **draft, blocked by exact unresolved decisions** (2026-10-24). This is a source-level review packet. It is neither an independently frozen protocol nor authority to access datasets or execute benchmarks.

## Primary metadata recovered without dataset rows

The [OpenML task API](https://docs.openml.org/reference/tasks/) reports the following for the exact B0 task IDs. The SHA-256 values below identify the raw JSON metadata responses observed on 2026-10-23; they are **not dataset content hashes** or split-file hashes.

| Task | Task metadata | Dataset metadata | Procedure | OpenML evaluation measure |
|---|---|---|---|---|
| credit-g, 168757, 31/v1, `class` | [task JSON](https://www.openml.org/api/v1/json/task/168757), `85d7f40ac2abb0693d6ce7e9c17f142e0f8cacc1a20a76694b3d3623b24b360e` | [dataset JSON](https://www.openml.org/api/v1/json/data/31), `0a42592519aeb3f473eac041a5b65c9054d46cf94665c489386dbe3371348f6a` | procedure 1, crossvalidation, 1 repeat, 10 folds, stratified | predictive_accuracy |
| covertype, 7593, 1596/v4, `class` | [task JSON](https://www.openml.org/api/v1/json/task/7593), `70f36bdf86a13b97b7c488d654a3e09ec881e1c6751649e86b49cb15fc6a4775` | [dataset JSON](https://www.openml.org/api/v1/json/data/1596), `ad626c4d13a55b46cc8da522dc917a62542a30ed3572217e1e779c95219abd04` | procedure 1, crossvalidation, 1 repeat, 10 folds, stratified | no measure in response |
| california_housing, 362423, 43939/v1, `median_house_value` | [task JSON](https://www.openml.org/api/v1/json/task/362423), `cdd1a20e903a367a351fb30ad604d050dfeab291c202b87e5f87b0857dc252f1` | [dataset JSON](https://www.openml.org/api/v1/json/data/43939), `052a47b7b2af4590868110ca747ceb7e2abed197dd43e65f433a659fbf56b373` | procedure 1, crossvalidation, 1 repeat, 10 folds; stratification unspecified | mean_absolute_error |

The raw task JSON responses were fetched again on 2026-10-24 and matched these exact SHA-256 values. The task responses name the split ARFF URLs. The dataset API lists `Public`, `Public`, and `public` respectively as license metadata; this is not a rights review or admission decision.

## Authorized official split artifact verification

Under `AUTHORIZE_STAGE3_B0_OFFICIAL_OPENML_SPLIT_READONLY_PINNING_1`, only the three task split ARFF files were retrieved. Each source URL came from the current task JSON and returned HTTP 301 to the same task path on `www.openml.org`, then HTTP 200. California Housing's task JSON contains `openml.org//api_splits`; that exact URL was requested and the redirect normalized the doubled slash. The complete source URLs, redirect chains, byte lengths, membership digests, and immutable evidence records are in [the pin manifest](stage3_b0_official_split_pins.json).

| Task | Split ARFF SHA-256 | Bytes | Split row indices | TRAIN/TEST memberships |
|---|---|---:|---:|---:|
| [168757](https://www.openml.org/api_splits/get/168757/Task_168757_splits.arff) | `71a9403433b9461501ecddd9388889c519d423fbaf33a4f5832484ed8dece7b5` | 138,037 | 0–999 (1,000) | 10,000 |
| [7593](https://www.openml.org/api_splits/get/7593/Task_7593_splits.arff) | `3658598c9b144e6c237a4734c7ffb53dcc3642105f8ea86a0c670614f09c2088` | 97,080,066 | 0–581,011 (581,012) | 5,810,120 |
| [362423](https://www.openml.org/api_splits/get/362423/Task_362423_splits.arff) | `9f9c96fc2e1c16e4431bd7660aafbf011a791af6caaedead5e7d84f842f048f2` | 3,170,807 | 0–20,639 (20,640) | 206,400 |

All three ARFF schemas are `type,rowid,repeat,fold`; none declares `sample`. The observed repeat is `0` and observed folds are `0–9` in every task. For each task and fold, TRAIN and TEST are nonempty, disjoint, and cover the observed row index population. Each row appears in TEST exactly once across the ten folds and in TRAIN for the remaining nine. Duplicate or conflicting memberships were rejected by the verifier. These row counts are **derived from split files only**; no dataset file was retrieved, so dataset row-count and content correspondence remain unverified. Task JSON binds dataset IDs and targets; the listed dataset versions still rely on the previously pinned dataset metadata, not on split ARFF contents. No split bytes are checked into Git; the manifest pins their SHA-256 and per-fold canonical membership digests. Source bytes are verified and split membership is structurally verified. Dataset admission, scientific execution, and independent protocol approval remain absent.

[AMLB v2.1.7 config](https://raw.githubusercontent.com/openml/automlbenchmark/v2.1.7/resources/config.yaml) at tag commit `73823c55d8674761aab25520a75cbeea065ca124` (config SHA-256 `7a7c6fe7ac4b5697f7919aaac830a5e4e1c65f98919f1690fd7c7e6815fb3d48`) defaults to ten folds and primary metrics AUC for binary classification, log loss for multiclass classification, and RMSE for regression. AMLB's [benchmark definition](https://openml.github.io/automlbenchmark/docs/extending/benchmark/) says OpenML task definitions provide the splits; its [reproduction guidance](https://openml.github.io/automlbenchmark/docs/using/reproducing/) says the splits are supplied by OpenML rather than generated from framework seeds. AMLB v2.1.7 is a **reference**, not an approved version for this B0 pilot.

## Exact decisions required before freeze

1. **Official split artifact — factual source work resolved:** The three hashes, observed identities, and per-fold membership digests are pinned above. Dataset-content correspondence and later admission are separate open gates.
2. **Primary metric policy:** B0 specifies ROC-AUC, log loss, and MAE. The OpenML credit-g task reports predictive accuracy, covertype supplies no evaluation measure, and task 362423 reports `mean_absolute_error`. AMLB v2.1.7 defaults to RMSE for regression. The precise scientific decision is whether all comparators, including AMLB runners, must optimize and report MAE for California Housing, with the AMLB objective override and its configuration pinned and verified; if that cannot be established, the owner must approve a protocol revision before execution. The credit-g objective/reporting mismatch and covertype evaluation measure also need explicit policy. No benchmark metric or comparator configuration has been silently changed.
3. **Resource and seed policy:** Set and approve actual per-fold/per-task time, memory, cores, fit limits, seed derivation, and hardware parity. Existing Stage 3 dry-run ceilings and historical three-hour AMLB runs are different contexts; neither selects the pilot budget. AMLB's default seed is `auto`.
4. **Comparator versions and configurations:** Pin framework and dependency versions, VIXANA Core/Semantic portfolio snapshots, tuned Random Forest search specification, and allowed preprocessing. The current registry names comparators but not executable builds.
5. **Failure and analysis rules:** Decide whether any failed-run imputation is appropriate for analysis while retaining Stage 3's explicit failure receipts; precommit complete-slot reporting, metric recomputation, uncertainty, paired comparison, and multiple-comparison rules.
6. **Governance:** Record owner/science review decisions and later separate dataset rights/admission and protected execution approvals. A complete draft may become `PROTOCOL_READY_FOR_INDEPENDENT_REVIEW`; it is not independently frozen or scientifically accepted until that review occurs.

The canonical no-plan protocol draft lives in `tools/release_engineering/stage3_benchmark_protocol.py`. The prior blocked draft digest was `3d880c6c946fef3151a3ebdde5a1558bb97ff0e3c3dd784643619170cd590cb0` with 23 unresolved entries. The new version 2 draft pins the official split evidence; its digest is `ff7c9a20e6d318fa2ebf1115f7c9c68abeaa7861a9c6e3439ec905ccbcfdc6e2` and it has 20 remaining entries. Only the three `official_split:*` entries were removed. The protocol remains `PROTOCOL_BLOCKED_BY_EXACT_UNRESOLVED_DECISIONS`; this does not authorize a physical fit.
