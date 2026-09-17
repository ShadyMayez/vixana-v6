from __future__ import annotations

import importlib.util
import os
from typing import Protocol

from .state import BrainV2State


class BrainStage(Protocol):
    def run(self, state: BrainV2State) -> BrainV2State: ...


class BrainGraphNode(Protocol):
    def run(self, state: BrainV2State) -> BrainV2State: ...


class BrainRunner(Protocol):
    def run(self, state: BrainV2State) -> BrainV2State: ...


class DeterministicBrainRunner:
    name = "deterministic"

    def __init__(self, stage_a: BrainStage, stage_b: BrainStage, stage_c: BrainStage | None = None) -> None:
        self.stage_a = stage_a
        self.stage_b = stage_b
        self.stage_c = stage_c

    def run(self, state: BrainV2State) -> BrainV2State:
        state.status["brain_runner"] = self.name
        state.status["langgraph_fallback_used"] = False
        for label, stage in self._stages():
            state = stage.run(state)
            state.checkpoint(label)
        return state

    def _stages(self) -> list[tuple[str, BrainStage]]:
        stages: list[tuple[str, BrainStage]] = [("stage_1_data_reasoning", self.stage_a), ("stage_2_modeling", self.stage_b)]
        if self.stage_c is not None:
            stages.append(("stage_3_advanced_lab", self.stage_c))
        return stages


class LangGraphBrainRunner:
    name = "langgraph"

    def __init__(self, stage_a: BrainStage, stage_b: BrainStage, stage_c: BrainStage | None = None, fallback: DeterministicBrainRunner | None = None) -> None:
        self.stage_a = stage_a
        self.stage_b = stage_b
        self.stage_c = stage_c
        self.fallback = fallback or DeterministicBrainRunner(stage_a, stage_b, stage_c)
        self.available = importlib.util.find_spec("langgraph") is not None

    def run(self, state: BrainV2State) -> BrainV2State:
        state.status["langgraph_enabled"] = True
        state.status["langgraph_available"] = self.available
        if not self.available:
            state.status["brain_runner"] = "deterministic"
            state.status["langgraph_fallback_used"] = True
            state.status["graph_runner_unavailable_reason"] = "langgraph_package_not_installed"
            for label, stage in self.fallback._stages():
                state = stage.run(state)
                state.checkpoint(label)
            return state

        # LangGraph stays optional. The same deterministic node contract is used
        # until a full graph dependency is deliberately enabled and tested.
        state.status["brain_runner"] = self.name
        state.status["langgraph_fallback_used"] = False
        for label, stage in self.fallback._stages():
            state = stage.run(state)
            state.checkpoint(label)
        return state


def graph_runtime_status(langgraph_enabled: bool | None = None) -> dict[str, object]:
    enabled = (
        os.getenv("VIXANA_LANGGRAPH_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
        if langgraph_enabled is None
        else bool(langgraph_enabled)
    )
    available = importlib.util.find_spec("langgraph") is not None
    return {
        "langgraph_enabled": enabled,
        "langgraph_available": available,
        "langgraph_fallback_used": bool(enabled and not available),
        "brain_runner": "langgraph" if enabled and available else "deterministic",
        "graph_runner_unavailable_reason": "langgraph_package_not_installed" if enabled and not available else "",
    }


def select_brain_runner(stage_a: BrainStage, stage_b: BrainStage, stage_c: BrainStage | None = None, *, langgraph_enabled: bool | None = None) -> BrainRunner:
    status = graph_runtime_status(langgraph_enabled)
    if status["langgraph_enabled"]:
        return LangGraphBrainRunner(stage_a, stage_b, stage_c)
    return DeterministicBrainRunner(stage_a, stage_b, stage_c)
