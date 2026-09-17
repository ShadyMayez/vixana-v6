from __future__ import annotations

import re
from typing import Any

import pandas as pd


STRONG_SIGNAL_ALIASES = {
    "sprint_40yd": {"sprint_40yd", "sprint_40_yard", "forty_yard_dash"},
    "40_yard": {"40_yard", "40_yards", "40_yd", "40yd", "forty_yard", "forty_yards", "forty"},
    "bench_press_reps": {"bench_press_reps", "bench_reps", "bench_press", "bench"},
    "broad_jump": {"broad_jump", "broad"},
    "vertical_jump": {"vertical_jump", "vertical"},
    "agility_3cone": {"agility_3cone", "three_cone", "3_cone", "3cone"},
    "shuttle": {"shuttle", "short_shuttle"},
}

WEAK_CONTEXT_ALIASES = {"height", "weight", "speed", "agility"}
LABEL_ONLY_ALIASES = {"drafted", "position", "player_type"}


def normalize_column_name(value: Any) -> str:
    lowered = str(value).strip().lower()
    lowered = lowered.replace("40yd", "40_yard").replace("40 yd", "40_yard")
    lowered = re.sub(r"[^a-z0-9]+", "_", lowered)
    return re.sub(r"_+", "_", lowered).strip("_")


def physics_signal_score(profile: dict[str, Any], df: pd.DataFrame | None = None) -> dict[str, Any]:
    raw_columns: list[Any] = []
    if df is not None:
        raw_columns.extend(list(df.columns))
    raw_columns.extend(profile.get("numeric_columns", []) or [])
    raw_columns.extend(profile.get("categorical_columns", []) or [])
    normalized = {normalize_column_name(col) for col in raw_columns}

    strong_matches: list[str] = []
    for canonical, aliases in STRONG_SIGNAL_ALIASES.items():
        if normalized.intersection(aliases):
            strong_matches.append(canonical)
    weak_matches = sorted(normalized.intersection(WEAK_CONTEXT_ALIASES))
    ignored_label_only = sorted(normalized.intersection(LABEL_ONLY_ALIASES))
    modality_hint = "physics_math" in {str(item).lower() for item in profile.get("modalities", [])}
    strong_count = len(set(strong_matches))
    score = strong_count + (0.5 if modality_hint else 0.0) + min(len(weak_matches), 2) * 0.15
    selected = strong_count >= 2 or (modality_hint and strong_count >= 1)
    return {
        "selected": bool(selected),
        "score": float(score),
        "strong_signal_count": strong_count,
        "strong_matches": sorted(set(strong_matches)),
        "weak_matches": weak_matches,
        "ignored_label_only_matches": ignored_label_only,
        "reason": "strong_measurement_signals_detected" if selected else "not_enough_strong_measurement_signals",
    }
