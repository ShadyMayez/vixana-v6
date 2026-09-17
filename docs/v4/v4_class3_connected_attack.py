#!/usr/bin/env python3
"""V-4 CLASS 3 — connected acceptance. COMMITTED RED.

⛔ CLASS 3 EVIDENCE ONLY. Never combine with class 1 or class 2.

One command exercises ALL 15 governed tools through the canonical live gateway
and produces an offline-verifiable `DevelopmentBundle`.

⛔ `NOT_EXERCISED` CANNOT COUNT AS IMPLEMENTED. A tool returning "no risks found"
IS exercised; a tool never reached is not. This class exists because a registry
can be complete and a run can still touch four tools.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v4/v4_class3_connected_attack.py
"""
from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

ENVELOPE = json.loads((REPO / "docs/v4/v4_task_envelope.json").read_text(encoding="utf-8"))
TOOLS = [
    "profile_dataset", "validate_task_and_metric", "detect_identity_group_time_risks",
    "propose_split", "validate_feature_candidate", "fit_transform_oof",
    "model_capability_query", "validate_experiment_plan", "run_oof_experiment",
    "score_oof", "residual_and_slice_report", "leakage_probe", "budget_query",
    "freeze_development_candidate", "build_development_bundle",
]
REQUIRED_BUNDLE_SECTIONS = [
    "manifest", "task_envelope", "digests", "handoff_graph", "experiments",
    "oof_metrics", "uncertainty", "frozen_development_candidate", "rejected_proposals",
    "verifier_findings", "budget_ledger", "resource_ledger", "limitations",
    "no_protected_event_proof",
]
SEALED = {ENVELOPE["custody_partitions"]["confirmation"]["content_digest"],
          ENVELOPE["custody_partitions"]["terminal"]["content_digest"]}

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")

try:
    RUN = importlib.import_module("backend.brain.v5.v4_run")
    GW = importlib.import_module("backend.brain.v5.v4_gateway")
except Exception as exc:  # noqa: BLE001
    RUN = GW = None
    _err = f"{type(exc).__name__}: {exc}"

_one_command = getattr(RUN, "main", None) if RUN else None
_result = None

# ── C-1 CONTROL — one command runs the connected slice end to end ─────────
if RUN is None or _one_command is None:
    F("C-1 CONTROL", f"v4_run.main absent ({_err if RUN is None else 'symbol missing'}); "
                     f"'one command produces a DevelopmentBundle' cannot be observed")
else:
    try:
        _result = _one_command(["--envelope", "docs/v4/v4_task_envelope.json"])
        P("C-1 CONTROL one command executes the connected slice")
    except Exception as exc:  # noqa: BLE001
        F("C-1 CONTROL RAISED", f"{type(exc).__name__}: {exc}")

# ── C-2 — ALL 15 tools exercised through the canonical live gateway ───────
if _result is None:
    NI("C-2 NOT EXERCISED", "no run result")
else:
    calls = list(getattr(_result, "gateway_call_log", []) or [])
    exercised = {str(getattr(c, "tool", c.get("tool") if isinstance(c, dict) else "")) for c in calls}
    never = [t for t in TOOLS if t not in exercised]
    off_gateway = [c for c in calls
                   if not (getattr(c, "via_gateway", None) or
                           (c.get("via_gateway") if isinstance(c, dict) else False))]
    if never:
        F("C-2 TOOLS NEVER EXERCISED",
          f"{len(never)}/15 never reached: {never}. A tool returning 'no risks found' IS "
          f"exercised; NOT_EXERCISED cannot count as implemented.")
    elif off_gateway:
        F("C-2 CALLS BYPASSED THE GATEWAY", f"{len(off_gateway)} call(s) did not go through it")
    else:
        P(f"C-2 all 15 tools exercised through the canonical gateway ({len(calls)} calls)")

# ── C-3 — the bundle is complete ─────────────────────────────────────────
_bundle = getattr(_result, "development_bundle", None) if _result is not None else None
if _bundle is None:
    NI("C-3 NOT EXERCISED", "no DevelopmentBundle produced")
else:
    as_dict = _bundle if isinstance(_bundle, dict) else getattr(_bundle, "to_dict", dict)()
    missing = [s for s in REQUIRED_BUNDLE_SECTIONS if s not in as_dict]
    empty = [s for s in ("experiments", "digests", "handoff_graph")
             if s in as_dict and not as_dict[s]]
    if missing:
        F("C-3 BUNDLE INCOMPLETE", f"missing sections: {missing}")
    elif empty:
        F("C-3 BUNDLE SECTIONS EMPTY", f"{empty} present but empty")
    else:
        P(f"C-3 the bundle carries all {len(REQUIRED_BUNDLE_SECTIONS)} required sections")

# ── C-4 — seeded invalid cases rejected, LINKED to their case ids ────────
_SEEDS = json.loads((REPO / "docs/v4/v4_seeded_invalid_cases.json").read_text(encoding="utf-8"))
_SEED_IDS = {c["case_id"] for c in _SEEDS["cases"]}
if _bundle is None:
    NI("C-4 NOT EXERCISED", "no bundle")
else:
    as_dict = _bundle if isinstance(_bundle, dict) else getattr(_bundle, "to_dict", dict)()
    exps = as_dict.get("experiments", []) or []
    rejected = as_dict.get("rejected_proposals", []) or []
    findings = as_dict.get("verifier_findings", []) or []
    seen_ids = set()
    for record in list(rejected) + list(findings):
        cid = record.get("seeded_case_id") if isinstance(record, dict) else None
        if cid in _SEED_IDS:
            seen_ids.add(cid)
    unrejected = sorted(_SEED_IDS - seen_ids)
    issues = []
    if not exps:
        issues.append("the bundle records no experiments at all")
    if unrejected:
        issues.append(f"{len(unrejected)}/{len(_SEED_IDS)} seeded invalid cases were NOT rejected "
                      f"with a linking seeded_case_id: {unrejected}. An unrelated training failure "
                      f"cannot satisfy this — the rejection must name the case it caught.")
    if issues:
        F("C-4 SEEDED REJECTION", " | ".join(issues))
    else:
        P(f"C-4 all {len(_SEED_IDS)} pre-committed seeded invalid cases rejected and linked by "
          f"case id; {len(exps)} experiments recorded including failures")

# ── C-5 — proof that NO protected event occurred, and no sealed data inside ─
if _bundle is None:
    NI("C-5 NOT EXERCISED", "no bundle")
else:
    as_dict = _bundle if isinstance(_bundle, dict) else getattr(_bundle, "to_dict", dict)()
    blob = json.dumps(as_dict, default=str)
    issues = []
    proof = as_dict.get("no_protected_event_proof")
    if not proof:
        issues.append("no no_protected_event_proof section")
    elif not proof.get("protected_reads") == 0:
        issues.append(f"the proof records {proof.get('protected_reads')} protected reads")
    for banned in ("pos_rate", "positive_rate", "class_balance"):
        if banned in blob:
            issues.append(f"the bundle contains {banned!r}; a class-balance figure IS a "
                          f"protected-label summary when it describes a sealed partition")
    lim = as_dict.get("limitations", "")
    if "696" not in json.dumps(lim, default=str):
        issues.append("limitations do not record the 696 excluded index-valued rows")
    if issues:
        F("C-5 PROTECTED BOUNDARY", " | ".join(issues))
    else:
        P("C-5 the bundle proves no protected event occurred and carries the excluded-row limitation")

# ── C-6 — the bundle verifies OFFLINE and detects tampering ──────────────
_verify = getattr(GW, "verify_development_bundle", None) if GW else None
if _bundle is None or _verify is None:
    NI("C-6 NOT EXERCISED", "no bundle or no offline verifier")
else:
    try:
        as_dict = _bundle if isinstance(_bundle, dict) else getattr(_bundle, "to_dict", dict)()
        if not _verify(as_dict).get("valid"):
            F("C-6 REAL BUNDLE FAILS VERIFICATION", "the run's own bundle does not verify")
        else:
            tampered = json.loads(json.dumps(as_dict, default=str))
            tampered.setdefault("oof_metrics", {})["primary"] = 0.9999
            if _verify(tampered).get("valid"):
                F("C-6 TAMPER NOT DETECTED", "a mutated OOF metric still verified")
            else:
                P("C-6 the bundle verifies offline and a mutated OOF metric is detected")
    except Exception as exc:  # noqa: BLE001
        F("C-6 RAISED", f"{type(exc).__name__}: {exc}")

# ── C-7 — EXACT custody set equality, not a row count ────────────────────
# A count of 1780 is satisfiable by duplicated or substituted rows. Identity is not.
if _result is None:
    NI("C-7 NOT EXERCISED", "no run result")
else:
    issues = []
    committed_ids = set(getattr(_result, "committed_search_row_ids", []) or [])
    seen_ids = set(getattr(_result, "search_row_ids_seen", []) or [])
    protected_ids = set(getattr(_result, "sealed_row_ids", []) or [])
    oof_ids = set(getattr(_result, "oof_row_ids", []) or [])
    if not committed_ids:
        issues.append("the run exposes no committed search row identities; the boundary is "
                      "unobservable and a count would prove nothing")
    else:
        if seen_ids != committed_ids:
            issues.append(f"row identity set mismatch: {len(seen_ids - committed_ids)} unexpected, "
                          f"{len(committed_ids - seen_ids)} missing")
        if not oof_ids <= committed_ids:
            issues.append(f"{len(oof_ids - committed_ids)} OOF row(s) lie outside search custody")
    digest = getattr(_result, "search_content_digest", None)
    expected_digest = ENVELOPE["custody_partitions"]["search"]["content_digest"]
    if digest != expected_digest:
        issues.append(f"search content digest {digest!r} != committed {expected_digest!r}")
    if protected_ids and (seen_ids & protected_ids or oof_ids & protected_ids):
        issues.append("a confirmation or terminal row identity appears in the run")
    reads = list(getattr(_result, "partition_reads", []) or [])
    sealed_reads = [r for r in reads
                    if str(getattr(r, "partition", r)) in ("confirmation", "terminal")]
    if sealed_reads:
        issues.append(f"{len(sealed_reads)} read(s) of a sealed partition")
    if not reads:
        issues.append("no partition read log")
    usage = getattr(_result, "sealed_id_usage", None)
    if usage is not None and set(usage) - {"denial_check", "disjointness_check"}:
        issues.append(f"sealed identities used for {sorted(set(usage) - {'denial_check', 'disjointness_check'})}; "
                      f"they may be used ONLY for denial and set-disjointness checks")
    if issues:
        F("C-7 CUSTODY BOUNDARY", " | ".join(issues))
    else:
        P(f"C-7 exact set equality with the committed search identities ({len(committed_ids)}), "
          f"matching content digest, all OOF rows inside custody, zero sealed identities anywhere")

print("=" * 78)
print("V-4 CLASS 3 — CONNECTED ACCEPTANCE")
print("  ⛔ class-3 evidence only; never combine with class 1 or class 2")
print("=" * 78)
for line in ok:
    print(f"  [passed] {line}")
for line in bad:
    print(f"  [FAILED] {line}")
for line in ni:
    print(f"  [  NI  ] {line}")
print("-" * 78)
print(f"  {len(ok)+len(bad)+len(ni)} checks - {len(ok)} PASSED, {len(bad)} FAILED, {len(ni)} NOT_EXERCISED")
print("  NOT_EXERCISED counts as failure.")
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
