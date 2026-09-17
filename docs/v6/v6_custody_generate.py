#!/usr/bin/env python3
"""V-6 custody generator — the producer that was missing (X-D).

⛔ EVERY PARAMETER HERE IS QUOTED FROM THE COMMITTED PRE-COMMITMENT, NOT CHOSEN.
`docs/v6/v6_cohort_precommitment.md` §1 commits, per study: the split policy, the
grouping and time keys, the task type, the target and the seed. The two ratios it
does not state are taken from `generate_split`'s own documented defaults.

    ⛔ THE RATIOS ARE NOT TUNED. Nothing in this file may be adjusted until the
    partition counts match the shipped artifacts. An encoding adjusted until it
    matches is fitted to the answer, not verified against it. Whatever counts come
    out ARE the result, including if they contradict the shipped receipts.

This writes to `docs/v6/custody/regenerated/`. It does NOT overwrite the shipped
artifacts: replacing custody redefines the committed split identity that every
downstream artifact references, which is a governance act and is the owner's.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v6/v6_custody_generate.py
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

import pandas as pd  # noqa: E402

from backend.brain.v5.split_policy import (  # noqa: E402
    build_search_membership_artifact,
    generate_split,
)

OUT = REPO / "docs/v6/custody/regenerated"

# Quoted from the pre-commitment §1 table. Source paths and the row-identity rule
# are quoted from `backend/brain/v5/v6_arms.py::_committed_source_frame`, so the
# regenerated custody addresses exactly the rows the arms are delivered.
STUDIES = {
    "v6_cls": {
        "source": Path("/home/shady/Vixana/test/nada test/train.csv"),
        "target_col": "Drafted",
        "task_type": "binary",
        "policy": "TEMPORAL_HOLDOUT",
        "group_key": None,
        "time_key": "Year",
        "exclusion_rule": "none",
    },
    "v6_reg": {
        "source": REPO / "docs/v6/fixtures/v6_regression_study.csv",
        "target_col": "yield_grams",
        "task_type": "regression",
        "policy": "GROUPED_TEMPORAL_HOLDOUT",
        "group_key": "site_id",
        "time_key": "period",
        "exclusion_rule": "row outside its cohort's assigned window",
    },
}
SEED = 42  # pre-commitment §1

# ⛔ DERIVED FROM SEMANTICS, NOT SELECTED BY OUTCOME. The pre-commitment does not
# state a time direction and `generate_split` has no default for it. The choice is
# settled by what the policy MEANS, read from `_temporal_windows`: the value list
# is sorted, SEARCH takes the earliest block, confirmation the middle, terminal the
# latest. "ascending" therefore trains on the past and holds out the future, which
# is the entire purpose of a temporal holdout. "descending" would train on the
# future and evaluate on the past.
#
# This was fixed BEFORE the counts were observed. It must never be flipped because
# the other value happens to reproduce the shipped partition sizes.
TIME_DIRECTION = "ascending"


def _source_frame(study: str, spec: dict) -> pd.DataFrame:
    """Load exactly as the arms do, so identities address the same rows."""
    frame = pd.read_csv(spec["source"])
    if study == "v6_cls":
        # The classification custody is committed over the binary-labelled study
        # fixture; identities are assigned AFTER that fixed normalization.
        frame = frame[frame[spec["target_col"]].isin([0, 1, 0.0, 1.0])].copy()
        frame[spec["target_col"]] = frame[spec["target_col"]].astype(int)
    frame["_row_id"] = [f"r{index}" for index in range(len(frame))]
    return frame


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    shipped_dir = REPO / "docs/v6/custody"
    report = []
    for study, spec in STUDIES.items():
        frame = _source_frame(study, spec)
        dataset_sha256 = hashlib.sha256(
            frame.to_csv(index=False).encode("utf-8")
        ).hexdigest()
        result = generate_split(
            frame,
            target_col=spec["target_col"],
            task_type=spec["task_type"],
            policy=spec["policy"],
            group_key=spec["group_key"],
            time_key=spec["time_key"],
            time_direction=TIME_DIRECTION,
            seed=SEED,
            row_id_col="_row_id",
            # ratios: generate_split defaults, deliberately not overridden
        )
        artifact = build_search_membership_artifact(
            result,
            artifact=f"{study}_search_membership",
            study=study,
            dataset_sha256=dataset_sha256,
            exclusion_rule=spec["exclusion_rule"],
            target_col=spec["target_col"],
        )
        path = OUT / f"{study}_search_membership.json"
        with path.open("w", encoding="utf-8") as handle:
            json.dump(artifact, handle, indent=2, sort_keys=True)
            handle.write("\n")

        shipped = json.loads(
            (shipped_dir / f"{study}_search_membership.json").read_text(encoding="utf-8")
        )
        report.append({
            "study": study,
            "regenerated": {
                "search": artifact["search"]["count"],
                "confirmation": artifact["sealed"]["confirmation"]["count"],
                "terminal": artifact["sealed"]["terminal"]["count"],
                "excluded": artifact["exclusions"]["excluded_count"],
                "policy_digest": artifact["split_policy_digest"][:16],
                "split_hash": artifact["split_hash"][:16],
            },
            "shipped": {
                "search": shipped["search"]["count"],
                "confirmation": shipped["sealed"]["confirmation"]["count"],
                "terminal": shipped["sealed"]["terminal"]["count"],
                "excluded": shipped["exclusions"]["excluded_count"],
                "policy_digest": shipped["split_policy_digest"][:16],
                "split_hash": shipped["split_hash"][:16],
            },
        })

    print("=" * 78)
    print("V-6 CUSTODY REGENERATION — committed parameters, defaults, no tuning")
    print("=" * 78)
    for entry in report:
        print(f"\n  {entry['study']}")
        print(f"    {'':14} {'regenerated':>14} {'shipped':>18}")
        for key in ("search", "confirmation", "terminal", "excluded"):
            r, s = entry["regenerated"][key], entry["shipped"][key]
            flag = "" if r == s else "   <-- DIFFERS"
            print(f"    {key:14} {r:>14} {s:>18}{flag}")
        for key in ("policy_digest", "split_hash"):
            r, s = entry["regenerated"][key], entry["shipped"][key]
            flag = "" if r == s else "   <-- DIFFERS"
            print(f"    {key:14} {r:>14} {s:>18}{flag}")
    print("\n" + "-" * 78)
    print(f"  written to {OUT.relative_to(REPO)}/ — the shipped artifacts are NOT overwritten")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
