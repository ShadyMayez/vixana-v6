#!/usr/bin/env python3
"""Freeze the eight V-6 finalists by RUNNING the arms, not by transcribing them.

⛔ A TRANSCRIBED FINALIST IS AN UNVERIFIED FINALIST. Every field written here comes
from the arm's own returned result. Nothing is typed in by hand, so the artifact
cannot drift from what the harness actually produced.

⛔ NO PROTECTED PARTITION IS TOUCHED. Each arm runs its SEARCH-only development
path exactly as it did during development; the confirmation partition is not read
and its scores do not exist yet. Freezing is what happens BEFORE the event.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v6/v6_freeze_finalists.py
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

from backend.brain.v5 import v6_arms  # noqa: E402

OUT = REPO / "docs/v6/v6_finalists.json"


def main() -> int:
    finalists = []
    for study in ("v6_cls", "v6_reg"):
        for arm in v6_arms._ARMS:
            result = v6_arms.run_development_arm(arm=arm, study=study)
            evidence = result.fit_evidence
            ledger = v6_arms.arm_ledger(arm, study)
            finalists.append({
                "arm": arm,
                "study": study,
                "candidate_digest": result.candidate_digest,
                "identity_digest": result.identity_digest,
                "fitted_model_digest": evidence["fitted_model_digest"],
                "candidate_space_version": evidence["candidate_space_version"],
                # The winning candidate, not the strategy that found it. A frozen
                # finalist must be refittable at confirmation time.
                "chosen_candidate": evidence["chosen_candidate"],
                "model_name": evidence["model_name"],
                "strategy": evidence.get("planning", {}).get("strategy"),
                "metric": result.finalist["metric"],
                "direction": result.finalist["direction"],
                # ⛔ DEVELOPMENT evidence. Named so it can never be mistaken for a
                # confirmation result in a later reading of this file.
                "search_score": result.finalist["search_score"],
                "baseline_score": evidence["baseline_score"],
                "scoring_regime": evidence["scoring_regime"],
                "fold_count": evidence["fold_count"],
                "prediction_distinct_values": evidence["prediction_distinct_values"],
                "generative_invocations": evidence["generative_invocations"],
                "executed_experiments": ledger["executed_experiments"],
                "planning": evidence.get("planning", {}),
                "freezable": result.freezable,
            })

    artifact = {
        "schema_version": "1.0.0",
        "artifact": "v6_cohort_finalists",
        "immutable": True,
        "count": len(finalists),
        "authority": "produced by running backend.brain.v5.v6_arms.run_development_arm; "
                     "every field is the arm's own returned value, none transcribed",
        "evidence_scope": "DEVELOPMENT — SEARCH partition only. No confirmation or terminal "
                          "partition was read to produce this artifact.",
        "governing_criteria": {
            "v6_cls": "V6-CLS-CRITERION",
            "v6_reg": "V6-REG-CRITERION",
        },
        "⛔_criteria_are_per_study": "Two criteria govern eight finalists. No finalist carries a "
                                    "threshold of its own; a per-arm threshold is a per-arm "
                                    "advantage.",
        "finalists": finalists,
    }
    with OUT.open("w", encoding="utf-8") as handle:
        json.dump(artifact, handle, indent=2)
        handle.write("\n")

    print(f"froze {len(finalists)} finalists -> {OUT.relative_to(REPO)}")
    for entry in finalists:
        print(f"  {entry['study']:8} {entry['arm']:20} {entry['search_score']:>10.4f}  "
              f"baseline {entry['baseline_score']:>9.4f}  gen {entry['generative_invocations']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
