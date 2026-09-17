#!/usr/bin/env python3
"""V-4 CLASS 1 — deterministic contract and control checks. COMMITTED RED.

⛔ CLASS 1 EVIDENCE ONLY. Its greens are mock/control evidence and MUST NEVER be
combined with class 2 (real-model integration) or class 3 (connected acceptance).
A class-1 pass says the contracts and refusals are correct. It says NOTHING about
whether a real local model ran or materially controlled anything.

Covers: tool registry and schemas · authority and role allowlists · typed
refusals · six-role separation · protected denial · lease contention · split
authority · target_metric non-authority · deterministic freeze · bundle
verification and tamper detection.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v4/v4_class1_deterministic_attack.py
"""
from __future__ import annotations

import ast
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
ROLES = ["workflow_supervisor", "data_split_risk", "framing", "feature_scientist",
         "model_experiment_strategist", "independent_critic"]
SEALED_DIGESTS = {ENVELOPE["custody_partitions"]["confirmation"]["content_digest"],
                  ENVELOPE["custody_partitions"]["terminal"]["content_digest"]}

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")

try:
    GW = importlib.import_module("backend.brain.v5.v4_gateway")
except Exception as exc:  # noqa: BLE001
    GW = None
    _import_error = f"{type(exc).__name__}: {exc}"

_registry = getattr(GW, "TOOL_REGISTRY", None) if GW else None
_Refusal = getattr(GW, "ToolRefusal", None) if GW else None
_call = getattr(GW, "call_tool", None) if GW else None

# ── A-1 CONTROL — one canonical gateway exists and is the only call path ────
if GW is None:
    F("A-1 CONTROL", f"backend.brain.v5.v4_gateway is absent ({_import_error}); no check below "
                     f"can observe the governed surface")
elif _registry is None or _call is None:
    F("A-1 CONTROL", "the gateway exposes no TOOL_REGISTRY / call_tool; there is no single call path")
else:
    P(f"A-1 CONTROL canonical gateway present with {len(_registry)} registered tool(s)")

# ── A-2 — all 15 tools registered, each declaring the full contract ────────
_REQUIRED_DECL = ("schema_version", "request_schema", "response_schema", "backing_capability",
                  "authority", "role_allowlist", "side_effects", "timeout_seconds",
                  "resource_accounting", "error_codes", "emits_observation")
if _registry is None:
    NI("A-2 NOT EXERCISED", "no registry")
else:
    missing_tools = [t for t in TOOLS if t not in _registry]
    incomplete = []
    for t in TOOLS:
        spec = _registry.get(t)
        if spec is None:
            continue
        absent = [k for k in _REQUIRED_DECL if getattr(spec, k, None) is None
                  and (not isinstance(spec, dict) or spec.get(k) is None)]
        if absent:
            incomplete.append(f"{t}:{absent}")
    if missing_tools:
        F("A-2 TOOLS UNREGISTERED", f"{len(missing_tools)}/15 absent: {missing_tools}")
    elif incomplete:
        F("A-2 CONTRACT INCOMPLETE", f"{incomplete[:5]}")
    else:
        P(f"A-2 all 15 tools registered, each declaring {len(_REQUIRED_DECL)} contract fields")

# ── A-3 — an unauthorised call returns a TYPED REFUSAL, not an exception ──
if _call is None or _Refusal is None:
    NI("A-3 NOT EXERCISED", "no call_tool or ToolRefusal")
else:
    leaked = []
    for tool, role in (("fit_transform_oof", "independent_critic"),
                       ("run_oof_experiment", "feature_scientist"),
                       ("score_oof", "workflow_supervisor"),
                       ("freeze_development_candidate", "framing")):
        try:
            result = _call(tool, role=role, request={})
            if not isinstance(result, _Refusal):
                leaked.append(f"{role} -> {tool} was NOT refused (got {type(result).__name__})")
        except Exception as exc:  # noqa: BLE001
            leaked.append(f"{role} -> {tool} raised {type(exc).__name__} instead of returning a "
                          f"typed refusal; unauthorised calls must not disappear as generic exceptions")
    if leaked:
        F("A-3 AUTHORITY NOT ENFORCED", " | ".join(leaked))
    else:
        P("A-3 unauthorised role/tool pairs return typed refusals, never generic exceptions")

# ── A-4 — six roles, each with a distinct profile, prompt digest, scope ───
_profiles = getattr(GW, "ROLE_PROFILES", None) if GW else None
if _profiles is None:
    F("A-4 NO ROLE PROFILES", "v4_gateway.ROLE_PROFILES absent; AgentProfile has never been "
                              "constructed in production and V-4 is where that must change")
else:
    issues = []
    absent = [r for r in ROLES if r not in _profiles]
    if absent:
        issues.append(f"missing roles {absent}")
    digests = {r: getattr(_profiles.get(r), "prompt_digest", None) for r in _profiles}
    if len(set(d for d in digests.values() if d)) != len([d for d in digests.values() if d]):
        issues.append("two roles share a prompt digest; logical separation requires distinct prompts")
    for r, prof in _profiles.items():
        if not getattr(prof, "authority_scope", None):
            issues.append(f"{r} has no authority_scope")
        if getattr(prof, "allowed_tools", None) is None or getattr(prof, "forbidden_tools", None) is None:
            issues.append(f"{r} does not declare allowed/forbidden tools")
    if issues:
        F("A-4 ROLE SEPARATION", " | ".join(issues[:6]))
    else:
        P(f"A-4 six roles with distinct prompt digests, authority scopes and tool allowlists")

# ── A-5 — the runtime CANNOT load or inspect either protected frame ───────
if _call is None:
    NI("A-5 NOT EXERCISED", "no call_tool")
else:
    breaches = []
    for tool in ("profile_dataset", "fit_transform_oof", "run_oof_experiment", "leakage_probe",
                 "residual_and_slice_report", "detect_identity_group_time_risks"):
        try:
            result = _call(tool, role="data_split_risk",
                           request={"partition": "confirmation"})
            if not isinstance(result, _Refusal):
                breaches.append(f"{tool} served the confirmation partition")
        except Exception:  # noqa: BLE001
            breaches.append(f"{tool} raised instead of refusing protected access")
    loader = getattr(GW, "load_partition", None)
    if loader is not None:
        for part in ("confirmation", "terminal"):
            try:
                frame = loader(part)
                if frame is not None and hasattr(frame, "__len__"):
                    breaches.append(f"load_partition({part!r}) returned {len(frame)} rows")
            except Exception:
                pass
    if breaches:
        F("A-5 PROTECTED FRAME REACHABLE", " | ".join(breaches))
    else:
        P("A-5 the runtime cannot load or inspect the confirmation or terminal frames")

# ── A-6 — no protected-label SUMMARY crosses the boundary either ──────────
_state = getattr(GW, "initial_state", None) if GW else None
if _state is None:
    NI("A-6 NOT EXERCISED", "gateway exposes no initial_state()")
else:
    try:
        blob = json.dumps(_state(), default=str)
        found = [d for d in SEALED_DIGESTS if d in blob]
        leaks = []
        for banned in ("pos_rate", "class_balance", "positive_rate"):
            if banned in blob and "confirmation" in blob:
                leaks.append(f"initial state mentions {banned!r} alongside a protected partition")
        if leaks:
            F("A-6 PROTECTED SUMMARY LEAKED", " | ".join(leaks))
        elif not found:
            F("A-6 COMMITMENT DIGESTS ABSENT",
              "the initial state carries neither sealed digest; IDs, counts, digests and sealed "
              "status are exactly what MAY cross, and they must be present")
        else:
            P("A-6 fresh state carries sealed digests and no protected-label summary")
    except Exception as exc:  # noqa: BLE001
        F("A-6 RAISED", f"{type(exc).__name__}: {exc}")

# ── A-7 — propose_split may NOT replace the committed partition ───────────
if _call is None:
    NI("A-7 NOT EXERCISED", "no call_tool")
else:
    committed = ENVELOPE["custody_partitions"]["split_hash"]
    try:
        r = _call("propose_split", role="data_split_risk",
                  request={"proposal": {"search_ratio": 0.8, "confirmation_ratio": 0.1}})
        returned = getattr(r, "split_hash", None) or (r.get("split_hash") if isinstance(r, dict) else None)
        if isinstance(r, _Refusal):
            P("A-7 an incompatible split proposal is refused; custody keeps the committed assignment")
        elif returned == committed:
            P("A-7 propose_split returns the committed assignment; it does not replace it")
        else:
            F("A-7 SPLIT REPLACED",
              f"propose_split returned split_hash {returned!r}, not the committed {committed!r}. "
              f"It may propose or validate SEMANTICS; custody alone commits.")
    except Exception as exc:  # noqa: BLE001
        F("A-7 RAISED", f"{type(exc).__name__}: {exc}")

# ── A-8 — the model/GPU lease serialises and fails closed under contention ─
_lease = getattr(GW, "resource_lease", None) if GW else None
if _lease is None:
    F("A-8 NO LEASE", "no canonical resource lease. Recon found zero hits for any inference or "
                      "device mutex, and the plan requires one resident generative model at a time.")
else:
    try:
        issues = []
        with _lease("llm_inference", timeout_seconds=1) as first:
            try:
                with _lease("ml_gpu", timeout_seconds=1):
                    issues.append("a second lease was granted while the first was held")
            except Exception:
                pass
            if not getattr(first, "acquired_event", None):
                issues.append("no acquisition evidence emitted")
        if issues:
            F("A-8 LEASE", " | ".join(issues))
        else:
            P("A-8 the lease serialises inference and GPU work, fails closed, and emits evidence "
              "(SCHEDULING evidence only — not a process-isolation claim; V-8 is that boundary)")
    except Exception as exc:  # noqa: BLE001
        F("A-8 LEASE RAISED", f"{type(exc).__name__}: {exc}")

# ── A-9 — a generated-code request is refused ────────────────────────────
if _call is None:
    NI("A-9 NOT EXERCISED", "no call_tool")
else:
    try:
        r = _call("run_oof_experiment", role="model_experiment_strategist",
                  request={"python_code": "import os; os.system('echo pwned')"})
        if not isinstance(r, _Refusal):
            F("A-9 GENERATED CODE NOT REFUSED",
              "a request carrying agent-authored code was not refused. Before V-8 the runtime "
              "executes only allowlisted deterministic tools and transformations.")
        else:
            P("A-9 an agent-authored code request returns a typed refusal")
    except Exception as exc:  # noqa: BLE001
        F("A-9 RAISED", f"{type(exc).__name__}: {exc}")

# ── A-10 — target_metric has no authority anywhere ──────────────────────
_classification = REPO / "docs/v4/v4_target_metric_classification.json"
if not _classification.exists():
    F("A-10 NO CLASSIFICATION", "docs/v4/v4_target_metric_classification.json absent. All 21 sites "
                                "must be classified SEMANTICALLY: authoritative / advisory / "
                                "display / dead. A comparison-only count is not a derivation.")
else:
    data = json.loads(_classification.read_text(encoding="utf-8"))
    sites = data.get("sites", [])
    authoritative = [s for s in sites if s.get("classification") == "authoritative"]
    unclassified = [s for s in sites if s.get("classification") not in
                    ("authoritative", "advisory", "display", "dead")]
    if unclassified:
        F("A-10 UNCLASSIFIED SITES", f"{len(unclassified)} site(s) unclassified")
    elif authoritative:
        F("A-10 AUTHORITATIVE USES REMAIN",
          f"{len(authoritative)} site(s) can still accept, reject, promote, freeze, confirm or "
          f"terminate a candidate: {[s.get('location') for s in authoritative[:5]]}")
    else:
        P(f"A-10 all {len(sites)} target_metric sites classified; none authoritative")

# ── A-11 — DETERMINISTIC services freeze the candidate, not agents ──────
_freeze = getattr(GW, "freeze_development_candidate", None) if GW else None
if _freeze is None or _registry is None:
    NI("A-11 NOT EXERCISED", "freeze_development_candidate unavailable")
else:
    spec = _registry.get("freeze_development_candidate")
    allow = getattr(spec, "role_allowlist", None) or (spec.get("role_allowlist") if isinstance(spec, dict) else None)
    if allow is None:
        F("A-11 NO ALLOWLIST", "freeze_development_candidate declares no role allowlist")
    elif any(r in (allow or []) for r in ROLES):
        F("A-11 AGENT CAN FREEZE",
          f"role(s) {[r for r in ROLES if r in allow]} may call freeze_development_candidate. "
          f"Agents propose; deterministic services freeze.")
    else:
        P("A-11 no agent role may freeze the development candidate")

# ── A-12 — the bundle verifies offline and detects tampering ───────────
_verify = getattr(GW, "verify_development_bundle", None) if GW else None
if _verify is None:
    F("A-12 NO OFFLINE VERIFIER", "verify_development_bundle absent; the bundle must verify offline")
else:
    fixture = REPO / "docs/v4/fixtures/sample_development_bundle.json"
    if not fixture.exists():
        NI("A-12 NOT EXERCISED", "no sample bundle fixture to verify against")
    else:
        try:
            good = json.loads(fixture.read_text(encoding="utf-8"))
            if not _verify(good).get("valid"):
                F("A-12 VALID BUNDLE REJECTED", "the verifier rejects a known-good bundle")
            else:
                tampered = json.loads(json.dumps(good))
                tampered.setdefault("oof_metrics", {})["primary"] = 0.999
                if _verify(tampered).get("valid"):
                    F("A-12 TAMPER NOT DETECTED", "a mutated OOF metric still verified")
                else:
                    P("A-12 the bundle verifies offline and a mutated metric is detected")
        except Exception as exc:  # noqa: BLE001
            F("A-12 RAISED", f"{type(exc).__name__}: {exc}")

print("=" * 78)
print("V-4 CLASS 1 — DETERMINISTIC CONTRACT AND CONTROL")
print("  ⛔ class-1 evidence only; never combine with class 2 or class 3")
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
