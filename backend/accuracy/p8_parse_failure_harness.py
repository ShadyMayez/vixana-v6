"""P8 — raw-response measurement for agent-layer JSON parse failures.

Captures the RAW response string BEFORE any JSON parsing, which no existing
instrument in this stack does: every prior check inspected the parsed artifact
and therefore could not observe this failure at all.

Design and pre-registered branches: docs/aip/P8_JSON_PARSE_FAILURE_PRECOMMITMENT.md

UNGATED. Real model, host network, not gate-verifiable.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import requests

from backend.brain.v4.ollama_brain import OllamaBrain
from backend.llm.shared_ollama import build_json_schema_from_response_schema

# The REAL Stage 4 proposal schema (stage4_code_lab.py:74) - not a toy.
STAGE4_RESPONSE_SCHEMA = {
    "feature_name": "str",
    "code_body": "str",
    "rationale": "str",
}

STAGE4_SYSTEM = (
    "Senior ML Engineer specializing in feature engineering for tabular data. "
    "You write concise, clean, vectorized pandas code to construct high-signal features."
)

STAGE4_QUESTION = (
    "Return a JSON object with fields:\n"
    "- 'feature_name': short descriptive column name (snake_case, e.g. 'ratio_age_income')\n"
    "- 'code_body': complete body of def custom_feature(df):\n"
    "- 'rationale': brief explanation of why this feature is expected to improve CV score"
)

# Four DISTINCT contexts. A fixed prompt repeated measures determinism, not
# capability - established in P5.
CONTEXTS: list[tuple[str, str]] = [
    (
        "nba_draft",
        "Dataset columns: Player, Height_cm, Weight_kg, Sprint_40yd, Vertical_Leap, "
        "Points_Per_Game, Assists, Rebounds, School, Position, Age, Drafted. "
        "Target: Drafted (binary). 1780 training rows.",
    ),
    (
        "credit_risk",
        "Dataset columns: applicant_income, coapplicant_income, loan_amount, loan_term, "
        "credit_history, property_area, dependents, education, self_employed, default. "
        "Target: default (binary). 4200 training rows.",
    ),
    (
        "sensor_fault",
        "Dataset columns: temp_c, pressure_kpa, vibration_rms, rpm, hours_since_service, "
        "ambient_humidity, coolant_level, load_pct, fault. "
        "Target: fault (binary). 9800 training rows.",
    ),
    (
        "churn",
        "Dataset columns: tenure_months, monthly_charges, total_charges, contract_type, "
        "payment_method, num_support_tickets, avg_latency_ms, plan_tier, churned. "
        "Target: churned (binary). 3100 training rows.",
    ),
]

ARMS: list[dict[str, Any]] = [
    {"arm": "A_baseline", "think": True, "num_predict": 1024},
    {"arm": "B_big_budget", "think": True, "num_predict": 4096},
    {"arm": "C_no_think", "think": False, "num_predict": 1024},
    {"arm": "D_both", "think": False, "num_predict": 4096},
]


def _analyse(content: str, thinking: str) -> dict[str, Any]:
    """Structural analysis of the RAW string, before any parse is attempted."""
    stripped = content.strip()
    try:
        json.loads(stripped)
        parsed_ok = True
    except Exception:
        parsed_ok = False
    return {
        "raw_chars": len(content),
        "thinking_chars": len(thinking),
        "think_open_tag": "<think>" in content,
        "think_closed_tag": "</think>" in content,
        "brace_opened": "{" in content,
        "brace_closed": "}" in content,
        "json_parses": parsed_ok,
        # Rough token estimate, stated as an estimate wherever quoted.
        "est_raw_tokens": round(len(content) / 3.2, 1),
        "est_thinking_tokens": round(len(thinking) / 3.2, 1),
    }


def run(
    *,
    model: str,
    url: str,
    samples: int,
    num_ctx: int,
    out_path: Path,
    temperature: float,
) -> None:
    json_schema = build_json_schema_from_response_schema(STAGE4_RESPONSE_SCHEMA)
    brain = OllamaBrain.__new__(OllamaBrain)  # prompt builder only; no init side effects
    records: list[dict[str, Any]] = []

    for arm in ARMS:
        for ctx_name, ctx_text in CONTEXTS:
            for rep in range(samples):
                prompt = OllamaBrain._build_prompt(
                    brain,
                    STAGE4_SYSTEM,
                    f"{ctx_text}\n\n{STAGE4_QUESTION}",
                    STAGE4_RESPONSE_SCHEMA,
                )
                payload = {
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "think": arm["think"],
                    "keep_alive": "60m",
                    "format": json_schema,
                    "options": {
                        "temperature": temperature,
                        "num_predict": arm["num_predict"],
                        "num_ctx": num_ctx,
                    },
                }
                start = time.time()
                rec: dict[str, Any] = {
                    "arm": arm["arm"],
                    "think": arm["think"],
                    "num_predict": arm["num_predict"],
                    "num_ctx": num_ctx,
                    "context": ctx_name,
                    "rep": rep,
                }
                try:
                    resp = requests.post(url, json=payload, timeout=(10, 600))
                    resp.raise_for_status()
                    body = resp.json()
                    msg = body.get("message") or {}
                    content = msg.get("content") or ""
                    thinking = msg.get("thinking") or ""
                    rec.update(
                        {
                            "ok": True,
                            # THE decisive field: "length" = budget hit, "stop" = model chose to end.
                            "done_reason": body.get("done_reason"),
                            "eval_count": body.get("eval_count"),
                            "prompt_eval_count": body.get("prompt_eval_count"),
                            "elapsed_s": round(time.time() - start, 2),
                            **_analyse(content, thinking),
                        }
                    )
                except Exception as exc:  # transport failure is its OWN class, never a parse failure
                    rec.update(
                        {
                            "ok": False,
                            "transport_error": f"{type(exc).__name__}: {exc}"[:300],
                            "elapsed_s": round(time.time() - start, 2),
                        }
                    )
                records.append(rec)
                print(
                    f"{rec['arm']:14s} {ctx_name:12s} rep{rep} "
                    f"done={rec.get('done_reason')} parses={rec.get('json_parses')} "
                    f"eval={rec.get('eval_count')} think_tok={rec.get('est_thinking_tokens')} "
                    f"{rec.get('elapsed_s')}s",
                    flush=True,
                )

    out_path.write_text(
        "\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8"
    )
    print(f"\nwrote {len(records)} records -> {out_path}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen3:4b-q4_K_M")
    ap.add_argument("--url", default="http://127.0.0.1:11434/api/chat")
    ap.add_argument("--samples", type=int, default=3, help="reps per (arm, context) cell")
    ap.add_argument("--num-ctx", type=int, default=8192)
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--out", default="/tmp/p8_raw_responses.jsonl")
    a = ap.parse_args()
    run(
        model=a.model,
        url=a.url,
        samples=a.samples,
        num_ctx=a.num_ctx,
        out_path=Path(a.out),
        temperature=a.temperature,
    )


if __name__ == "__main__":
    main()
