from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .awareness_sanitizer import sanitize_awareness_value
from .schemas import AwarenessMemorySnapshot


class AwarenessMemory:
    def __init__(self, output_dir: str | Path) -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, name: str) -> Path:
        return self.output_dir / name

    def _write_json(self, name: str, payload: dict[str, Any]) -> Path:
        path = self._path(name)
        path.write_text(json.dumps(sanitize_awareness_value(payload), indent=2), encoding="utf-8")
        return path

    def _append_jsonl(self, name: str, payload: dict[str, Any]) -> Path:
        path = self._path(name)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(sanitize_awareness_value(payload), ensure_ascii=False, sort_keys=True))
            handle.write("\n")
        return path

    def write_awareness_snapshot(self, snapshot: AwarenessMemorySnapshot) -> Path:
        return self._write_json("awareness_memory_snapshot.json", snapshot.to_dict())

    def read_latest_awareness_snapshot(self) -> dict[str, Any]:
        path = self._path("awareness_memory_snapshot.json")
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    def write_agent_decision(self, payload: dict[str, Any]) -> Path:
        return self._append_jsonl("agent_awareness_decisions.jsonl", payload)

    def read_agent_decisions(self) -> list[dict[str, Any]]:
        path = self._path("agent_awareness_decisions.jsonl")
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def write_governor_decision(self, payload: dict[str, Any]) -> Path:
        return self._write_json("task_awareness_decision.json", payload)

    def read_governor_decision(self) -> dict[str, Any]:
        path = self._path("task_awareness_decision.json")
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    def write_report(self, payload: dict[str, Any]) -> Path:
        return self._write_json("task_awareness_report.json", payload)

    def write_brief(self, payload: dict[str, Any]) -> Path:
        return self._write_json("god_supervisor_awareness_brief.json", payload)

    def write_big_awareness_board(self, payload: dict[str, Any]) -> Path:
        return self._write_json("big_awareness_board.json", payload)

    def write_agent_proposals(self, payload: dict[str, Any]) -> Path:
        return self._write_json("agent_proposals.json", payload)

    def append_team_deliberation_round(self, payload: dict[str, Any]) -> Path:
        return self._append_jsonl("team_deliberation_rounds.jsonl", payload)

    def write_team_consensus(self, payload: dict[str, Any]) -> Path:
        return self._write_json("team_consensus_decision.json", payload)

    def write_god_supervisor_decision(self, payload: dict[str, Any]) -> Path:
        return self._write_json("god_supervisor_decision.json", payload)

    def write_coding_agent_report(self, payload: dict[str, Any]) -> Path:
        return self._write_json("coding_agent_patch_report.json", payload)

    def write_registry_snapshot(self, payload: dict[str, Any]) -> Path:
        return self._write_json("skill_hypothesis_registry.json", payload)

    def write_failure_catalog_snapshot(self, payload: dict[str, Any]) -> Path:
        return self._write_json("failure_mode_catalog_snapshot.json", payload)

    def write_evidence(self, payload: dict[str, Any]) -> Path:
        return self._append_jsonl("awareness_evidence.jsonl", payload)
