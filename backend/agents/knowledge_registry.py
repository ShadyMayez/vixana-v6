from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def pydantic_validate(model_cls, payload: dict[str, Any]):
    if hasattr(model_cls, "model_validate"):
        return model_cls.model_validate(payload)
    return model_cls.parse_obj(payload)


def pydantic_dump(model) -> dict[str, Any]:
    if hasattr(model, "model_dump"):
        return model.model_dump()
    return model.dict()


class KnowledgeRegistry:
    """Loads prompt and registry assets used by Sherlock-related agents."""

    def __init__(self, base_dir: str | Path) -> None:
        self.base_dir = Path(base_dir)
        self.prompts_dir = self.base_dir / "prompts"
        self.registries_dir = self.base_dir / "registries"

    def load_prompt(self, filename: str) -> str:
        path = self.prompts_dir / filename
        if not path.exists():
            return ""
        return path.read_text(encoding="utf-8")

    def load_registry(self, filename: str) -> dict[str, Any]:
        path = self.registries_dir / filename
        if not path.exists():
            return {}
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    def processing_registry(self) -> dict[str, Any]:
        return self.load_registry("processing_registry.yaml")

    def model_registry(self) -> dict[str, Any]:
        return self.load_registry("model_registry.yaml")

    def timeseries_registry(self) -> dict[str, Any]:
        return self.load_registry("timeseries_registry.yaml")

    def search_sources(self) -> dict[str, Any]:
        return self.load_registry("search_sources.yaml")

    def plateau_strategies(self) -> dict[str, Any]:
        return self.load_registry("plateau_strategies.yaml")
