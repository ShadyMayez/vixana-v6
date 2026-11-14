"""Save fitted models without engine code inside them.

The engine's own ``save`` uses cloudpickle, which stores local classes and lambdas *by value* (their bytecode and
the source file path). Three engine objects are like that, in both ``research_core_v5_5_1`` and
``research_core_v5_7`` (the frozen modules are not changed):

- ``_tabm_net.<locals>.Net`` (TabM network)      -> rebuilt at load by the frozen ``_tabm_net`` plus its weights;
- ``_fit3.<locals>._Cap`` (XGBoost wall-cap callback, training only) -> a module-level no-op callback;
- ``_robust_pre.<locals>.<lambda>`` (RealMLP clip) -> taken again from the frozen ``_robust_pre`` at load.

Every other function or class that cloudpickle would store by value makes the save refuse (fail closed), absolute
paths are stripped from the model's reporting strings, and the written file is audited before it replaces the
target: no by-value code constructors, no checkout path, no engine source paths. Files load with ``joblib.load``
(the engine's ``load``) wherever ``vixana_cli`` is importable."""

from __future__ import annotations

import importlib
import os
import pickletools
import re
import types
from pathlib import Path
from typing import Any, BinaryIO

ENGINE_MODULES = ("backend.automl.v6.research_core_v5_5_1", "backend.automl.v6.research_core_v5_7")
TABM_NET = "_tabm_net.<locals>.Net"
XGB_CAP = "_fit3.<locals>._Cap"
ROBUST_CLIP = "_robust_pre.<locals>.<lambda>"
# Globals that rebuild code from a pickle (cloudpickle by-value functions/classes, raw code objects, eval).
BY_VALUE_GLOBALS = {
    *(("cloudpickle.cloudpickle", n) for n in (
        "_builtin_type", "_make_function", "_make_skeleton_class", "_make_skeleton_enum", "_make_cell",
        "_make_empty_cell", "_function_setstate", "_class_setstate", "_enum_setstate", "_make_typevar")),
    ("types", "CodeType"), ("types", "FunctionType"), ("marshal", "loads"),
    ("builtins", "eval"), ("builtins", "exec"), ("builtins", "compile"),
}
SOURCE_PATH = re.compile(rb"(?:backend[\\/]automl|vixana_cli)[\\/][\w\\/.-]*?\.py\b")
ABSOLUTE_PATH = re.compile(r"""(?<![\w.~-])(?:~|[A-Za-z]:)?[\\/](?:[^\s\\/'"`:;,()\[\]]+[\\/])+[^\s'"`:;,()\[\]]*""")
_PACKAGE_ROOT = Path(__file__).resolve().parents[1]
CHUNK, OVERLAP = 8 * 1024 * 1024, 4096


class UnsafeModelError(Exception):
    """The model would carry code or internal paths; nothing was written."""


# ---------------------------------------------------------------- rebuilders (referenced by name in model files)
def rebuild_tabm(module: str, d: int, out: int, width: int, dropout: float, members: int, state: Any,
                 training: bool) -> Any:
    import torch

    with torch.random.fork_rng(devices=[]):  # the fresh initialisation is overwritten; keep the global RNG as is
        net = importlib.import_module(module)._tabm_net(d, out, width, dropout, members)
    net.load_state_dict(state)
    net.train(training)
    return net


def rebuild_robust_clip(module: str) -> Any:
    from sklearn.preprocessing import FunctionTransformer

    for _, est, _ in importlib.import_module(module)._robust_pre("BINARY").transformers:
        for _, step in getattr(est, "steps", []):
            if isinstance(step, FunctionTransformer):
                return step.func
    raise UnsafeModelError(f"{module}._robust_pre has no FunctionTransformer")


def noop_callback() -> Any:
    from ._xgb_noop import NoOpCallback
    return NoOpCallback()


# ---------------------------------------------------------------- pickler
def _engine_local(obj: Any, qualname: str) -> str | None:
    """The engine module when ``obj`` is that module's local object ``qualname``."""
    module = getattr(obj, "__module__", None)
    if module in ENGINE_MODULES and getattr(obj, "__qualname__", None) == qualname:
        return module
    return None


def _reduce_tabm(net: Any, module: str) -> tuple:
    import torch

    members, width, out = net.head_w.shape
    d, dropout = net.scale.shape[0], float(net.body[2].p)
    with torch.random.fork_rng(devices=[]):
        fresh = importlib.import_module(module)._tabm_net(1, 1, 1, 0.0, 1)
    cls, ref = type(net), type(fresh)
    if cls.forward.__code__ != ref.forward.__code__ or cls.__init__.__code__ != ref.__init__.__code__:
        raise UnsafeModelError(f"{module}.{TABM_NET} differs from the installed engine; refusing to save")
    if set(net.__dict__) != set(fresh.__dict__):
        raise UnsafeModelError(f"{module}.{TABM_NET} carries extra state "
                               f"{sorted(set(net.__dict__) ^ set(fresh.__dict__))}; refusing to save")
    return rebuild_tabm, (module, int(d), int(out), int(width), dropout, int(members), net.state_dict(),
                          bool(net.training))


def _pickler_class() -> type:
    import cloudpickle
    from cloudpickle import cloudpickle as cp

    by_reference = getattr(cp, "_should_pickle_by_reference", None)

    class SafePickler(cloudpickle.Pickler):
        def reducer_override(self, obj: Any) -> Any:
            if isinstance(obj, types.FunctionType):
                module = _engine_local(obj, ROBUST_CLIP)
                if module:
                    if rebuild_robust_clip(module).__code__ != obj.__code__:
                        raise UnsafeModelError(f"{module}.{ROBUST_CLIP} differs from the installed engine")
                    return rebuild_robust_clip, (module,)
            elif not isinstance(obj, type):
                module = _engine_local(type(obj), TABM_NET)
                if module:
                    return _reduce_tabm(obj, module)
                if _engine_local(type(obj), XGB_CAP):
                    return noop_callback, ()
            if isinstance(obj, (types.FunctionType, type)) and by_reference is not None and not by_reference(obj):
                name = f"{getattr(obj, '__module__', '?')}.{getattr(obj, '__qualname__', '?')}"
                raise UnsafeModelError(f"the model would carry the code of {name} by value; refusing to save")
            return super().reducer_override(obj)

    return SafePickler


# ---------------------------------------------------------------- path stripping
def strip_path(text: str) -> str:
    return ABSOLUTE_PATH.sub("<path>", text)


def _strip(obj: Any, seen: set[int]) -> Any:
    if isinstance(obj, str):
        return strip_path(obj)
    if id(obj) in seen:
        return obj
    seen.add(id(obj))
    if isinstance(obj, list):
        obj[:] = [_strip(v, seen) for v in obj]
    elif isinstance(obj, tuple):
        return type(obj)(_strip(v, seen) for v in obj) if not hasattr(obj, "_fields") else obj
    elif isinstance(obj, dict):
        for k in list(obj):
            obj[k] = _strip(obj[k], seen)
    elif hasattr(obj, "__dataclass_fields__"):
        for k in obj.__dataclass_fields__:
            if hasattr(obj, k):
                setattr(obj, k, _strip(getattr(obj, k), seen))
    return obj


def strip_paths(model: Any) -> None:
    """Strip absolute paths from the model's reporting strings: the fit report (notes, candidate failures, …), the
    prep report, the route and the CLI metadata. Data-derived strings (classes, columns, categories) and the fitted
    learners are left alone, so predictions cannot change."""
    seen: set[int] = set()
    for name in ("fit_report", "prep_report", "vixana_cli", "route", "metric_id", "task_type"):
        if name in model.__dict__:
            model.__dict__[name] = _strip(model.__dict__[name], seen)
    prep = model.__dict__.get("prep")
    if prep is not None and isinstance(getattr(prep, "report", None), dict):
        prep.report = _strip(prep.report, seen)


# ---------------------------------------------------------------- audit
def pickle_globals(stream: BinaryIO) -> set[tuple[str, str]]:
    """Every ``(module, name)`` a pickle imports, from its opcodes (nothing is loaded)."""
    found: set[tuple[str, str]] = set()
    memo: dict[int, Any] = {}
    recent: list[Any] = []
    for op, arg, _ in pickletools.genops(stream):
        name = op.name
        if name in ("SHORT_BINUNICODE", "BINUNICODE", "BINUNICODE8", "UNICODE", "SHORT_BINSTRING", "BINSTRING",
                    "STRING"):
            recent.append(arg)
        elif name == "MEMOIZE":
            memo[len(memo)] = recent[-1] if recent else None
        elif name in ("PUT", "BINPUT", "LONG_BINPUT"):
            memo[arg] = recent[-1] if recent else None
        elif name in ("GET", "BINGET", "LONG_BINGET"):
            recent.append(memo.get(arg))
        elif name in ("GLOBAL", "INST"):
            module, _, attr = str(arg).partition(" ")
            found.add((module, attr))
            recent.append(None)
        elif name == "STACK_GLOBAL":
            found.add((str(recent[-2]) if len(recent) > 1 else "?", str(recent[-1]) if recent else "?"))
            recent.append(None)
        elif name not in ("FRAME", "PROTO", "MARK", "STOP"):
            recent.append(None)
        if len(recent) > 64:
            del recent[:-8]
    return found


def internal_roots() -> list[str]:
    """Where the engine and CLI code live (a checkout or an install folder)."""
    roots = {str(_PACKAGE_ROOT)}
    try:
        roots.add(str(Path(importlib.import_module("backend.automl.vixana_core_v5_7").REPO_ROOT)))
    except Exception:  # noqa: BLE001 - the CLI root still applies
        pass
    return sorted({r for r in roots | {str(Path(r).resolve()) for r in roots} if len(r) > 1}, key=len, reverse=True)


def audit_file(path: str | Path, roots: list[str] | None = None) -> list[str]:
    """Problems that make a model file unsafe to hand out: by-value code, internal paths, engine source paths."""
    problems: list[str] = []
    with open(path, "rb") as handle:
        for module, name in sorted(pickle_globals(handle)):
            if (module, name) in BY_VALUE_GLOBALS or (module.startswith("cloudpickle") and name in
                                                      {n for _, n in BY_VALUE_GLOBALS}):
                problems.append(f"code by value: {module}.{name}")
    needles = [r.encode() for r in (internal_roots() if roots is None else roots)]
    hits: set[str] = set()
    with open(path, "rb") as handle:
        tail = b""
        while chunk := handle.read(CHUNK):
            window = tail + chunk
            hits.update(f"internal path {n.decode()!r}" for n in needles if n in window)
            hits.update(f"engine source path {m.group(0).decode(errors='replace')!r}"
                        for m in SOURCE_PATH.finditer(window))
            tail = window[-OVERLAP:]
    return problems + sorted(hits)


# ---------------------------------------------------------------- save
def save_object(obj: Any, path: str | Path) -> Path:
    """Pickle ``obj`` with the engine's local objects by name; refuse by-value code; audit before replacing ``path``."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with tmp.open("wb") as handle:
            _pickler_class()(handle).dump(obj)
        problems = audit_file(tmp)
        if problems:
            raise UnsafeModelError("refusing to save: " + "; ".join(problems[:5]))
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def save_model(model: Any, path: str | Path) -> Path:
    strip_paths(model)
    return save_object(model, path)
