#!/usr/bin/env python3
"""V-7c runner — ask the local model for a candidate the closed list does not contain.

⛔ DEVELOPMENT DATA ONLY. The frame is the custody-selected DEVELOPMENT partition, the
same one v9_precheck uses. No confirmation read, no terminal read, no cohort, no
entitlement. Every score below is out-of-fold on that partition.

⛔ THE HONEST FAILURE IS A RESULT. If nothing the model proposes clears the frozen 1%
behavioural-distinctness threshold, this writes status=NO_ADMISSIBLE_NOVEL_PROPOSAL
with zero proposals and exits non-zero. It does NOT lower the threshold, widen the
schema, retry until something passes, or promote a near-miss. "The safe expressible
space is too narrow to host the proposition" is a finding, and it is the finding V-9
already produced once for the framing grammar.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v7/run_v7c.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

from backend.brain.v5 import v6_arms as A          # noqa: E402
from backend.brain.v5 import v7c_proposal as P     # noqa: E402

STUDY = "v6_cls"
TASK = "binary classification"
RESULT = REPO / "docs/v7/v7c_novel_proposal_result.json"
# ⛔ THE SAME CONSTANT THE FROZEN ATTACK COMMITTED AT f180c50. Imported by value here
# and asserted below, so the runner cannot quietly disagree with its own instrument.
MIN_DISAGREEMENT = 0.01
ATTEMPTS = 4
ASK_PER_ATTEMPT = 4


def _oof_predictions(candidate, frame, target, folds, features):
    """Out-of-fold predictions for one candidate. The ONLY scoring regime used."""
    import numpy as np
    from sklearn.pipeline import Pipeline

    y = frame[target]
    predictions = np.empty(len(frame), dtype=float)
    with A._single_thread_cpu():
        for fit_idx, score_idx in folds:
            pipeline = Pipeline([
                ("preprocess", A._build_preprocessor(features)),
                ("model", A._estimator(candidate, STUDY)),
            ])
            pipeline.fit(features.iloc[fit_idx], y.iloc[fit_idx])
            predictions[score_idx] = pipeline.predict(features.iloc[score_idx])
    return predictions


def main() -> int:
    import numpy as np

    # the frozen attack's threshold, read from the instrument rather than re-typed
    attack = (REPO / "docs/v7/v7c_novel_proposal_attack.py").read_text(encoding="utf-8")
    if f"_MIN_PREDICTION_DISAGREEMENT = {MIN_DISAGREEMENT}" not in attack:
        raise SystemExit("⛔ the runner's threshold disagrees with the frozen attack's")

    source, target = A._committed_source_frame(STUDY)
    identities, _digest, _sealed = A._load_custody_membership(STUDY)
    frame = A._custody_selected_frame(source, identities, STUDY, target)
    direction = A._registration()["studies"][STUDY]["direction"].strip().lower()
    features = A._feature_frame(frame, target)
    folds = A._fold_assignment(frame[target], STUDY)
    y_true = frame[target]
    print(f"development frame: {len(frame)} rows, {features.shape[1]} features, "
          f"direction={direction}")

    # ── baseline: the closed list, out-of-fold ───────────────────────────
    listed_pred, listed_score = {}, {}
    for candidate in A._CANDIDATE_SPACE:
        cid = candidate["candidate_id"]
        listed_pred[cid] = _oof_predictions(candidate, frame, target, folds, features)
        listed_score[cid] = A._metric_score(STUDY, y_true, listed_pred[cid])
        print(f"  listed {cid:<14} {listed_score[cid]:.4f}")

    # ── the model proposes ───────────────────────────────────────────────
    ledger = {"generative_calls": 0}
    invocations, seen, admitted = [], set(), []
    rejected_equivalent = []
    for attempt in range(ATTEMPTS):
        try:
            record = P.invoke_model(
                study=STUDY, task=TASK, direction=direction,
                listed=list(A._CANDIDATE_SPACE), n=ASK_PER_ATTEMPT,
                attempt=attempt, ledger=ledger)
        except P.ProposalError as exc:
            # ⛔ FAIL LOUD, NEVER SUBSTITUTE. Recorded and re-raised on the last attempt.
            print(f"  attempt {attempt}: {exc}")
            if attempt == ATTEMPTS - 1 and not admitted:
                raise
            continue
        invocations.append(record)
        print(f"  attempt {attempt}: {len(record['proposals'])} typed proposal(s) "
              f"in {record['elapsed_seconds']:.1f}s")

        for proposal in record["proposals"]:
            # ── structural dedup against v6.candidates.1.0.0 ─────────────
            key = (proposal["family"], json.dumps(proposal["params"], sort_keys=True))
            structural = {(c["family"], json.dumps(c["params"], sort_keys=True))
                          for c in A._CANDIDATE_SPACE}
            if key in structural or proposal["candidate_id"] in seen:
                continue
            seen.add(proposal["candidate_id"])

            # ── behavioural dedup: OOF disagreement with EVERY listed ────
            pred = _oof_predictions(proposal, frame, target, folds, features)
            distances = {cid: float(np.mean(pred != other))
                         for cid, other in listed_pred.items()}
            nearest = min(distances, key=distances.get)
            worst = distances[nearest]
            proposal["nearest_listed_candidate"] = nearest
            proposal["min_prediction_disagreement_vs_listed"] = round(worst, 6)
            if worst < MIN_DISAGREEMENT:
                rejected_equivalent.append({
                    "candidate_id": proposal["candidate_id"], "family": proposal["family"],
                    "params": proposal["params"], "nearest": nearest,
                    "disagreement": round(worst, 6)})
                print(f"    reject {proposal['candidate_id']} — {worst:.4f} vs {nearest} "
                      f"(< {MIN_DISAGREEMENT})")
                continue
            proposal["evaluation"] = {
                "scoring_regime": "out_of_fold",
                "score": A._metric_score(STUDY, y_true, pred),
                "metric": "balanced_accuracy",
                "prediction_distinct_values": int(len(np.unique(pred))),
                "folds": len(folds),
            }
            admitted.append(proposal)
            print(f"    ADMIT  {proposal['candidate_id']} {proposal['family']} "
                  f"{proposal['params']} -> {proposal['evaluation']['score']:.4f} "
                  f"(disagrees {worst:.4f} vs {nearest})")

    P.write_invocation_receipt(REPO / "docs/v7", invocations)

    # ── counterfactual: what the study would have chosen without them ────
    better = max if direction == "maximize" else min
    with_scores = dict(listed_score)
    for proposal in admitted:
        with_scores[proposal["candidate_id"]] = proposal["evaluation"]["score"]
    selected_with = better(with_scores, key=with_scores.get) if with_scores else None
    selected_without = better(listed_score, key=listed_score.get)

    status = "NOVEL_PROPOSAL_ADMITTED" if admitted else "NO_ADMISSIBLE_NOVEL_PROPOSAL"
    result = {
        "status": status,
        "study": STUDY,
        "candidate_space_version": A._CANDIDATE_SPACE_VERSION,
        "min_prediction_disagreement_threshold": MIN_DISAGREEMENT,
        "proposals": admitted,
        "rejected_as_equivalent": rejected_equivalent,
        "governance": {
            "validated_by": "backend.brain.v5.v7c_proposal._validate",
            "code_executed": False,
            "generative_calls": ledger["generative_calls"],
            "generative_cap": P._MAX_GENERATIVE_CALLS,
            "gateway_receipts": [
                {"invocation_id": r["invocation_id"], "lease": "llm_inference",
                 "endpoint": r["endpoint"], "model": r["model"],
                 "response_digest": r["response_digest"]}
                for r in invocations
            ],
        },
        "counterfactual": {
            "evaluated_with": sorted(with_scores),
            "evaluated_without": sorted(listed_score),
            "selected_with": selected_with,
            "selected_without": selected_without,
            "score_with": with_scores.get(selected_with),
            "score_without": listed_score.get(selected_without),
        },
        "protected_access": {
            "confirmation_reads": 0,
            "terminal_reads": 0,
            "entitlement_consumed": False,
        },
    }
    RESULT.write_text(json.dumps(result, indent=2, default=float) + "\n", encoding="utf-8")
    print(f"\n{status}: {len(admitted)} admitted, {len(rejected_equivalent)} rejected as "
          f"behaviourally equivalent")
    print(f"selection {selected_without!r} -> {selected_with!r}")
    return 0 if admitted else 1


if __name__ == "__main__":
    raise SystemExit(main())
