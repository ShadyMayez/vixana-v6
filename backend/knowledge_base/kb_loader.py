from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml


class KBLoader:
    def __init__(self, base_dir: str | Path) -> None:
        self.base_dir = Path(base_dir)
        self.method_dir = self.base_dir / "method_cards"
        self.source_dir = self.base_dir / "source_cards"
        self.index_path = self.base_dir / "kb_index.json"
        self.source_registry_path = self.base_dir / "source_registry.json"

    def load_index(self) -> dict[str, Any]:
        return json.loads(self.index_path.read_text(encoding="utf-8"))

    def load_method_cards(self) -> list[dict[str, Any]]:
        index = self.load_index()
        return [self._load_yaml(self.method_dir / f"{name}.yaml") for name in index.get("method_cards", [])]

    def load_source_cards(self) -> list[dict[str, Any]]:
        index = self.load_index()
        return [self._load_yaml(self.source_dir / f"{name}.yaml") for name in index.get("source_cards", [])]

    def load_source_registry(self) -> list[dict[str, Any]]:
        return json.loads(self.source_registry_path.read_text(encoding="utf-8"))

    def _load_yaml(self, path: Path) -> dict[str, Any]:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}

