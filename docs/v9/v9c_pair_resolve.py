#!/usr/bin/env python3
"""V-9c — resolve `v6_cls` admissibility against the structurally derived q_max.

⛔ HARD STOP AT n=1000, COMMITTED AT docs/v9/v9c_endpoint_preregistration.md BEFORE
THIS RAN. If the interval has not closed by then, undetermined IS the answer. An
experiment whose sample size grows until it resolves is not measuring what it thinks
it is.

⛔ PAIRS ARE SAMPLED WITHOUT REPLACEMENT, and the single-predicate pool is widened to
120 draws because V-9b's 35 survivors admit only 595 distinct pairs — fewer than the
committed stop. Counting repeats as independent draws would make the interval a lie.

v9b_pair_search.py is left untouched as the record of the completed n=150 run.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v9/v9c_pair_resolve.py
"""
from __future__ import annotations

import importlib.util, json, math, random, sys
from pathlib import Path
from statistics import mean, stdev

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))
_spec = importlib.util.spec_from_file_location("v9b", REPO / "docs/v9/v9b_pair_search.py")
V9B = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(V9B)
from backend.brain.v5 import framing_grammar as G  # noqa: E402
from backend.brain.v5 import v6_arms as A  # noqa: E402

STUDY, BASE = "v6_cls", "binary"
Q_MAX = 0.005563           # 9cf6e3f, derived from N=40 and the 0.20 bar
N_TARGET, N_STOP = 700, 1000
SINGLE_POOL = 120
REPORT = REPO / "docs/v9/v9c_result.json"


def wilson(k, n, z=1.96):
    if n == 0:
        return 0.0, 1.0
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (c - m) / d), min(1.0, (c + m) / d)


def main() -> int:
    done = V9B._load_checkpoint()
    source, target = A._committed_source_frame(STUDY)
    identities, _d, _s = A._load_custody_membership(STUDY)
    frame = A._custody_selected_frame(source, identities, STUDY, target)
    direction = A._registration()["studies"][STUDY]["direction"].strip().lower()
    base = [V9B.PC._score(G.default_framing(BASE), frame, target, STUDY, s)
            [0] for s in V9B.PC.SEEDS]

    rng = random.Random(20260814)
    pool = []
    for predicate in V9B._atomic_predicates(rng, frame, target, SINGLE_POOL):
        framing = G.Framing("identity", None, (predicate,), G.legal_metrics(BASE)[0])
        try:
            G.validate(framing, frame, target, BASE); G.training_view(framing, frame, target)
            _delta, _spread, won = V9B._evaluate(framing, frame, target, STUDY, base,
                                                 direction, stage="single", done=done)
        except G.FramingError:
            continue
        if not won:
            pool.append(predicate)
    available = len(pool) * (len(pool) - 1) // 2
    print(f"pool {len(pool)} non-winning predicates -> {available} distinct pairs available")
    if available < N_STOP:
        print(f"⛔ pool admits fewer distinct pairs than the committed stop {N_STOP}")

    seen, tested, wins, winners = set(), 0, 0, []
    attempts = 0
    while tested < N_STOP and attempts < N_STOP * 20:
        attempts += 1
        left, right = rng.sample(pool, 2)
        if left.column == right.column:
            continue
        key = tuple(sorted((f"{left.column}{left.operator}{left.value}",
                            f"{right.column}{right.operator}{right.value}")))
        if key in seen:
            continue                      # WITHOUT REPLACEMENT
        seen.add(key)
        framing = G.Framing("identity", None, (left, right), G.legal_metrics(BASE)[0])
        try:
            G.validate(framing, frame, target, BASE); G.training_view(framing, frame, target)
            delta, spread, won = V9B._evaluate(framing, frame, target, STUDY, base,
                                               direction, stage="pair", done=done)
        except G.FramingError:
            continue
        tested += 1
        if won:
            wins += 1
            winners.append({"framing": framing.describe(), "mean_delta": delta,
                            "stdev_delta": spread,
                            "columns": tuple(sorted((left.column, right.column)))})
        if tested % 50 == 0:
            lo, hi = wilson(wins, tested)
            print(f"  n={tested:4} wins={wins:3} q={wins/tested:.5f} CI[{lo:.5f},{hi:.5f}]")
        # stop early only when the ANSWER is already determined, never to chase one
        if tested >= N_TARGET:
            lo, hi = wilson(wins, tested)
            if hi <= Q_MAX or lo > Q_MAX:
                break

    lo, hi = wilson(wins, tested)
    if hi <= Q_MAX:
        verdict = "ADMISSIBLE"
    elif lo > Q_MAX:
        verdict = "NOT_ADMISSIBLE"
    else:
        verdict = "UNDETERMINED_AT_COMMITTED_STOP"
    report = {"study": STUDY, "q_max": Q_MAX, "n": tested, "wins": wins,
              "q": wins / tested if tested else None, "ci": [lo, hi], "verdict": verdict,
              "p_best_of_40": 1 - (1 - wins / tested) ** 40 if tested else None,
              "pool": len(pool), "distinct_pairs_available": available,
              "committed_stop": N_STOP, "pre_registration": "v9c_endpoint_preregistration.md",
              "winners": sorted(winners, key=lambda w: -w["mean_delta"])[:15]}
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"\n{STUDY}: n={tested} wins={wins} q={report['q']:.5f} "
          f"CI[{lo:.5f},{hi:.5f}] vs q_max={Q_MAX}  -> {verdict}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
