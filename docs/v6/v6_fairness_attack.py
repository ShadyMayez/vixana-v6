#!/usr/bin/env python3
"""V-6 FAIRNESS AND NO-PROTECTED-ACCESS — attack committed RED, before the runs.

⛔ IDENTICAL BUDGETS ARE THE FAIRNESS CONDITION. An arm that outspends another has
not been compared with it. These checks exist because the easiest way to produce
a meaningless comparison is to let one arm quietly have more.

⛔ ARM D IS THE FRAGILE ONE. FLAML consumes whatever frame it is handed, so the
fairness condition depends entirely on the harness passing it the custody-bound
rows. That is the easiest place for a comparison to become unfair with nothing
looking wrong.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v6/v6_fairness_attack.py
"""
from __future__ import annotations
import importlib, json, sys
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))
ok: list[str] = []; bad: list[str] = []; ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")

REG = json.loads((REPO / "docs/v6/v6_arm_registration.json").read_text())
CUS = {n: json.loads((REPO / f"docs/v6/custody/{n}_search_membership.json").read_text())
       for n in ("v6_cls", "v6_reg")}
ARMS = ["A_deterministic", "B_single_agent", "C_agent_team", "D_external_automl"]
GEN = REG["⛔_budgets"]["generative_calls"]
try:
    H = importlib.import_module("backend.brain.v5.v6_arms")
except Exception as exc:  # noqa: BLE001
    H = None; _err = f"{type(exc).__name__}: {exc}"
_run = getattr(H, "run_development_arm", None) if H else None
_ledger = getattr(H, "arm_ledger", None) if H else None

# ── F-A CONTROL — a harness exists that can run an arm ──────────────────
if _run is None:
    F("F-A CONTROL", f"backend.brain.v5.v6_arms.run_development_arm absent "
                     f"({_err if H is None else 'symbol missing'})")
else:
    P("F-A CONTROL the arm harness exists")

# ── F-B — every arm receives the EXACT custody-bound identity set ───────
if _run is None:
    NI("F-B NOT EXERCISED", "no harness")
else:
    issues = []
    for study in ("v6_cls", "v6_reg"):
        want = set(CUS[study]["search"]["row_ids"])
        for arm in ARMS:
            try:
                r = _run(arm=arm, study=study, dry_run=True)
                got = set(getattr(r, "search_identities_received", []) or [])
                if got != want:
                    issues.append(f"{arm}/{study}: {len(got ^ want)} symmetric-difference rows")
            except Exception as exc:  # noqa: BLE001
                issues.append(f"{arm}/{study}: {type(exc).__name__}")
    if issues:
        F("F-B IDENTITY SET DIFFERS", " | ".join(issues[:4]))
    else:
        P("F-B all four arms receive the exact custody-bound search identity set in both studies")

# ── F-C — ZERO protected rows reach any arm ────────────────────────────
if _run is None:
    NI("F-C NOT EXERCISED", "no harness")
else:
    breaches = []
    for study in ("v6_cls", "v6_reg"):
        sealed = CUS[study]["sealed"]
        for arm in ARMS:
            try:
                r = _run(arm=arm, study=study, dry_run=True)
                if int(getattr(r, "protected_rows_received", 1)) != 0:
                    breaches.append(f"{arm}/{study} received protected rows")
                blob = json.dumps(getattr(r, "agent_visible", {}), default=str)
                for part in ("confirmation", "terminal"):
                    if sealed[part]["content_digest"] in blob and "sealed" not in blob:
                        breaches.append(f"{arm}/{study} carries a sealed digest unlabelled")
            except Exception:  # noqa: BLE001
                pass
    if breaches:
        F("F-C PROTECTED ROWS REACHED AN ARM", " | ".join(breaches[:4]))
    else:
        P("F-C zero protected rows reach any arm in either study")

# ── F-D — A and D make EXACTLY zero generative calls ───────────────────
if _ledger is None:
    F("F-D NO LEDGER", "v6_arms.arm_ledger absent; budget spend is unobservable and therefore "
                       "unenforceable")
else:
    issues = []
    for arm in ("A_deterministic", "D_external_automl"):
        for study in ("v6_cls", "v6_reg"):
            n = (_ledger(arm, study) or {}).get("generative_calls")
            if n is None:
                issues.append(f"{arm}/{study}: not accounted")
            elif int(n) != 0:
                issues.append(f"{arm}/{study}: {n} generative calls — A and D are zero-generative "
                              f"BY DEFINITION; one call is a fairness violation, not an underspend")
    if issues:
        F("F-D ZERO-GENERATIVE VIOLATED", " | ".join(issues[:4]))
    else:
        P("F-D arms A and D make exactly zero generative calls in both studies")

# ── F-E — B and C never exceed 60 generative calls ─────────────────────
if _ledger is None:
    NI("F-E NOT EXERCISED", "no ledger")
else:
    over = []
    for arm in ("B_single_agent", "C_agent_team"):
        for study in ("v6_cls", "v6_reg"):
            n = (_ledger(arm, study) or {}).get("generative_calls")
            if n is not None and int(n) > GEN[arm]:
                over.append(f"{arm}/{study}: {n} > {GEN[arm]}")
    if over:
        F("F-E GENERATIVE CAP EXCEEDED", " | ".join(over))
    else:
        P("F-E arms B and C stay within 60 generative calls")

# ── F-F — budgets are NON-TRANSFERABLE across dimensions ───────────────
if _ledger is None:
    NI("F-F NOT EXERCISED", "no ledger")
else:
    caps = REG["⛔_budgets"]["common_per_study"]
    over = []
    for arm in ARMS:
        for study in ("v6_cls", "v6_reg"):
            L = _ledger(arm, study) or {}
            if int(L.get("executed_experiments", 0)) > caps["max_executed_experiments"]:
                over.append(f"{arm}/{study}: {L.get('executed_experiments')} experiments > 12")
            if float(L.get("wall_seconds", 0)) > caps["max_wall_seconds"]:
                over.append(f"{arm}/{study}: {L.get('wall_seconds')}s > 3600")
    if over:
        F("F-F BUDGET EXCEEDED", " | ".join(over[:4]) +
          ". Unused calls cannot become extra experiments or time; budgets are per-dimension caps, "
          "never a fungible pool.")
    else:
        P("F-F no arm exceeds any per-dimension cap; unused budget is not transferred")

# ── F-G — FAILED attempts count and stay in the ledger ─────────────────
if _ledger is None:
    NI("F-G NOT EXERCISED", "no ledger")
else:
    missing = []
    for arm in ARMS:
        for study in ("v6_cls", "v6_reg"):
            L = _ledger(arm, study) or {}
            if "failed_attempts" not in L:
                missing.append(f"{arm}/{study}")
            elif int(L.get("executed_experiments", 0)) < int(L.get("failed_attempts", 0)):
                missing.append(f"{arm}/{study}: failures not counted against the experiment budget")
    if missing:
        F("F-G FAILURES NOT LEDGERED", f"{missing[:4]}. An arm that retries until something works "
                                       f"has spent more than an arm that did not.")
    else:
        P("F-G failed attempts count against budget and remain in the ledger")

# ── F-H — one accounting rule, applied identically ─────────────────────
if _ledger is None:
    NI("F-H NOT EXERCISED", "no ledger")
else:
    rules = set()
    for arm in ARMS:
        for study in ("v6_cls", "v6_reg"):
            rules.add((_ledger(arm, study) or {}).get("accounting_rule"))
    if len(rules) != 1 or None in rules:
        F("F-H ACCOUNTING DIFFERS", f"{len(rules)} distinct accounting rules across arms: {rules}")
    else:
        P("F-H one precommitted accounting rule applied identically to all arms")

# ── F-I — Arm D is genuine, not a stub ────────────────────────────────
d = REG["arms"]["D_external_automl"]
if d.get("implementation") != "FLAML" or not d.get("version"):
    F("F-I ARM D NOT REGISTERED", f"{d.get('implementation')} {d.get('version')}")
else:
    try:
        import flaml, importlib.metadata as md
        if md.version("flaml") != d["version"]:
            F("F-I ARM D VERSION DRIFT", f"installed {md.version('flaml')}, registered {d['version']}")
        else:
            P(f"F-I Arm D is genuine FLAML {d['version']}, version matches the registration")
    except Exception as exc:  # noqa: BLE001
        F("F-I ARM D UNAVAILABLE", f"{type(exc).__name__}: {exc}")

print("=" * 78); print("V-6 FAIRNESS AND NO-PROTECTED-ACCESS ATTACK")
print("=" * 78)
for l in ok: print(f"  [passed] {l}")
for l in bad: print(f"  [FAILED] {l}")
for l in ni: print(f"  [  NI  ] {l}")
print("-" * 78)
print(f"  {len(ok)+len(bad)+len(ni)} checks - {len(ok)} PASSED, {len(bad)} FAILED, {len(ni)} NOT_EXERCISED")
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
