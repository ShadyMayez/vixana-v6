"""Saving and loading a fitted predictor (``docs/research/engine_P2_contract.md`` §3, persistence).

Layout of a predictor directory:

- ``manifest.json``: engine version, sha256 of every engine source file, preset, options, problem type, metric,
  class order, column schema, timings, route, and the foundation-model checkpoints the predictor needs (name and
  sha256; the weights stay under ``artifacts/models/``).
- ``state.joblib``: the fitted state (``PrepV56``, fold models, refits, stack inputs, ensemble weights,
  temperatures, small-data prior, ICL / GPU-lane context rows).
- ``torch/<i>.pt``: each ``_TorchMLP`` network as a ``state_dict``; its constructor arguments and fitted
  preprocessing live in ``state.joblib`` (``TorchRef``).

Two objects are not picklable as fitted and are stored without changing what they compute:
- XGBoost estimators carry the fit-time wall-cap callback (a local class); a shallow copy with ``callbacks=None``
  is stored (prediction does not use callbacks).
- The TabM network's RealMLP preprocessing holds a lambda (``_robust_pre``); it is replaced by ``_robust_clip``,
  the same expression at module level.

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

import copy
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

ENGINE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = ENGINE_ROOT.parents[1]


def source_digests() -> dict[str, str]:
    """sha256 of every engine source file (``*.py`` and the packaged ``data/*.json``), by package-relative path."""
    files = sorted(p for p in ENGINE_ROOT.rglob("*")
                   if p.is_file() and "__pycache__" not in p.parts and p.suffix in (".py", ".json"))
    return {p.relative_to(ENGINE_ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def digest_drift(recorded: dict[str, str]) -> list[str]:
    """Differences between a manifest's source digests and the installed engine (empty list: identical)."""
    current = source_digests()
    out = [f"changed: {name}" for name in sorted(recorded) if name in current and current[name] != recorded[name]]
    out += [f"missing: {name}" for name in sorted(recorded) if name not in current]
    out += [f"added: {name}" for name in sorted(current) if name not in recorded]
    return out


def file_sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _robust_clip(z: Any) -> Any:
    """``_robust_pre``'s smooth clipping, the same expression as its lambda, at module level so it pickles."""
    return z / np.sqrt(1 + (z / 3) ** 2)


def _fix_lambdas(obj: Any, seen: set[int] | None = None) -> None:
    """Replace ``_robust_pre``'s clipping lambda by ``_robust_clip`` inside fitted scikit-learn objects."""
    from sklearn.preprocessing import FunctionTransformer
    seen = set() if seen is None else seen
    if id(obj) in seen:
        return
    seen.add(id(obj))
    if isinstance(obj, FunctionTransformer):
        if getattr(obj.func, "__qualname__", "") == "_robust_pre.<locals>.<lambda>":
            obj.func = _robust_clip
        return
    if isinstance(obj, (list, tuple)):
        for v in obj:
            _fix_lambdas(v, seen)
    elif isinstance(obj, dict):
        for v in obj.values():
            _fix_lambdas(v, seen)
    elif (type(obj).__module__ or "").startswith("sklearn") and hasattr(obj, "__dict__"):
        for v in vars(obj).values():
            _fix_lambdas(v, seen)


@dataclass
class TorchRef:
    """A ``_TorchMLP`` in ``state.joblib``: constructor arguments, fitted preprocessing, input width and fitted
    scalars; the network weights are ``torch/<index>.pt``."""

    index: int
    init: dict
    pre: Any
    d: int
    extra: dict


def _is_xgb(obj: Any) -> bool:
    return type(obj).__module__.startswith("xgboost") and type(obj).__name__ in ("XGBClassifier", "XGBRegressor")


def pack(obj: Any, torch_states: list) -> Any:
    """Copy of ``obj`` (nested dict / list / tuple) ready for joblib; ``_TorchMLP`` -> ``TorchRef``."""
    from .models.neural import _TorchMLP
    if isinstance(obj, _TorchMLP):
        net = obj.net
        d = int(net.scale.shape[0]) if obj.style == "tabm" else int(net[0].in_features)
        init = dict(regression=obj.regression, metric_id=obj.metric_id, k=obj.k, seed=obj.seed, threads=obj.threads,
                    epochs=obj.epochs, width=obj.width, dropout=obj.dropout, lr=obj.lr, style=obj.style,
                    members=obj.members, batch=obj.batch)
        extra = {a: getattr(obj, a) for a in ("mu", "sd") if hasattr(obj, a)}
        _fix_lambdas(obj.pre)
        torch_states.append({name: t.detach().cpu().clone() for name, t in net.state_dict().items()})
        return TorchRef(len(torch_states) - 1, init, obj.pre, d, extra)
    if _is_xgb(obj):
        stored = copy.copy(obj)
        stored.callbacks = None
        return stored
    if isinstance(obj, dict):
        return {key: pack(value, torch_states) for key, value in obj.items()}
    if isinstance(obj, list):
        return [pack(value, torch_states) for value in obj]
    if isinstance(obj, tuple):
        return tuple(pack(value, torch_states) for value in obj)
    return obj


def unpack(obj: Any, torch_states: list) -> Any:
    """Inverse of ``pack``: ``TorchRef`` -> a ``_TorchMLP`` with its network rebuilt and its weights loaded."""
    from .models.neural import _TorchMLP
    if isinstance(obj, TorchRef):
        i = obj.init
        m = _TorchMLP(obj.pre, i["regression"], i["metric_id"], i["k"], i["seed"], i["threads"], i["epochs"],
                      width=i["width"], dropout=i["dropout"], lr=i["lr"], style=i["style"], members=i["members"],
                      batch=i["batch"])
        m.net = m._net(obj.d)
        m.net.load_state_dict(torch_states[obj.index])
        m.net.eval()
        for name, value in obj.extra.items():
            setattr(m, name, value)
        return m
    if isinstance(obj, dict):
        return {key: unpack(value, torch_states) for key, value in obj.items()}
    if isinstance(obj, list):
        return [unpack(value, torch_states) for value in obj]
    if isinstance(obj, tuple):
        return tuple(unpack(value, torch_states) for value in obj)
    return obj


def write_state(directory: Path, state: dict) -> list[str]:
    """``state.joblib`` plus ``torch/<i>.pt``; returns the torch file names."""
    import joblib
    torch_states: list = []
    packed = pack(state, torch_states)
    names = []
    if torch_states:
        import torch
        (directory / "torch").mkdir(parents=True, exist_ok=True)
        for i, sd in enumerate(torch_states):
            names.append(f"torch/{i}.pt")
            torch.save(sd, directory / names[-1])
    joblib.dump(packed, directory / "state.joblib")
    return names


def read_state(directory: Path, torch_files: list[str]) -> dict:
    import joblib
    packed = joblib.load(directory / "state.joblib")
    torch_states = []
    if torch_files:
        import torch
        torch_states = [torch.load(directory / name, map_location="cpu", weights_only=True) for name in torch_files]
    return unpack(packed, torch_states)


def checkpoint_refs(core: dict) -> list[dict]:
    """Foundation-model checkpoints the fitted ensemble needs at predict time: the CPU TabICL holdout model and
    the GPU-lane members, by file name (relative to the repository) and sha256 (``None`` if absent here)."""
    from .lanes import gpu as lane
    from .models.icl import _icl_model_path
    from .core.replay import gpu_labels
    paths: list[tuple[str, Path]] = []
    if core.get("nn_hold") is not None and core["nn_hold"][0] == "icl":
        paths.append(("tabicl-cpu", Path(_icl_model_path())))
    if core.get("mode") == "ensemble":
        regression = core["task_type"] == "REGRESSION"
        for label in gpu_labels(core):
            model = label[len("gpu~"):].split("_")[0]
            if model == "kumo":
                found = sorted(p for p in lane.KUMO_DIR.rglob("*") if p.is_file()) if lane.KUMO_DIR.is_dir() else []
                paths += [(label, p) for p in found] or [(label, lane.KUMO_DIR)]
            elif model == "tabicl":
                paths.append((label, lane.TABICL_CKPT["reg" if regression else "cls"]))
            elif model == "tabdpt":
                paths.append((label, lane.TABDPT_WEIGHTS))
            elif model == "nori":
                paths.append((label, lane.NORI_CKPT))
    out = []
    for member, p in paths:
        try:
            rel = p.resolve().relative_to(REPO_ROOT).as_posix()
        except ValueError:
            rel = str(p)
        out.append({"member": member, "file": rel, "sha256": file_sha256(p)})
    return out
