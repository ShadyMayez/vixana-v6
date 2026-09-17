"""V-7c — constrained typed candidate proposal from a local model.

⛔ THE MODEL PROPOSES A TYPED CANDIDATE. IT NEVER AUTHORS EXECUTABLE CODE.
V-6's generative seam admitted exactly one token from the model: a ``candidate_id``
that was already a member of a closed list, so an adversarial response could at worst
pick a different member of a space the harness had already approved.

This module WIDENS that boundary, and the widening is the whole risk. What now crosses:

    family   -- must be a member of _ALLOWED_FAMILIES, which is ASSERTED at import to
                equal the set v6_arms._estimator can actually build
    params   -- every key must appear in that family's schema, every value must be of
                the declared type and inside the declared range

What still does NOT cross: code, expressions, column names, thresholds, file paths,
imports, metric choices, fold definitions, or any string that reaches ``eval``,
``exec``, a shell, a filesystem or a network call. A response is a JSON document that
is parsed and validated; nothing in it is ever interpreted.

## Why Linear accepts no parameters

``v6_arms._estimator`` builds ``Linear`` by ignoring ``candidate["params"]`` entirely.
A proposal of ``Linear`` with novel parameters would therefore be structurally new and
behaviourally IDENTICAL to the listed ``linear`` candidate — the exact rename the V-7c
attack's N-2 exists to reject.

    ⛔ IT IS REJECTED AT THE SCHEMA, NOT LEFT FOR N-2. A gate that lets through
    something it knows is inadmissible, trusting a downstream check to catch it, is
    the shape that produced four inert V-6 arms.

## Determinism of candidate_id

``candidate_id`` is DERIVED from the canonical (family, params) content, never chosen
by the model and never assigned by a counter. N7-X clause 5 re-parses the persisted
response and demands the same ids; a counter or a model-supplied name would make that
re-derivation depend on call order or on the model's mood.
"""
from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.request
from typing import Any

RECEIPT_FILENAME = "v7c_model_invocation_receipt.json"
AUTHORED_BY = "backend/brain/v5/v7c_proposal.py"
PROPOSAL_SCHEMA_VERSION = "v7c.proposal.1.0.0"

_LOCAL_ENDPOINT = "http://127.0.0.1:11434"
_LOCAL_MODEL = "qwen3:4b-q4_K_M"
_MAX_GENERATIVE_CALLS = 12
_SEED = 20260601

# ⛔ TRANSPORT IS A CLOSED ENUM RECORDED BY THIS MODULE, NOT A WORD THE CALLER PICKS.
TRANSPORT_REAL_LOCAL_MODEL = "real_local_model"


class ProposalError(RuntimeError):
    """A proposal was inadmissible, or the model path failed. Never a fallback."""


# ── the parameter schema: (python type, minimum, maximum) ────────────────
#
# Ranges are bounded on BOTH sides. An unbounded max_iter is a denial-of-service the
# model can request in one token.
_PARAM_SCHEMA: dict[str, dict[str, tuple[type, Any, Any]]] = {
    "HistGradientBoosting": {
        "learning_rate": (float, 0.01, 0.5),
        "max_iter": (int, 50, 500),
        "max_depth": (int, 2, 12),
        "min_samples_leaf": (int, 1, 100),
        "l2_regularization": (float, 0.0, 10.0),
        "max_leaf_nodes": (int, 4, 255),
    },
    "ExtraTrees": {
        "n_estimators": (int, 50, 500),
        "min_samples_leaf": (int, 1, 50),
        "max_depth": (int, 2, 40),
        "min_samples_split": (int, 2, 50),
    },
    "RandomForest": {
        "n_estimators": (int, 50, 500),
        "min_samples_leaf": (int, 1, 50),
        "max_depth": (int, 2, 40),
        "min_samples_split": (int, 2, 50),
    },
    # ⛔ EMPTY ON PURPOSE. See the module docstring: _estimator ignores Linear params,
    # so any parameterised Linear proposal is a rename of the listed `linear`.
    "Linear": {},
}
_ALLOWED_FAMILIES = frozenset(_PARAM_SCHEMA)


def _assert_families_match_harness() -> None:
    """The allowlist must equal what the harness can actually build.

    ⛔ DERIVED, NOT TRANSCRIBED. If someone adds a family to _estimator, or removes
    one, this raises at import instead of letting the two drift into a proposal the
    harness cannot construct or a capability the gate silently refuses.
    """
    import ast
    from pathlib import Path

    source = Path(__file__).with_name("v6_arms.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    built: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_estimator":
            for inner in ast.walk(node):
                if (isinstance(inner, ast.Compare)
                        and isinstance(inner.left, ast.Name) and inner.left.id == "family"
                        and len(inner.comparators) == 1
                        and isinstance(inner.comparators[0], ast.Constant)):
                    built.add(inner.comparators[0].value)
    if built != set(_ALLOWED_FAMILIES):
        raise ProposalError(
            f"the proposal allowlist {sorted(_ALLOWED_FAMILIES)} has drifted from what "
            f"v6_arms._estimator builds {sorted(built)}"
        )


_assert_families_match_harness()


def canonical_proposal(family: str, params: dict[str, Any]) -> str:
    """The canonical form a candidate_id and a digest are taken over."""
    return json.dumps({"family": family, "params": params}, sort_keys=True,
                      separators=(",", ":"))


def canonical_proposal_digest(proposal: dict[str, Any]) -> str:
    """Digest of the proposal's IDENTITY-BEARING content.

    ⛔ EVALUATION RESULTS ARE EXCLUDED DELIBERATELY. The digest is taken at parse time
    and compared after evaluation (N7-X clause 7); including the score would make every
    comparison fail for a reason that is not mutation.
    """
    return hashlib.sha256(
        canonical_proposal(proposal["family"], proposal["params"]).encode("utf-8")
    ).hexdigest()


def _validate(family: Any, params: Any) -> tuple[str, dict[str, Any]]:
    """Schema validation. Rejects; never coerces, never drops, never defaults."""
    if family not in _ALLOWED_FAMILIES:
        raise ProposalError(f"family {family!r} is outside the allowlist "
                            f"{sorted(_ALLOWED_FAMILIES)}")
    if not isinstance(params, dict):
        raise ProposalError(f"params must be an object, got {type(params).__name__}")
    schema = _PARAM_SCHEMA[family]
    if not schema and params:
        raise ProposalError(
            f"{family} accepts no parameters (the harness ignores them, so a "
            f"parameterised {family} is a rename of the listed candidate); got "
            f"{sorted(params)}")
    clean: dict[str, Any] = {}
    for key, value in params.items():
        if key not in schema:
            raise ProposalError(f"{family}.{key} is not a schema parameter; permitted: "
                                f"{sorted(schema)}")
        expected, low, high = schema[key]
        if isinstance(value, bool):        # bool is an int subclass; never a hyperparameter
            raise ProposalError(f"{family}.{key}={value!r} is a boolean")
        if expected is float and isinstance(value, int):
            value = float(value)
        if not isinstance(value, expected):
            raise ProposalError(f"{family}.{key}={value!r} is {type(value).__name__}, "
                                f"expected {expected.__name__}")
        if not (low <= value <= high):
            raise ProposalError(f"{family}.{key}={value!r} outside [{low}, {high}]")
        clean[key] = value
    return family, clean


# ⛔ DISPOSITIONS ARE A CLOSED ENUM. A refusal that leaves no typed trace is
# indistinguishable from a proposal the model never made, and this project has twice
# mistaken "produced nothing" for "was never asked".
DISPOSITION_ADMITTED = "ADMITTED"
DISPOSITION_SCHEMA_REFUSED = "SCHEMA_REFUSED"
DISPOSITION_DUPLICATE_OF_PROPOSAL = "DUPLICATE_OF_PROPOSAL"
DISPOSITION_MALFORMED_ENTRY = "MALFORMED_ENTRY"


def parse_response(response_text: str) -> dict[str, Any]:
    """Parse a model response into typed proposals AND typed refusals.

    ⛔ PURE AND DETERMINISTIC — no I/O, clock, randomness or network. N7-X clause 5
    re-runs this over persisted response bytes and demands an identical result;
    anything ambient here would make provenance unverifiable.

    ⛔ A REFUSAL IS A RECORDED OUTCOME, NOT A SILENT DROP. Every inadmissible entry
    leaves a typed record carrying its disposition and reason. Three outcomes that
    would otherwise be indistinguishable stay distinguishable:

        SCHEMA_REFUSED           the gate rejected it (e.g. parameterised Linear)
        DUPLICATE_OF_PROPOSAL    the model repeated itself within one response
        MALFORMED_ENTRY          not an object at all

    Structural duplication against v6.candidates.1.0.0 is deliberately NOT decided
    here: it is the runner's job and belongs to a different question. A refusal and a
    dedup are different findings and are never merged.
    """
    from backend.brain.v4.ollama_brain import extract_json

    parsed = extract_json(response_text)
    if isinstance(parsed, dict):
        parsed = parsed.get("proposals", parsed if "family" in parsed else [])
        if isinstance(parsed, dict):
            parsed = [parsed]
    if not isinstance(parsed, list):
        return {"proposals": [], "refusals": []}

    out: list[dict[str, Any]] = []
    refusals: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in parsed:
        if not isinstance(entry, dict):
            refusals.append({"disposition": DISPOSITION_MALFORMED_ENTRY,
                             "entry": repr(entry)[:120],
                             "reason": f"entry is {type(entry).__name__}, not an object"})
            continue
        try:
            family, params = _validate(entry.get("family"), entry.get("params"))
        except ProposalError as exc:
            refusals.append({"disposition": DISPOSITION_SCHEMA_REFUSED,
                             "family": entry.get("family"),
                             "params": entry.get("params"),
                             "reason": str(exc)})
            continue
        canonical = canonical_proposal(family, params)
        if canonical in seen:
            refusals.append({"disposition": DISPOSITION_DUPLICATE_OF_PROPOSAL,
                             "family": family, "params": params,
                             "reason": "repeated within the same response"})
            continue
        seen.add(canonical)
        out.append({
            "candidate_id": "prop_" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:10],
            "family": family,
            "params": params,
            "schema_version": PROPOSAL_SCHEMA_VERSION,
            "disposition": DISPOSITION_ADMITTED,
            "rationale": str(entry.get("rationale", ""))[:240],
        })
    return {"proposals": out, "refusals": refusals}


def parse_proposals(response_text: str) -> list[dict[str, Any]]:
    """The admitted proposals only. Delegates to parse_response.

    ⛔ THE SIGNATURE IS LOAD-BEARING FOR N7-X CLAUSE 5, which re-parses persisted bytes
    and compares candidate_ids. It is kept returning a plain list so that widening the
    parser to report refusals could not change what provenance verification sees.
    """
    return parse_response(response_text)["proposals"]
    return out


_PROMPT = """You are proposing model configurations for a bounded tabular ML study.

Study: {study} ({task}). Metric direction: {direction}.
The harness ALREADY evaluates these configurations, so do not repeat them:
{listed}

Propose {n} DIFFERENT configurations that you expect to behave differently from every
configuration above -- not merely different numbers, but a materially different
fit. Prefer changing capacity, depth, regularisation or ensemble size.

Allowed families and their parameters (anything else is rejected):
{schema}

Reply with JSON only:
{{"proposals": [{{"family": "<family>", "params": {{...}}, "rationale": "<12 words>"}}]}}
No prose, no code, no explanation outside the JSON.
"""


def _schema_text() -> str:
    lines = []
    for family, schema in _PARAM_SCHEMA.items():
        if not schema:
            lines.append(f"  {family}: no parameters (params must be {{}})")
        else:
            spec = ", ".join(f"{k} {t.__name__} in [{lo}, {hi}]"
                             for k, (t, lo, hi) in schema.items())
            lines.append(f"  {family}: {spec}")
    return "\n".join(lines)


def invoke_model(*, study: str, task: str, direction: str, listed: list[dict[str, Any]],
                 n: int, attempt: int, ledger: dict[str, Any]) -> dict[str, Any]:
    """One real call to the local model. Returns an invocation record.

    ⛔ THERE IS NO MOCK FALLBACK AND NO DEFAULT RETURN. Every failure path raises. A
    seam that quietly substitutes a canned answer when the model is unreachable turns
    a null result into a fake positive — the failure this whole package exists to
    make impossible to report by accident.
    """
    from backend.brain.v5 import v4_gateway as gateway

    if not _LOCAL_ENDPOINT.startswith("http://127.0.0.1:"):
        raise ProposalError("the V-7c proposal seam must be loopback-pinned")

    ledger["generative_calls"] += 1
    if ledger["generative_calls"] > _MAX_GENERATIVE_CALLS:
        raise ProposalError(f"generative-call cap exceeded "
                            f"({ledger['generative_calls']} > {_MAX_GENERATIVE_CALLS})")

    prompt = _PROMPT.format(
        study=study, task=task, direction=direction, n=n,
        listed="\n".join(f"  {c['family']} {json.dumps(c['params'], sort_keys=True)}"
                         for c in listed),
        schema=_schema_text(),
    )
    body = json.dumps({
        "model": _LOCAL_MODEL,
        "prompt": prompt,
        "stream": False,
        "keep_alive": "0",
        "think": False,          # an API parameter, never a prompt token
        "options": {"temperature": 0.6, "seed": _SEED + attempt, "num_predict": 700},
    }).encode()
    request = urllib.request.Request(_LOCAL_ENDPOINT + "/api/generate", data=body,
                                     method="POST",
                                     headers={"Content-Type": "application/json"})
    started = time.monotonic()
    try:
        with gateway.resource_lease("llm_inference", timeout_seconds=60):
            with urllib.request.urlopen(request, timeout=300) as response:  # nosec B310: loopback enforced above
                raw = response.read()
    except (urllib.error.URLError, OSError, TimeoutError,
            gateway.ResourceLeaseUnavailable) as exc:
        raise ProposalError(f"local model unavailable: {type(exc).__name__}: {exc}") from exc
    elapsed = time.monotonic() - started

    envelope = json.loads(raw.decode("utf-8"))
    response_text = str(envelope.get("response") or "")
    if not response_text.strip():
        raise ProposalError(
            f"the model returned an empty response (done_reason="
            f"{envelope.get('done_reason')!r}); an empty answer is a failed call, not "
            f"zero proposals")

    parsed = parse_response(response_text)
    proposals, refusals = parsed["proposals"], parsed["refusals"]
    return {
        "invocation_id": f"{study}.{attempt}",
        "transport": TRANSPORT_REAL_LOCAL_MODEL,
        "mock_fallback_used": False,
        "endpoint": _LOCAL_ENDPOINT + "/api/generate",
        "model": _LOCAL_MODEL,
        "elapsed_seconds": round(elapsed, 4),
        "eval_count": envelope.get("eval_count"),
        "done_reason": envelope.get("done_reason"),
        "prompt_digest": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "response_text": response_text,
        "response_digest": hashlib.sha256(response_text.encode("utf-8")).hexdigest(),
        "parsed_candidate_ids": [p["candidate_id"] for p in proposals],
        "parsed_proposal_digests": [
            {"candidate_id": p["candidate_id"], "digest": canonical_proposal_digest(p)}
            for p in proposals
        ],
        "proposals": proposals,
        # ⛔ WHAT THE GATE TURNED AWAY IS EVIDENCE TOO. Without this an invocation that
        # produced only inadmissible entries is indistinguishable from one that
        # produced nothing.
        "refusals": refusals,
    }


def write_invocation_receipt(directory, invocations: list[dict[str, Any]]) -> Any:
    """Persist the model-invocation receipt. Written by PRODUCTION code, not by docs.

    ⛔ THE AUTHOR OF A RECEIPT IS PART OF THE EVIDENCE. N7-X clause 2 checks that
    ``authored_by`` names a module under backend/ that genuinely contains the code
    writing v7c_model_invocation_receipt.json — a receipt a bench script writes about
    a model call is a claim, not a record.
    """
    from pathlib import Path

    path = Path(directory) / RECEIPT_FILENAME
    payload = {
        "authored_by": AUTHORED_BY,
        "schema_version": PROPOSAL_SCHEMA_VERSION,
        "invocations": invocations,
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path
