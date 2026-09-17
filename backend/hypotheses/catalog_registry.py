from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .schemas import (
    HypothesisStage,
    HypothesisTemplate,
    HypothesisTier,
    validate_template_safety,
)

UNIFIED_CATALOG_NAME = "vixana_ready_hypothesis_catalog"
UNIFIED_CATALOG_ARTIFACT = "hypothesis_catalog.json"
UNIFIED_CATALOG_SUMMARY_ARTIFACT = "hypothesis_catalog_summary.json"
CATALOG_VALIDATION_ARTIFACT = "hypothesis_catalog_validation_report.json"

TIER_ORDER = {
    "tier_0_fast_baseline": 0,
    "tier_1_strong_classical": 1,
    "tier_2_extended_variations": 2,
    "tier_3_advanced_hpo": 3,
    "tier_4_stage_3_neural_advanced": 4,
}

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
PHONE_REGEX = re.compile(r"\b\d{3}[-.]?\d{3}[-.]?\d{4}\b")
PATH_REGEX = re.compile(r"(?:/home/|/usr/|/var/|/tmp/|[A-Za-z]:\\)")


def _safe_text(value: object) -> str:
    if value is None:
        return ""
    return str(value)


def _enum_or_str(value: object) -> str:
    if value is None:
        return ""
    if hasattr(value, "value"):
        return str(value.value)
    return str(value)


def _template_matches_stage(template: HypothesisTemplate, stage: str | None) -> bool:
    if not stage:
        return True
    t_stage = _enum_or_str(template.stage)
    req_stage = _enum_or_str(stage)
    return t_stage == req_stage or t_stage == "cross_stage"


def _template_matches_task(template: HypothesisTemplate, task_type: str | None) -> bool:
    if not task_type:
        return True
    req_task = _enum_or_str(task_type)
    if not template.task_types:
        return True
    return any(_enum_or_str(t) == req_task for t in template.task_types)


def _template_matches_signals(template: HypothesisTemplate, signals: list[str] | None) -> bool:
    if not signals:
        return True
    if not template.problem_signals:
        return True
    t_signals = {_enum_or_str(s) for s in template.problem_signals}
    req_signals = {_enum_or_str(s) for s in signals}
    return bool(t_signals & req_signals)


def _dedupe_templates(templates: list[HypothesisTemplate]) -> list[HypothesisTemplate]:
    seen = set()
    result = []
    for t in templates:
        if t.hypothesis_id not in seen:
            seen.add(t.hypothesis_id)
            result.append(t)
    return result


def _sort_templates(templates: list[HypothesisTemplate]) -> list[HypothesisTemplate]:
    def sort_key(t: HypothesisTemplate):
        t_tier_str = _enum_or_str(t.tier)
        tier_val = TIER_ORDER.get(t_tier_str, 99)
        return (tier_val, t.estimated_cost, -t.expected_gain, t.hypothesis_id)

    return sorted(templates, key=sort_key)


def _catalog_counts(templates: list[HypothesisTemplate]) -> dict[str, Any]:
    counts = {
        "stage_counts": {},
        "tier_counts": {},
        "kind_counts": {},
        "task_type_counts": {},
        "optional_dependency_count": 0,
        "stage_3_gate_required_count": 0,
    }
    for t in templates:
        s = _enum_or_str(t.stage)
        counts["stage_counts"][s] = counts["stage_counts"].get(s, 0) + 1

        tr = _enum_or_str(t.tier)
        counts["tier_counts"][tr] = counts["tier_counts"].get(tr, 0) + 1

        k = _enum_or_str(t.kind)
        counts["kind_counts"][k] = counts["kind_counts"].get(k, 0) + 1

        for tt in t.task_types:
            tts = _enum_or_str(tt)
            counts["task_type_counts"][tts] = counts["task_type_counts"].get(tts, 0) + 1

        if t.requires_optional_dependency:
            counts["optional_dependency_count"] += 1

        if t.requires_stage_3_gate:
            counts["stage_3_gate_required_count"] += 1

    return counts


def _check_privacy_leaks(text: str) -> list[str]:
    leaks = []
    if not text:
        return leaks
    if EMAIL_REGEX.search(text):
        leaks.append("email-like string detected")
    if PHONE_REGEX.search(text):
        leaks.append("phone-like string detected")
    if PATH_REGEX.search(text):
        leaks.append("absolute path detected")

    lower_text = text.lower()
    for word in ["api_key", "api-key", "apikey", "password", "secret", "api_token", "auth_token", "access_token"]:
        if word in lower_text:
            leaks.append(f"credential-like word '{word}' detected")

    for csv_file in ["train.csv", "test.csv", "submission.csv"]:
        if csv_file in lower_text:
            leaks.append(f"private file reference '{csv_file}' detected")

    return leaks


def _load_seed_catalogs_safely() -> tuple[list[HypothesisTemplate], list[dict[str, Any]]]:
    templates: list[HypothesisTemplate] = []
    warnings_list: list[dict[str, Any]] = []

    # 1. Preprocessing Catalog
    try:
        from .catalog_seed_preprocessing import build_preprocessing_hypotheses
        templates.extend(build_preprocessing_hypotheses())
    except Exception as e:
        warnings_list.append({
            "catalog": "preprocessing",
            "warning": f"Failed to import/build preprocessing catalog: {e}"
        })

    # 2. Models HPO Catalog
    try:
        from .catalog_seed_models_hpo import build_model_hpo_hypotheses
        templates.extend(build_model_hpo_hypotheses())
    except Exception as e:
        warnings_list.append({
            "catalog": "models_hpo",
            "warning": f"Failed to import/build models HPO catalog: {e}"
        })

    # 3. Neural Stage 3 Catalog
    try:
        from .catalog_seed_neural_stage3 import build_neural_stage3_hypotheses
        templates.extend(build_neural_stage3_hypotheses())
    except Exception as e:
        warnings_list.append({
            "catalog": "neural_stage3",
            "warning": f"Failed to import/build neural stage3 catalog: {e}"
        })

    if not templates:
        raise ImportError(f"All seed catalogs failed to load. Warnings: {warnings_list}")

    return templates, warnings_list


_cached_catalog: list[HypothesisTemplate] | None = None


def build_unified_hypothesis_catalog() -> list[HypothesisTemplate]:
    templates, _ = _load_seed_catalogs_safely()
    deduped = _dedupe_templates(templates)
    return _sort_templates(deduped)


def get_unified_hypothesis_catalog() -> list[HypothesisTemplate]:
    global _cached_catalog
    if _cached_catalog is None:
        _cached_catalog = build_unified_hypothesis_catalog()
    return _cached_catalog


def summarize_unified_catalog() -> dict[str, Any]:
    templates = get_unified_hypothesis_catalog()
    counts = _catalog_counts(templates)
    return {
        "total_count": len(templates),
        "by_tier": counts["tier_counts"],
        "by_kind": counts["kind_counts"],
        "by_stage": counts["stage_counts"],
    }


def export_unified_catalog_json(output_path: str | Path) -> Path:
    templates = get_unified_hypothesis_catalog()
    serializable = [t.to_dict() for t in templates]
    p = Path(output_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(serializable, f, indent=2)
    return p


def export_unified_catalog_summary_json(output_path: str | Path) -> Path:
    summary = summarize_unified_catalog()
    p = Path(output_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    return p


def validate_unified_catalog(templates: list[HypothesisTemplate] | None = None) -> dict[str, Any]:
    if templates is None:
        templates = get_unified_hypothesis_catalog()

    ids = [t.hypothesis_id for t in templates]
    duplicates = sorted(list(set(x for x in ids if ids.count(x) > 1)))

    safety_warnings: list[str] = []
    warnings: list[str] = []

    counts = _catalog_counts(templates)

    for t in templates:
        # Standard safety check
        t_warnings = validate_template_safety(t)
        for w in t_warnings:
            safety_warnings.append(f"[{t.hypothesis_id}] {w}")

        # Explicit safety rules check
        if t.keeper_rule != "BestModelKeeper only":
            safety_warnings.append(f"[{t.hypothesis_id}] Keeper rule is not 'BestModelKeeper only'")
        if t.execution_authority != "scheduler_only":
            safety_warnings.append(f"[{t.hypothesis_id}] Execution authority is not 'scheduler_only'")

        t_stage = _enum_or_str(t.stage)
        if t_stage == "stage_3_advanced_lab" and not t.requires_stage_3_gate:
            safety_warnings.append(f"[{t.hypothesis_id}] Stage 3 template does not require Stage 3 gate")

        # Privacy checks
        fields_to_check = [t.description] + t.recommended_if + t.blocked_if
        for field in fields_to_check:
            leaks = _check_privacy_leaks(field)
            for leak in leaks:
                safety_warnings.append(f"[{t.hypothesis_id}] Privacy leak: {leak}")

    unique_id_count = len(set(ids))

    return {
        "catalog_name": UNIFIED_CATALOG_NAME,
        "template_count": len(templates),
        "unique_id_count": unique_id_count,
        "duplicate_ids": duplicates,
        "safety_warning_count": len(safety_warnings),
        "safety_warnings": safety_warnings,
        "stage_counts": counts["stage_counts"],
        "tier_counts": counts["tier_counts"],
        "kind_counts": counts["kind_counts"],
        "task_type_counts": counts["task_type_counts"],
        "optional_dependency_count": counts["optional_dependency_count"],
        "stage_3_gate_required_count": counts["stage_3_gate_required_count"],
        "keeper_rule": "BestModelKeeper only",
        "can_train_models": False,
        "can_promote_model": False,
        "can_export_model": False,
        "can_mutate_scores": False,
        "can_mutate_best_model_keeper": False,
        "privacy_rule": "No raw rows, targets, predictions, private paths, secrets, or unredacted logs",
        "warnings": warnings,
    }


class HypothesisCatalogRegistry:
    def __init__(self, templates: list[HypothesisTemplate] | None = None) -> None:
        if templates is None:
            templates = get_unified_hypothesis_catalog()
        self.templates = templates

    def all(self) -> list[HypothesisTemplate]:
        return self.templates

    def get(self, hypothesis_id: str) -> HypothesisTemplate | None:
        for t in self.templates:
            if t.hypothesis_id == hypothesis_id:
                return t
        return None

    def by_stage(self, stage: str) -> list[HypothesisTemplate]:
        stage_str = _enum_or_str(stage)
        return [t for t in self.templates if _enum_or_str(t.stage) == stage_str]

    def by_task_type(self, task_type: str) -> list[HypothesisTemplate]:
        task_str = _enum_or_str(task_type)
        return [t for t in self.templates if any(_enum_or_str(tt) == task_str for tt in t.task_types)]

    def by_kind(self, kind: str) -> list[HypothesisTemplate]:
        kind_str = _enum_or_str(kind)
        return [t for t in self.templates if _enum_or_str(t.kind) == kind_str]

    def by_tier(self, tier: str) -> list[HypothesisTemplate]:
        tier_str = _enum_or_str(tier)
        return [t for t in self.templates if _enum_or_str(t.tier) == tier_str]

    def by_problem_signal(self, signal: str) -> list[HypothesisTemplate]:
        sig_str = _enum_or_str(signal)
        return [t for t in self.templates if any(_enum_or_str(ps) == sig_str for ps in t.problem_signals)]

    def stage_2_classical(self) -> list[HypothesisTemplate]:
        return [t for t in self.templates if _enum_or_str(t.stage) == "stage_2_modeling" and not t.requires_stage_3_gate]

    def stage_3_advanced(self) -> list[HypothesisTemplate]:
        return [t for t in self.templates if _enum_or_str(t.stage) == "stage_3_advanced_lab"]

    def compatible_basic(
        self,
        task_type: str | None = None,
        stage: str | None = None,
        problem_signals: list[str] | None = None,
        max_tier: str | None = None,
        allow_stage_3: bool = False,
        allow_optional_dependencies: bool = True,
    ) -> list[HypothesisTemplate]:
        filtered = []
        for t in self.templates:
            # 1. Safety validation
            if validate_template_safety(t):
                continue

            # 2. Stage 3 check
            if t.requires_stage_3_gate and not allow_stage_3:
                continue

            # 3. Optional dependencies check
            if t.requires_optional_dependency and not allow_optional_dependencies:
                continue

            # 4. Max tier check
            if max_tier:
                req_max_tier = _enum_or_str(max_tier)
                req_tier_val = TIER_ORDER.get(req_max_tier, 99)
                t_tier_val = TIER_ORDER.get(_enum_or_str(t.tier), 99)
                if t_tier_val > req_tier_val:
                    continue

            # 5. Stage match
            if not _template_matches_stage(t, stage):
                continue

            # 6. Task type match
            if not _template_matches_task(t, task_type):
                continue

            # 7. Problem signals match
            if not _template_matches_signals(t, problem_signals):
                continue

            filtered.append(t)

        deduped = _dedupe_templates(filtered)
        return _sort_templates(deduped)

    def safe_summary(self) -> dict[str, Any]:
        return summarize_unified_catalog()

    def export(self, output_path: str | Path) -> Path:
        return export_unified_catalog_json(output_path)
