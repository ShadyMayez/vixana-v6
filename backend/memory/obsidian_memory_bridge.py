from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ObsidianWriteResult:
    path: str
    note_type: str
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ObsidianMemoryBridge:
    def __init__(self, vault_root: Path | None = None) -> None:
        self.vault_root = vault_root or Path("obsidian_vault") / "Vixana"

    def write_run_summary_markdown(self, run_id: str, summary: dict[str, Any]) -> ObsidianWriteResult:
        return self._write("Runs", f"{run_id}-summary.md", "run_summary", run_id, summary)

    def write_failure_postmortem_markdown(self, run_id: str, summary: dict[str, Any]) -> ObsidianWriteResult:
        return self._write("Failures", f"{run_id}-postmortem.md", "failure_postmortem", run_id, summary)

    def write_boostable_card_markdown(self, boostable_id: str, summary: dict[str, Any]) -> ObsidianWriteResult:
        return self._write("Boostables", f"{_slug(boostable_id)}.md", "boostable_card", boostable_id, summary)

    def write_stage3_lab_note_markdown(self, run_id: str, summary: dict[str, Any]) -> ObsidianWriteResult:
        return self._write("Stage3", f"{run_id}-stage3.md", "stage3_lab_note", run_id, summary)

    def _write(self, folder: str, filename: str, note_type: str, title: str, summary: dict[str, Any]) -> ObsidianWriteResult:
        root = self.vault_root / folder
        root.mkdir(parents=True, exist_ok=True)
        path = root / filename
        warnings: list[str] = []
        safe_summary = _sanitize_summary(summary, warnings)
        lines = [
            f"# {title}",
            "",
            f"- note_type: {note_type}",
            f"- created_at: {datetime.now(timezone.utc).isoformat()}",
            "",
            "## Summary",
            "",
        ]
        for key, value in safe_summary.items():
            lines.append(f"- **{key}**: {value}")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return ObsidianWriteResult(path=str(path), note_type=note_type, warnings=warnings)


def write_run_summary_markdown(run_id: str, summary: dict[str, Any], vault_root: Path | None = None) -> ObsidianWriteResult:
    return ObsidianMemoryBridge(vault_root).write_run_summary_markdown(run_id, summary)


def write_failure_postmortem_markdown(run_id: str, summary: dict[str, Any], vault_root: Path | None = None) -> ObsidianWriteResult:
    return ObsidianMemoryBridge(vault_root).write_failure_postmortem_markdown(run_id, summary)


def write_boostable_card_markdown(boostable_id: str, summary: dict[str, Any], vault_root: Path | None = None) -> ObsidianWriteResult:
    return ObsidianMemoryBridge(vault_root).write_boostable_card_markdown(boostable_id, summary)


def write_stage3_lab_note_markdown(run_id: str, summary: dict[str, Any], vault_root: Path | None = None) -> ObsidianWriteResult:
    return ObsidianMemoryBridge(vault_root).write_stage3_lab_note_markdown(run_id, summary)


def _sanitize_summary(summary: dict[str, Any], warnings: list[str]) -> dict[str, str]:
    safe: dict[str, str] = {}
    for key, value in summary.items():
        text = str(value)
        if re.search(r"(/home/|/Users/|C:\\|api[_-]?key|token|password|secret)", text, re.I):
            warnings.append(f"Redacted sensitive-looking value for {key}.")
            text = "[redacted]"
        safe[str(key)] = text[:1000]
    return safe


def _slug(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]+", "-", value).strip("-") or "boostable"

