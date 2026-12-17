"""V6.0 run receipt (docs/research/vixana_core_v6_0_spec.md §5.1).

A ``Receipt`` is created by ``compat`` for every V6 arm, passed to the core (``receipt=``) and written to
``<scratch_dir>/v6_receipt.json`` after each phase, by atomic rename, so it survives a kill of the run. A sampler
thread records the resident memory of this process and its children every 0.2 s (``/proc``) and the GPU memory in use
every 0.5 s (NVML, when available). A receipt never changes a prediction: the core only calls ``phase``, ``member``,
``best`` and ``event``, which record and return nothing.

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Iterable, Mapping

PHASES = ("prep", "icl_holdout", "screen", "priority_net", "l1", "extras", "lane_collect", "l2", "repeat_fill",
          "select", "refit_seeds", "calibrate")
EVENTS = ("fallback", "lane_kill", "lane_deadline", "alone_fallback", "infeasible_plan", "lane_off_rule")
RSS_PERIOD, VRAM_PERIOD = 0.2, 0.5


def _children(pid: int) -> list[int]:
    out, todo = [], [pid]
    while todo:
        p = todo.pop()
        try:
            for task in os.listdir(f"/proc/{p}/task"):
                with open(f"/proc/{p}/task/{task}/children") as fh:
                    kids = [int(x) for x in fh.read().split()]
                out += kids
                todo += kids
        except (FileNotFoundError, ProcessLookupError, PermissionError, NotADirectoryError):
            continue
    return out


def _rss_bytes(pid: int) -> int:
    try:
        with open(f"/proc/{pid}/status") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        pass
    return 0


def tree_rss_bytes(pid: int | None = None) -> int:
    """Resident memory of ``pid`` (default: this process) and all its descendants."""
    pid = pid or os.getpid()
    return _rss_bytes(pid) + sum(_rss_bytes(c) for c in _children(pid))


class _Nvml:
    def __init__(self) -> None:
        self.handle = None
        try:
            import pynvml
            pynvml.nvmlInit()
            self.pynvml, self.handle = pynvml, pynvml.nvmlDeviceGetHandleByIndex(0)
        except Exception:  # noqa: BLE001 - no driver / no package: no VRAM samples
            self.handle = None

    def used_mb(self) -> float:
        if self.handle is None:
            return 0.0
        try:
            return self.pynvml.nvmlDeviceGetMemoryInfo(self.handle).used / 2**20
        except Exception:  # noqa: BLE001
            return 0.0

    def close(self) -> None:
        if self.handle is not None:
            try:
                self.pynvml.nvmlShutdown()
            except Exception:  # noqa: BLE001
                pass


class Receipt:
    """See the module docstring. ``path`` None keeps the receipt in memory only (tests, the app)."""

    def __init__(self, path: str | Path | None, *, engine_version: str, cap_mb: int = 0, budget_s: float | None = None,
                 sample: bool = True) -> None:
        self.path = Path(path) if path else None
        self.t0 = time.perf_counter()
        self.data: dict[str, Any] = {
            "engine_version": engine_version, "shape": {}, "cap_mb": int(cap_mb or 0), "budget_s": budget_s,
            "plan_frozen": {}, "plan_chosen": {}, "predicted": {"anon_p90_mb": 0.0, "lane_s": 0.0, "icl_s": 0.0},
            "phases": [], "members": [], "screen_scores": {}, "best_so_far": [], "final_oof": None,
            "lane_rss_peak_mb": 0.0, "lane_context": {}, "events": []}
        self._lock = threading.Lock()
        self._peak_rss = self._peak_vram = 0.0
        self._stop = threading.Event()
        self._thread = None
        if sample:
            self._thread = threading.Thread(target=self._sample, name="v6-receipt-sampler", daemon=True)
            self._thread.start()

    # ------------------------------------------------------------------ sampling
    def _sample(self) -> None:
        nvml, next_vram = _Nvml(), 0.0
        try:
            while not self._stop.wait(RSS_PERIOD):
                rss = tree_rss_bytes() / 2**20
                now = time.perf_counter()
                vram = None
                if now >= next_vram:
                    vram, next_vram = nvml.used_mb(), now + VRAM_PERIOD
                with self._lock:
                    self._peak_rss = max(self._peak_rss, rss)
                    if vram is not None:
                        self._peak_vram = max(self._peak_vram, vram)
        finally:
            nvml.close()

    def _now(self) -> float:
        return round(time.perf_counter() - self.t0, 3)

    # ------------------------------------------------------------------ recording (never affects predictions)
    def set(self, **fields: Any) -> None:
        with self._lock:
            self.data.update(fields)

    def merge(self, field: str, values: dict) -> None:
        """Update a dict field (``shape``, ``plan_frozen``, ``plan_chosen``, ``lane_context``) without replacing it."""
        with self._lock:
            self.data.setdefault(field, {}).update(values)

    def phase(self, name: str) -> None:
        """Close the open phase (its peaks since it opened) and open ``name``; the file is written at each change."""
        if name not in PHASES:
            raise ValueError(f"unknown phase {name!r}")
        with self._lock:
            now = self._now()
            if self.data["phases"] and self.data["phases"][-1]["end_s"] is None:
                self._close_phase(now)
            self.data["phases"].append({"name": name, "start_s": now, "end_s": None, "peak_rss_mb": 0.0,
                                        "peak_vram_mb": 0.0})
            self._peak_rss = self._peak_vram = 0.0
        self.write()

    def _close_phase(self, now: float) -> None:
        last = self.data["phases"][-1]
        last.update(end_s=now, peak_rss_mb=round(max(self._peak_rss, tree_rss_bytes() / 2**20), 1),
                    peak_vram_mb=round(self._peak_vram, 1))

    def event(self, what: str, **detail: Any) -> None:
        if what not in EVENTS:
            raise ValueError(f"unknown event {what!r}")
        with self._lock:
            self.data["events"].append({"t_s": self._now(), "what": what, **detail})
        self.write()

    def best(self, score: float) -> None:
        with self._lock:
            self.data["best_so_far"].append([self._now(), float(score)])

    def members(self, candidates: Iterable[Any], family: Mapping[str, str], external: Iterable[str] = ()) -> None:
        external = set(external)
        rows = []
        for c in candidates:
            status = {"COMPLETED": "completed", "FAILED": "failed"}.get(c.status)
            if status is None:
                status = "plan_skipped" if c.failure == "PLAN_SKIPPED" else "skipped"
            rows.append({"name": c.learner, "family": family.get(c.learner, c.learner), "status": status,
                         "seconds": round(c.seconds, 3), "oof_score": c.score, "lane": c.learner in external,
                         "failure": c.failure})
        with self._lock:
            self.data["members"] = rows

    def finish(self, final_oof: float | None) -> None:
        with self._lock:
            if self.data["phases"] and self.data["phases"][-1]["end_s"] is None:
                self._close_phase(self._now())
            self.data["final_oof"] = final_oof
            self.data["wall_s"] = self._now()
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        self.write()

    # ------------------------------------------------------------------ file
    def write(self) -> None:
        if self.path is None:
            return
        with self._lock:
            text = json.dumps(self.data, default=str)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(text)
        os.replace(tmp, self.path)


class NullReceipt:
    """The receipt of a run without receipts: every call does nothing."""

    def __getattr__(self, name: str) -> Any:
        return lambda *a, **k: None
