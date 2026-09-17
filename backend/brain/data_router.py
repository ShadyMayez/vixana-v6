from __future__ import annotations

import os
from typing import Any


FUTURE_BRANCHES = {"text", "image", "multimodal", "timeseries"}


def experimental_multimodal_enabled() -> bool:
    return os.getenv("VIXANA_EXPERIMENTAL_MULTIMODAL", "false").strip().lower() in {"1", "true", "yes", "on"}


def disabled_future_branches(profile: dict[str, Any]) -> list[dict[str, Any]]:
    modalities = {str(item) for item in profile.get("modalities", [])}
    detected: list[dict[str, Any]] = []
    if profile.get("datetime_columns") or "timeseries" in modalities:
        detected.append({"branch": "timeseries", "reason": "datetime columns detected but Brain V2 timeseries executor is not stable yet"})
    if profile.get("text_columns") or "text" in modalities:
        detected.append({"branch": "text", "reason": "text columns detected but text executor is disabled"})
    if profile.get("image_path_columns") or "image" in modalities:
        detected.append({"branch": "image", "reason": "image path columns detected but image executor is disabled"})
    if "multimodal" in modalities:
        detected.append({"branch": "multimodal", "reason": "multimodal data detected but multimodal executor is disabled"})
    return detected


class DataRouter:
    def rank(self, profile: dict[str, Any]) -> list[dict[str, Any]]:
        branches: list[dict[str, Any]] = []
        modalities = set(profile.get("modalities", []))
        allow_experimental = experimental_multimodal_enabled()
        if "tabular" in modalities:
            branches.append({"branch": "tabular", "priority": 1.0, "reason": "CSV with numeric/categorical features"})
        if "physics_math" in modalities:
            branches.append({"branch": "physics_math", "priority": 0.85, "reason": "Measurement/sports/physical columns detected"})
        if allow_experimental and (profile.get("datetime_columns") or "timeseries" in modalities):
            branches.append({"branch": "timeseries", "priority": 0.75, "reason": "Datetime columns detected"})
        if allow_experimental and (profile.get("text_columns") or "text" in modalities):
            branches.append({"branch": "text", "priority": 0.65, "reason": "Long text columns detected"})
        if allow_experimental and (profile.get("image_path_columns") or "image" in modalities):
            branches.append({"branch": "image", "priority": 0.6, "reason": "Image path columns detected"})
        if allow_experimental and "multimodal" in modalities:
            branches.append({"branch": "multimodal", "priority": 0.7, "reason": "Multiple non-tabular modalities detected"})
        risk_flags = set(profile.get("risk_flags", []))
        if risk_flags.intersection({"high_missingness", "moderate_missingness", "suspected_leakage", "single_target_value"}):
            branches.append({"branch": "dirty_data", "priority": 0.9, "reason": f"Data risk flags present: {sorted(risk_flags)}"})
        if not branches:
            branches.append({"branch": "tabular", "priority": 0.5, "reason": "Fallback tabular route"})
        return sorted(branches, key=lambda item: float(item.get("priority", 0.0)), reverse=True)
