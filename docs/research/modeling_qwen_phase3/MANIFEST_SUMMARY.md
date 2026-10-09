# Manifest verification and actual acquisition counts

Research-only shortlist; no corpus construction or local model evaluation.

| Source | Actual shortlisted records | Training-ready |
|---|---:|---:|
| OpenML Runs | 27 | 0 |
| TabArena-2025-06-12 S3 result artifacts | 153 | 0 |
| FLAML default configuration evaluation table | 36 | 0 |
| auto-sklearn bundled meta-learning | 47 | 0 |
| RTDL Revisiting Models CatBoost artifacts | 15 | 0 |
| **Total** | **278** | **0** |

These are unique source-record IDs, not independent dataset counts. Cross-source aliases are not yet resolved; dataset-family grouping is a required admission step. All records have real measured upstream evidence, but configuration/protocol/licensing gaps remain. TabArena scores belong to wrapped bagged systems and do not establish exact standalone equivalence.

## Representative stable IDs

| Source | Record | Dataset | Exact learner or base-family lead |
|---|---|---|---|
| OpenML Runs | [537355](https://www.openml.org/api/v1/json/run/537355) | iris | logistic_regression |
| OpenML Runs | [537175](https://www.openml.org/api/v1/json/run/537175) | iris | logistic_regression |
| TabArena-2025-06-12 S3 result artifacts | [tabarena-2025-06-12/APSFailure/0/CatBoost_r103_BAG_L1](https://tabarena.s3.amazonaws.com/cache/artifacts/tabarena-2025-06-12/methods/CatBoost/results/model_results.parquet) | APSFailure | catboost |
| TabArena-2025-06-12 S3 result artifacts | [tabarena-2025-06-12/Amazon_employee_access/0/CatBoost_r113_BAG_L1](https://tabarena.s3.amazonaws.com/cache/artifacts/tabarena-2025-06-12/methods/CatBoost/results/model_results.parquet) | Amazon_employee_access | catboost |
| FLAML default configuration evaluation table | [16bc42e071b3320625dc8358f52e241a88de3b19:test/default/extra_tree/results.csv:csv_line_2](https://github.com/microsoft/FLAML/blob/16bc42e071b3320625dc8358f52e241a88de3b19/test/default/extra_tree/results.csv#L2) | 2dplanes | extra_trees |
| FLAML default configuration evaluation table | [16bc42e071b3320625dc8358f52e241a88de3b19:test/default/extra_tree/results.csv:csv_line_6](https://github.com/microsoft/FLAML/blob/16bc42e071b3320625dc8358f52e241a88de3b19/test/default/extra_tree/results.csv#L6) | 2dplanes | extra_trees |
| auto-sklearn bundled meta-learning | [673211252ca508b6f5bb92cf5fa87c6455bbad99:autosklearn/metalearning/files/accuracy_binary.classification_dense/:autouniv-au1-1000:repetition=1.0:configuration=7](https://github.com/automl/auto-sklearn/blob/673211252ca508b6f5bb92cf5fa87c6455bbad99/autosklearn/metalearning/files/accuracy_binary.classification_dense/algorithm_runs.arff) | autouniv-au1-1000 | hist_gradient_boosting |
| auto-sklearn bundled meta-learning | [673211252ca508b6f5bb92cf5fa87c6455bbad99:autosklearn/metalearning/files/accuracy_binary.classification_dense/:eye_movements:repetition=1.0:configuration=14](https://github.com/automl/auto-sklearn/blob/673211252ca508b6f5bb92cf5fa87c6455bbad99/autosklearn/metalearning/files/accuracy_binary.classification_dense/algorithm_runs.arff) | eye_movements | hist_gradient_boosting |
| RTDL Revisiting Models CatBoost artifacts | [e3ed46cac38568785289d8fa16b8cfa585bde27e:output/adult/catboost/default/0/stats.json](https://github.com/yandex-research/rtdl-revisiting-models/blob/e3ed46cac38568785289d8fa16b8cfa585bde27e/output/adult/catboost/default/0/stats.json) | adult | catboost |
| RTDL Revisiting Models CatBoost artifacts | [e3ed46cac38568785289d8fa16b8cfa585bde27e:output/adult/catboost/tuned/0/stats.json](https://github.com/yandex-research/rtdl-revisiting-models/blob/e3ed46cac38568785289d8fa16b8cfa585bde27e/output/adult/catboost/tuned/0/stats.json) | adult | catboost |

## Verified locally

- JSON parses with no NaN/Infinity values; every record has the requested common manifest fields.
- Source/record ID pairs are unique; records use only the five allowed exact learner IDs or null.
- Every candidate is EXTERNAL_EMPIRICAL for its actual upstream experiment; no surrogate score or synthetic repair is mislabeled.
- Every recommended_for_vixana flag is false; every local survivor binding and Vixana evaluation remains null.
- Counts are derived from this manifest, not rounded up to the target.
- OpenML: 28 distinct task/flow acquisition requests were selected, 27 individual run payloads fetched; run 10228956 timed out and is omitted. Some task metadata fetches failed; those protocol fields remain null.
- The source inventory is bounded, not an exhaustive census. No statement that 1,000 ready examples exist follows from these counts.
