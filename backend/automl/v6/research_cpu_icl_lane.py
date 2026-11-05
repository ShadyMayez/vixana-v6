"""RESEARCH_ONLY CPU TabICL lane (vs_autogluon_v1 Stage S loss review, cause T5). V5.5.1 blends CPU TabICLv2 with a
single weight fitted on a 20% holdout: on 168 training rows (seeds) that is 34 rows, and the weight swings from 0 to
0.85 between folds. On small classification tables TabICL is cheap enough to predict out-of-fold on the core's own CV
folds instead, so it joins Caruana selection and stacking like any other member.

``CpuIclLane`` has ``GpuLane``'s interface, so the G1 classification core (which joins lane members as completed
candidates) runs it unchanged; it works in the core's process on CPU, before the CPU candidates, within ``seconds``.
"""

from __future__ import annotations

import time
from typing import Any, Sequence

import numpy as np
import pandas as pd

from .research_core_v5_5_1 import _icl_predict


class CpuIclLane:
    BAG_TEST = False  # True: the test prediction averages the fold-context predictions (AutoGluon-style bagging)

    def __init__(self, members: Sequence[str], *, task_type: str, metric_id: str, k: int, seed: int,
                 estimators: int = 4, context_rows: int = 0, max_features: int = 300, threads: int = 2):
        self.task_type, self.k, self.seed, self.threads = task_type, k, seed, threads
        self.notes: list[str] = []
        self.results: dict[str, tuple[np.ndarray, np.ndarray, float]] = {}

    def start(self, X: Any, y: np.ndarray, X_eval: Any, folds: Sequence[tuple[np.ndarray, np.ndarray]],
              seconds: float) -> None:
        if self.task_type == "REGRESSION":
            return
        t0 = time.perf_counter()
        stop = t0 + max(1.0, seconds)
        try:
            oof, tests = np.zeros((len(y), self.k)), []
            for tr, va in folds:
                if self.BAG_TEST:  # one call per fold: validation and test rows share the fold's context
                    both = _icl_predict(X.iloc[tr], y[tr], pd.concat([X.iloc[va], X_eval]), self.k, self.seed,
                                        self.threads, stop)
                    oof[va], _ = both[:len(va)], tests.append(both[len(va):])
                else:
                    oof[va] = _icl_predict(X.iloc[tr], y[tr], X.iloc[va], self.k, self.seed, self.threads, stop)
            test = np.mean(tests, axis=0) if self.BAG_TEST else \
                _icl_predict(X, y, X_eval, self.k, self.seed, self.threads, stop)
            self.results["icl~oof"] = (oof, test, time.perf_counter() - t0)
            self.notes.append(f"icl~oof: {time.perf_counter() - t0:.0f}s on {len(folds)} folds"
                              + (", bagged test" if self.BAG_TEST else ""))
        except Exception as exc:
            self.notes.append(f"icl~oof {type(exc).__name__}: {exc}"[:160])

    def collect(self, wait_until: float) -> dict[str, tuple[np.ndarray, np.ndarray, float]]:
        return self.results
