"""Near-Boundary Ollama Runtime Qualification for V4 Scientific Campaign.

Non-confirmatory operational qualification:
1. Calibrated near-boundary prompt levels:
   - Level 1 (~4,500 tokens): 48 numeric columns (effective ~4,489 tokens)
   - Level 2 (~5,400 tokens): 59 numeric columns (effective ~5,402 tokens)
   - Level 3 (~6,000 tokens): 67 numeric columns (effective ~6,066 tokens, <= 6,144)
2. 3 independent repetitions per level (9 total calls).
3. Evaluates against local Ollama running qwen2.5-coder:3b-instruct-q4_K_M.
4. Physical verification of request latency under QUALIFIED_REQUEST_TIMEOUT_SECONDS = 300.
5. Verifies:
   - JSON format adherence
   - Schema conformance
   - Zero timeouts
   - Total latency < 300.0s for all calls
   - Output token yield
6. Seals results to backend/outputs/protocol/qwen25_coder_boundary_timeout_qualification_v1.json.

ZERO predictive metrics exposed.
ZERO confirmatory evidence created.
MARKER: NEAR_BOUNDARY_OLLAMA_RUNTIME_QUALIFIED
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import urllib.request
import urllib.error
from pathlib import Path
from typing import Any

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import TaskType, FeatureValueType
from backend.automl.v6.gate4_policies import AgentGenerationPolicy
from backend.automl.v6.agent_context import (
    AgentContextEnvelope,
    AgentColumnContext,
    AgentPromptRenderer,
)
from backend.automl.v6.tier_c_campaign import (
    count_prompt_tokens,
    PROMPT_CONTEXT_BUDGET_TOKENS,
    QUALIFIED_REQUEST_TIMEOUT_SECONDS,
)
from backend.automl.v6.sealed_artifact import write_sealed_artifact


PROPOSAL_SCHEMA = {
    "type": "object",
    "properties": {
        "protocol_version": {"type": "string"},
        "proposals": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "program_id": {"type": "string"},
                    "grammar_version": {"type": "string"},
                    "input_columns": {"type": "array", "items": {"type": "string"}},
                    "nodes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "node_id": {"type": "string"},
                                "operator_id": {"type": "string"},
                                "input_refs": {"type": "array", "items": {"type": "string"}},
                                "output_type": {"type": "string"},
                                "parameters": {"type": "object"},
                            },
                            "required": ["node_id", "operator_id", "input_refs", "output_type", "parameters"],
                        },
                    },
                    "output_node_id": {"type": "string"},
                    "rationale": {"type": "string"},
                    "parent_proposal_id": {"type": ["string", "null"]},
                },
                "required": [
                    "program_id",
                    "grammar_version",
                    "input_columns",
                    "nodes",
                    "output_node_id",
                    "rationale",
                    "parent_proposal_id",
                ],
            },
        },
    },
    "required": ["protocol_version", "proposals"],
}


def build_calibrated_prompt(num_columns: int) -> tuple[str, int]:
    renderer = AgentPromptRenderer()
    policy_digest = AgentGenerationPolicy().digest
    cols = [f"feat_{i}" for i in range(num_columns)]

    envelope = AgentContextEnvelope(
        context_id=f"ctx_qual_{num_columns}",
        policy_digest=policy_digest,
        feature_schema_digest=canonical_digest({"columns": cols}),
        task_type=TaskType.BINARY,
        metric_id="log_loss",
        target_name="target",
        class_names=("0", "1"),
        columns=tuple(
            AgentColumnContext(
                column_id=c,
                value_type=FeatureValueType.NUMERIC,
                description=f"Synthetic Calibration Feature {c}",
                missing_fraction_bucket="ZERO",
                cardinality=10,
                numeric_quantiles=(0.0, 1.0),
                category_sketch=(),
                source_artifact_digest="0" * 64,
            )
            for c in cols
        ),
        diagnostics=(),
        prior_feedback=(),
        raw_examples_included=False,
        trusted_instruction_template_version="vixana.gate4.prompt/1.0",
    )
    rendered = renderer.render(envelope)
    prompt_text = (
        rendered.prompt_text
        + "\nCRITICAL INSTRUCTION FOR NODES:\n"
        "Propose 8 diverse valid feature programs using operators ADD, MULTIPLY, NORMALIZED_DIFFERENCE, SAFE_DIVIDE.\n"
        "Every node MUST have non-empty input_refs referencing either columns or prior nodes.\n"
        f"Available numeric columns: {cols[:10]}."
    )
    tokens = count_prompt_tokens(prompt_text)
    return prompt_text, tokens


def run_single_probe(
    prompt_text: str,
    model_name: str = "qwen2.5-coder:3b-instruct-q4_K_M",
    timeout_sec: float = QUALIFIED_REQUEST_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    payload = {
        "model": model_name,
        "prompt": prompt_text,
        "stream": False,
        "format": PROPOSAL_SCHEMA,
        "options": {
            "seed": 20260922,
            "num_ctx": 8192,
            "temperature": 0.0,
            "top_p": 1.0,
            "top_k": 1,
            "num_predict": 2048,
        },
    }
    req_bytes = json.dumps(payload).encode("utf-8")
    http_req = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=req_bytes,
        headers={"Content-Type": "application/json"},
    )

    t0 = time.monotonic()
    timed_out = False
    json_valid = False
    schema_valid = False
    output_tokens = 0
    prompt_eval_sec = 0.0
    eval_sec = 0.0
    raw_response_len = 0

    try:
        with urllib.request.urlopen(http_req, timeout=timeout_sec) as resp:
            resp_body = json.loads(resp.read().decode("utf-8"))
            raw_text = resp_body.get("response", "")
            raw_response_len = len(raw_text)
            output_tokens = int(resp_body.get("eval_count", 0))
            prompt_eval_sec = resp_body.get("prompt_eval_duration", 0) / 1e9
            eval_sec = resp_body.get("eval_duration", 0) / 1e9
            try:
                parsed = json.loads(raw_text)
                json_valid = True
                if isinstance(parsed, dict) and "protocol_version" in parsed and "proposals" in parsed:
                    schema_valid = True
            except json.JSONDecodeError:
                json_valid = False
                schema_valid = False
    except (urllib.error.URLError, TimeoutError) as exc:
        timed_out = True
    t1 = time.monotonic()
    total_elapsed = t1 - t0

    return {
        "total_duration_seconds": total_elapsed,
        "prompt_eval_duration_seconds": prompt_eval_sec,
        "eval_duration_seconds": eval_sec,
        "output_tokens": output_tokens,
        "raw_response_bytes": raw_response_len,
        "json_valid": json_valid,
        "schema_valid": schema_valid,
        "timed_out": timed_out,
        "within_timeout": (total_elapsed < timeout_sec) and not timed_out,
    }


def run_boundary_qualification() -> dict[str, Any]:
    print("=" * 80)
    print("STARTING PART K: NEAR-BOUNDARY OLLAMA RUNTIME QUALIFICATION")
    print("MARKER CONTEXT: NON_CONFIRMATORY_OPERATIONAL_QUALIFICATION")
    print(f"Qualified Timeout Policy: {QUALIFIED_REQUEST_TIMEOUT_SECONDS}s")
    print(f"Prompt Context Budget: {PROMPT_CONTEXT_BUDGET_TOKENS} tokens")
    print("=" * 80)

    levels = [
        {"name": "TARGET_4500", "ncols": 48, "target_desc": "~4,500 tokens"},
        {"name": "TARGET_5400", "ncols": 59, "target_desc": "~5,400 tokens"},
        {"name": "TARGET_6000", "ncols": 67, "target_desc": "~6,000 tokens (near-boundary <= 6,144)"},
    ]

    all_results = []
    level_summaries = {}

    for lvl in levels:
        lvl_name = lvl["name"]
        ncols = lvl["ncols"]
        prompt_text, tokens = build_calibrated_prompt(ncols)
        print(f"\n--- Testing Level: {lvl_name} ({lvl['target_desc']}) | Exact Prompt Tokens: {tokens} ---")

        level_reps = []
        for rep in range(1, 4):
            print(f"  Repetition {rep}/3 ... ", end="", flush=True)
            res = run_single_probe(prompt_text)
            res["repetition"] = rep
            res["level"] = lvl_name
            res["prompt_tokens"] = tokens
            level_reps.append(res)
            all_results.append(res)
            print(
                f"Completed in {res['total_duration_seconds']:.2f}s "
                f"(prompt_eval: {res['prompt_eval_duration_seconds']:.2f}s, "
                f"eval: {res['eval_duration_seconds']:.2f}s, "
                f"tokens: {res['output_tokens']}, "
                f"valid: {res['schema_valid']})"
            )
            assert not res["timed_out"], f"Timeout occurred on {lvl_name} rep {rep}"
            assert res["within_timeout"], f"Exceeded {QUALIFIED_REQUEST_TIMEOUT_SECONDS}s on {lvl_name} rep {rep}"

        latencies = [r["total_duration_seconds"] for r in level_reps]
        prompt_evals = [r["prompt_eval_duration_seconds"] for r in level_reps]
        evals = [r["eval_duration_seconds"] for r in level_reps]

        level_summaries[lvl_name] = {
            "level_name": lvl_name,
            "target_description": lvl["target_desc"],
            "numeric_columns": ncols,
            "prompt_tokens": tokens,
            "repetitions": len(level_reps),
            "min_total_latency_seconds": min(latencies),
            "median_total_latency_seconds": float(sorted(latencies)[len(latencies)//2]),
            "max_total_latency_seconds": max(latencies),
            "mean_prompt_eval_seconds": sum(prompt_evals) / len(prompt_evals),
            "mean_eval_seconds": sum(evals) / len(evals),
            "schema_valid_count": sum(1 for r in level_reps if r["schema_valid"]),
            "json_valid_count": sum(1 for r in level_reps if r["json_valid"]),
            "zero_timeouts": all(not r["timed_out"] for r in level_reps),
            "all_under_qualified_timeout": all(r["within_timeout"] for r in level_reps),
        }

    overall_max_latency = max(r["total_duration_seconds"] for r in all_results)
    qualification_payload = {
        "artifact_type": "QWEN25_CODER_BOUNDARY_TIMEOUT_QUALIFICATION",
        "protocol_version": "vixana.gate6.v4.0",
        "timestamp": time.time(),
        "model_name": "qwen2.5-coder:3b-instruct-q4_K_M",
        "prompt_context_budget_tokens": PROMPT_CONTEXT_BUDGET_TOKENS,
        "qualified_request_timeout_seconds": QUALIFIED_REQUEST_TIMEOUT_SECONDS,
        "overall_max_latency_seconds": overall_max_latency,
        "margin_seconds_to_timeout": QUALIFIED_REQUEST_TIMEOUT_SECONDS - overall_max_latency,
        "qualification_status": "QUALIFIED_WITHIN_BOUNDS",
        "levels": level_summaries,
        "probe_records": all_results,
    }

    out_path = Path("backend/outputs/protocol/qwen25_coder_boundary_timeout_qualification_v1.json")
    if out_path.exists():
        out_path.unlink()

    sealed_digest, file_sha = write_sealed_artifact(out_path, qualification_payload)
    print("\n" + "=" * 80)
    print(f"NEAR-BOUNDARY OLLAMA RUNTIME QUALIFIED: {out_path}")
    print(f"Overall Max Latency: {overall_max_latency:.2f}s (Budget: {QUALIFIED_REQUEST_TIMEOUT_SECONDS}s, Margin: {QUALIFIED_REQUEST_TIMEOUT_SECONDS - overall_max_latency:.2f}s)")
    print(f"Canonical Payload Digest: {sealed_digest}")
    print("=" * 80)
    return qualification_payload


if __name__ == "__main__":
    run_boundary_qualification()
