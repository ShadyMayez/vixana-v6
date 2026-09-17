from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

from .kb_retriever import KBRetriever
from .kb_synthesizer import KBSynthesizer


class KBRuntime:
    def __init__(self, base_dir: str | Path) -> None:
        self.base_dir = Path(base_dir)
        self.retriever = KBRetriever(str(self.base_dir))
        self.synthesizer = KBSynthesizer()

    def available_libraries(self) -> list[str]:
        packages = [
            "catboost",
            "lightgbm",
            "xgboost",
            "autogluon",
            "tabpfn",
            "cleanlab",
            "imblearn",
            "featuretools",
            "tsfresh",
            "optuna",
            "ray",
            "keras_tuner",
        ]
        available = []
        for package in packages:
            try:
                importlib.import_module(package)
                available.append(package if package != "imblearn" else "imbalanced_learn")
            except Exception:
                continue
        return available

    def query(self, context: dict[str, Any], moment: str) -> dict[str, Any]:
        merged = dict(context)
        merged["available_libraries"] = merged.get("available_libraries") or self.available_libraries()
        retrieval = self.retriever.retrieve(merged)
        synthesis = self.synthesizer.synthesize(retrieval, merged)
        return {"moment": moment, "retrieval": retrieval, "synthesis": synthesis}

