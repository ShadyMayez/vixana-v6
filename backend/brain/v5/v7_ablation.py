"""V-7 role and mechanism ablation, on development evidence only.

⛔ REPEATED SEEDS ARE NOT AN OPTIONAL REFINEMENT HERE. V-6 measured, on these
exact studies, that changing the fold assignment moved two arms from producing an
identical fitted artefact to producing clearly different ones -- with nothing
about either arm changed. Any single-seed role delta on these studies is
therefore indistinguishable from fold noise. Every number this module reports is
a mean over repeated seeds with its dispersion.

⛔ NO PROTECTED PARTITION IS TOUCHED, AND THE V-6 CONFIRMATION IS NOT REUSED.
That entitlement is spent; its results are a record, not a partition that can be
measured again.

⛔ BUDGET AND TOOL ACCESS ARE HELD CONSTANT. Every condition draws from the same
closed candidate space under the same caps. An ablation that also changes the
budget measures the budget.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from statistics import mean, stdev
from typing import Any

from backend.brain.v5 import v6_arms

_REPO = Path(__file__).resolve().parents[3]
_REPORT = _REPO / "docs/v7/v7_contribution_table.json"

# The six roles arm C actually runs, quoted from v6_arms._plan_candidates.
_FULL_TEAM = ("framing", "data_split_risk", "feature_scientist",
              "model_experiment_strategist", "independent_critic", "workflow_supervisor")

_CONDITIONS: dict[str, dict[str, Any]] = {
    "full_team": {"roles": _FULL_TEAM, "kind": "team"},
    "drop_framing": {"roles": tuple(r for r in _FULL_TEAM if r != "framing"), "kind": "team"},
    "drop_data_split_risk": {"roles": tuple(r for r in _FULL_TEAM if r != "data_split_risk"),
                             "kind": "team"},
    "drop_feature_scientist": {"roles": tuple(r for r in _FULL_TEAM if r != "feature_scientist"),
                               "kind": "team"},
    "drop_model_experiment_strategist": {
        "roles": tuple(r for r in _FULL_TEAM if r != "model_experiment_strategist"),
        "kind": "team"},
    "drop_independent_critic": {"roles": tuple(r for r in _FULL_TEAM if r != "independent_critic"),
                                "kind": "team"},
    "consolidated_single_agent": {"roles": ("consolidated_agent",), "kind": "consolidated"},
    # ⛔ THE CONTROL THE FIRST RUN SHOWED WAS MISSING. Four of five role drops
    # produced EXACTLY zero delta with zero dispersion -- the shortlist was
    # unchanged -- while the consolidated agent lost badly. The obvious competing
    # explanation is that the team's advantage is not deliberation at all but
    # simply evaluating THREE candidates instead of one. This condition takes the
    # first three candidates of the closed space with NO model call. If it matches
    # the full team, the deliberation contributes nothing beyond the search.
    "arbitrary_three_shortlist": {"roles": None, "kind": "no_deliberation"},
    # ⛔ REPORTED AS ABSENT, NOT AS ZERO. The current agents carry no memory or
    # retrieval mechanism at all. Ablating something that does not exist yields a
    # delta of zero, and publishing that zero would read as "memory does not
    # help" when the true statement is "memory was never built". A fabricated
    # null is worse than a missing one.
    "drop_memory_retrieval": {"roles": None, "kind": "mechanism_absent"},
}

_SEEDS = (11, 23, 42, 57, 91)
_STUDIES = ("v6_cls", "v6_reg")


@dataclass(frozen=True)
class AblationRow:
    condition: str
    per_study: dict[str, Any]
    seeds: int
    status: str


def _role_questions(roles: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    """The committed remit of each role. Quoted from v6_arms, never re-worded.

    Re-wording a question per condition would make the ablation measure the
    prompt rather than the role's presence.
    """
    catalogue = {
        "framing": "Which candidate best fits this task type and primary metric?",
        "data_split_risk": "Which candidate is most robust to grouping and "
                           "distribution shift between folds?",
        "feature_scientist": "Which candidate best handles wide one-hot encoded "
                             "categorical features and missing values?",
        "model_experiment_strategist": "Which candidate gives the best accuracy per "
                                       "unit of training time under a small budget?",
        "independent_critic": "Which candidate is LEAST likely to overfit this sample "
                              "size? Argue against the popular choice.",
        "workflow_supervisor": "Which candidate is the safest default if the others "
                               "disagree?",
        "consolidated_agent": "Choose the single model candidate most likely to generalise.",
    }
    return tuple((role, catalogue[role]) for role in roles)


def _nominations(condition: str, study: str, cache: dict) -> list[str]:
    """Role nominations, cached per (condition, study).

    The generative seam is temperature 0 with a fixed seed and does not depend on
    the cross-validation seed, so re-asking once per CV seed would spend budget to
    receive the same answer. Caching is an efficiency, not a shortcut: the
    nominations that enter every seed are byte-identical either way.
    """
    key = (condition, study)
    if key not in cache:
        ledger = {"generative_calls": 0}
        picks = [
            v6_arms._generative_choice(role=role, study=study,
                                       allowed=v6_arms._CANDIDATE_IDS,
                                       question=question, ledger=ledger)
            for role, question in _role_questions(_CONDITIONS[condition]["roles"])
        ]
        cache[key] = picks
    return cache[key]


def _score_condition(condition: str, study: str, seed: int, cache: dict) -> float:
    """One condition, one study, one fold assignment. Returns the OOF score."""
    source, target = v6_arms._committed_source_frame(study)
    identities, _digest, _sealed = v6_arms._load_custody_membership(study)
    frame = v6_arms._custody_selected_frame(source, identities, study, target)
    y = frame[target]
    features = v6_arms._feature_frame(frame, target)
    row_ids = [str(v) for v in frame["_row_id"]]

    original_seed = v6_arms._SEED
    try:
        v6_arms._SEED = seed          # the fold assignment is what varies
        folds = v6_arms._fold_assignment(y, study)
        if _CONDITIONS[condition]["kind"] == "no_deliberation":
            # No model call at all: the first three of the closed space.
            nominations = list(v6_arms._CANDIDATE_IDS[:3])
        else:
            nominations = _nominations(condition, study, cache)
        if _CONDITIONS[condition]["kind"] == "consolidated":
            shortlist = nominations[:1]
        else:
            ranked = sorted(set(nominations),
                            key=lambda cid: (-nominations.count(cid),
                                             v6_arms._CANDIDATE_IDS.index(cid)))
            shortlist = ranked[:3]
        direction = v6_arms._registration()["studies"][study]["direction"].strip().lower()
        better = (lambda a, b: a > b) if direction == "maximize" else (lambda a, b: a < b)
        best = None
        for candidate_id in shortlist:
            candidate = v6_arms._candidate(candidate_id)
            trial = v6_arms._evaluate_out_of_fold(
                lambda c=candidate: v6_arms._estimator(c, study),
                features, y, row_ids, folds, study)
            if best is None or better(trial["score"], best):
                best = trial["score"]
        return float(best)
    finally:
        v6_arms._SEED = original_seed


def _proposals(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Derive bounded proposals from the measured rows.

    ⛔ THE ACTION VOCABULARY IS CLOSED AND EXCLUDES REMOVAL. A role that shows no
    measurable contribution here has shown no contribution UNDER THIS AGGREGATION
    RULE, on two studies, against a five-candidate space. That licenses a redesign
    question, never a retirement.
    """
    measured = {row["condition"]: row for row in rows if row.get("status") == "MEASURED"}
    out: list[dict[str, Any]] = []
    inert = []
    for condition, row in measured.items():
        if not condition.startswith("drop_"):
            continue
        deltas = [stats["mean_delta"] for stats in row["per_study"].values()]
        spreads = [stats["stdev_delta"] or 0.0 for stats in row["per_study"].values()]
        if all(abs(d) <= s for d, s in zip(deltas, spreads)):
            inert.append(condition.removeprefix("drop_"))
    if inert:
        out.append({
            "action": "redesign",
            "target": "shortlist aggregation rule",
            "finding": f"removing any of {inert} left the evaluated shortlist unchanged, so these "
                       f"roles had no effect on WHICH candidates were tried. Under a "
                       f"top-three-by-vote rule over five candidates, one vote rarely moves the "
                       f"top three. This is a property of the AGGREGATION, not evidence that the "
                       f"roles are worthless.",
            "question": "does an aggregation rule exist under which distinct role remits change "
                        "the candidate set? If not, six remits are decoration.",
        })
    control = measured.get("arbitrary_three_shortlist")
    if control is not None:
        deltas = [stats["mean_delta"] for stats in control["per_study"].values()]
        spreads = [stats["stdev_delta"] or 0.0 for stats in control["per_study"].values()]
        if all(abs(d) <= max(s, 1e-9) for d, s in zip(deltas, spreads)):
            out.append({
                "action": "further_study",
                "target": "the value of deliberation itself",
                "finding": "an arbitrary three-candidate shortlist chosen with NO model call "
                           "matched the full six-role team. On this evidence the team's advantage "
                           "over the consolidated agent comes from evaluating three candidates "
                           "rather than one — from the SEARCH, not from the deliberation.",
                "question": "does role deliberation beat an arbitrary shortlist of equal size on "
                            "any study? Until it does, the six-role structure is unsupported.",
            })
    return out or [{"action": "none", "target": "", "finding": "no bounded proposal is licensed "
                                                               "by these results.", "question": ""}]


def run_ablation_study() -> dict[str, Any]:
    """Run every condition across every seed and both studies."""
    cache: dict = {}
    raw: dict[str, dict[str, list[float]]] = {}
    for condition, spec in _CONDITIONS.items():
        if spec["kind"] == "mechanism_absent":
            continue
        raw[condition] = {}
        for study in _STUDIES:
            raw[condition][study] = [_score_condition(condition, study, seed, cache)
                                     for seed in _SEEDS]

    rows: list[dict[str, Any]] = []
    for condition, spec in _CONDITIONS.items():
        if spec["kind"] == "mechanism_absent":
            rows.append({
                "condition": condition,
                "status": "MECHANISM_ABSENT",
                "seeds": len(_SEEDS),
                "per_study": {},
                "note": "No memory or retrieval mechanism exists in the current agents, so this "
                        "cannot be ablated. A delta of zero is NOT reported: it would read as "
                        "'memory does not help' when the true statement is 'memory was never "
                        "built'.",
                "max_generative_calls": 60,
                "max_experiments": v6_arms._MAX_EXPERIMENTS,
                "candidate_space_version": v6_arms._CANDIDATE_SPACE_VERSION,
            })
            continue
        per_study: dict[str, Any] = {}
        for study in _STUDIES:
            scores = raw[condition][study]
            base = raw["full_team"][study]
            direction = v6_arms._registration()["studies"][study]["direction"].strip().lower()
            # Positive delta ALWAYS means "the full team did better", i.e. the
            # removed role contributed. The sign is normalised per direction so a
            # reader never has to remember which metric is inverted.
            deltas = [(b - s) if direction == "maximize" else (s - b)
                      for s, b in zip(scores, base)]
            per_study[study] = {
                "mean_score": mean(scores),
                "stdev_score": stdev(scores) if len(scores) > 1 else None,
                "mean_delta": mean(deltas),
                "stdev_delta": stdev(deltas) if len(deltas) > 1 else None,
                "n": len(deltas),
                "metric": v6_arms._registration()["studies"][study]["metric"],
                "delta_convention": "positive = full team better = the removed role contributed",
            }
        rows.append({
            "condition": condition,
            "status": "MEASURED",
            "seeds": len(_SEEDS),
            "per_study": per_study,
            "max_generative_calls": 60,
            "max_experiments": v6_arms._MAX_EXPERIMENTS,
            "candidate_space_version": v6_arms._CANDIDATE_SPACE_VERSION,
        })

    table = {
        "schema_version": "1.0.0",
        "artifact": "v7_role_contribution_table",
        "evidence_scope": "DEVELOPMENT out-of-fold, SEARCH partition only. No protected "
                          "partition was read and the consumed V-6 confirmation is not reused.",
        "seeds": list(_SEEDS),
        "rows": rows,
        # ⛔ TYPED ACTIONS FROM A CLOSED SET. Permanent removal is not an
        # available action; the gate forbids retiring a role on two datasets and
        # one consumed protected event.
        "proposals": _proposals(rows),
        "limitations": [
            "Two studies, one of them synthetic. This is a pilot contribution table.",
            "Deltas are measured against a closed five-candidate space. A role whose value "
            "lies in proposing something outside that space cannot show it here.",
            "V-6 demonstrated that fold assignment alone can flip a qualitative result on "
            "these studies. Read any delta smaller than its own dispersion as no effect.",
            "No role may be permanently removed on this evidence. Null or negative results "
            "license a bounded redesign, consolidation or deactivation PROPOSAL only; a "
            "stronger claim needs fresh preregistered studies.",
            "⛔ THE SPACE IS TOO SMALL FOR SELECTION TO MATTER MUCH. Three of five candidates "
            "are evaluated, so any shortlist of three overlaps heavily with any other, and the "
            "best-of-shortlist rule then hides most of the difference. This BOUNDS the "
            "no-deliberation result: it shows deliberation buys nothing HERE, not that it buys "
            "nothing. The decisive follow-up is a candidate space large enough that choosing "
            "three of it is a real decision.",
            "Nominations are cached per condition because the generative seam is temperature 0 "
            "with a fixed seed. Role opinions therefore do not vary across seeds; only the fold "
            "assignment does. This isolates fold noise, and does NOT measure the stability of "
            "the roles' own choices.",
        ],
    }
    _REPORT.parent.mkdir(parents=True, exist_ok=True)
    with _REPORT.open("w", encoding="utf-8") as handle:
        json.dump(table, handle, indent=2)
        handle.write("\n")
    return table


__all__ = ["AblationRow", "run_ablation_study"]
