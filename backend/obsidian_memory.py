from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.runtime_paths import load_operational_paths


class ObsidianMemory:
    """Small local bridge to the user's Obsidian memory vault.

    This intentionally avoids SDK calls. It reads local markdown hints and appends
    compact Vixana run lessons that future local agents can scan.
    """

    def __init__(self, vault_dir: str | Path | None = None) -> None:
        self.vault_dir = Path(vault_dir) if vault_dir is not None else load_operational_paths().obsidian_vault
        self.memory_dir = self.vault_dir / "Memory"
        self.session_notes = self.memory_dir / "Session-Notes.md"
        self.vixana_notes = self.memory_dir / "Vixana-Agent-Memory.md"
        self.last_diagnostics: dict[str, Any] = {
            "obsidian_available": False,
            "obsidian_path": str(self.vault_dir),
            "obsidian_matches_count": 0,
            "obsidian_last_error": "",
        }

    def available(self) -> bool:
        return self.vault_dir.exists() and self.memory_dir.exists()

    def recall(self, profile: dict[str, Any], limit: int = 6) -> list[dict[str, Any]]:
        available = self.available()
        self.last_diagnostics = {
            "obsidian_available": available,
            "obsidian_path": str(self.vault_dir),
            "obsidian_matches_count": 0,
            "obsidian_last_error": "",
        }
        if not available:
            return []
        try:
            terms = {
                "vixana",
                "automl",
                "swarm",
                "stuck",
                "plateau",
                "accuracy",
                str(profile.get("task_type", "")).lower(),
            }
            if profile.get("high_cardinality_cols"):
                terms.add("categorical")
            if profile.get("time_series_profile", {}).get("is_time_series") or profile.get("datetime_cols"):
                terms.add("time")
            matches: list[dict[str, Any]] = []
            for path in [self.vixana_notes, self.session_notes, self.vault_dir / "Memory" / "USER.md", self.vault_dir / "knowledge" / "index.md"]:
                if not path.exists():
                    continue
                text = path.read_text(encoding="utf-8", errors="ignore")
                lowered = text.lower()
                score = sum(1 for term in terms if term and term in lowered)
                if score <= 0:
                    continue
                snippets = [
                    line.strip()
                    for line in text.splitlines()
                    if any(term in line.lower() for term in terms if term)
                ][:4]
                matches.append(
                    {
                        "source": str(path),
                        "score": score,
                        "snippets": snippets,
                    }
                )
            matches.sort(key=lambda item: item["score"], reverse=True)
            matches = matches[:limit]
            self.last_diagnostics["obsidian_matches_count"] = len(matches)
            return matches
        except Exception as exc:
            self.last_diagnostics["obsidian_last_error"] = str(exc)
            return []

    def append_run_lesson(
        self,
        *,
        run_id: str,
        profile: dict[str, Any],
        pipeline_config: dict[str, Any],
        metrics: dict[str, Any],
        outcome: dict[str, Any],
        plateau_events: list[dict[str, Any]],
    ) -> str:
        if not self.available():
            self.last_diagnostics = {
                "obsidian_available": False,
                "obsidian_path": str(self.vault_dir),
                "obsidian_matches_count": self.last_diagnostics.get("obsidian_matches_count", 0),
                "obsidian_last_error": "vault_unavailable",
            }
            return ""
        try:
            self.memory_dir.mkdir(parents=True, exist_ok=True)
            if not self.vixana_notes.exists():
                self.vixana_notes.write_text("# Vixana Agent Memory\n\n", encoding="utf-8")
            metric_name = "accuracy" if profile.get("task_type") == "classification" else "r2"
            metric_value = float(metrics.get(metric_name, pipeline_config.get("score", 0.0)) or 0.0)
            latest_plateau = plateau_events[-1] if plateau_events else {}
            now = datetime.now(timezone.utc).isoformat()
            lines = [
                f"## {now} - {run_id}",
                "",
                f"- Task: {profile.get('task_type', 'unknown')} rows={profile.get('n_rows')} cols={profile.get('n_cols')} target={profile.get('target_col', '')}",
                f"- Best pipeline: {pipeline_config.get('preprocessor', 'unknown')} + {pipeline_config.get('model', 'unknown')}",
                f"- Metric: {metric_name}={metric_value:.4f}",
                f"- Outcome: {outcome.get('final_status', 'unknown')} stop_reason={outcome.get('stop_reason', '')}",
            ]
            if latest_plateau:
                lines.append(
                    f"- Latest swarm stage: {latest_plateau.get('active_swarm_stage', '')} selected_skill={latest_plateau.get('selected_skill', '')}"
                )
                if latest_plateau.get("new_hypotheses"):
                    names = [item.get("name", item.get("model", "")) for item in latest_plateau["new_hypotheses"][:4]]
                    lines.append(f"- Next hypotheses: {', '.join(name for name in names if name)}")
            lines.append("")
            with self.vixana_notes.open("a", encoding="utf-8") as handle:
                handle.write("\n".join(lines))
                handle.write("\n")
            self.last_diagnostics.update({"obsidian_available": True, "obsidian_path": str(self.vault_dir), "obsidian_last_error": ""})
            return str(self.vixana_notes)
        except Exception as exc:
            self.last_diagnostics["obsidian_last_error"] = str(exc)
            return ""
