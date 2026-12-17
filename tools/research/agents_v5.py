"""RESEARCH_ONLY adapter: the V5 LLM multi-agent pipeline (``backend/brain/v5/v5_pipeline.py``) as a harness system.

The pipeline is configured as its own AMLB benchmark driver configured it (``scripts/run_openml_benchmark.py``, per-fold
block): benchmark mode, Stage 2 fidelity ladder, Stage 4 code lab off, the driver's P9-c confirmation floor, a time
budget and a deadline. Two things differ from that driver and are part of the registration:

* the deadline is the harness budget B (no 3-hour dataset cap, no per-fold reserve), and
* there is no rescue: the driver substituted an "emergency guaranteed fallback" estimator when V5 returned no usable
  model; here a run without predictions fails and is scored by the registered failure rule.

Instrumentation only (no behaviour change): every HTTP request to the local Ollama server and every
``OllamaBrain.reason``/``reason_text`` call is logged with its provenance; a sampler records the Ollama service's memory
and CPU time and the GPU's memory while the run lasts. The LLM server is the host's Ollama service, reached through a
pasta namespace that forwards loopback port 11434 only (no other network).
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

OLLAMA_CGROUP = Path("/sys/fs/cgroup/system.slice/ollama.service")
OLLAMA_BASE = "http://127.0.0.1:11434"


def _read_int(path: Path) -> int | None:
    try:
        return int(path.read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return None


def _ollama_cpu_usec() -> int | None:
    try:
        for line in (OLLAMA_CGROUP / "cpu.stat").read_text().splitlines():
            if line.startswith("usage_usec"):
                return int(line.split()[1])
    except OSError:
        return None
    return None


def _cg_usec(path: Path) -> int | None:
    try:
        for line in (path / "cpu.stat").read_text().splitlines():
            if line.startswith("usage_usec"):
                return int(line.split()[1])
    except OSError:
        return None
    return None


def _busy_jiffies() -> int:
    v = [int(x) for x in open("/proc/stat").readline().split()[1:]]
    return sum(v) - v[3] - v[4]  # all minus idle and iowait


class _Sampler(threading.Thread):
    """Every 2 s: Ollama service memory, GPU memory and compute processes, and the CPU used OUTSIDE this cell and the
    Ollama service ("foreign" cores = system busy time minus the cell cgroup's and the service's CPU time). A cell is
    disturbed (registration §6, reviewer item d) if a compute process other than Ollama's appears on the GPU, or if the
    foreign CPU use averages more than 2.0 cores over any 30 s window (an idle desktop measured about 1 core)."""

    WINDOW, LIMIT = 15, 2.0  # 15 samples of 2 s

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.stop = threading.Event()
        self.max_ollama_mem = 0
        self.max_gpu_mib = 0
        self.samples = 0
        self.foreign_gpu: set[str] = set()
        self.foreign_cores: list[float] = []
        self.cell_cg = Path("/sys/fs/cgroup") / open("/proc/self/cgroup").read().strip().split(":", 2)[2].lstrip("/")
        self.hz = os.sysconf("SC_CLK_TCK")

    def run(self) -> None:
        import subprocess
        last = None
        while not self.stop.is_set():
            m = _read_int(OLLAMA_CGROUP / "memory.current")
            if m is not None:
                self.max_ollama_mem = max(self.max_ollama_mem, m)
            try:
                out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                     capture_output=True, text=True, timeout=10).stdout.strip().splitlines()
                if out:
                    self.max_gpu_mib = max(self.max_gpu_mib, int(out[0]))
                apps = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,process_name",
                                       "--format=csv,noheader"], capture_output=True, text=True, timeout=10).stdout
                for line in apps.strip().splitlines():
                    if line.strip() and "llama" not in line and "ollama" not in line:
                        self.foreign_gpu.add(line.strip())
            except Exception:
                pass
            now = (time.time(), _busy_jiffies(), _cg_usec(self.cell_cg) or 0, _ollama_cpu_usec() or 0)
            if last is not None and now[0] > last[0]:
                dt = now[0] - last[0]
                total = (now[1] - last[1]) / self.hz
                own = (now[2] - last[2]) / 1e6 + (now[3] - last[3]) / 1e6
                self.foreign_cores.append(max(0.0, (total - own) / dt))
            last = now
            self.samples += 1
            self.stop.wait(2.0)

    def disturbed(self) -> dict:
        fc, w = self.foreign_cores, self.WINDOW
        w = min(w, len(fc)) or 1
        worst = max((sum(fc[i:i + w]) / w for i in range(0, len(fc) - w + 1)), default=0.0) if fc else 0.0
        return {"disturbed": bool(self.foreign_gpu) or worst > self.LIMIT, "foreign_gpu": sorted(self.foreign_gpu),
                "foreign_cores_worst_30s": round(worst, 2),
                "foreign_cores_mean": round(sum(fc) / len(fc), 2) if fc else None}


def _instrument(log: list[dict]) -> None:
    """Wrap requests.post as used by the shared Ollama client, and OllamaBrain.reason / reason_text."""
    import requests

    import backend.llm.shared_ollama as so
    from backend.brain.v4 import ollama_brain as ob

    real_post = requests.post

    def post(url, *args, **kwargs):  # noqa: ANN001
        if ":11434" not in str(url):
            return real_post(url, *args, **kwargs)
        body = kwargs.get("json") or {}
        rec = {"kind": "http", "path": str(url).rsplit("/", 1)[-1], "model": body.get("model"),
               "think": body.get("think"), "num_predict": (body.get("options") or {}).get("num_predict"),
               "keep_alive": body.get("keep_alive"), "temperature": (body.get("options") or {}).get("temperature"),
               "num_ctx": (body.get("options") or {}).get("num_ctx"), "format": "json_schema" if body.get("format") else None,
               "t0": time.time()}
        try:
            resp = real_post(url, *args, **kwargs)
            rec["status"] = resp.status_code
            try:
                j = resp.json()
                rec.update({"done_reason": j.get("done_reason"), "eval_count": j.get("eval_count"),
                            "prompt_eval_count": j.get("prompt_eval_count")})
            except Exception:
                pass
            return resp
        except Exception as exc:
            rec["exception"] = type(exc).__name__
            raise
        finally:
            rec["seconds"] = round(time.time() - rec["t0"], 3)
            log.append(rec)

    so.requests.post = post  # the module object is shared, so this patches requests.post for the child process

    real_reason, real_text = ob.OllamaBrain.reason, ob.OllamaBrain.reason_text

    def reason(self, *args, **kwargs):  # noqa: ANN001
        t0 = time.time()
        out = real_reason(self, *args, **kwargs)
        fb = isinstance(out, dict) and bool(out.get("fallback"))
        log.append({"kind": "reason", "structured": kwargs.get("response_schema") is not None, "t0": t0,
                    "seconds": round(time.time() - t0, 3),
                    "provenance": ("fallback:" + str(out.get("error"))) if fb else "model"})
        return out

    def reason_text(self, *args, **kwargs):  # noqa: ANN001
        t0 = time.time()
        out = real_text(self, *args, **kwargs)
        fb = out == "Analysis unavailable — LLM connection failed."
        log.append({"kind": "reason_text", "t0": t0, "seconds": round(time.time() - t0, 3),
                    "provenance": "fallback:text_call_failed" if fb else "model"})
        return out

    ob.OllamaBrain.reason, ob.OllamaBrain.reason_text = reason, reason_text


def _summary(log: list[dict]) -> dict:
    http = [r for r in log if r["kind"] == "http"]
    gen = [r for r in http if r["path"] in ("generate", "chat") and r.get("num_predict") not in (None, 1)]
    calls = [r for r in log if r["kind"] in ("reason", "reason_text")]
    prov: dict[str, int] = {}
    for r in calls:
        prov[r["provenance"]] = prov.get(r["provenance"], 0) + 1
    done: dict[str, int] = {}
    for r in gen:
        k = str(r.get("done_reason") or r.get("exception") or r.get("status"))
        done[k] = done.get(k, 0) + 1
    return {"agent_calls": len(calls), "agent_calls_by_provenance": prov,
            "agent_calls_model": prov.get("model", 0),
            "llm_requests": len(gen), "llm_requests_by_outcome": done,
            "llm_seconds": round(sum(r["seconds"] for r in gen), 1),
            "llm_output_tokens": sum(int(r.get("eval_count") or 0) for r in gen),
            "llm_prompt_tokens": sum(int(r.get("prompt_eval_count") or 0) for r in gen),
            "models": sorted({str(r.get("model")) for r in gen}),
            "think_on_requests": sum(bool(r.get("think")) for r in gen),
            "num_ctx": sorted({r.get("num_ctx") for r in gen if r.get("num_ctx") is not None}),
            "temperatures": sorted({r.get("temperature") for r in gen if r.get("temperature") is not None}),
            "num_predict": sorted({r.get("num_predict") for r in gen if r.get("num_predict") is not None})}


def _floor(df, target: str, task_type: str, metric: str) -> float:
    """The driver's ``derive_preregistered_confirmation_floor`` (P9-c, metric-aware Option A), on the training rows."""
    from backend.accuracy.p9_confirmation_floor import derive_metric_aware_confirmation_floor
    return float(derive_metric_aware_confirmation_floor(df, target, metric_id=metric, task_type=task_type)["threshold_value"])


def _keys(scratch: Path) -> None:
    """The driver's ``setup_governance_keys``, in the cell's scratch folder (a throwaway signing key per cell)."""
    from cryptography.hazmat.primitives import serialization

    from backend.governance.signer import _generate_and_store_key, derive_evaluator_key_id
    keys = scratch / "keys"
    keys.mkdir(parents=True, exist_ok=True)
    key_path, trusted = keys / "signing.key", keys / "trusted_keys.json"
    os.environ["VIXANA_GOVERNANCE_SIGNING_KEY_PATH"] = str(key_path)
    os.environ["VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH"] = str(trusted)
    pub = _generate_and_store_key(key_path).public_key().public_bytes(
        encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)
    trusted.write_text(json.dumps({derive_evaluator_key_id(pub): pub.hex()}, indent=2), encoding="utf-8")


def _predict(pipeline, res: dict, eval_df, target: str, task_type: str, class_order: list[str], y_train) -> list:
    """V5's own holdout feature path (``_evaluate_holdout``) up to the predictions, without the labels: the committed
    feature plan and fitted transformer, the committed column list, then predict / predict_proba. The eval frame gets
    a placeholder target column (the first training label) because the transform executor expects the column; the
    smoke check confirms that predictions do not depend on it."""
    import numpy as np

    from backend.brain.v5.data_transforms import DataTransformExecutor
    from backend.brain.v5.v5_pipeline import Layer2PipelineWrapper, StackedEnsemble, clamp_regression_predictions

    model = res["pipeline"]
    recipe = pipeline._evaluation_recipe_for(res)
    df = eval_df.copy()
    df[target] = y_train.iloc[0]
    prep = DataTransformExecutor(df, target_col=target, plan=recipe["feature_plan"])
    prep.remove_leakage()
    tr = recipe.get("feature_transformer")
    feat = prep.df if tr is None else tr.transform(prep.df)
    control = {"_row_id", "_exclude_from_oof", "_sample_weight", target}
    if isinstance(model, (StackedEnsemble, Layer2PipelineWrapper)):
        X = feat.drop(columns=[c for c in control if c in feat.columns], errors="ignore").copy()
        if res.get("feature_cols"):
            cols = [c for c in res["feature_cols"] if c not in control]
            for c in cols:
                if c not in X.columns:
                    X[c] = 0.0
            X = X[cols]
    else:
        cols = list(getattr(model, "feature_names_in_", [])) or res.get("feature_cols") or []
        wants_w = "_sample_weight" in cols or any(
            "_sample_weight" in list(getattr(s, "feature_names_in_", []) or []) for _, s in getattr(model, "steps", []))
        if wants_w:
            feat["_sample_weight"] = 1.0
        if cols:
            keep = [c for c in cols if c not in control or (c == "_sample_weight" and wants_w)]
            for c in keep:
                if c not in feat.columns:
                    feat[c] = 1.0 if c == "_sample_weight" else 0.0
            X = feat[keep]
        else:
            X = feat.drop(columns=[c for c in control if c in feat.columns], errors="ignore")
    X.columns = [str(c) for c in X.columns]
    if task_type == "regression":
        raw = np.asarray(model.predict(X), dtype=float)
        clamped = clamp_regression_predictions(raw, np.asarray(y_train, dtype=float))  # V5's +/- 3 IQR envelope
        return [[float(v)] for v in np.nan_to_num(np.asarray(clamped, dtype=float))]
    proba = np.asarray(model.predict_proba(X), dtype=float)
    le = getattr(pipeline, "label_encoder", None)
    classes = [str(c) for c in (le.classes_ if le is not None and hasattr(le, "classes_") else
                                getattr(model, "classes_", range(proba.shape[1])))]
    if task_type == "binary" and proba.ndim == 1:
        proba = np.column_stack([1 - proba, proba])
    out = np.zeros((proba.shape[0], len(class_order)))
    for j, c in enumerate(class_orderer(classes, class_order)):
        if c is not None:
            out[:, c] = proba[:, j]
    row = out.sum(axis=1, keepdims=True)
    out = np.where(row > 0, out / np.where(row > 0, row, 1), 1.0 / len(class_order))
    return out.tolist()


def class_orderer(model_classes: list[str], class_order: list[str]) -> list[int | None]:
    """Index in ``class_order`` of each model class; classes the model saw only as integers map by position."""
    pos = {c: i for i, c in enumerate(class_order)}
    if all(c in pos for c in model_classes):
        return [pos[c] for c in model_classes]
    if len(model_classes) == len(class_order) and all(c.isdigit() for c in model_classes):
        return [int(c) for c in model_classes]
    return [pos.get(c) for c in model_classes]


def run(bundle: dict[str, Any]) -> dict[str, Any]:
    import numpy as np
    import pandas as pd

    t_start = time.time()
    scratch = Path(bundle["scratch_dir"])
    budget = float(bundle["framework_budget_seconds"])
    os.environ.setdefault("VIXANA_ENABLE_OPENROUTER", "0")
    os.environ.setdefault("VIXANA_ENABLE_ZENMUX", "0")
    if bundle.get("agents_off"):
        os.environ["VIXANA_DETERMINISTIC_AGENTS"] = "1"
    for k, v in (bundle.get("llm_env") or {}).items():
        os.environ[k] = str(v)
    from backend.llm.timeout_policy import TimeoutPolicy
    TimeoutPolicy.set_active_mode(bundle.get("timeout_mode", "benchmark"))

    log: list[dict] = []
    _instrument(log)
    sampler = _Sampler()
    cpu0 = _ollama_cpu_usec()
    sampler.start()

    task_type = {"BINARY": "binary", "MULTICLASS": "multiclass", "REGRESSION": "regression"}[bundle["task_type"]]
    metric = bundle["metric_id"]
    target = "__target__"
    train = pd.DataFrame(bundle["train_features"])
    y = pd.Series(bundle["train_targets"])
    y = y.astype(float) if task_type == "regression" else y.astype(str)
    train[target] = y.values
    test = pd.DataFrame(bundle["eval_features"])
    for c in train.columns:
        if c != target and not pd.api.types.is_numeric_dtype(train[c]):
            train[c] = train[c].astype(object)
            test[c] = test[c].astype(object)
    train.name = f"openml_{bundle['openml_task_id']}"

    _keys(scratch)
    from backend.brain.v4.ollama_brain import OllamaBrain, evict_ollama_model
    from backend.brain.v5.confirmation_outcomes import ConfirmationFailedError
    from backend.brain.v5.v5_pipeline import V5Pipeline
    from backend.governance.operator_criterion import build_operator_criterion
    from backend.brain.v5.stage2_hpo import CostFrugalAllocator

    stage = "setup"
    status, err, preds, res, conf_failed = "FAILED", None, None, {}, False
    pipeline = None
    try:
        floor = _floor(train, target, task_type, metric)
        direction = "MINIMIZE" if metric in ("log_loss", "mae", "rmse") else "MAXIMIZE"
        study = __import__("hashlib").sha256(f"openml_{bundle['openml_task_id']}_seed{bundle['seed']}".encode()).hexdigest()
        criterion = build_operator_criterion(
            metric_id=metric, study_digest=study, direction=direction, threshold_value=floor,
            evidence_ids=(f"p9c_preregistered_floor={floor}", f"dataset=openml_{bundle['openml_task_id']}",
                          f"direction={direction}"))
        trials = CostFrugalAllocator().base_trials_per_family
        brain = OllamaBrain(ollama_url=OLLAMA_BASE + "/api/generate", model_name=bundle["llm_model"],
                            fallback_model=bundle.get("llm_fallback_model", bundle["llm_model"]))
        deadline = t_start + budget
        pipeline = V5Pipeline(brain=brain, run_dir=str(scratch / "v5_run"), target_metric=0.999, config={
            "seed": int(bundle["seed"]) % (2 ** 31), "optuna_n_trials": trials, "benchmark_mode": True,
            "stage2_fidelity_ladder_enabled": True, "stage4_enabled": False, "confirmation_criterion": criterion,
            "task_type": task_type, "time_budget_sec": max(1.0, deadline - time.time()), "deadline_ts": deadline,
            "disable_regression_envelope": False,
            "stage2_hpo_max_seconds": min(float(trials * 15.0), max(30.0, budget * 0.7))})
        stage = "fit"
        try:
            res = pipeline.run(train, target_col=target) or {}
        except ConfirmationFailedError:
            conf_failed = True  # the driver's path: evaluate the best development candidate
            res = getattr(pipeline, "last_finalist_result", None) or getattr(pipeline, "best_result", None) or {}
        if not res or "pipeline" not in res:
            for alt in (getattr(pipeline, "last_finalist_result", None), getattr(pipeline, "best_result", None)):
                if isinstance(alt, dict) and "pipeline" in alt:
                    res = alt
                    break
        stage = "predict"
        if not res or "pipeline" not in res:
            raise RuntimeError("V5 returned no fitted pipeline")
        preds = _predict(pipeline, res, test, target, task_type, list(bundle["class_order"]), y)
        if bundle.get("check_placeholder"):  # smoke only: predictions must not depend on the placeholder label
            alt_y = y.iloc[::-1].reset_index(drop=True) if task_type != "regression" else y * 0 + float(y.max()) + 1.0
            p2 = _predict(pipeline, res, test, target, task_type, list(bundle["class_order"]), alt_y)
            if task_type != "regression" and not np.allclose(np.asarray(preds), np.asarray(p2)):
                raise RuntimeError("predictions depend on the placeholder target")
        status = "PENDING_INDEPENDENT_SCORING"
    except BaseException as exc:  # noqa: BLE001 - recorded, scored by the registered failure rule
        err = f"{stage}: {type(exc).__name__}: {str(exc)[:600]}"
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
    finally:
        fit_s = time.time() - t_start
        for m in {bundle["llm_model"], bundle.get("llm_fallback_model", bundle["llm_model"])}:
            try:
                evict_ollama_model(m, OLLAMA_BASE + "/api/generate")  # free the card for the next cell's GPU gate
            except Exception:
                pass
        sampler.stop.set()
        sampler.join(timeout=10)
        cpu1 = _ollama_cpu_usec()
    (scratch / "agents_call_log.jsonl").write_text("\n".join(json.dumps(r) for r in log))
    tele = {**_summary(log), "ollama_service_peak_mem_bytes": sampler.max_ollama_mem,
            "ollama_service_cpu_seconds": None if cpu0 is None or cpu1 is None else round((cpu1 - cpu0) / 1e6, 1),
            "gpu_peak_used_mib": sampler.max_gpu_mib, "sampler_samples": sampler.samples, **sampler.disturbed(),
            "fit_seconds": round(fit_s, 1), "confirmation_failed": conf_failed,
            "result_source": res.get("source") if isinstance(res, dict) else None,
            "agents_off": bool(bundle.get("agents_off")), "llm_model": bundle["llm_model"], "error": err}
    (scratch / "agents_telemetry.json").write_text(json.dumps(tele, indent=1))  # kept when the run fails too
    out: dict[str, Any] = {"status": status if preds is not None else "FAILED", "eval_row_ids": bundle["eval_row_ids"],
                           "agents_telemetry": tele}
    if preds is not None:
        out["predictions"] = preds
    if err:
        out["error"] = err
    if out["status"] == "FAILED":
        raise RuntimeError(err or "no predictions") from None
    return out
