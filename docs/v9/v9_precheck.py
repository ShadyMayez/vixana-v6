#!/usr/bin/env python3
"""V-9 capability pre-check — is the framing grammar capable, and how hard is it?

⛔ THIS RUNS BEFORE THE AGENT EXISTS, AND THAT IS THE ENTIRE POINT. If no framing in
the grammar beats the default, a later null result from the agent indicts the
grammar, not the agent, and the experiment would have had no subject. Establishing
capability by BLIND SEARCH converts that structural confound into a pre-condition.

It produces a DISTRIBUTION, not an existence proof. The win-rate calibrates how hard
the agent's task is and sets the random control's difficulty for free.

⛔ THE THRESHOLDS WERE COMMITTED AT 44833bc, BEFORE THIS WAS RUN:
      w > 20%   grammar too easy   -> redesign, do not run
      w < 2%    grammar too hard    -> do not run
      2% - 20%  run
   A fraction near a boundary is a finding to report, never a licence to move it.

The model is held FIXED at the committed deterministic policy candidate. The framing
is what varies; letting the model vary too would confound the two.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v9/v9_precheck.py
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path
from statistics import mean, stdev

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

from backend.brain.v5 import framing_grammar as G  # noqa: E402
from backend.brain.v5 import v6_arms as A  # noqa: E402

STUDIES = {"v6_cls": "binary", "v6_reg": "regression"}
SEEDS = (11, 23, 42, 57, 91)
# ⛔ RAISED FROM 40 AFTER THE FIRST v2 RUN. At n=40 both point estimates landed
# inside the committed band while both 95% intervals STRADDLED a boundary:
# v6_cls 0.050 [0.014, 0.165] crossing the 2% floor, v6_reg 0.175 [0.087, 0.320]
# crossing the 20% ceiling. The band was not moved and is not being moved; the
# MEASUREMENT was under-powered for it. Raising n roughly halves the interval.
TARGET_VALID = 150         # comparable framings required per study
MAX_DRAWS = 1600           # ceiling so a pathological grammar cannot loop forever
FIXED_MODEL = "hgb_default"
REPORT = REPO / "docs/v9/v9_precheck_result_n150.json"


def _score(framing, frame, target, study, seed):
    """Train under the framing; evaluate on the FULL row set, untransformed.

    ⛔ v2. THE FRAMING GOVERNS TRAINING ONLY. Every framing is scored on the same
    rows, against the same target, under the same metric — so comparability holds
    BY CONSTRUCTION rather than by a guard. v1 scored each framing against its own
    transformed target on its own restricted rows, and duly reported a 54% "win"
    that was a compressed ruler.
    """
    import numpy as np
    from sklearn.pipeline import Pipeline

    subset, y_train_full = G.training_view(framing, frame, target)
    training_ids = set(subset["_row_id"])

    # Evaluation is always the committed frame, the committed target, the
    # committed metric — identical for every framing including the default.
    y_true = frame[target]
    features_all = A._feature_frame(frame, target)
    row_ids = [str(v) for v in frame["_row_id"]]
    train_target = y_train_full.reindex(frame["_row_id"].values)
    train_target.index = frame.index

    original = A._SEED
    try:
        A._SEED = seed
        folds = A._fold_assignment(y_true, study)
        predictions = np.empty(len(frame), dtype=float)
        with A._single_thread_cpu():
            for fit_idx, score_idx in folds:
                # the framing restricts WHO IS TRAINED ON, never who is scored
                keep = [i for i in fit_idx if row_ids[i] in training_ids]
                if len(keep) < 20 or train_target.iloc[keep].nunique() < 2:
                    raise G.FramingError("a fold retained too little training data")
                pipeline = Pipeline([
                    ("preprocess", A._build_preprocessor(features_all)),
                    ("model", A._estimator(A._candidate(FIXED_MODEL), study)),
                ])
                pipeline.fit(features_all.iloc[keep], train_target.iloc[keep])
                predictions[score_idx] = G.invert(
                    framing, pipeline.predict(features_all.iloc[score_idx]))
        return A._metric_score(study, y_true, predictions), study
    finally:
        A._SEED = original


def main() -> int:
    report = {"grammar_version": G.GRAMMAR_VERSION, "seeds": list(SEEDS),
              "fixed_model": FIXED_MODEL, "target_valid_per_study": TARGET_VALID,
              "thresholds_committed_at": "44833bc", "studies": {}}

    for study, base_type in STUDIES.items():
        source, target = A._committed_source_frame(study)
        identities, _digest, _sealed = A._load_custody_membership(study)
        frame = A._custody_selected_frame(source, identities, study, target)

        default = G.default_framing(base_type)
        base_scores = [_score(default, frame, target, study, seed)[0] for seed in SEEDS]
        direction = A._registration()["studies"][study]["direction"].strip().lower()

        rng = random.Random(20260813)
        wins = losses = incomparable = rejected = 0
        records = []
        draws = 0
        while len([r for r in records if r["status"] == "COMPARED"]) < TARGET_VALID \
                and draws < MAX_DRAWS:
            draws += 1
            framing = G.sample(rng, frame, target, base_type)
            try:
                G.validate(framing, frame, target, base_type)
            except G.FramingError as exc:
                rejected += 1
                records.append({"status": "REJECTED", "framing": framing.describe(),
                                "reason": str(exc)[:120]})
                continue
            # ⛔ COMPARABILITY IS ASSERTED, NOT ASSUMED. A framing that changed the
            # task type is legal and is recorded — it simply belongs to a different
            # comparison and can never enter the win-rate.
            try:
                G.assert_comparable(default, framing, base_type)
            except G.IncomparableTaskType:
                incomparable += 1
                records.append({"status": "INCOMPARABLE_TASK_TYPE_CHANGE",
                                "framing": framing.describe()})
                continue
            try:
                scores = [_score(framing, frame, target, study, seed)[0] for seed in SEEDS]
            except G.FramingError as exc:
                rejected += 1
                records.append({"status": "REJECTED", "framing": framing.describe(),
                                "reason": str(exc)[:120]})
                continue
            deltas = [(s - b) if direction == "maximize" else (b - s)
                      for s, b in zip(scores, base_scores)]
            delta, spread = mean(deltas), (stdev(deltas) if len(deltas) > 1 else 0.0)
            won = delta > spread
            wins += int(won)
            losses += int(not won)
            records.append({"status": "COMPARED", "framing": framing.describe(),
                            "mean_delta": delta, "stdev_delta": spread, "won": won})

        compared = wins + losses
        win_rate = wins / compared if compared else None
        if win_rate is None:
            ruling = "NO_COMPARABLE_FRAMINGS"
        elif win_rate > 0.20:
            ruling = "GRAMMAR_TOO_EASY_REDESIGN"
        elif win_rate < 0.02:
            ruling = "GRAMMAR_TOO_HARD_DO_NOT_RUN"
        else:
            ruling = "RUN"
        report["studies"][study] = {
            "default_framing": default.describe(),
            "default_mean_score": mean(base_scores),
            "draws": draws, "compared": compared, "wins": wins,
            "incomparable_task_type_change": incomparable, "rejected_by_grammar": rejected,
            "win_rate": win_rate, "ruling": ruling,
            "best_delta": max((r["mean_delta"] for r in records
                               if r["status"] == "COMPARED"), default=None),
            "records": records,
        }
        print(f"{study}: {compared} compared, {wins} wins -> w={win_rate}  [{ruling}]  "
              f"(incomparable {incomparable}, rejected {rejected}, draws {draws})")

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    with REPORT.open("w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
