#!/usr/bin/env python3
"""V-9b — do COMPOSITIONAL winners exist in the existing studies?

⛔ PAIRS ARE DRAWN ONLY FROM INDIVIDUALLY-NON-WINNING PREDICATES. A conjunction whose
element already wins alone is a single-axis winner wearing a conjunction; counting it
would inflate the rate with exactly what the compositional constraint exists to exclude.
The single-predicate pool is therefore evaluated FIRST and winners are removed from it.

⛔ THE WINNERS' DISTRIBUTION IS REPORTED, NOT ONLY THEIR COUNT. Searchability applies one
level up: a low count concentrated in one column pair is a sweepable neighbourhood, not a
sparse winning set.

Pre-registration: docs/v9/v9b_pair_preregistration.md, committed at 892d467 before this ran.
N = 40, fixed before the measurement and not movable after it.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v9/v9b_pair_search.py
"""
from __future__ import annotations

import collections
import importlib.util
import json
import random
import sys
from pathlib import Path
from statistics import mean, stdev

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

_spec = importlib.util.spec_from_file_location("v9_precheck", REPO / "docs/v9/v9_precheck.py")
PC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(PC)

from backend.brain.v5 import framing_grammar as G  # noqa: E402
from backend.brain.v5 import v6_arms as A  # noqa: E402

STUDIES = {"v6_cls": "binary", "v6_reg": "regression"}
N_BUDGET = 40              # fixed at 892d467; NOT movable after the measurement
SINGLE_POOL = 60           # single predicates evaluated to build the pool
PAIR_SAMPLES = 150         # compositional pairs tested per study
ADMISSIBLE_AT = 0.20
REPORT = REPO / "docs/v9/v9b_pair_result.json"
# ⛔ CHECKPOINTED BECAUSE THREE-HOUR RUNS KEEP DYING WITH THE SESSION. Two prior
# multi-hour measurements were killed and left NOTHING — the cost was not the
# compute, it was that the evidence had to be regenerated from zero. Every
# evaluation is appended here as it completes, and a restart skips what is already
# recorded. The RNG is seeded, so the candidate sequence regenerates identically
# and the keys line up.
CHECKPOINT = REPO / "docs/v9/v9b_checkpoint.jsonl"


def _load_checkpoint() -> dict:
    done = {}
    if CHECKPOINT.exists():
        for line in CHECKPOINT.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue          # a torn final line from a kill mid-write
            done[(record["study"], record["stage"], record["key"])] = record
    return done


def _append_checkpoint(record: dict) -> None:
    CHECKPOINT.parent.mkdir(parents=True, exist_ok=True)
    with CHECKPOINT.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")
        handle.flush()


def _atomic_predicates(rng, frame, target, count):
    """A pool of single predicates, drawn blind from the same grammar."""
    import pandas as pd

    out, seen = [], set()
    columns = [c for c in frame.columns if c not in (target, "_row_id")]
    while len(out) < count * 4 and len(seen) < count * 8:
        column = rng.choice(columns)
        series = frame[column].dropna()
        if series.empty:
            continue
        if pd.api.types.is_numeric_dtype(series):
            predicate = G.Predicate(column, rng.choice((">=", "<=")),
                                    float(series.quantile(rng.uniform(0.05, 0.4))))
        else:
            predicate = G.Predicate(column, rng.choice(("==", "!=")),
                                    str(rng.choice(series.unique().tolist())))
        key = (predicate.column, predicate.operator, str(predicate.value))
        if key in seen:
            continue
        seen.add(key)
        out.append(predicate)
        if len(out) >= count:
            break
    return out[:count]


def _evaluate(framing, frame, target, study, base_scores, direction,
              *, stage=None, done=None):
    """Evaluate, reusing a checkpointed result when one exists."""
    key = framing.describe()
    if done is not None and stage is not None:
        cached = done.get((study, stage, key))
        if cached is not None:
            return cached["delta"], cached["spread"], cached["won"]
    scores = [PC._score(framing, frame, target, study, seed)[0] for seed in PC.SEEDS]
    deltas = [(s - b) if direction == "maximize" else (b - s)
              for s, b in zip(scores, base_scores)]
    delta = mean(deltas)
    spread = stdev(deltas) if len(deltas) > 1 else 0.0
    won = delta > spread
    if done is not None and stage is not None:
        record = {"study": study, "stage": stage, "key": key,
                  "delta": delta, "spread": spread, "won": won}
        done[(study, stage, key)] = record
        _append_checkpoint(record)
    return delta, spread, won


def main() -> int:
    report = {"pre_registration": "892d467", "N_budget": N_BUDGET,
              "admissible_at": ADMISSIBLE_AT, "grammar": G.GRAMMAR_VERSION, "studies": {}}
    done = _load_checkpoint()
    if done:
        print(f"resuming: {len(done)} evaluations already checkpointed")

    for study, base_type in STUDIES.items():
        source, target = A._committed_source_frame(study)
        identities, _d, _s = A._load_custody_membership(study)
        frame = A._custody_selected_frame(source, identities, study, target)
        direction = A._registration()["studies"][study]["direction"].strip().lower()
        base_scores = [PC._score(G.default_framing(base_type), frame, target, study, seed)[0]
                       for seed in PC.SEEDS]

        rng = random.Random(20260814)
        # ── stage 1: the single-predicate pool, winners removed ─────────
        pool, single_winners = [], []
        for predicate in _atomic_predicates(rng, frame, target, SINGLE_POOL):
            framing = G.Framing("identity", None, (predicate,),
                                G.legal_metrics(base_type)[0])
            try:
                G.validate(framing, frame, target, base_type)
                G.training_view(framing, frame, target)
                delta, spread, won = _evaluate(framing, frame, target, study,
                                               base_scores, direction,
                                               stage="single", done=done)
            except G.FramingError:
                continue
            if won:
                single_winners.append(framing.describe())
            else:
                pool.append(predicate)
        print(f"{study}: pool {len(pool)} non-winning predicates "
              f"({len(single_winners)} discarded as single-axis winners)")

        # ── stage 2: conjunctions of two INDIVIDUALLY NON-WINNING predicates ──
        tested = wins = 0
        winners = []
        attempts = 0
        while tested < PAIR_SAMPLES and attempts < PAIR_SAMPLES * 6 and len(pool) >= 2:
            attempts += 1
            left, right = rng.sample(pool, 2)
            if left.column == right.column:
                continue
            framing = G.Framing("identity", None, (left, right),
                                G.legal_metrics(base_type)[0])
            try:
                G.validate(framing, frame, target, base_type)
                G.training_view(framing, frame, target)
                delta, spread, won = _evaluate(framing, frame, target, study,
                                               base_scores, direction,
                                               stage="pair", done=done)
            except G.FramingError:
                continue
            tested += 1
            if won:
                wins += 1
                winners.append({"framing": framing.describe(), "mean_delta": delta,
                                "stdev_delta": spread,
                                "columns": tuple(sorted((left.column, right.column)))})

        q = wins / tested if tested else None
        saturation = 1 - (1 - q) ** N_BUDGET if q is not None else None
        # ⛔ Distribution, not only count: concentrated winners are a sweepable
        # neighbourhood however few of them there are.
        pairs = collections.Counter(tuple(w["columns"]) for w in winners)
        concentration = (max(pairs.values()) / len(winners)) if winners else None

        if q is None or wins == 0:
            branch = "BRANCH_3_NO_COMPOSITIONAL_WINNERS"
        elif saturation <= ADMISSIBLE_AT:
            branch = "BRANCH_1_ADMISSIBLE"
        else:
            branch = "BRANCH_2_THIRD_STUDY_REQUIRED"

        report["studies"][study] = {
            "single_pool": len(pool), "single_winners_discarded": len(single_winners),
            "pairs_tested": tested, "pair_wins": wins, "q": q,
            "p_blind_best_of_N": saturation, "branch": branch,
            "distinct_column_pairs_among_winners": len(pairs),
            "largest_column_pair_share": concentration,
            "winner_column_pairs": {str(k): v for k, v in pairs.most_common()},
            "winners": sorted(winners, key=lambda w: -w["mean_delta"])[:10],
        }
        print(f"   pairs {tested}, wins {wins} -> q={q}  P(best-of-{N_BUDGET})="
              f"{saturation}  [{branch}]")
        if winners:
            print(f"   winners span {len(pairs)} column pairs, largest share "
                  f"{concentration:.2f}")

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    with REPORT.open("w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
