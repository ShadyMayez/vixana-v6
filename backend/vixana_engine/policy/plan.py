"""``Plan``, ``Shape`` and the plan layer (spec §3.1). With ``mode="off"`` and no ``plan_override`` every function
returns the frozen values and leaves its input unchanged, so the frozen code path runs."""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

MODES = ("off", "prior", "learned")
LANE_MODES = ("off", "ensemble", "alone")


@dataclass(frozen=True)
class Shape:
    """P1a: from the raw bundle; P1b: from the prepared feature dict (before ``_frame``)."""
    rows: int
    cols: int
    task: str
    classes: int
    cat_share: float
    vram_gib: float = 0.0


@dataclass(frozen=True)
class Plan:
    icl: bool | None                       # None on lines without the option
    lane_mode: str                         # "off" | "ensemble" | "alone"
    lane_context_rows: int | None          # resolved context (None = no lane)
    split: tuple[float, ...]               # classification (screen, l1, l2_end); regression (cv_fraction,)
    members: tuple[str, ...] | None = None  # allowed member names or families; None = frozen
    drop_priority: bool = False

    def as_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


def _non_numeric_share(features: Mapping[str, Sequence[Any]]) -> float:
    if not features:
        return 0.0
    def is_num(col: Sequence[Any]) -> bool:
        for v in col:
            if v is None:
                continue
            return isinstance(v, (int, float)) and not isinstance(v, bool)
        return True
    return sum(0 if is_num(c) else 1 for c in features.values()) / len(features)


def shape_from_features(features: Mapping[str, Sequence[Any]], targets: Sequence[Any], class_order: Sequence[str],
                        task: str, vram_gib: float = 0.0) -> Shape:
    """Shape of a harness column dict (numbers as floats, everything else as strings, ``None`` for missing)."""
    return Shape(rows=len(targets), cols=len(features), task=task,
                 classes=1 if task == "REGRESSION" else len(class_order),
                 cat_share=_non_numeric_share(features), vram_gib=vram_gib)


def shape_from_bundle(bundle: Mapping[str, Any]) -> Shape:
    return shape_from_features(bundle["train_features"], bundle["train_targets"], bundle.get("class_order", ()),
                               bundle["task_type"], nvml_total_gib())


def nvml_total_gib() -> float:
    """Total VRAM of GPU 0 in GiB through NVML (no CUDA call in this process); 0.0 when unavailable."""
    try:
        import pynvml  # nvidia-ml-py
        pynvml.nvmlInit()
        try:
            return pynvml.nvmlDeviceGetMemoryInfo(pynvml.nvmlDeviceGetHandleByIndex(0)).total / 2**30
        finally:
            pynvml.nvmlShutdown()
    except Exception:  # noqa: BLE001 - no driver / no package: no GPU default
        return 0.0


def nvml_context_default(vram_gib: float) -> int:
    """``lanes.gpu.vram_defaults`` thresholds (GiB), applied to the NVML total."""
    if vram_gib < 6:
        return 8000
    if vram_gib < 16:
        return 20000
    return 50000


def _split_of(task: str, opts: Mapping[str, Any], defaults: Any) -> tuple[float, ...]:
    if task == "REGRESSION":
        return (float(opts.get("cv_fraction", defaults.cv_fraction)),)
    return (float(opts.get("screen_fraction", defaults.screen_fraction)),
            float(opts.get("l1_fraction", defaults.l1_fraction)), float(opts.get("l2_end", defaults.l2_end)))


def frozen_plan(task: str, route_opts: Mapping[str, Any], gpu_opts: Mapping[str, Any] | None, shape: Shape,
                lane: bool) -> Plan:
    """The plan the frozen arm runs: preset ``icl``, the preset's lane (resolved context = ``_lane_guard``'s value
    if set, else the NVML default), preset split, frozen member order."""
    from ..config import ClassificationConfig, RegressionConfig
    defaults = RegressionConfig() if task == "REGRESSION" else ClassificationConfig()
    icl = None if task == "REGRESSION" else bool(route_opts.get("icl", defaults.icl))
    gpu_opts = gpu_opts or {}
    has_lane = lane and bool(gpu_opts.get("gpu_members"))
    ctx = (int(gpu_opts.get("gpu_context_rows") or 0) or nvml_context_default(shape.vram_gib)) if has_lane else None
    return Plan(icl=icl, lane_mode="ensemble" if has_lane else "off", lane_context_rows=ctx,
                split=_split_of(task, route_opts, defaults))


def _override(plan: Plan, override: Mapping[str, Any] | None) -> Plan:
    if not override:
        return plan
    fields = {f.name for f in dataclasses.fields(Plan)}
    unknown = set(override) - fields
    if unknown:
        raise ValueError(f"unknown plan_override fields: {sorted(unknown)}")
    vals = dict(override)
    for key in ("split", "members"):
        if vals.get(key) is not None:
            vals[key] = tuple(vals[key])
    return dataclasses.replace(plan, **vals)


def _check_mode(mode: str) -> None:
    if mode not in MODES:
        raise ValueError(f"policy_mode must be one of {MODES}, got {mode!r}")
    if mode != "off":
        raise NotImplementedError("policy modes 'prior' and 'learned' arrive in V6 build step 7 (choose.py)")


def choose_p1a(task: str, route_opts: Mapping[str, Any], gpu_opts: Mapping[str, Any] | None, shape: Shape,
               cap_mb: int, budget: float | None, mode: str, override: Mapping[str, Any] | None = None) -> Plan:
    """P1a (compat, G line, after ``_lane_guard``): lane mode and context."""
    plan = frozen_plan(task, route_opts, gpu_opts, shape, lane=True)
    if override:
        keys = {k: v for k, v in override.items() if k in ("lane_mode", "lane_context_rows")}
        if keys.get("lane_context_rows") == "half":  # D0 grid: half of the resolved context (spec §1 "half")
            keys["lane_context_rows"] = max(1, (plan.lane_context_rows or 0) // 2) if plan.lane_context_rows else None
        return _override(plan, keys)
    _check_mode(mode)
    return plan


def apply_p1a(gpu_opts: Mapping[str, Any], route_opts: Mapping[str, Any], plan: Plan,
              frozen: Plan) -> tuple[dict[str, Any], dict[str, Any]]:
    """Write a P1a plan into the ``gpu`` and route option blocks. A plan equal to the frozen one changes nothing
    (the frozen blocks are returned as they are, so the route and record stay identical)."""
    gpu, route = dict(gpu_opts), dict(route_opts)
    if (plan.lane_mode, plan.lane_context_rows) == (frozen.lane_mode, frozen.lane_context_rows):
        return gpu, route
    if plan.lane_mode not in LANE_MODES:
        raise ValueError(f"lane_mode must be one of {LANE_MODES}")
    if plan.lane_mode == "off":
        gpu["gpu_members"] = []
    else:
        if plan.lane_context_rows and plan.lane_context_rows != frozen.lane_context_rows:
            gpu["gpu_context_rows"] = int(min(plan.lane_context_rows, frozen.lane_context_rows or math.inf))
        if plan.lane_mode == "alone":
            route["lane_final"] = "alone"
    return gpu, route


def choose_p1b(config: Any, shape: Shape, mode: str) -> Any:
    """P1b (core, first, before any deadline): ``icl`` and the split. Returns ``config`` itself when nothing
    changes (policy off, no override)."""
    override = config.plan_override or {}
    keys = {k: v for k, v in override.items() if k in ("icl", "split", "members", "drop_priority")}
    if not keys:
        _check_mode(mode)
        return config
    changes: dict[str, Any] = {}
    if keys.get("members") is not None:  # the D0 grid forces a member set through the override
        changes["member_plan"] = tuple(keys["members"])
    if keys.get("drop_priority") is not None:
        changes["drop_priority"] = bool(keys["drop_priority"])
    if "icl" in keys and keys["icl"] is not None and shape.task != "REGRESSION":
        changes["icl"] = bool(keys["icl"])
    if keys.get("split") is not None:
        split = tuple(float(x) for x in keys["split"])
        if shape.task == "REGRESSION":
            changes["cv_fraction"] = split[0]
        else:
            changes["screen_fraction"], changes["l1_fraction"], changes["l2_end"] = split
    return dataclasses.replace(config, **changes) if changes else config


def member_allowed(name: str, family: str, member_plan: Sequence[str] | None) -> bool:
    """``member_plan`` holds allowed member names and/or families (``specs[name][0]``); None = all."""
    return member_plan is None or name in member_plan or family in member_plan


def choose_p2(config: Any, ranked: list[str], screened: Mapping[str, float], fit_s: Mapping[str, float],
              mode: str) -> list[str]:
    """P2 (end of the screen): the order that replaces ``ranked``. Policy off: ``ranked`` unchanged (any
    ``member_plan`` filter is applied by the core before and after this call)."""
    if mode == "off" or config.plan_override:
        return list(ranked)
    _check_mode(mode)
    return list(ranked)
