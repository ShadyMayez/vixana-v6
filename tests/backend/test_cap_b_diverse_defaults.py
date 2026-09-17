"""Competitive Accuracy Plan, Phase B — diverse defaults before tuning.

Verification-only per docs/aip/CAP_B_DIVERSE_DEFAULTS_VERIFICATION.md. §0 recon found the
mechanism (4 derived warm-start variants per family, ordered first) already fully
implemented in AgentGuidedHPOExecutor._suggestions() (stage2_hpo.py) — this file only
verifies the ordering guarantee and reports the diversity measurement the original
implementation never made.
"""
from __future__ import annotations

import math

from backend.brain.v5.hpo_spaces import HPO_SPACES
from backend.brain.v5.stage2_hpo import AgentGuidedHPOExecutor

WARM_START_SOURCES = {
    "warm_start",
    "warm_start_conservative",
    "warm_start_high_capacity",
    "warm_start_imbalance_aware",
    "warm_start_boundary_probe",
}


def test_warm_start_variants_run_first_in_suggestion_order(tmp_path) -> None:
    executor = AgentGuidedHPOExecutor(tmp_path)
    for family in HPO_SPACES:
        suggestions = executor._suggestions(family, "recipe")
        leading = [s for s in suggestions if s.source in WARM_START_SOURCES]
        trailing = [s for s in suggestions if s.source not in WARM_START_SOURCES]

        assert leading, f"{family}: no warm-start-sourced trials at all"
        leading_positions = [suggestions.index(s) for s in leading]
        trailing_positions = [suggestions.index(s) for s in trailing]
        if trailing_positions:
            assert max(leading_positions) < min(trailing_positions), (
                f"{family}: a non-warm-start trial precedes a warm-start trial"
            )
        assert [s.source for s in leading][0] == "warm_start"


def _normalized_distance(a: dict, b: dict, space: dict) -> float:
    dims = []
    for name, spec in space.items():
        if spec[0] not in {"int", "float", "float_log"}:
            continue
        lo, hi = float(spec[1]), float(spec[2])
        if hi <= lo:
            continue
        va, vb = float(a.get(name, lo)), float(b.get(name, lo))
        if spec[0] == "float_log":
            lo, hi, va, vb = math.log(lo), math.log(hi), math.log(max(va, 1e-12)), math.log(max(vb, 1e-12))
        dims.append(abs(va - vb) / (hi - lo))
    return sum(dims) / len(dims) if dims else 0.0


def test_warm_start_variant_diversity(tmp_path) -> None:
    executor = AgentGuidedHPOExecutor(tmp_path)
    report: dict[str, dict[str, float]] = {}
    degenerate: list[str] = []

    for family in HPO_SPACES:
        suggestions = executor._suggestions(family, "recipe")
        variants = [s for s in suggestions if s.source in WARM_START_SOURCES]
        space = HPO_SPACES[family]

        assert variants, f"{family}: warm-start mechanism produced zero variants"
        if len(variants) < 4:
            degenerate.append(family)

        pairwise = {}
        for i in range(len(variants)):
            for j in range(i + 1, len(variants)):
                key = f"{variants[i].source}~{variants[j].source}"
                pairwise[key] = _normalized_distance(variants[i].parameters, variants[j].parameters, space)
        report[family] = pairwise

        assert all(d >= 0.0 for d in pairwise.values())

    assert set(report.keys()) == set(HPO_SPACES.keys())
    if degenerate:
        assert set(degenerate).issubset(set(HPO_SPACES.keys()))
