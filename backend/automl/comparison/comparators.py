"""Comparator AutoML systems for Vixana Studio comparisons (RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED).

The runner functions are copied unchanged from the benchmark harness ``tools/research/systems.py``
(sha256 5c10abd91fe8608995754569784cac9ab475eeb99a8807311625aee15a0f4b94, the file the amlb_unseen_v1 and BeyondArena results used), so a comparison in the
app runs each system exactly as the benchmarks did. Each one runs in its own interpreter (``child.py``) and
receives only training rows and unlabeled held-out rows.

One addition since that copy, read-only and after each fit, so training is unchanged: the system's own validation
score on its training rows (AutoGluon ``score_val``, H2O ``leader_metric``; FLAML already returns ``best_loss``), shown
next to the held-out score in the app. Each read is guarded and can never fail a run.
"""

from __future__ import annotations

from typing import Any, Callable


def _frames(bundle: dict[str, Any]) -> tuple[Any, Any, Any]:
    """Raw pandas frames: numeric float columns, nominal columns as pandas category."""
    import pandas as pd

    train = pd.DataFrame(bundle["train_features"])
    test = pd.DataFrame(bundle["eval_features"])
    for col in train.columns:
        if not pd.api.types.is_numeric_dtype(train[col]):  # object (pandas 2) or str (pandas 3) columns
            cats = sorted({str(v) for v in train[col].dropna()})
            train[col] = pd.Categorical(train[col], categories=cats)
            test[col] = pd.Categorical(test[col], categories=cats)
        else:
            train[col] = train[col].astype(float)
            test[col] = test[col].astype(float)
    y = pd.Series(bundle["train_targets"])
    y = y.astype(float) if bundle["task_type"] == "REGRESSION" else y.astype(str)
    return train, y, test


def _ordered(proba: Any, classes: Any, class_order: list[str]) -> list[list[float]]:
    classes = [str(c) for c in classes]
    idx = [classes.index(c) for c in class_order]
    return [[float(row[i]) for i in idx] for row in proba]


def run_flaml(bundle: dict[str, Any]) -> dict[str, Any]:
    from flaml import AutoML

    train, y, test = _frames(bundle)
    regression = bundle["task_type"] == "REGRESSION"
    automl = AutoML()
    automl.fit(X_train=train, y_train=y, task="regression" if regression else "classification",
               metric=bundle["metric_id"], time_budget=bundle["framework_budget_seconds"],
               n_jobs=bundle["threads"], seed=bundle["seed"] % (2**31), verbose=0)
    if regression:
        preds = [[float(v)] for v in automl.predict(test)]
    else:
        preds = _ordered(automl.predict_proba(test), automl.classes_, bundle["class_order"])
    return {"status": "PENDING_INDEPENDENT_SCORING", "eval_row_ids": bundle["eval_row_ids"], "predictions": preds,
            "config": {"best_estimator": automl.best_estimator, "best_config": automl.best_config,
                       "best_loss": automl.best_loss, "time_budget": bundle["framework_budget_seconds"]}}


def run_autogluon(bundle: dict[str, Any]) -> dict[str, Any]:
    import os
    import tempfile

    from autogluon.tabular import TabularPredictor

    train, y, test = _frames(bundle)
    if bundle.get("ag_raw_strings"):  # nominal columns as the raw strings, so AutoGluon's own date and text
        import pandas as pd  # feature generators see them (beyondarena_v1_rerun amendment)
        for col in train.columns:
            if isinstance(train[col].dtype, pd.CategoricalDtype):
                train[col] = pd.Series(bundle["train_features"][col], dtype=object)
                test[col] = pd.Series(bundle["eval_features"][col], dtype=object)
    label = "__target__"
    train[label] = y.values
    problem = {"BINARY": "binary", "MULTICLASS": "multiclass", "REGRESSION": "regression"}[bundle["task_type"]]
    metric = {"roc_auc": "roc_auc", "log_loss": "log_loss", "mae": "mean_absolute_error"}[bundle["metric_id"]]
    with tempfile.TemporaryDirectory(prefix="ag_", dir=bundle.get("scratch_dir")) as path:
        # log kept in the cell folder so a failed fit can be diagnosed (logging only; training is unchanged)
        predictor = TabularPredictor(label=label, problem_type=problem, eval_metric=metric, path=path, verbosity=2,
                                     log_to_file=True, log_file_path=os.path.join(bundle["scratch_dir"], "autogluon_log.txt"))
        predictor.fit(train, time_limit=bundle["framework_budget_seconds"], presets=bundle.get("ag_presets", "best_quality"),
                      num_cpus=bundle["threads"], num_gpus=bundle.get("ag_num_gpus", 0),  # 0 in every CPU study
                      ag_args_ensemble={"fold_fitting_strategy": "sequential_local"},
                      dynamic_stacking=bundle.get("ag_dynamic_stacking", False))
        if problem == "regression":
            preds = [[float(v)] for v in predictor.predict(test)]
        else:
            proba = predictor.predict_proba(test)
            preds = _ordered(proba.values, proba.columns, bundle["class_order"])
        board = predictor.leaderboard(silent=True)
        config = {"best_model": predictor.model_best, "n_models": int(len(board)),
                  "presets": bundle.get("ag_presets", "best_quality"), "num_gpus": bundle.get("ag_num_gpus", 0), "time_limit": bundle["framework_budget_seconds"], "dynamic_stacking": bundle.get("ag_dynamic_stacking", False),
                  "raw_strings": bool(bundle.get("ag_raw_strings")),
                  "special_features": {k: list(v) for k, v in predictor.feature_metadata_in.get_type_map_special().items() if v}}
        try:  # read-only, after the fit: its validation score of the model it predicts with
            config["score_val"] = float(board.set_index("model").loc[predictor.model_best, "score_val"])
        except Exception:  # noqa: BLE001
            pass
    return {"status": "PENDING_INDEPENDENT_SCORING", "eval_row_ids": bundle["eval_row_ids"], "predictions": preds,
            "config": config}


def run_h2o(bundle: dict[str, Any]) -> dict[str, Any]:
    """H2O AutoML defaults (as AMLB): one JVM per cell, heap ~2/3 of the cell's memory, sort by the task metric."""
    import h2o
    from h2o.automl import H2OAutoML

    train, y, test = _frames(bundle)
    regression = bundle["task_type"] == "REGRESSION"
    label = "__target__"
    order = bundle["class_order"]
    # class labels as tokens: H2O re-parses label strings ("1.0" becomes level "1"), so map back by index
    train[label] = y.values if regression else y.map({c: f"k{i}" for i, c in enumerate(order)}).values
    mem = int(bundle.get("h2o_heap_mb", 2560))  # 3,072 MB heap was OOM-killed in a 4 GiB cell (JVM overhead)
    h2o.init(nthreads=bundle["threads"], max_mem_size=f"{mem}M", ice_root=bundle["scratch_dir"], port=54321,
             bind_to_localhost=True, verbose=False)
    h2o.no_progress()
    try:
        tr = h2o.H2OFrame(train)
        te = h2o.H2OFrame(test, column_types={c: t for c, t in tr.types.items() if c != label})  # same schema
        if not regression:
            tr[label] = tr[label].asfactor()
        sort = {"roc_auc": "AUC", "log_loss": "logloss", "mae": "mae"}[bundle["metric_id"]]
        aml = H2OAutoML(max_runtime_secs=bundle["framework_budget_seconds"], seed=bundle["seed"] % (2**31),
                        sort_metric=sort, project_name="vixana_bench")
        aml.train(y=label, training_frame=tr)
        pred = aml.leader.predict(te).as_data_frame(use_multi_thread=True)
        if regression:
            preds = [[float(v)] for v in pred["predict"]]
        else:
            cols = [c for c in pred.columns if c != "predict"]  # in level order; "0"/"1" come back as p0/p1
            pos = {lv: j for j, lv in enumerate(tr[label].levels()[0])}  # a class absent from train gets 0
            preds = [[float(row[pos[f"k{i}"]]) if f"k{i}" in pos else 0.0 for i in range(len(order))]
                     for row in pred[cols].values]
        config = {"leader": aml.leader.model_id, "n_models": int(aml.leaderboard.nrows),
                  "max_runtime_secs": bundle["framework_budget_seconds"], "h2o_version": h2o.__version__,
                  "heap_mb": mem}
        try:  # read-only, after the fit: the leader's cross-validated score from the leaderboard
            board = aml.leaderboard.as_data_frame(use_multi_thread=True)
            config["leader_metric"] = float(board.iloc[0][{"roc_auc": "auc", "log_loss": "logloss",
                                                           "mae": "mae"}[bundle["metric_id"]]])
        except Exception:  # noqa: BLE001
            pass
    finally:
        h2o.cluster().shutdown()
    return {"status": "PENDING_INDEPENDENT_SCORING", "eval_row_ids": bundle["eval_row_ids"], "predictions": preds,
            "config": config}


def run_lightautoml(bundle: dict[str, Any]) -> dict[str, Any]:
    """LightAutoML TabularAutoML defaults (as AMLB), optimising the task metric."""
    import lightautoml
    from lightautoml.automl.presets.tabular_presets import TabularAutoML
    from lightautoml.tasks import Task

    train, y, test = _frames(bundle)
    if bundle.get("lama_raw_strings"):  # nominal columns as the raw strings, so LightAutoML's reader can type
        import pandas as pd  # date columns itself (beyondarena_v1_rerun amendment)
        for col in train.columns:
            if isinstance(train[col].dtype, pd.CategoricalDtype):
                train[col] = pd.Series(bundle["train_features"][col], dtype=object)
                test[col] = pd.Series(bundle["eval_features"][col], dtype=object)
    label = "__target__"
    train[label] = y.values
    task = {"BINARY": lambda: Task("binary", metric="auc"),
            "MULTICLASS": lambda: Task("multiclass", metric="crossentropy"),
            "REGRESSION": lambda: Task("reg", loss="mae", metric="mae")}[bundle["task_type"]]()
    automl = TabularAutoML(task=task, timeout=bundle["framework_budget_seconds"], cpu_limit=bundle["threads"],
                           reader_params={"n_jobs": bundle["threads"], "random_state": bundle["seed"] % (2**31)})
    automl.fit_predict(train, roles={"target": label}, verbose=0)
    if bundle.get("lama_raw_strings"):  # test frame gets the training types: a string column the reader stored as
        import numpy as np  # numbers (numeric, or a category of numbers) is parsed as numbers, unparseable codes
        import pandas as pd  # (e.g. ".b") missing
        for col, role in automl.reader.roles.items():
            if np.issubdtype(np.dtype(role.dtype), np.number) and col in test.columns and test[col].dtype == object:
                test[col] = pd.to_numeric(test[col], errors="coerce")
    out = automl.predict(test).data
    if bundle["task_type"] == "REGRESSION":
        preds = [[float(v)] for v in out[:, 0]]
    else:
        mapping = automl.reader.class_mapping
        if isinstance(mapping, dict):
            classes = [k for k, _ in sorted(mapping.items(), key=lambda kv: kv[1])]
        else:
            classes = sorted(y.unique())
        if bundle["task_type"] == "BINARY":  # one column: probability of the class mapped to 1
            out = [[1.0 - float(p), float(p)] for p in out[:, 0]]
        preds = _ordered(out, classes, bundle["class_order"])
    return {"status": "PENDING_INDEPENDENT_SCORING", "eval_row_ids": bundle["eval_row_ids"], "predictions": preds,
            "config": {"timeout": bundle["framework_budget_seconds"], "lightautoml_version": lightautoml.__version__,
                       "raw_strings": bool(bundle.get("lama_raw_strings")),
                       "roles": {str(k): str(v.name) for k, v in automl.reader.roles.items()}}}


def run_mljar(bundle: dict[str, Any]) -> dict[str, Any]:
    """mljar-supervised in Compete mode (as AMLB), optimising the task metric."""
    import os
    import supervised
    from supervised.automl import AutoML

    import pandas as pd
    train, y, test = _frames(bundle)
    for col in train.columns:  # nominal columns as the raw strings: mljar's CatBoost fails on NaN it never saw in
        if isinstance(train[col].dtype, pd.CategoricalDtype):  # training, which unseen categories would become
            train[col] = pd.Series(bundle["train_features"][col], dtype=object)
            test[col] = pd.Series(bundle["eval_features"][col], dtype=object)
    task = {"BINARY": "binary_classification", "MULTICLASS": "multiclass_classification",
            "REGRESSION": "regression"}[bundle["task_type"]]
    metric = {"roc_auc": "auc", "log_loss": "logloss", "mae": "mae"}[bundle["metric_id"]]
    automl = AutoML(results_path=os.path.join(bundle["scratch_dir"], "mljar"), mode=bundle.get("mljar_mode", "Compete"),
                    ml_task=task, eval_metric=metric, total_time_limit=bundle["framework_budget_seconds"],
                    n_jobs=bundle["threads"], random_state=bundle["seed"] % (2**31), explain_level=0, verbose=0)
    automl.fit(train, y)
    out = automl.predict_all(test)
    if task == "regression":
        preds = [[float(v)] for v in out["prediction"]]
    else:
        cols = [c for c in out.columns if c.startswith("prediction_")]
        preds = _ordered(out[cols].values, [c[len("prediction_"):] for c in cols], bundle["class_order"])
    return {"status": "PENDING_INDEPENDENT_SCORING", "eval_row_ids": bundle["eval_row_ids"], "predictions": preds,
            "config": {"mode": bundle.get("mljar_mode", "Compete"), "mljar_version": supervised.__version__}}


SYSTEMS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "autogluon163": run_autogluon,
    "flaml270": run_flaml,
    "h2o": run_h2o,
    "lightautoml": run_lightautoml,
    "mljar": run_mljar,
}
