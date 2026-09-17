"""V-7b — does deliberation beat an arbitrary shortlist when choosing is hard?

⛔ THE V-6 CANDIDATE SPACE IS NOT MODIFIED. V-6 is confirmed and its entitlement is
spent; its eight finalists reference ``v6.candidates.1.0.0``. This module defines a
SEPARATE, larger space. Retroactively editing the space V-6 ran on would invalidate a
record that cannot be regenerated.

The decision rule lives in ``docs/v7/v7b_preregistration.md`` and was committed before
this ran.
"""
from __future__ import annotations

import json
from pathlib import Path
import random
from statistics import mean, stdev
from typing import Any

from backend.brain.v5 import v6_arms

_REPO = Path(__file__).resolve().parents[3]
_REPORT = _REPO / "docs/v7/v7b_deliberation_result.json"

CANDIDATE_SPACE_VERSION = "v7b.candidates.1.0.0"

# Twenty candidates. A shortlist of three now covers 15% of the space rather than
# 60%, so which three are chosen is a real decision.
CANDIDATE_SPACE: tuple[dict[str, Any], ...] = tuple(
    [
        {"candidate_id": f"hgb_lr{lr}_d{depth}", "family": "HistGradientBoosting",
         "params": {"learning_rate": lr, "max_iter": iters, "max_depth": depth}}
        for lr, iters, depth in (
            (0.1, 200, None), (0.05, 300, 3), (0.2, 150, 5), (0.03, 400, 8),
            (0.15, 250, None), (0.07, 350, 4),
        )
    ] + [
        {"candidate_id": f"extra_trees_{n}_{leaf}", "family": "ExtraTrees",
         "params": {"n_estimators": n, "min_samples_leaf": leaf}}
        for n, leaf in ((300, 1), (600, 2), (150, 4), (450, 8))
    ] + [
        {"candidate_id": f"random_forest_{n}_{leaf}", "family": "RandomForest",
         "params": {"n_estimators": n, "min_samples_leaf": leaf}}
        for n, leaf in ((300, 2), (600, 1), (150, 5), (450, 10))
    ] + [
        {"candidate_id": "linear_plain", "family": "Linear", "params": {}},
    ] + [
        {"candidate_id": f"hgb_reg_l2_{l2}", "family": "HistGradientBoosting",
         "params": {"learning_rate": 0.1, "max_iter": 200, "max_depth": None,
                    "l2_regularization": l2}}
        for l2 in (0.1, 1.0, 10.0)
    ] + [
        {"candidate_id": f"extra_trees_deep_{n}", "family": "ExtraTrees",
         "params": {"n_estimators": n, "min_samples_leaf": 1, "max_depth": 12}}
        for n in (200, 500)
    ]
)
CANDIDATE_IDS = tuple(c["candidate_id"] for c in CANDIDATE_SPACE)

_ROLES = (
    ("framing", "Which candidate best fits this task type and primary metric?"),
    ("data_split_risk", "Which candidate is most robust to grouping and distribution "
                        "shift between folds?"),
    ("feature_scientist", "Which candidate best handles wide one-hot encoded "
                          "categorical features and missing values?"),
    ("model_experiment_strategist", "Which candidate gives the best accuracy per unit "
                                    "of training time under a small budget?"),
    ("independent_critic", "Which candidate is LEAST likely to overfit this sample "
                           "size? Argue against the popular choice."),
    ("workflow_supervisor", "Which candidate is the safest default if the others "
                            "disagree?"),
)
_SEEDS = (11, 23, 42, 57, 91)
_STUDIES = ("v6_cls", "v6_reg")
_SHORTLIST = 3


def _candidate(candidate_id: str) -> dict[str, Any]:
    for candidate in CANDIDATE_SPACE:
        if candidate["candidate_id"] == candidate_id:
            return candidate
    raise ValueError(f"{candidate_id!r} is outside the V-7b space")


def _nominate(condition: str, study: str, seed: int, cache: dict) -> list[str]:
    if condition == "arbitrary_three_shortlist":
        return list(CANDIDATE_IDS[:_SHORTLIST])
    if condition == "random_three_shortlist":
        # Seeded, so it varies per seed: the arbitrary baseline becomes a
        # distribution rather than one lucky triple.
        return random.Random(seed).sample(list(CANDIDATE_IDS), _SHORTLIST)
    key = (condition, study)
    if key not in cache:
        ledger = {"generative_calls": 0}
        roles = _ROLES if condition == "full_team" else _ROLES[:1]
        picks = [
            v6_arms._generative_choice(role=role, study=study, allowed=CANDIDATE_IDS,
                                       question=question, ledger=ledger)
            for role, question in roles
        ]
        cache[key] = picks
    return list(cache[key])


def _score(condition: str, study: str, seed: int, cache: dict) -> float:
    source, target = v6_arms._committed_source_frame(study)
    identities, _d, _s = v6_arms._load_custody_membership(study)
    frame = v6_arms._custody_selected_frame(source, identities, study, target)
    y = frame[target]
    features = v6_arms._feature_frame(frame, target)
    row_ids = [str(v) for v in frame["_row_id"]]

    original = v6_arms._SEED
    try:
        v6_arms._SEED = seed
        folds = v6_arms._fold_assignment(y, study)
        nominations = _nominate(condition, study, seed, cache)
        if condition == "consolidated_single_agent":
            shortlist = nominations[:1]
        else:
            ranked = sorted(set(nominations),
                            key=lambda cid: (-nominations.count(cid), CANDIDATE_IDS.index(cid)))
            shortlist = ranked[:_SHORTLIST]
        direction = v6_arms._registration()["studies"][study]["direction"].strip().lower()
        better = (lambda a, b: a > b) if direction == "maximize" else (lambda a, b: a < b)
        best = None
        for candidate_id in shortlist:
            candidate = _candidate(candidate_id)
            trial = v6_arms._evaluate_out_of_fold(
                lambda c=candidate: v6_arms._estimator(c, study),
                features, y, row_ids, folds, study)
            if best is None or better(trial["score"], best):
                best = trial["score"]
        return float(best)
    finally:
        v6_arms._SEED = original


_CONDITIONS = ("full_team", "arbitrary_three_shortlist", "random_three_shortlist",
               "consolidated_single_agent")


def run_deliberation_study() -> dict[str, Any]:
    cache: dict = {}
    raw = {c: {s: [_score(c, s, seed, cache) for seed in _SEEDS] for s in _STUDIES}
           for c in _CONDITIONS}

    verdicts = {}
    for study in _STUDIES:
        direction = v6_arms._registration()["studies"][study]["direction"].strip().lower()
        team = raw["full_team"][study]
        per_baseline = {}
        for baseline in ("arbitrary_three_shortlist", "random_three_shortlist"):
            other = raw[baseline][study]
            # normalised so positive always means the team did better
            diffs = [(t - o) if direction == "maximize" else (o - t)
                     for t, o in zip(team, other)]
            delta = mean(diffs)
            spread = stdev(diffs) if len(diffs) > 1 else 0.0
            if delta > spread:
                call = "DELIBERATION_HELPS"
            elif delta < -spread:
                call = "DELIBERATION_HURTS"
            else:
                call = "DELIBERATION_DOES_NOT_HELP"
            per_baseline[baseline] = {"mean_delta": delta, "stdev_delta": spread,
                                      "verdict": call}
        # The pre-registration requires beating BOTH baselines.
        calls = {v["verdict"] for v in per_baseline.values()}
        verdicts[study] = {
            "per_baseline": per_baseline,
            "verdict": ("DELIBERATION_HELPS" if calls == {"DELIBERATION_HELPS"}
                        else "DELIBERATION_HURTS" if "DELIBERATION_HURTS" in calls
                        else "DELIBERATION_DOES_NOT_HELP"),
        }

    report = {
        "schema_version": "1.0.0",
        "artifact": "v7b_deliberation_result",
        "candidate_space_version": CANDIDATE_SPACE_VERSION,
        "candidate_space_size": len(CANDIDATE_SPACE),
        "shortlist_size": _SHORTLIST,
        "arbitrary_coverage": f"{_SHORTLIST}/{len(CANDIDATE_SPACE)}",
        "seeds": list(_SEEDS),
        "decision_rule": "committed in docs/v7/v7b_preregistration.md before this ran: "
                         "the team must exceed its own run-to-run dispersion against BOTH "
                         "arbitrary baselines",
        "mean_scores": {c: {s: mean(v) for s, v in studies.items()}
                        for c, studies in raw.items()},
        "verdicts": verdicts,
        "evidence_scope": "DEVELOPMENT out-of-fold, SEARCH partition only. The V-6 protected "
                          "confirmation is spent and is not reused.",
        "limitations": [
            "Two studies, one synthetic. A pilot.",
            "The space is larger but still CLOSED and hyperparameter-only. A role whose value "
            "lies in proposing a feature, a transform, or a different framing still cannot show "
            "it here.",
            "A null result bounds the value of THIS deliberation mechanism over THIS space. It "
            "does not establish that agent deliberation is worthless in general.",
        ],
    }
    _REPORT.parent.mkdir(parents=True, exist_ok=True)
    with _REPORT.open("w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    return report


__all__ = ["CANDIDATE_SPACE", "CANDIDATE_SPACE_VERSION", "run_deliberation_study"]
