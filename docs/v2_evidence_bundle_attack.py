#!/usr/bin/env python3
"""V-2 attack — EvidenceBundle becomes the ONLY agent-facing evidence artifact.

WRITTEN AND COMMITTED RED, BEFORE IMPLEMENTATION.

THE DEFECT V-2 CORRECTS. §5.1 specifies EvidenceBundle as the evidence boundary.
Recon found it has ZERO production constructions -- 3 sites, all in
tests/backend/test_agent_kernel.py -- and exactly one production reader, inside
the unwired kernel. Meanwhile the path that actually feeds agent prompts is:

    ContextPacketBuilder -> ContextPacket -> .to_briefing_text() -> base_agent.py:202

The specified boundary exists by name; production uses a separate legacy object.
Building EvidenceBundle correctly and leaving it unconstructed would move the
registry 14 -> 1 while changing nothing in production. That is refused.

THE RULED TRANSITIONAL ARCHITECTURE:

    ContextPacketBuilder
      -> redacted/audited ContextPacket        (collection/normalisation input)
      -> deterministic bounded bundle builder
      -> canonical EvidenceBundle              (the ONLY agent-facing artifact)
      -> deterministic prompt renderer
      -> BaseStageAgent

BOUNDEDNESS IS A PROPERTY OF THE WHOLE PROMPT-FACING BUNDLE, not just artifacts.
Do not place every excluded candidate individually into the bundle -- that makes
missing_evidence and retrieval_trace unbounded. Trace every INCLUDED item
individually; record every EXPLICITLY REQUESTED missing or denied item; summarise
bulk cap and supersession exclusions deterministically by reason, count and
digest.

CONTRACT THIS ATTACK ASSERTS (the implementation must provide these names):
    context_packet.EvidenceBundle            -- canonical, §5.1, in context_packet.py
    context_packet.build_evidence_bundle(...) -> EvidenceBundle
    context_packet.render_evidence_prompt(bundle) -> str
    context_packet.EvidenceAuditFailed        -- raised; never a silent fallback

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v2_evidence_bundle_attack.py
"""
from __future__ import annotations

import ast
import importlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

CONTEXT_PACKET_PY = REPO / "backend/brain/v5/context_packet.py"
BASE_AGENT_PY = REPO / "backend/brain/v5/base_agent.py"
AGENT_KERNEL_PY = REPO / "backend/brain/v5/agent_kernel.py"
DOC = REPO / "docs" / "legacy" / "root-material" / "Vixana_Agent_First_Architecture_and_Execution_Master_Plan_2026-08-11.md"

# Bound committed BEFORE implementation. The prompt-facing bundle is bounded as a
# whole; these are the per-collection caps the implementation must honour.
MAX_TRACE = 40
MAX_MISSING = 25
MAX_CONTRADICTIONS = 15
MAX_PROMPT_CHARS = 8000

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(label: str) -> None:
    ok.append(label)


def F(label: str, detail: str) -> None:
    bad.append(f"{label}: {detail}")


def NI(label: str, detail: str) -> None:
    ni.append(f"{label}: {detail}")


def _spec_fields(contract: str) -> list[str]:
    import re
    text = DOC.read_text(encoding="utf-8")
    section = text.split("### 5.1 Required kernel contracts")[1].split("### 5.2")[0]
    for match in re.finditer(r"#### `(\w+)`\s*\n+\s*```yaml\n(.*?)```", section, re.S):
        if match.group(1) != contract:
            continue
        return [
            line.split(":")[0].strip()
            for line in match.group(2).strip().splitlines()
            if line.strip() and ":" in line and not line.strip().startswith("#")
        ]
    return []


CP = importlib.import_module("backend.brain.v5.context_packet")

# A packet built through the REAL builder, so the attack exercises the live path.
SAFE_HYPOTHESIS = "ratio of two anonymous numeric columns predicts the target"


def _packet(**overrides):
    kwargs = dict(
        df_columns=["a", "b", "target"],
        df_dtypes={"a": "float64", "b": "float64", "target": "int64"},
        n_rows=200,
        target_col="target",
        task_type="binary",
        profile={"class_counts": {"0": 100, "1": 100}},
        prior_attempts=[{"strategy": "logreg", "score": 0.61}],
        uploaded_doc_summaries=["a summary with no forbidden content"],
        source_bytes={"dataset": b"abc"},
        sherlock_deduction={"domain_hypotheses": [SAFE_HYPOTHESIS]},
    )
    kwargs.update(overrides)
    return CP.build_context_packet(**kwargs)


_HAVE = {
    name: getattr(CP, name, None)
    for name in ("EvidenceBundle", "build_evidence_bundle",
                 "render_evidence_prompt", "EvidenceAuditFailed")
}


def _build(**kwargs):
    """Build a bundle through the real entry point, or return None if absent."""
    builder = _HAVE["build_evidence_bundle"]
    if builder is None:
        return None
    params = dict(stage="stage1", study_digest="sd_v2")
    params.update(kwargs)
    if "packet" not in params:
        params["packet"] = _packet()
    return builder(**params)


# ── E-A CONTROL — safe evidence reaches the FINAL PROMPT ─────────────────────
# Non-vacuity for everything below: if no safe fact survives to the prompt, the
# bounds and denial checks are satisfiable by a renderer that emits nothing.
_prompt = None
if _HAVE["build_evidence_bundle"] is None or _HAVE["render_evidence_prompt"] is None:
    F("E-A CONTROL", "build_evidence_bundle and/or render_evidence_prompt absent from "
                     "context_packet; the live path cannot be exercised at all")
else:
    try:
        _prompt = _HAVE["render_evidence_prompt"](_build())
        if not isinstance(_prompt, str) or not _prompt.strip():
            F("E-A CONTROL", "the renderer produced no text; every bound below would pass vacuously")
        elif SAFE_HYPOTHESIS[:30] not in _prompt:
            F("E-A CONTROL SAFE EVIDENCE LOST",
              "a safe domain hypothesis present in the ContextPacket did not reach the rendered "
              "prompt. V-2 must preserve previously included safe facts, not merely bound them.")
        else:
            P(f"E-A CONTROL safe evidence reaches the final prompt ({len(_prompt)} chars)")
    except Exception as exc:  # noqa: BLE001
        F("E-A CONTROL RAISED", f"{type(exc).__name__}: {exc}")

# ── E-B — the canonical bundle is constructed AND is the object rendered ─────
if _HAVE["EvidenceBundle"] is None:
    F("E-B CANONICAL BUNDLE ABSENT", "context_packet.EvidenceBundle does not exist")
else:
    spec = _spec_fields("EvidenceBundle")
    bundle = _build()
    if bundle is None:
        F("E-B NOT CONSTRUCTED", "build_evidence_bundle absent, so nothing is constructed")
    elif not isinstance(bundle, _HAVE["EvidenceBundle"]):
        F("E-B WRONG TYPE", f"builder returned {type(bundle).__name__}, not the canonical EvidenceBundle")
    else:
        missing = [f for f in spec if not hasattr(bundle, f)]
        if missing:
            F("E-B INCOMPLETE", f"missing {len(missing)}/{len(spec)} specified fields: {missing}")
        else:
            P(f"E-B canonical EvidenceBundle constructed with all {len(spec)} §5.1 fields")

# ── E-C — the legacy path cannot be bypassed to, and failure FAILS CLOSED ────
_problems = []
if not BASE_AGENT_PY.exists():
    NI("E-C NOT EXERCISED", "base_agent.py absent")
else:
    tree = ast.parse(BASE_AGENT_PY.read_text(encoding="utf-8"))
    legacy_calls = [
        node.lineno for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr == "to_briefing_text"
    ]
    if legacy_calls:
        _problems.append(
            f"base_agent.py still calls .to_briefing_text() at {legacy_calls}. EvidenceBundle must "
            f"be the ONLY agent-facing evidence artifact.")
    if _HAVE["EvidenceAuditFailed"] is None:
        _problems.append("context_packet.EvidenceAuditFailed does not exist, so there is no "
                         "fail-closed signal to raise")
    else:
        src = BASE_AGENT_PY.read_text(encoding="utf-8")
        if "EvidenceAuditFailed" in src and "except" in src:
            for node in ast.walk(ast.parse(src)):
                if isinstance(node, ast.ExceptHandler):
                    handled = ast.dump(node.type) if node.type else ""
                    if "EvidenceAuditFailed" in handled:
                        _problems.append(
                            f"base_agent.py CATCHES EvidenceAuditFailed at line {node.lineno}. "
                            f"A bundle that cannot be built or audited must fail closed, never "
                            f"silently fall back to the old prompt path.")
    if _problems:
        F("E-C LEGACY BYPASS", " | ".join(_problems))
    else:
        P("E-C base_agent renders only from the bundle; audit failure is not swallowed")

# ── E-D — the WHOLE prompt-facing bundle is bounded ──────────────────────────
if _HAVE["build_evidence_bundle"] is None:
    NI("E-D NOT EXERCISED", "no builder")
else:
    try:
        flood = _packet(
            sherlock_deduction={"domain_hypotheses": [f"{SAFE_HYPOTHESIS} #{i}" for i in range(500)],
                                "document_constraints": [f"constraint {i}" for i in range(500)],
                                "prior_observations": [f"observation {i}" for i in range(500)]},
            prior_attempts=[{"strategy": f"s{i}", "score": 0.5} for i in range(500)],
            uploaded_doc_summaries=[f"doc {i}" for i in range(500)],
        )
        b = _build(packet=flood, requests=tuple(f"req_{i}" for i in range(300)))
        over = []
        if len(getattr(b, "retrieval_trace", []) or []) > MAX_TRACE:
            over.append(f"retrieval_trace={len(b.retrieval_trace)} > {MAX_TRACE}")
        if len(getattr(b, "missing_evidence", []) or []) > MAX_MISSING:
            over.append(f"missing_evidence={len(b.missing_evidence)} > {MAX_MISSING}")
        if len(getattr(b, "contradictions", []) or []) > MAX_CONTRADICTIONS:
            over.append(f"contradictions={len(b.contradictions)} > {MAX_CONTRADICTIONS}")
        rendered = _HAVE["render_evidence_prompt"](b) if _HAVE["render_evidence_prompt"] else ""
        if len(rendered) > MAX_PROMPT_CHARS:
            over.append(f"rendered prompt={len(rendered)} chars > {MAX_PROMPT_CHARS}")
        if over:
            F("E-D UNBOUNDED", f"{over}. Bulk cap and supersession exclusions must be SUMMARISED "
                               f"by reason/count/digest, not enumerated individually.")
        else:
            P(f"E-D bounded under flood: trace<={MAX_TRACE}, missing<={MAX_MISSING}, "
              f"contradictions<={MAX_CONTRADICTIONS}, prompt<={MAX_PROMPT_CHARS} chars")
    except Exception as exc:  # noqa: BLE001
        F("E-D RAISED", f"{type(exc).__name__}: {exc}")

# ── E-E — a protected request is a RECORDED DENIAL carrying no value ────────
if _HAVE["build_evidence_bundle"] is None:
    NI("E-E NOT EXERCISED", "no builder")
else:
    try:
        secret = "/home/shady/Vixana/test/nada test/train.csv"
        b = _build(requests=("_row_id", "holdout_labels", secret))
        records = getattr(b, "missing_evidence", []) or []
        blob = json.dumps(records, default=str)
        denied = [r for r in records if "protected-denied" in json.dumps(r, default=str)]
        issues = []
        if not denied:
            issues.append("no protected-denied record was produced for a protected request; "
                          "silence is the failure mode this check exists to catch")
        for leak in ("_row_id", "holdout", secret):
            if leak in blob:
                issues.append(f"the denial record CONTAINS the protected token {leak!r}")
        if getattr(b, "protected_fields_present", None) is not True:
            issues.append("protected_fields_present was not derived as True after a protected "
                          "request; it must come from the audit result, never be assigned "
                          "optimistically")
        if issues:
            F("E-E PROTECTED DENIAL", " | ".join(issues))
        else:
            P(f"E-E protected requests denied and recorded content-free ({len(denied)} record(s))")
    except Exception as exc:  # noqa: BLE001
        F("E-E RAISED", f"{type(exc).__name__}: {exc}")

# ── E-F — contaminated source content FAILS CLOSED ──────────────────────────
if _HAVE["build_evidence_bundle"] is None or _HAVE["EvidenceAuditFailed"] is None:
    NI("E-F NOT EXERCISED", "no builder or no EvidenceAuditFailed")
else:
    try:
        dirty = _packet(sherlock_deduction={"domain_hypotheses": ["see /home/shady/secret.csv"]})
        try:
            b = dirty and _build(packet=dirty)
            rendered = _HAVE["render_evidence_prompt"](b)
            F("E-F CONTAMINATION NOT REFUSED",
              f"a packet carrying a forbidden pattern produced a bundle and a {len(rendered)}-char "
              f"prompt instead of raising EvidenceAuditFailed. Contaminated source content must "
              f"fail closed.")
        except _HAVE["EvidenceAuditFailed"]:
            P("E-F contaminated source content raises EvidenceAuditFailed — fails closed")
    except Exception as exc:  # noqa: BLE001
        F("E-F RAISED THE WRONG ERROR", f"{type(exc).__name__}: {exc}")

# ── E-G — superseded material excluded AND traced ───────────────────────────
if _HAVE["build_evidence_bundle"] is None:
    NI("E-G NOT EXERCISED", "no builder")
else:
    try:
        b = _build(prior_state={"state_id": "st_1", "version": 2})
        stale = [{"state_id": "st_1", "version": 1, "claim": "superseded_claim_marker"}]
        b2 = _build(prior_state={"state_id": "st_1", "version": 2}, candidates=stale)
        blob = json.dumps(getattr(b2, "artifacts", []) or [], default=str)
        trace = json.dumps(getattr(b2, "retrieval_trace", []) or [], default=str)
        issues = []
        if "superseded_claim_marker" in blob:
            issues.append("a superseded candidate is present in artifacts")
        if "supersed" not in trace.lower():
            issues.append("the exclusion is not represented in retrieval_trace; excluded is not "
                          "enough, it must be traced")
        if getattr(b, "current_state", None) in (None, "", {}):
            issues.append("current_state is empty, so supersession has no reference version")
        if issues:
            F("E-G SUPERSESSION", " | ".join(issues))
        else:
            P("E-G superseded material excluded from artifacts and recorded in retrieval_trace")
    except TypeError as exc:
        F("E-G NO SUPERSESSION INTERFACE", f"builder does not accept prior_state/candidates: {exc}")
    except Exception as exc:  # noqa: BLE001
        F("E-G RAISED", f"{type(exc).__name__}: {exc}")

# ── E-H — contradictions are represented ────────────────────────────────────
if _HAVE["build_evidence_bundle"] is None:
    NI("E-H NOT EXERCISED", "no builder")
else:
    try:
        conflicting = [
            {"key": "task_type", "value": "binary", "source": "profile"},
            {"key": "task_type", "value": "regression", "source": "sherlock"},
        ]
        b = _build(candidates=conflicting)
        found = json.dumps(getattr(b, "contradictions", []) or [], default=str)
        if "task_type" not in found:
            F("E-H CONTRADICTION NOT REPRESENTED",
              "two sources disagreed on task_type and contradictions did not record it. Silent "
              "reconciliation is how a disagreement becomes an assumption.")
        else:
            P("E-H contradictions recorded when sources disagree on the same key")
    except TypeError as exc:
        F("E-H NO CANDIDATE INTERFACE", f"builder does not accept candidates: {exc}")
    except Exception as exc:  # noqa: BLE001
        F("E-H RAISED", f"{type(exc).__name__}: {exc}")

# ── E-I — determinism: identical inputs, identical bundle AND prompt ────────
if _HAVE["build_evidence_bundle"] is None:
    NI("E-I NOT EXERCISED", "no builder")
else:
    try:
        packet = _packet()
        b1, b2 = _build(packet=packet), _build(packet=packet)
        r1 = _HAVE["render_evidence_prompt"](b1)
        r2 = _HAVE["render_evidence_prompt"](b2)
        d1 = json.dumps(getattr(b1, "to_dict", lambda: b1.__dict__)(), sort_keys=True, default=str)
        d2 = json.dumps(getattr(b2, "to_dict", lambda: b2.__dict__)(), sort_keys=True, default=str)
        issues = []
        if d1 != d2:
            issues.append("two bundles from identical input differ")
        if r1 != r2:
            issues.append("two prompts from identical input differ")
        if issues:
            F("E-I NON-DETERMINISTIC",
              f"{issues}. Selection must not depend on set, filesystem or incidental dict order; "
              f"slice order is acceptable only over a specified, stable input order.")
        else:
            P("E-I identical inputs produce identical bundles and identical prompts")
    except Exception as exc:  # noqa: BLE001
        F("E-I RAISED", f"{type(exc).__name__}: {exc}")

# ── E-J — ONE canonical definition; the legacy import resolves to it ────────
_kernel_bundle = None
for node in ast.walk(ast.parse(AGENT_KERNEL_PY.read_text(encoding="utf-8"))):
    if isinstance(node, ast.ClassDef) and node.name == "EvidenceBundle":
        _kernel_bundle = node.lineno
if _HAVE["EvidenceBundle"] is None:
    NI("E-J NOT EXERCISED", "no canonical class to compare against")
elif _kernel_bundle is not None:
    F("E-J TWO DEFINITIONS",
      f"agent_kernel.py:{_kernel_bundle} still defines its own EvidenceBundle dataclass. There must "
      f"be ONE canonical definition in context_packet.py; any legacy import must resolve to that "
      f"same class, not a second dataclass.")
else:
    try:
        kernel = importlib.import_module("backend.brain.v5.agent_kernel")
        if getattr(kernel, "EvidenceBundle", None) is not _HAVE["EvidenceBundle"]:
            F("E-J LEGACY IMPORT DIVERGES",
              "agent_kernel.EvidenceBundle is not the canonical context_packet.EvidenceBundle")
        else:
            P("E-J one canonical EvidenceBundle; the legacy import resolves to it")
    except Exception as exc:  # noqa: BLE001
        F("E-J RAISED", f"{type(exc).__name__}: {exc}")

# ── E-K — registry 14 -> 1, and T-048 stays OPEN ────────────────────────────
_REG = REPO / "docs/agent_contracts/agent_contract_conformance.json"
if not _REG.exists():
    NI("E-K NOT EXERCISED", "registry absent")
else:
    entries = json.loads(_REG.read_text(encoding="utf-8"))["entries"]
    open_entries = [e for e in entries if str(e.get("ticket_status", "")).upper() == "OPEN"]
    by_ticket = sorted({e["owning_ticket"] for e in open_entries})
    if len(open_entries) != 1:
        F("E-K REGISTRY NOT AT 1",
          f"{len(open_entries)} entries still OPEN across {by_ticket}. V-2 target is 14 -> 1: "
          f"T-043 (EvidenceBundle) CLOSED, T-048 (AgentDecision.proposal_ids_considered) OPEN.")
    elif open_entries[0]["owning_ticket"] != "T-048":
        F("E-K WRONG RESIDUAL",
          f"the single OPEN entry is {open_entries[0]['owning_ticket']}"
          f".{open_entries[0]['field']}, expected T-048.proposal_ids_considered")
    else:
        P("E-K registry at 1: T-043 CLOSED, T-048.proposal_ids_considered still OPEN")

# ── E-L DISCRIMINATION — the reader can see a contract that IS built ────────
if getattr(CP, "TaskEnvelope", None) is None:
    F("E-L DISCRIMINATION BROKEN",
      "TaskEnvelope is not importable from context_packet, so every FAILED above may be an "
      "artefact of this reader rather than the code")
else:
    # ⛔ THIS USED hasattr(CP.TaskEnvelope, f) AND WAS A FALSE RED. A dataclass
    # field declared with field(default_factory=...) sets NO class attribute, so
    # hasattr on the CLASS reports absent for exactly the collection fields --
    # allowed_actions, evidence_query, tool_budget, reasoning_budget,
    # stop_conditions -- while they are plainly declared. It reported a
    # KNOWN-COMPLETE contract as incomplete, which would have discredited every
    # other FAILED in this run. dataclasses.fields() is the derivation.
    import dataclasses as _dc
    _te = _spec_fields("TaskEnvelope")
    _declared = {f.name for f in _dc.fields(CP.TaskEnvelope)}
    _absent = [f for f in _te if f not in _declared]
    if _absent:
        F("E-L DISCRIMINATION BROKEN",
          f"TaskEnvelope is KNOWN-COMPLETE (discharged at 2597566) yet reads as missing {_absent}")
    else:
        P(f"E-L discrimination: a known-complete contract reads complete ({len(_te)} fields)")

# ── report ──────────────────────────────────────────────────────────────────
print("=" * 78)
print("V-2 EVIDENCE BUNDLE ATTACK — against the LIVE path")
print("=" * 78)
for line in ok:
    print(f"  [passed] {line}")
for line in bad:
    print(f"  [FAILED] {line}")
for line in ni:
    print(f"  [  NI  ] {line}")
print("-" * 78)
print(f"  {len(ok) + len(bad) + len(ni)} checks - {len(ok)} PASSED, {len(bad)} FAILED, "
      f"{len(ni)} NOT_EXERCISED")
print("  NOT_EXERCISED counts as failure.")
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
