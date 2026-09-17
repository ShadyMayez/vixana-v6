#!/usr/bin/env python3
"""Generate Vixana Sherlock Holmes scaffold files in a Vixana repo."""

from __future__ import annotations

import argparse
from pathlib import Path

FILES = {
    "backend/prompts/sherlock_system_prompt.md": """You are Vixana's Sherlock Holmes intelligence module. Understand the dataset before choosing preprocessing, features, models, or HPO. Use statistical clues only, not raw private data. Return valid JSON matching SherlockDeduction. Never recommend random split if time order matters. Never send raw data to search. Treat plateau as evidence.""",
    "backend/prompts/search_query_prompt.md": """Create privacy-safe external search queries. Never include raw rows, labels, IDs, names, emails, or sensitive text. Use abstract task description, modality, target type, metric, and challenge. Return phase 1 general queries and phase 2 specialized queries.""",
    "backend/prompts/search_synthesis_prompt.md": """Rank external search results by task match, source quality, reproducibility, local feasibility, code/model availability, recency, and expected lift. Reject cloud-only or unrelated results. Return actionable hypotheses.""",
    "backend/prompts/plateau_escape_prompt.md": """Diagnose why the current AutoML loop is stuck. Recommend a fundamentally different strategy, not tiny hyperparameter changes. Return PlateauEscape JSON.""",
    "backend/prompts/timeseries_reasoning_prompt.md": """Decide whether time is part of the prediction mechanism. If yes, require chronological or rolling validation and leakage-safe lag, rolling, calendar, and seasonal features.""",
    "backend/skills/sherlock_holmes.yaml": """name: sherlock_holmes
description: deep dataset understanding, privacy-safe search, plateau escape, and time-series reasoning skill for vixana
trigger_conditions:
  always_run_before_pipeline: true
priority: 1.0
confidence_boost: 0.30
rules:
  - sherlock_runs_first_always
  - never_send_raw_data_to_external_search
  - use_time_aware_validation_for_time_series
  - trigger_plateau_escape_if_score_improvement_below_0_005_for_3_rounds
""",
    "backend/registries/README.md": """Copy the full registries from this skill package references into this folder: processing_registry.yaml, model_registry.yaml, time-series-registry.yaml, search-sources.yaml, and plateau-strategies.yaml.""",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("target", help="path to the Vixana repository")
    parser.add_argument("--overwrite", action="store_true", help="overwrite existing files")
    args = parser.parse_args()

    target = Path(args.target).expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)
    written = []
    skipped = []
    for rel, content in FILES.items():
        path = target / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and not args.overwrite:
            skipped.append(str(path))
            continue
        path.write_text(content, encoding="utf-8")
        written.append(str(path))
    print("written:")
    for item in written:
        print(f"  {item}")
    if skipped:
        print("skipped existing files:")
        for item in skipped:
            print(f"  {item}")


if __name__ == "__main__":
    main()
