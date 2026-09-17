#!/usr/bin/env python3
"""Independent attack on the DEFAULT-PATH three-way split wiring.

WRITTEN BEFORE THE WIRING EXISTS, deliberately, and committed before any Codex
dispatch so the implementation cannot be shaped by knowing what is checked.

This is the step that moves the attribution ceiling, so it gets its own attack
rather than riding on the custody suite. The custody suite proves the controls
work when called. This proves the PRODUCTION DEFAULT PATH actually calls them.

MANDATED CONTRACT (the work order must implement these observables):
  * with default config — `disable_internal_holdout` NOT set — the frame that
    reaches nested CV is the SEARCH partition, not the full development set
  * `V5Pipeline` exposes `partition_commitment`: a mapping with row counts and
    CONTENT digests for search / confirmation / terminal
  * the terminal partition never reaches the training path

WHY THE DEFAULT BRANCH SPECIFICALLY (the W1 lesson): a seam exercised only on
the non-default `train_test_split` path passes a naive assertion while missing
production entirely. `disable_internal_holdout` defaults to True and that is
exactly what changes, so every assertion here runs with config `{}`.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/wp2_independent_wiring_attack.py
Exit 0 = every check executed AND passed. NOT_IMPLEMENTED is not a pass.
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import sys
import tempfile

import pandas as pd

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
_tmp = pathlib.Path(tempfile.mkdtemp())
os.environ.setdefault("VIXANA_GOVERNANCE_SIGNING_KEY_PATH", str(_tmp / "wiring_key"))
os.environ.setdefault("VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH", str(_tmp / "wiring_keys.json"))

passed: list[str] = []
failures: list[str] = []
absent: list[str] = []

# 2,781 rows is the working total; 64/16/20 gives exactly 1780/445/556.
TOTAL, SEARCH, CONFIRM, TERMINAL = 2781, 1780, 445, 556


def P(label): passed.append(label)
def F(label, detail): failures.append(f"{label}: {detail}")
def NI(label, detail): absent.append(f"{label}: {detail}")


def dataset() -> pd.DataFrame:
    """Content-unique rows, so a content commitment is meaningful."""
    return pd.DataFrame({
        "feat_a": list(range(TOTAL)),
        "feat_b": [(i * 7) % 101 for i in range(TOTAL)],
        "target": [i % 2 for i in range(TOTAL)],
    })


def content_digest(df: pd.DataFrame) -> str:
    keep = [c for c in df.columns if not c.startswith("_")]
    return hashlib.sha256(
        pd.util.hash_pandas_object(df[keep], index=False).values.tobytes()
    ).hexdigest()


class _Captured(Exception):
    pass


class _CaptureCV:
    """Stand-in for StratifiedKFold that captures the frame reaching nested CV."""
    captured: list = []

    def __init__(self, *a, **k):
        pass

    def split(self, X, y=None, groups=None):
        _CaptureCV.captured.append(X.copy() if hasattr(X, "copy") else X)
        raise _Captured


def run_default_to_partition(tmp: pathlib.Path):
    """Drive V5Pipeline with DEFAULT config until the frame reaches nested CV."""
    from backend.brain.v5 import v5_pipeline as vp

    _CaptureCV.captured = []
    original = getattr(vp, "StratifiedKFold", None)
    if original is None:
        raise RuntimeError("v5_pipeline has no StratifiedKFold to intercept")
    vp.StratifiedKFold = _CaptureCV
    try:
        class _Brain:
            def __getattr__(self, _n):
                return lambda *a, **k: {}
        pipe = vp.V5Pipeline(brain=_Brain(), run_dir=str(tmp), config={})   # DEFAULT
        try:
            pipe.run(dataset(), target_col="target")
        except _Captured:
            pass
        except Exception as exc:                      # noqa: BLE001
            if not _CaptureCV.captured:
                raise RuntimeError(f"never reached nested CV: {type(exc).__name__}: {exc}")
        return pipe, (_CaptureCV.captured[0] if _CaptureCV.captured else None)
    finally:
        vp.StratifiedKFold = original


# ── CONTROL — must run first ──────────────────────────────────────────────────
# If a legitimate DEFAULT-config run cannot reach the partition step at all, every
# check below is a broken fixture rather than a finding.
pipe = train_frame = None
try:
    pipe, train_frame = run_default_to_partition(_tmp)
    if train_frame is None:
        NI("CONTROL", "default-config run never reached nested CV; nothing below is evidence")
    else:
        P(f"CONTROL — default-config run reached the partition step ({len(train_frame)} rows)")
except Exception as exc:  # noqa: BLE001
    NI("CONTROL", f"{type(exc).__name__}: {exc}")

# ── W-A: the DEFAULT branch must yield the SEARCH partition, not all rows ────
if train_frame is None:
    NI("W-A default produces search partition", "CONTROL did not complete")
elif len(train_frame) == TOTAL:
    F("W-A default produces search partition",
      f"the default path passed ALL {TOTAL} rows to nested CV — it still performs no "
      f"partitioning. This is the pre-wiring behaviour; the attribution ceiling stands.")
elif len(train_frame) != SEARCH:
    F("W-A default produces search partition",
      f"default path yielded {len(train_frame)} rows, expected {SEARCH}")
else:
    P("W-A default branch yields the 1,780-row search partition")

# ── W-B: the pipeline must publish a CONTENT-bound partition commitment ──────
commitment = getattr(pipe, "partition_commitment", None) if pipe is not None else None
if commitment is None:
    NI("W-B partition commitment published",
       "V5Pipeline exposes no `partition_commitment`; counts and content digests for "
       "search/confirmation/terminal are unobservable from a production run")
else:
    try:
        counts = {k: commitment[k]["row_count"] for k in ("search", "confirmation", "terminal")}
        digs = {k: commitment[k]["content_digest"] for k in ("search", "confirmation", "terminal")}
        if counts != {"search": SEARCH, "confirmation": CONFIRM, "terminal": TERMINAL}:
            F("W-B partition commitment", f"counts {counts} != 1780/445/556")
        elif len(set(digs.values())) != 3:
            F("W-B partition commitment", "two partitions share a content digest")
        else:
            P("W-B partition commitment is content-bound with correct counts")
    except Exception as exc:  # noqa: BLE001
        F("W-B partition commitment", f"malformed: {type(exc).__name__}: {exc}")

# ── W-C: the terminal partition must not reach the training path ─────────────
if train_frame is None or commitment is None:
    NI("W-C terminal sealed", "CONTROL or W-B did not complete")
else:
    try:
        train_dig = content_digest(train_frame)
        if train_dig == commitment["terminal"]["content_digest"]:
            F("W-C terminal sealed", "the frame reaching nested CV IS the terminal partition")
        elif len(train_frame) > SEARCH:
            F("W-C terminal sealed",
              f"training frame has {len(train_frame)} rows, more than the search partition — "
              f"protected rows may be included")
        else:
            P("W-C terminal partition absent from the training path")
    except Exception as exc:  # noqa: BLE001
        NI("W-C NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── report ───────────────────────────────────────────────────────────────────
total = len(passed) + len(failures) + len(absent)
print(f"independent wiring attack: {total} checks · {len(passed)} passed · "
      f"{len(failures)} FAILED · {len(absent)} NOT_IMPLEMENTED")
for f in failures:
    print(f"  [FAILED] {f}")
for a in absent:
    print(f"  [NOT_IMPLEMENTED] {a}")
for p in passed:
    print(f"  [passed] {p}")
print()
print("NOT_IMPLEMENTED is not a pass. The ceiling moves only when W-A, W-B and W-C all pass.")
sys.exit(0 if (not failures and not absent) else 1)
