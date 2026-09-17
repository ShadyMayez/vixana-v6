from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class KBAudit:
    def __init__(self, kb_dir: str | Path) -> None:
        self.kb_dir = Path(kb_dir)

    def run(self) -> dict[str, Any]:
        index_path = self.kb_dir / "kb_index.json"
        cards: list[dict[str, Any]] = []
        problems: list[str] = []
        if index_path.exists():
            try:
                index = json.loads(index_path.read_text(encoding="utf-8"))
                if isinstance(index, dict):
                    for item in index.get("cards", []) or []:
                        if isinstance(item, dict):
                            cards.append(
                                {
                                    "id": item.get("id", ""),
                                    "title": item.get("title", ""),
                                    "type": item.get("type", ""),
                                    "has_triggers": bool(item.get("triggers") or item.get("tags")),
                                    "path": item.get("path", ""),
                                }
                            )
                    for card_id in index.get("method_cards", []) or []:
                        cards.append({"id": str(card_id), "title": str(card_id).replace("_", " "), "type": "method", "has_triggers": True, "path": f"method_cards/{card_id}.json"})
                    for card_id in index.get("source_cards", []) or []:
                        cards.append({"id": str(card_id), "title": str(card_id).replace("_", " "), "type": "source", "has_triggers": True, "path": f"source_cards/{card_id}.json"})
            except Exception as exc:
                problems.append(f"kb_index_error: {exc}")
        else:
            problems.append("kb_index_missing")
        method_cards = sorted(str(path.relative_to(self.kb_dir)) for path in (self.kb_dir / "method_cards").glob("*.json")) if (self.kb_dir / "method_cards").exists() else []
        source_cards = sorted(str(path.relative_to(self.kb_dir)) for path in (self.kb_dir / "source_cards").glob("*.json")) if (self.kb_dir / "source_cards").exists() else []
        return {
            "kb_dir": str(self.kb_dir),
            "index_path": str(index_path),
            "card_count": len(cards),
            "method_card_count": len(method_cards),
            "source_card_count": len(source_cards),
            "cards": cards,
            "method_cards": method_cards,
            "source_cards": source_cards,
            "problems": problems,
            "recommended_fix": problems[0] if problems else "",
        }


def audit_kb(kb_dir: str | Path, output_path: str | Path) -> dict[str, Any]:
    report = KBAudit(kb_dir).run()
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
