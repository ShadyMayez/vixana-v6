from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping


@dataclass(frozen=True)
class HybridV3HypothesisSeed:
    seed_id: str
    source: str
    hypothesis_type: str
    recommended_stage: str
    priority: float
    reason: str
    risk: str = "low"
    expected_gain: float = 0.0
    required_contract: dict[str, Any] = field(default_factory=dict)
    blocked_if: list[str] = field(default_factory=list)
    artifact_refs: list[str] = field(default_factory=list)
    runtime_candidate: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def merge_hybrid_v3_hypothesis_seeds(
    v1_initial_hypothesis_seeds: Iterable[Mapping[str, Any]] | None = None,
    brain_v2_capability_hypotheses: Iterable[Mapping[str, Any]] | None = None,
    ready_hypothesis_catalog: Iterable[Mapping[str, Any]] | None = None,
    boostables_recommendations: Iterable[Mapping[str, Any]] | None = None,
    previous_run_lessons: Iterable[Mapping[str, Any]] | None = None,
    search_summaries: Iterable[Mapping[str, Any]] | None = None,
    skills_kb_recommendations: Iterable[Mapping[str, Any]] | None = None,
    *,
    artifact_path: Path | None = None,
) -> dict[str, Any]:
    raw_groups = [
        ("v1", v1_initial_hypothesis_seeds or []),
        ("brain_v2_capability", brain_v2_capability_hypotheses or []),
        ("ready_catalog", ready_hypothesis_catalog or []),
        ("boostables", boostables_recommendations or []),
        ("previous_lessons", previous_run_lessons or []),
        ("search_summary", search_summaries or []),
        ("skills_kb", skills_kb_recommendations or []),
    ]
    seeds: list[HybridV3HypothesisSeed] = []
    seen: set[str] = set()
    for default_source, items in raw_groups:
        for item in items:
            seed = _normalize_seed(item, default_source)
            dedupe_key = _dedupe_key(seed)
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            seeds.append(seed)
    seeds.sort(key=lambda seed: (seed.priority, seed.expected_gain), reverse=True)
    payload = {
        "authority": "V1 trains first; V2-derived items are seeds only.",
        "promotion_rule": "BestModelKeeper only",
        "seed_count": len(seeds),
        "seeds": [seed.to_dict() for seed in seeds],
        "v1_runtime_candidates": [seed.runtime_candidate for seed in seeds if seed.runtime_candidate],
    }
    if artifact_path is not None:
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return payload


def _normalize_seed(item: Mapping[str, Any], default_source: str) -> HybridV3HypothesisSeed:
    source = str(item.get("source") or default_source)
    hypothesis_type = str(item.get("hypothesis_type") or item.get("type") or item.get("feature_strategy") or "strategy_seed")
    runtime_candidate = _runtime_candidate(item)
    priority = _safe_float(item.get("priority", item.get("boosted_priority", 0.5)), 0.5)
    expected_gain = _safe_float(item.get("expected_gain", item.get("score_delta", 0.0)), 0.0)
    reason = str(item.get("reason") or item.get("summary") or item.get("recommended_action") or f"{source} recommended {hypothesis_type}")
    return HybridV3HypothesisSeed(
        seed_id=str(item.get("seed_id") or item.get("id") or _hash_seed(source, hypothesis_type, reason)),
        source=source,
        hypothesis_type=hypothesis_type,
        recommended_stage=str(item.get("recommended_stage") or "v1_seed"),
        priority=max(0.0, min(1.0, priority)),
        reason=_safe_text(reason),
        risk=str(item.get("risk") or item.get("risk_level") or "low"),
        expected_gain=expected_gain,
        required_contract=dict(item.get("required_contract", {}) or {}),
        blocked_if=[str(value) for value in item.get("blocked_if", []) or []],
        artifact_refs=[str(value) for value in item.get("artifact_refs", []) or []],
        runtime_candidate=runtime_candidate,
    )


def _runtime_candidate(item: Mapping[str, Any]) -> dict[str, Any]:
    model = item.get("model") or item.get("model_name") or item.get("boost_target")
    preprocessor = item.get("preprocessor") or item.get("preprocessor_name") or item.get("preprocessing") or "auto_pipeline"
    if not model:
        return {}
    return {
        "model": str(model),
        "preprocessor": str(preprocessor),
        "hpo_space": dict(item.get("hpo_space", {}) or {}),
        "confidence": _safe_float(item.get("confidence", item.get("priority", 0.5)), 0.5),
        "reason": _safe_text(str(item.get("reason") or item.get("recommended_action") or "Hybrid V3 seed.")),
        "source": str(item.get("source") or "hybrid_v3_seed"),
    }


def _safe_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except Exception:
        return default


def _safe_text(value: str) -> str:
    blocked_markers = ["/home/", "/Users/", "C:\\", "api_key", "token", "password", "secret"]
    cleaned = value
    for marker in blocked_markers:
        cleaned = cleaned.replace(marker, "[redacted]")
    return cleaned[:1000]


def _hash_seed(*values: str) -> str:
    return "seed_" + hashlib.sha256("|".join(values).encode("utf-8")).hexdigest()[:12]


def _dedupe_key(seed: HybridV3HypothesisSeed) -> str:
    payload = {
        "source": seed.source,
        "type": seed.hypothesis_type,
        "runtime_candidate": seed.runtime_candidate,
        "reason": seed.reason[:120],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()

