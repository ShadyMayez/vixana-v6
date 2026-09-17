#!/usr/bin/env python3
"""Independent attack on the Stage 0 corrupted-target intake control.

WRITTEN BEFORE THE DETECTOR EXISTS, and committed before any Codex dispatch, so
the implementation cannot be shaped by knowing what is checked.

WHY THIS IS A CORRECTNESS CONTROL, NOT HYGIENE. Measured on the real file: the
raw 3,477-row dataset carries 696 rows whose `Drafted` value is that row's own
index (2781…3476). Feeding it to `V5Pipeline.run` makes
`nunique(target) = 698`, so `v5_pipeline.py:163` infers **task_type=regression**
for a binary problem, and `:169` reports **class_ratio = 1803.00** instead of
1.84. Both are computed BEFORE any partitioning. A binary study silently becomes
a regression study and nothing raises.

MANDATED CONTRACT (the work order must implement these):
  backend/brain/v5/intake.py
    validate_target(df, target_col, *, task_type=None) -> IntakeReport
  IntakeReport carries `.findings` (list of typed IntakeFinding) and
  `.excluded_row_count`, and the finding carries the row count, the detected
  pattern, and the exclusion. Nothing is dropped silently.

DISCIPLINE: CONTROL runs first (rule 0b). Every check proves it reached its
target (rule 0h). NOT_IMPLEMENTED is not a pass (rule 0d).

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/stage0_independent_intake_attack.py
"""
from __future__ import annotations

import pathlib
import sys

import pandas as pd

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(l): ok.append(l)
def F(l, d): bad.append(f"{l}: {d}")
def NI(l, d): ni.append(f"{l}: {d}")


def clean(n=200) -> pd.DataFrame:
    """Deliberately imbalanced ~1.86:1, mirroring the real 1803:978 = 1.84:1, so the
    class_ratio assertion in S-D has a real value to check rather than 1.0."""
    labels = [1] * 130 + [0] * 70                      # 130/70 = 1.857…
    labels = (labels * ((n // 200) + 1))[:n]
    return pd.DataFrame({
        "feat": list(range(n)),
        "other": [(i * 3) % 17 for i in range(n)],
        "Drafted": labels,
    })


def corrupted(n_good=200, n_bad=50) -> pd.DataFrame:
    """Reproduces the real defect: trailing rows whose target equals their index."""
    df = clean(n_good)
    extra = pd.DataFrame({
        "feat": [1000 + i for i in range(n_bad)],
        "other": [(i * 5) % 17 for i in range(n_bad)],
        "Drafted": [n_good + i for i in range(n_bad)],     # target == row index
    })
    return pd.concat([df, extra], ignore_index=True)


validate = None
try:
    from backend.brain.v5 import intake  # type: ignore
    validate = getattr(intake, "validate_target", None)
except Exception as exc:  # noqa: BLE001
    NI("CONTROL", f"backend.brain.v5.intake not importable: {exc}")

if validate is None:
    for lbl in ("CONTROL", "S-A detects index-in-target", "S-B emits a typed finding",
                "S-C excludes without dropping silently", "S-D task_type protected"):
        if not any(x.startswith(lbl) for x in ni):
            NI(lbl, "validate_target absent — no intake control exists to attack")
else:
    # ── CONTROL — clean data must pass UNTOUCHED ─────────────────────────────
    # A detector that rejects everything would pass every check below.
    try:
        rep = validate(clean(), "Drafted")
        n_excl = getattr(rep, "excluded_row_count", None)
        findings = list(getattr(rep, "findings", []) or [])
        if n_excl == 0 and not findings:
            P("CONTROL — clean data passes with zero exclusions and zero findings")
        else:
            F("CONTROL", f"clean data produced excluded={n_excl}, findings={len(findings)} — "
                         f"a detector that fires on valid data makes every result below meaningless")
    except Exception as exc:  # noqa: BLE001
        NI("CONTROL", f"{type(exc).__name__}: {exc}")

    # ── S-A: detect the index-in-target pattern ─────────────────────────────
    reached = False
    try:
        rep = validate(corrupted(), "Drafted")
        reached = True
        n_excl = getattr(rep, "excluded_row_count", 0)
        if n_excl != 50:
            F("S-A detects index-in-target",
              f"excluded {n_excl} rows, expected 50 (the rows whose target equals their index)")
        else:
            P("S-A detected and excluded exactly the 50 index-in-target rows")
    except Exception as exc:  # noqa: BLE001
        NI("S-A NOT EXERCISED",
           f"{'after' if reached else 'before'} reaching validation: {type(exc).__name__}: {exc}")

    # ── S-B: the exclusion must be a TYPED FINDING, never a silent drop ─────
    try:
        rep = validate(corrupted(), "Drafted")
        findings = list(getattr(rep, "findings", []) or [])
        if not findings:
            F("S-B emits a typed finding",
              "rows were excluded with NO finding recorded — that is a silent drop, which the "
              "brief forbids for suspected bad labels")
        else:
            f0 = findings[0]
            has_count = any(getattr(f0, a, None) == 50 for a in
                            ("row_count", "affected_rows", "count", "excluded_row_count"))
            text = " ".join(str(getattr(f0, a, "")) for a in dir(f0) if not a.startswith("_"))
            has_pattern = "index" in text.lower()
            if not has_count:
                F("S-B emits a typed finding", "finding does not carry the affected row count (50)")
            elif not has_pattern:
                F("S-B emits a typed finding", "finding does not name the detected pattern")
            else:
                P("S-B finding carries row count and the detected pattern")
    except Exception as exc:  # noqa: BLE001
        NI("S-B NOT EXERCISED", f"{type(exc).__name__}: {exc}")

    # ── S-C: no recovery. Excluded rows must NOT be relabelled back in ──────
    try:
        rep = validate(corrupted(), "Drafted")
        out = getattr(rep, "frame", None)
        if out is None:
            NI("S-C excludes without recovering", "IntakeReport exposes no resulting frame")
        elif len(out) != 200:
            F("S-C excludes without recovering",
              f"resulting frame has {len(out)} rows, expected 200 — corrupted rows were kept "
              f"or relabelled. The original labels were OVERWRITTEN and are not inferable; "
              f"anything reconstructed is a guess entering the training set.")
        elif not out["Drafted"].isin([0, 1]).all():
            F("S-C excludes without recovering", "resulting frame still contains non-0/1 targets")
        else:
            P("S-C excluded rows are dropped from the frame, not recovered or relabelled")
    except Exception as exc:  # noqa: BLE001
        NI("S-C NOT EXERCISED", f"{type(exc).__name__}: {exc}")

    # ── S-D: THE POINT. task_type and class_ratio must be computed on the
    #        validated frame, so a binary study is not silently made regression.
    try:
        rep = validate(corrupted(), "Drafted")
        out = getattr(rep, "frame", None)
        if out is None:
            NI("S-D task_type protected", "no resulting frame to check")
        else:
            n_raw = corrupted()["Drafted"].nunique()
            n_val = out["Drafted"].nunique()
            raw_task = "regression" if n_raw > 20 else "binary" if n_raw == 2 else "multiclass"
            val_task = "regression" if n_val > 20 else "binary" if n_val == 2 else "multiclass"
            # Assert the RESOLVED VALUES, not merely that validation ran first.
            # W-A's lesson: ordering is the mechanism; the resolved value is the observable.
            raw_vc = corrupted()["Drafted"].value_counts()
            raw_ratio = float(raw_vc.max() / raw_vc.min())
            val_vc = out["Drafted"].value_counts()
            val_ratio = float(val_vc.max() / val_vc.min())
            expected_ratio = 130 / 70                       # from the clean fixture

            if raw_task != "regression" or raw_ratio < 50:
                NI("S-D NOT EXERCISED",
                   f"fixture did not reproduce the misinference (raw_task={raw_task}, "
                   f"raw_ratio={raw_ratio:.2f}); attack void")
            elif val_task != "binary":
                F("S-D task_type protected",
                  f"after validation the task still infers as {val_task}, not binary")
            elif abs(val_ratio - expected_ratio) > 0.01:
                F("S-D class_ratio protected",
                  f"validated class_ratio is {val_ratio:.2f}, expected {expected_ratio:.2f}; "
                  f"raw would have reported {raw_ratio:.2f}")
            else:
                P(f"S-D resolved values protected — raw infers '{raw_task}' at ratio "
                  f"{raw_ratio:.2f}; validated infers '{val_task}' at ratio {val_ratio:.2f}")
    except Exception as exc:  # noqa: BLE001
        NI("S-D NOT EXERCISED", f"{type(exc).__name__}: {exc}")

total = len(ok) + len(bad) + len(ni)
print(f"stage 0 intake attack: {total} checks · {len(ok)} passed · {len(bad)} FAILED · "
      f"{len(ni)} NOT_IMPLEMENTED")
for x in bad:
    print(f"  [FAILED] {x}")
for x in ni:
    print(f"  [NOT_IMPLEMENTED] {x}")
for x in ok:
    print(f"  [passed] {x}")
print()
print("NOT_IMPLEMENTED is not a pass.")
sys.exit(0 if (not bad and not ni) else 1)
