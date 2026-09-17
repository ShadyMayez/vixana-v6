#!/usr/bin/env python3
"""V-6 TASK VOCABULARY ATTACK — committed RED, before implementation.

V-6's prerequisite gate failed on a vocabulary mismatch invisible while one study
used the new splitter:

    generate_split accepts {"classification", "regression"}
    the V-4 envelope commits "binary"        -> InfeasibleSplitPolicy
    the V-5 envelope commits "regression"    -> accepted by coincidence

⛔ ONE CANONICAL CLOSED VOCABULARY EVERYWHERE: binary · multiclass · regression.
`classification` is REMOVED as an authoritative task type. The splitter treats
binary and multiclass as classification tasks and regression as continuous.

⛔ NEVER INFER binary vs multiclass FROM TARGET CARDINALITY. That inference is
what T-053 was filed for. A legacy `classification` is accepted ONLY through an
explicit deprecated compatibility adapter that REQUIRES a canonical subtype.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v6/v6_task_vocabulary_attack.py
"""
from __future__ import annotations
import importlib, json, sys
from pathlib import Path
import pandas as pd
REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))
ok: list[str] = []; bad: list[str] = []; ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")

SP = importlib.import_module("backend.brain.v5.split_policy")
_split = getattr(SP, "generate_split", None)
_Infeasible = getattr(SP, "InfeasibleSplitPolicy", None)
CANON = {"binary", "multiclass", "regression"}

def _cls():
    d = pd.read_csv("/home/shady/Vixana/test/nada test/train.csv")
    d = d[d["Drafted"].isin([0, 1, 0.0, 1.0])].copy(); d["Drafted"] = d["Drafted"].astype(int)
    d["_row_id"] = [f"r{i}" for i in range(len(d))]; return d

def _multi():
    d = _cls().copy(); d["Position_Type"] = d["Position_Type"].astype(str); return d

def _reg():
    d = pd.read_csv(REPO / "docs/v6/fixtures/v6_regression_study.csv")
    d["_row_id"] = [f"r{i}" for i in range(len(d))]; return d

# ── T-A — a V-4 `binary` envelope works ──────────────────────────────────
if _split is None:
    F("T-A NO ENTRY POINT", "generate_split absent")
else:
    try:
        o = _split(_cls(), target_col="Drafted", task_type="binary",
                   policy="TEMPORAL_HOLDOUT", time_key="Year", time_direction="ascending", seed=42)
        P(f"T-A `binary` accepted ({len(o.search_row_ids)}/{len(o.confirmation_row_ids)}/"
          f"{len(o.holdout_row_ids)})")
    except Exception as exc:  # noqa: BLE001
        F("T-A `binary` REJECTED", f"{type(exc).__name__}: {str(exc)[:130]} — 'binary' is what every "
                                   f"committed envelope and MetricPolicy already use")

# ── T-B — `multiclass` uses classification-safe splitting ───────────────
if _split is None:
    NI("T-B NOT EXERCISED", "no entry point")
else:
    try:
        o = _split(_multi(), target_col="Position_Type", task_type="multiclass",
                   policy="IID_STRATIFIED_CLASSIFICATION", seed=42)
        n = len(o.search_row_ids) + len(o.confirmation_row_ids) + len(o.holdout_row_ids)
        if n == 0:
            F("T-B MULTICLASS EMPTY", "no rows assigned")
        else:
            P(f"T-B `multiclass` accepted and stratified ({n} rows assigned)")
    except Exception as exc:  # noqa: BLE001
        F("T-B `multiclass` REJECTED", f"{type(exc).__name__}: {str(exc)[:130]}")

# ── T-C — `regression` still works ──────────────────────────────────────
if _split is None:
    NI("T-C NOT EXERCISED", "no entry point")
else:
    try:
        o = _split(_reg(), target_col="yield_grams", task_type="regression",
                   policy="GROUPED_TEMPORAL_HOLDOUT", group_key="site_id", time_key="period",
                   time_direction="ascending", seed=42)
        c, t = len(o.confirmation_row_ids), len(o.holdout_row_ids)
        if c < 300 or t < 300:
            F("T-C V6-REG UNDERPOWERED", f"confirmation {c}, terminal {t}; committed minimum 300")
        else:
            P(f"T-C `regression` works; V6-REG protected sizes {c}/{t} clear the committed 300")
    except Exception as exc:  # noqa: BLE001
        F("T-C `regression` REJECTED", f"{type(exc).__name__}: {str(exc)[:130]}")

# ── T-D — every canonical type ROUND-TRIPS unchanged ────────────────────
_norm = getattr(SP, "normalize_task_type", None)
if _norm is None:
    F("T-D NO NORMALISER", "split_policy.normalize_task_type absent; without one the vocabulary is "
                           "enforced ad hoc at each call site")
else:
    bad_rt = [t for t in sorted(CANON) if _norm(t) != t]
    if bad_rt:
        F("T-D ROUND-TRIP BROKEN", f"{bad_rt} did not round-trip unchanged")
    else:
        P(f"T-D all three canonical types round-trip unchanged")

# ── T-E — legacy `classification` needs an EXPLICIT canonical subtype ───
if _norm is None:
    NI("T-E NOT EXERCISED", "no normaliser")
else:
    issues = []
    try:
        _norm("classification")
        issues.append("bare `classification` was accepted; it must require a canonical subtype")
    except Exception:  # noqa: BLE001
        pass
    try:
        if _norm("classification", subtype="binary") != "binary":
            issues.append("the compatibility adapter did not resolve to `binary`")
    except TypeError:
        issues.append("no deprecated compatibility adapter accepting an explicit subtype")
    except Exception as exc:  # noqa: BLE001
        issues.append(f"adapter raised {type(exc).__name__}")
    if issues:
        F("T-E LEGACY ADAPTER", " | ".join(issues))
    else:
        P("T-E bare `classification` is refused; the adapter requires an explicit canonical subtype")

# ── T-F — unknown/ambiguous types fail with a REASON and allowed values ─
if _split is None:
    NI("T-F NOT EXERCISED", "no entry point")
else:
    msgs = []
    for bogus in ("classification", "ordinal", "", None):
        try:
            _split(_reg(), target_col="yield_grams", task_type=bogus,
                   policy="IID_RANDOM_REGRESSION", seed=42)
            msgs.append(f"{bogus!r} was ACCEPTED")
        except Exception as exc:  # noqa: BLE001
            text = str(exc)
            if not all(v in text for v in CANON):
                msgs.append(f"{bogus!r} refused without listing the allowed values")
    if msgs:
        F("T-F REFUSAL NOT INFORMATIVE", " | ".join(msgs[:4]))
    else:
        P("T-F unknown and ambiguous types fail with a typed reason listing the allowed values")

# ── T-G — no cardinality inference of binary vs multiclass ──────────────
src = (REPO / "backend/brain/v5/split_policy.py").read_text(encoding="utf-8")
hits = [l.strip() for l in src.splitlines()
        if "nunique" in l and ("binary" in l or "multiclass" in l or "task" in l.lower())]
if hits:
    F("T-G CARDINALITY INFERENCE", f"{hits[:2]} — binary vs multiclass must come from the committed "
                                   f"envelope. That inference is what T-053 was filed for.")
else:
    P("T-G no cardinality inference of binary vs multiclass in the splitter")

# ── T-H — V-4 and V-5 assignments remain BYTE-IDENTICAL ────────────────
try:
    r = SP.generate_three_way_split(_cls(), target_col="Drafted")
    sizes = (len(r.search_df), len(r.confirmation_df), len(r.holdout_df))
    dig = SP._dataset_content_digest(r.search_df)[:16]
    if sizes != (1780, 445, 556) or dig != "41fb2ef5d487446c" or r.split_hash[:16] != "5a6c8292295c86ec":
        F("T-H V-4 ASSIGNMENT MOVED", f"{sizes}, search digest {dig}, split_hash {r.split_hash[:16]}")
    else:
        P("T-H V-4's committed assignment byte-identical (1780/445/556)")
except Exception as exc:  # noqa: BLE001
    F("T-H RAISED", f"{type(exc).__name__}: {str(exc)[:120]}")

print("=" * 78); print("V-6 TASK VOCABULARY ATTACK")
print("=" * 78)
for l in ok: print(f"  [passed] {l}")
for l in bad: print(f"  [FAILED] {l}")
for l in ni: print(f"  [  NI  ] {l}")
print("-" * 78)
print(f"  {len(ok)+len(bad)+len(ni)} checks - {len(ok)} PASSED, {len(bad)} FAILED, {len(ni)} NOT_EXERCISED")
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
