#!/usr/bin/env python3
"""V-5 SPLIT POLICY ATTACK — committed RED, before implementation.

The V-5 break list found two engine defects: `generate_three_way_split` stratifies
on the target unconditionally (fatal for a continuous target) and has no group or
time parameters at all, so the split this study REQUIRES cannot be expressed.

⛔ THE FIX IS NOT OPTIONAL PARAMETERS. The implicit behaviour is replaced by an
explicit, manifest-committed `SplitPolicy`:

    IID_STRATIFIED_CLASSIFICATION · IID_RANDOM_REGRESSION · GROUP_HOLDOUT
    TEMPORAL_HOLDOUT · GROUPED_TEMPORAL_HOLDOUT

Task type and split policy come from the COMMITTED ENVELOPE. The task is never
inferred from target cardinality -- that inference is what T-053 was filed for.

⛔ NO SILENT RELAXATION. Under GROUPED_TEMPORAL_HOLDOUT both constraints hold or
the splitter returns a typed INFEASIBLE_SPLIT_POLICY. Rows excluded because they
fall outside their cohort's time window are counted, identity-bound,
digest-bound and recorded in limitations. Discarded rows are never hidden.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v5/v5_split_policy_attack.py
"""
from __future__ import annotations
import importlib, json, sys, hashlib
from pathlib import Path
import pandas as pd

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))
ok: list[str] = []; bad: list[str] = []; ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")

SP = importlib.import_module("backend.brain.v5.split_policy")
_Policy = getattr(SP, "SplitPolicy", None)
_split = getattr(SP, "generate_split", None)          # the new policy-driven entry point
_Infeasible = getattr(SP, "InfeasibleSplitPolicy", None)
V5 = json.loads((REPO / "docs/v5/v5_task_envelope.json").read_text(encoding="utf-8"))

def _reg_df():
    d = pd.read_csv(REPO / "docs/v5/fixtures/synthetic_regression_study.csv")
    d["_row_id"] = [f"r{i}" for i in range(len(d))]
    return d

# ── S-A — the five named strategies exist as a closed vocabulary ───────────
_REQUIRED = {"IID_STRATIFIED_CLASSIFICATION", "IID_RANDOM_REGRESSION", "GROUP_HOLDOUT",
             "TEMPORAL_HOLDOUT", "GROUPED_TEMPORAL_HOLDOUT"}
if _Policy is None:
    F("S-A NO SPLIT POLICY", "split_policy.SplitPolicy absent; the behaviour is still implicit")
else:
    members = {m.value if hasattr(m, "value") else str(m) for m in _Policy}
    absent = sorted(_REQUIRED - members)
    if absent:
        F("S-A VOCABULARY INCOMPLETE", f"missing {absent}")
    else:
        P(f"S-A SplitPolicy is a closed vocabulary with all 5 strategies")

# ── S-B — V-4's committed IID classification assignment is BYTE-IDENTICAL ──
try:
    cls = pd.read_csv("/home/shady/Vixana/test/nada test/train.csv")
    cls = cls[cls["Drafted"].isin([0, 1, 0.0, 1.0])].copy()
    cls["Drafted"] = cls["Drafted"].astype(int)
    cls["_row_id"] = [f"r{i}" for i in range(len(cls))]
    r = SP.generate_three_way_split(cls, target_col="Drafted")
    sizes = (len(r.search_df), len(r.confirmation_df), len(r.holdout_df))
    dig = SP._dataset_content_digest(r.search_df)[:16]
    if sizes != (1780, 445, 556):
        F("S-B V-4 ASSIGNMENT MOVED", f"sizes {sizes}, committed (1780, 445, 556)")
    elif dig != "41fb2ef5d487446c" or r.split_hash[:16] != "5a6c8292295c86ec":
        F("S-B V-4 DIGESTS MOVED", f"search {dig} (committed 41fb2ef5d487446c), "
                                   f"split_hash {r.split_hash[:16]} (committed 5a6c8292295c86ec)")
    else:
        P("S-B V-4's committed IID classification assignment is byte-identical (1780/445/556)")
except Exception as exc:  # noqa: BLE001
    F("S-B RAISED", f"{type(exc).__name__}: {exc}")

# ── S-C — a continuous target NEVER enters classification stratification ──
if _split is None:
    F("S-C NO POLICY ENTRY POINT", "split_policy.generate_split absent")
else:
    try:
        out = _split(_reg_df(), target_col="yield_grams", task_type="regression",
                     policy="IID_RANDOM_REGRESSION", seed=42)
        n = len(out.search_df) + len(out.confirmation_df) + len(out.holdout_df)
        if n != 1320:
            F("S-C REGRESSION SPLIT LOSES ROWS", f"{n} of 1320 assigned")
        else:
            out2 = _split(_reg_df(), target_col="yield_grams", task_type="regression",
                          policy="IID_RANDOM_REGRESSION", seed=42)
            if list(out.search_row_ids) != list(out2.search_row_ids):
                F("S-C NON-DETERMINISTIC", "identical inputs produced different assignments")
            else:
                P("S-C regression IID splitting works, deterministically, without stratification")
    except Exception as exc:  # noqa: BLE001
        F("S-C CONTINUOUS TARGET STRATIFIED",
          f"{type(exc).__name__}: {str(exc)[:130]} — the splitter still routes a continuous "
          f"target through classification stratification")

# ── S-D — GROUP_HOLDOUT produces exactly disjoint groups ─────────────────
if _split is None:
    NI("S-D NOT EXERCISED", "no entry point")
else:
    try:
        o = _split(_reg_df(), target_col="yield_grams", task_type="regression",
                   policy="GROUP_HOLDOUT", group_key="site_id", seed=42)
        d = _reg_df().set_index("_row_id")["site_id"].to_dict()
        s, c, t = ({d[i] for i in o.search_row_ids}, {d[i] for i in o.confirmation_row_ids},
                   {d[i] for i in o.holdout_row_ids})
        if s & c or s & t or c & t:
            F("S-D GROUPS NOT DISJOINT", f"overlaps: s∩c={len(s&c)} s∩t={len(s&t)} c∩t={len(c&t)}")
        else:
            P(f"S-D group holdout: {len(s)}/{len(c)}/{len(t)} sites, exactly disjoint")
    except Exception as exc:  # noqa: BLE001
        F("S-D RAISED", f"{type(exc).__name__}: {str(exc)[:130]}")

# ── S-E — TEMPORAL_HOLDOUT is strictly ordered, equal-time blocks unsplit ─
if _split is None:
    NI("S-E NOT EXERCISED", "no entry point")
else:
    try:
        o = _split(_reg_df(), target_col="yield_grams", task_type="regression",
                   policy="TEMPORAL_HOLDOUT", time_key="period", time_direction="ascending", seed=42)
        p = _reg_df().set_index("_row_id")["period"].to_dict()
        s, c, t = ([p[i] for i in o.search_row_ids], [p[i] for i in o.confirmation_row_ids],
                   [p[i] for i in o.holdout_row_ids])
        issues = []
        if s and c and max(s) >= min(c): issues.append("search overlaps confirmation in time")
        if c and t and max(c) >= min(t): issues.append("confirmation overlaps terminal in time")
        if len(set(s) & set(c)) or len(set(c) & set(t)):
            issues.append("an equal-time block was split across a boundary")
        if issues:
            F("S-E TEMPORAL ORDER", " | ".join(issues))
        else:
            P(f"S-E temporal partitions strictly ordered; equal-time blocks intact")
    except Exception as exc:  # noqa: BLE001
        F("S-E RAISED", f"{type(exc).__name__}: {str(exc)[:130]}")

# ── S-F — GROUPED_TEMPORAL satisfies BOTH or refuses; no silent relaxation ─
if _split is None or _Infeasible is None:
    F("S-F NO INFEASIBLE TYPE", "split_policy.InfeasibleSplitPolicy absent; a splitter that cannot "
                                "refuse will silently relax a constraint")
else:
    try:
        o = _split(_reg_df(), target_col="yield_grams", task_type="regression",
                   policy="GROUPED_TEMPORAL_HOLDOUT", group_key="site_id", time_key="period",
                   time_direction="ascending", seed=42)
        df = _reg_df().set_index("_row_id")
        g = df["site_id"].to_dict(); p = df["period"].to_dict()
        gs, gc, gt = ({g[i] for i in o.search_row_ids}, {g[i] for i in o.confirmation_row_ids},
                      {g[i] for i in o.holdout_row_ids})
        ps, pc, pt = ([p[i] for i in o.search_row_ids], [p[i] for i in o.confirmation_row_ids],
                      [p[i] for i in o.holdout_row_ids])
        issues = []
        if gs & gc or gs & gt or gc & gt: issues.append("group constraint violated")
        if ps and pc and max(ps) >= min(pc): issues.append("time constraint violated (search/conf)")
        if pc and pt and max(pc) >= min(pt): issues.append("time constraint violated (conf/term)")
        excluded = getattr(o, "excluded_row_ids", None)
        if excluded is None:
            issues.append("no excluded_row_ids: rows dropped by the window are HIDDEN")
        else:
            if getattr(o, "excluded_digest", None) is None:
                issues.append("excluded rows are not digest-bound")
            total = len(o.search_row_ids) + len(o.confirmation_row_ids) + len(o.holdout_row_ids) + len(excluded)
            if total != 1320:
                issues.append(f"{total} of 1320 rows accounted for; the remainder vanished")
        if issues:
            F("S-F GROUPED TEMPORAL", " | ".join(issues))
        else:
            P(f"S-F grouped-temporal satisfies BOTH constraints; "
              f"{len(getattr(o,'excluded_row_ids',[]))} excluded rows counted and digest-bound")
    except _Infeasible:
        P("S-F grouped-temporal correctly refuses as INFEASIBLE_SPLIT_POLICY rather than relaxing")
    except Exception as exc:  # noqa: BLE001
        F("S-F WRONG ERROR", f"{type(exc).__name__}: {str(exc)[:130]}")

# ── S-G — target values do NOT influence group/time membership ───────────
if _split is None:
    NI("S-G NOT EXERCISED", "no entry point")
else:
    try:
        base = _reg_df()
        shuffled = base.copy()
        shuffled["yield_grams"] = shuffled["yield_grams"].sample(frac=1.0, random_state=7).values
        a = _split(base, target_col="yield_grams", task_type="regression",
                   policy="GROUPED_TEMPORAL_HOLDOUT", group_key="site_id", time_key="period",
                   time_direction="ascending", seed=42)
        b = _split(shuffled, target_col="yield_grams", task_type="regression",
                   policy="GROUPED_TEMPORAL_HOLDOUT", group_key="site_id", time_key="period",
                   time_direction="ascending", seed=42)
        if list(a.search_row_ids) != list(b.search_row_ids):
            F("S-G TARGET LEAKS INTO MEMBERSHIP",
              "permuting the target changed the assignment; group/time membership must not depend "
              "on target values")
        else:
            P("S-G permuting the target does not change group/time membership")
    except _Infeasible:
        P("S-G both refuse identically as infeasible; membership is target-independent")
    except Exception as exc:  # noqa: BLE001
        F("S-G RAISED", f"{type(exc).__name__}: {str(exc)[:130]}")

# ── S-H — a changed seed or policy CHANGES the assignment ───────────────
if _split is None:
    NI("S-H NOT EXERCISED", "no entry point")
else:
    try:
        a = _split(_reg_df(), target_col="yield_grams", task_type="regression",
                   policy="IID_RANDOM_REGRESSION", seed=42)
        b = _split(_reg_df(), target_col="yield_grams", task_type="regression",
                   policy="IID_RANDOM_REGRESSION", seed=99)
        c = _split(_reg_df(), target_col="yield_grams", task_type="regression",
                   policy="GROUP_HOLDOUT", group_key="site_id", seed=42)
        issues = []
        if list(a.search_row_ids) == list(b.search_row_ids): issues.append("seed change did nothing")
        if list(a.search_row_ids) == list(c.search_row_ids): issues.append("policy change did nothing")
        if issues:
            F("S-H NOT SENSITIVE", " | ".join(issues))
        else:
            P("S-H changing the seed or the policy changes the assignment")
    except Exception as exc:  # noqa: BLE001
        F("S-H RAISED", f"{type(exc).__name__}: {str(exc)[:130]}")

# ── S-I — missing group/time columns and bad identities FAIL CLOSED ─────
if _split is None:
    NI("S-I NOT EXERCISED", "no entry point")
else:
    refused = 0; total = 0
    cases = [
        ("missing group column", dict(policy="GROUP_HOLDOUT", group_key="no_such_column")),
        ("missing time column", dict(policy="TEMPORAL_HOLDOUT", time_key="no_such_column")),
        ("null row identity", "null"),
        ("duplicate row identity", "dup"),
    ]
    for label, spec in cases:
        total += 1
        d = _reg_df()
        kw = dict(policy="IID_RANDOM_REGRESSION")
        if spec == "null":
            d.loc[0, "_row_id"] = None
        elif spec == "dup":
            d.loc[1, "_row_id"] = d.loc[0, "_row_id"]
        else:
            kw = spec
        try:
            _split(d, target_col="yield_grams", task_type="regression", seed=42, **kw)
        except Exception:  # noqa: BLE001
            refused += 1
    if refused < total:
        F("S-I NOT FAIL-CLOSED", f"only {refused}/{total} of missing-column and bad-identity cases refused")
    else:
        P(f"S-I all {total} missing-column and null/duplicate-identity cases fail closed")

# ── S-J — the task type comes from the ENVELOPE, never from cardinality ──
src = (REPO / "backend/brain/v5/split_policy.py").read_text(encoding="utf-8")
if "nunique()" in src and "task_type" in src:
    import re
    infer = [l.strip() for l in src.splitlines() if "nunique()" in l and "task" in l.lower()]
    if infer:
        F("S-J TASK INFERRED FROM CARDINALITY",
          f"{infer[:2]} — the task type must come from the committed envelope. Inferring it from "
          f"target cardinality is exactly what T-053 was filed for.")
    else:
        P("S-J no task-type inference from target cardinality in the splitter")
else:
    P("S-J no task-type inference from target cardinality in the splitter")

print("=" * 78); print("V-5 SPLIT POLICY ATTACK")
print("=" * 78)
for l in ok: print(f"  [passed] {l}")
for l in bad: print(f"  [FAILED] {l}")
for l in ni: print(f"  [  NI  ] {l}")
print("-" * 78)
print(f"  {len(ok)+len(bad)+len(ni)} checks - {len(ok)} PASSED, {len(bad)} FAILED, {len(ni)} NOT_EXERCISED")
print("  NOT_EXERCISED counts as failure.")
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
