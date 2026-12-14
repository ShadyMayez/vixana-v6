"""Compare Vixana (Core V5.7.1 or G-final) with other AutoML systems on the user's data (RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED).

Every system sees the same rows: one seeded split keeps 20% of the data out (stratified for classification),
every system trains on the other 80% with the same time budget and CPU threads, and every system is scored
on the same held-out rows with the frozen objective (ROC AUC / log loss / MAE) plus the usual extra metrics.
Comparators run with their frozen benchmark options (``amlb_unseen_options.json``), each in its own Python
environment, one after another. Results are written to ``comparison.json`` / ``comparison.csv`` in the job folder.
"""

from __future__ import annotations

import json
import math
import os
import pickle
import signal
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from ..vixana_core_v5_7 import (
    METRIC_BY_TASK,
    OPTIONS_FILE,
    REPO_ROOT,
    _class_labels,
    _column_dict,
    compute_task_metrics,
    infer_task_type,
)

HOLDOUT_FRACTION = 0.2
VIXANA = "core_v5_7"
VIXANA_SYSTEMS = {"cpu": VIXANA, "gpu": "g_final"}  # the Vixana side of a comparison, by engine
COMPARATORS: dict[str, dict[str, str]] = {
    "autogluon163": {"label": "AutoGluon 1.6.3", "venv": "autogluon163", "license": "Apache-2.0"},
    "h2o": {"label": "H2O AutoML 3.46", "venv": "h2o", "license": "Apache-2.0"},
    "flaml270": {"label": "FLAML 2.7.0", "venv": "flaml270", "license": "MIT"},
    "lightautoml": {"label": "LightAutoML 0.4.2", "venv": "lightautoml", "license": "Apache-2.0"},
    "mljar": {"label": "mljar-supervised 1.3.2", "venv": "mljar", "license": "MIT"},
}
SYSTEM_ORDER = (VIXANA, *COMPARATORS)
LABELS = {VIXANA: "Vixana Core V5.7.1", "g_final": "Vixana G-final", **{k: v["label"] for k, v in COMPARATORS.items()}}


def venv_roots() -> list[Path]:
    """Where comparison environments are looked for, in order: VIXANA_COMPARATOR_VENVS, the user's Vixana folder
    (installed on demand, install.py), then a checkout's research environments (artifacts/venvs)."""
    from .install import compare_root

    if os.environ.get("VIXANA_COMPARATOR_VENVS"):
        return [Path(os.environ["VIXANA_COMPARATOR_VENVS"])]
    return [compare_root(), REPO_ROOT / "artifacts" / "venvs"]


def venv_root() -> Path:
    return venv_roots()[0]


def interpreter(system: str) -> Path:
    from .install import python_in

    paths = [python_in(root / COMPARATORS[system]["venv"]) for root in venv_roots()]
    return next((p for p in paths if p.is_file()), paths[0])


def available_systems() -> list[dict[str, Any]]:
    from .install import SPECS, missing_requirement

    out = [{"system": VIXANA, "label": LABELS[VIXANA], "installed": True, "license": "Vixana", "vixana": True}]
    for name, info in COMPARATORS.items():
        out.append({"system": name, "label": info["label"], "installed": interpreter(name).is_file(),
                    "license": info["license"], "vixana": False, "size_gb": SPECS.get(name, {}).get("size_gb"),
                    "needs": missing_requirement(name)})
    return out


def normalize_systems(raw: str | list[str] | None) -> list[str]:
    """Comparator names from a form value (comma separated); Vixana itself is always run and never listed."""
    items = raw.split(",") if isinstance(raw, str) else list(raw or [])
    chosen = {s.strip() for s in items if s and s.strip() and s.strip() not in VIXANA_SYSTEMS.values()}
    names = [s for s in COMPARATORS if s in chosen] + sorted(chosen - set(COMPARATORS))
    unknown = [s for s in names if s not in COMPARATORS]
    if unknown:
        raise ValueError(f"unknown comparison systems: {', '.join(unknown)}")
    return names


def holdout_split(labels: pd.Series | None, n: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    from sklearn.model_selection import train_test_split
    idx = np.arange(n)
    stratify = None
    if labels is not None and labels.value_counts().min() >= 2:
        stratify = labels.to_numpy()
    train, test = train_test_split(idx, test_size=HOLDOUT_FRACTION, random_state=seed % (2**31), stratify=stratify)
    return np.sort(train), np.sort(test)


@dataclass
class SystemResult:
    system: str
    label: str
    status: str = "PENDING"
    metrics: dict[str, float] = field(default_factory=dict)
    primary: float | None = None
    seconds: float | None = None
    error: str = ""
    config: dict[str, Any] = field(default_factory=dict)
    rank: int | None = None
    # the noise check (verdict.py): gap to the top system with its 95% paired-bootstrap interval, and
    # "top" / "tied" / "behind"
    verdict: str | None = None
    gap: float | None = None
    gap_low: float | None = None
    gap_high: float | None = None
    own_validation: float | None = None  # the system's own estimate on its training rows (optimistic for all)
    process_seconds: float | None = None  # for comparators: including the new interpreter's start-up


@dataclass
class ComparisonResult:
    task_type: str
    metric_id: str
    train_rows: int
    holdout_rows: int
    budget_seconds: float
    threads: int
    seed: int
    results: list[SystemResult]
    model: VixanaCoreV57Model | None = None
    significance: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "execution_class": "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED",
            "task_type": self.task_type, "metric_id": self.metric_id,
            "higher_is_better": self.metric_id == "roc_auc",
            "protocol": (f"One seeded split: {self.train_rows} training rows, {self.holdout_rows} held-out rows "
                         f"({HOLDOUT_FRACTION:.0%}); every system gets {self.budget_seconds:.0f} s and "
                         f"{self.threads} CPU thread(s); comparators use their frozen benchmark options. Systems are "
                         f"ranked by their score on the held-out rows; \"tied\" means the 95% paired-bootstrap "
                         f"interval of the gap to the top system includes zero, so that lead is within noise"),
            "significance": self.significance,
            "train_rows": self.train_rows, "holdout_rows": self.holdout_rows,
            "budget_seconds": self.budget_seconds, "threads": self.threads, "seed": self.seed,
            "results": [{**r.__dict__, "metrics": dict(r.metrics), "config": dict(r.config)} for r in self.results],
        }


def _own_validation(system: str, metric_id: str, config: dict[str, Any]) -> float | None:
    """A comparator's own validation score on its training rows, in the metric's natural sign (None when the
    system does not report one). Read from the config the child returned; never fails a run."""
    try:
        if system == "autogluon163" and config.get("score_val") is not None:
            val = float(config["score_val"])  # AutoGluon reports higher-is-better: log loss and MAE come negated
            return val if metric_id == "roc_auc" else -val
        if system == "h2o" and config.get("leader_metric") is not None:
            return float(config["leader_metric"])  # the leaderboard's cross-validated auc / logloss / mae
        if system == "flaml270" and config.get("best_loss") is not None:
            loss = float(config["best_loss"])  # FLAML minimises: 1 - AUC for roc_auc, the metric itself otherwise
            return 1.0 - loss if metric_id == "roc_auc" else loss
    except (TypeError, ValueError):
        return None
    return None


def _write_predictions(path: Path, task_type: str, class_order: list[str], row_ids: np.ndarray, truth: np.ndarray,
                       preds: dict[str, np.ndarray], positive_class: str | None = None) -> None:
    """Every system's held-out predictions next to the truth, so anyone can recheck the scores."""
    table: dict[str, Any] = {"row_id": row_ids, "truth": truth}
    for system, p in preds.items():
        p = np.asarray(p, dtype=float)
        if task_type == "REGRESSION":
            table[f"{system}_prediction"] = p.reshape(len(p), -1)[:, 0]
        elif task_type == "BINARY":  # the positive class's probability
            pos = str(positive_class) if positive_class is not None and str(positive_class) in class_order \
                else class_order[1]
            table[f"{system}_p_{pos}"] = p[:, class_order.index(pos)]
        else:
            for i, cls in enumerate(class_order):
                table[f"{system}_p_{cls}"] = p[:, i]
    pd.DataFrame(table).to_csv(path, index=False)


def _rank(results: list[SystemResult], metric_id: str) -> None:
    scored = [r for r in results if r.primary is not None and math.isfinite(r.primary)]
    scored.sort(key=lambda r: -r.primary if metric_id == "roc_auc" else r.primary)
    for i, r in enumerate(scored, start=1):
        r.rank = i


def _kill_tree(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        os.killpg(proc.pid, signal.SIGKILL)


def _run_child(system: str, bundle: dict[str, Any], work: Path, threads: int, wall: float,
               should_stop: Callable[[], bool] = lambda: False) -> dict[str, Any]:
    work.mkdir(parents=True, exist_ok=True)
    bundle_path, out_path = work / "input_bundle.pkl", work / "child_output.json"
    with bundle_path.open("wb") as fh:
        pickle.dump(bundle, fh, protocol=pickle.HIGHEST_PROTOCOL)
    out_path.unlink(missing_ok=True)
    path = str(REPO_ROOT)
    if os.name == "nt":  # the child imports `resource`: Windows gets backend/compat/windows' stand-in
        path += os.pathsep + str(REPO_ROOT / "backend" / "compat" / "windows")
    env = {**os.environ, "PYTHONPATH": path, "PYTHONHASHSEED": "0", "OMP_NUM_THREADS": str(threads),
           "OPENBLAS_NUM_THREADS": str(threads), "MKL_NUM_THREADS": str(threads)}
    cmd = [str(interpreter(system)), "-m", "backend.automl.comparison.child", system, str(bundle_path), str(out_path)]
    with (work / "child.log").open("wb") as log:
        proc = subprocess.Popen(cmd, cwd=str(REPO_ROOT), env=env, stdout=log, stderr=subprocess.STDOUT,
                                start_new_session=True)
        deadline = time.monotonic() + wall
        while proc.poll() is None:
            stopped = should_stop()
            if stopped or time.monotonic() > deadline:
                _kill_tree(proc)  # the system and anything it started (H2O's JVM)
                proc.wait()
                bundle_path.unlink(missing_ok=True)
                if stopped:
                    return {"child_status": "STOPPED", "error": "job stopped"}
                return {"child_status": "TIMED_OUT", "error": f"no result after {wall:.0f} s"}
            time.sleep(1.0)
    bundle_path.unlink(missing_ok=True)  # a copy of the user's data; the job folder keeps the source CSV
    if not out_path.exists():
        return {"child_status": "NO_OUTPUT", "error": f"exit code {proc.returncode}; see {work.name}/child.log"}
    return json.loads(out_path.read_text())


def run_comparison(*, df: pd.DataFrame, target_col: str, systems: list[str], budget_seconds: float, threads: int,
                   seed: int, run_dir: Path, task_hint: str | None = None,
                   progress: Callable[[str], None] | None = None,
                   on_update: Callable[[dict[str, Any]], None] | None = None,
                   should_stop: Callable[[], bool] | None = None, engine: str = "cpu") -> ComparisonResult:
    """Train the Vixana engine (``cpu`` V5.7.1 or ``gpu`` G-final) and each comparator on one split; score all on
    the same held-out rows."""
    from ..vixana_engines import get_engine

    say = progress or (lambda _m: None)
    stop = should_stop or (lambda: False)
    run_dir = Path(run_dir).resolve()  # the children run in their own folders; a relative path would not reach them
    df = df[df[target_col].notna()].reset_index(drop=True)
    task_type = infer_task_type(df[target_col], task_hint)
    metric_id = METRIC_BY_TASK[task_type]
    regression = task_type == "REGRESSION"
    labels = None if regression else _class_labels(df[target_col])
    train_idx, test_idx = holdout_split(labels, len(df), seed)
    train_df, test_df = df.iloc[train_idx].reset_index(drop=True), df.iloc[test_idx].reset_index(drop=True)
    vixana = VIXANA_SYSTEMS[get_engine(engine).name]
    results = [SystemResult(vixana, LABELS[vixana])] + [SystemResult(s, LABELS[s]) for s in systems]
    comparison = ComparisonResult(task_type, metric_id, len(train_df), len(test_df), budget_seconds, threads, seed,
                                  results)

    def publish() -> None:
        _rank(results, metric_id)
        if on_update:
            on_update(comparison.to_dict())

    # Vixana: V5.7.1 in this process, G-final in the GPU worker.
    vix = results[0]
    vix.status = "RUNNING"
    publish()
    say(f"Comparison: training {vix.label} on {len(train_df)} rows, {len(test_df)} held out")
    start = time.perf_counter()
    model = get_engine(engine).fit(train_df, target_col, task_hint, budget_seconds, seed=seed, threads=threads,
                                   n_eval_hint=len(test_df), progress=say, should_stop=stop)
    X_test = test_df.drop(columns=[target_col])
    truth = test_df[target_col].astype(float).to_numpy() if regression else _class_labels(test_df[target_col]).to_numpy()
    raw = model.predict(X_test).reshape(-1, 1) if regression else model.predict_proba(X_test)
    vix.seconds = time.perf_counter() - start
    vix.metrics = compute_task_metrics(task_type, model.class_order, model.positive_class, truth, raw)
    vix.primary, vix.status = vix.metrics.get(metric_id), "COMPLETED"
    vix.config = {"route": model.route, "ensemble_members": len(model.summary()["ensemble_weights"])}
    try:
        score = model.summary().get("ensemble_selection_score")  # its cross-validation on the training rows
        vix.own_validation = float(score) if score is not None else None
    except (TypeError, ValueError, KeyError):
        vix.own_validation = None
    comparison.model = model
    preds_by_system: dict[str, np.ndarray] = {vix.system: np.asarray(raw, dtype=float)}
    publish()

    options = json.loads(OPTIONS_FILE.read_text(encoding="utf-8"))
    names = model.feature_names  # the harness's column names, shared by every system
    base = {
        "execution_class": "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED", "task_type": task_type, "metric_id": metric_id,
        "class_order": list(model.class_order), "positive_class": model.positive_class, "seed": seed,
        # whole seconds, as the benchmarks passed it (H2O rejects a float max_runtime_secs)
        "threads": threads, "framework_budget_seconds": int(round(budget_seconds)),
        "train_row_ids": [str(i) for i in train_idx], "eval_row_ids": [str(i) for i in test_idx],
        "train_features": _column_dict(train_df, names), "eval_features": _column_dict(X_test, names),
        "train_targets": (train_df[target_col].astype(float).tolist() if regression
                          else _class_labels(train_df[target_col]).tolist()),
    }
    wall = max(600.0, 3.0 * budget_seconds + 300.0)
    for res in results[1:]:
        if stop():
            res.status, res.error = "SKIPPED", "job stopped"
            continue
        if not interpreter(res.system).is_file():
            res.status, res.error = "UNAVAILABLE", f"Python environment not found: {interpreter(res.system)}"
            publish()
            continue
        res.status = "RUNNING"
        publish()
        say(f"Comparison: training {res.label} ({budget_seconds:.0f} s budget)")
        work = run_dir / "comparison" / res.system
        bundle = {**base, **options.get(res.system, {}), "scratch_dir": str(work)}
        start = time.perf_counter()
        out = _run_child(res.system, bundle, work, threads, wall, stop)
        res.process_seconds = time.perf_counter() - start
        # like Vixana's: fit and predict, timed inside the system's own process (not its interpreter's start-up)
        res.seconds = float(out["wall_seconds"]) if out.get("wall_seconds") is not None else res.process_seconds
        if out.get("child_status") != "COMPLETED":
            res.status, res.error = "FAILED", str(out.get("error") or out.get("child_status"))[:400]
            say(f"Comparison: {res.label} failed: {res.error[:160]}")
            publish()
            continue
        preds = np.asarray(out["predictions"], dtype=float)
        if list(out.get("eval_row_ids", base["eval_row_ids"])) != base["eval_row_ids"]:
            res.status, res.error = "FAILED", "returned rows differ from the held-out rows"
        else:
            res.metrics = compute_task_metrics(task_type, model.class_order, model.positive_class, truth, preds)
            res.primary, res.status = res.metrics.get(metric_id), "COMPLETED"
            res.config = {k: v for k, v in (out.get("config") or {}).items() if isinstance(v, (str, int, float, bool))}
            res.own_validation = _own_validation(res.system, metric_id, res.config)
            preds_by_system[res.system] = preds
        publish()

    # Is the top system's lead real? A paired bootstrap over the held-out rows (verdict.py).
    try:
        from .verdict import bootstrap_verdicts

        sig = bootstrap_verdicts(task_type, metric_id, list(model.class_order), truth, preds_by_system,
                                 higher_is_better=(metric_id == "roc_auc"), seed=seed)
        comparison.significance = {**sig, "labels": {s: LABELS.get(s, s) for s in sig["systems"]}}
        for r in results:
            v = sig["systems"].get(r.system)
            if v:
                r.verdict, r.gap, r.gap_low, r.gap_high = v["verdict"], v["gap"], v["low"], v["high"]
    except Exception as exc:  # noqa: BLE001 - the check reports; it never fails a finished comparison
        comparison.significance = {"error": f"{type(exc).__name__}: {exc}"}
    try:
        _write_predictions(run_dir / "holdout_predictions.csv", task_type, [str(c) for c in model.class_order],
                           test_idx, truth, preds_by_system, model.positive_class)
    except Exception:  # noqa: BLE001
        pass
    publish()
    (run_dir / "comparison.json").write_text(json.dumps(comparison.to_dict(), indent=2, default=str), encoding="utf-8")
    rows = [{"rank": r.rank, "system": r.label, "status": r.status, metric_id: r.primary, "verdict": r.verdict,
             "gap_to_top": r.gap, "gap_low": r.gap_low, "gap_high": r.gap_high, "own_validation": r.own_validation,
             "seconds": r.seconds, "process_seconds": r.process_seconds,
             **{f"metric_{k}": v for k, v in r.metrics.items() if k != metric_id}, "error": r.error} for r in results]
    pd.DataFrame(rows).sort_values("rank", na_position="last").to_csv(run_dir / "comparison.csv", index=False)
    return comparison
