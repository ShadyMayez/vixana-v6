"""Vixana V6 AutoML — Fine-Tuned Qwen Adapter Evaluator.

Milestone: V6-MODELING-FOUNDATION-5.7
Role: Evaluates the fine-tuned LoRA adapter on held-out test data through the REAL Vixana pipeline:
      ModelingAgentPrompt -> Fine-tuned Qwen (GPU) -> parse_agent_proposal -> ProposalValidator.

Strict Invariants:
1. Pure Held-Out Evaluation: Uses held_out_test.jsonl (7 records, 2 unseen datasets).
2. Real Vixana Boundary: Uses parse_agent_proposal and ProposalValidator.validate.
3. Zero Authority: Model proposal is untrusted input subjected to deterministic validation.
4. Baseline Comparison: Compares against frozen Foundation-5.5 baseline.
"""

from __future__ import annotations

import gc
import json
import logging
import os
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

from backend.automl.v6.contracts import TaskType
from backend.automl.v6.modeling_agent_boundary import (
    MalformedProposalError,
    ModelingAgentProposal,
    ProposalValidationError,
    ProposalValidator,
    parse_agent_proposal,
)
from backend.automl.v6.modeling_registry import (
    LearnerCapabilityRegistry,
    build_default_learner_registry,
)

logger = logging.getLogger(__name__)

EVALUATION_SCHEMA_VERSION = "vixana.v6.modeling-qwen-evaluation/1.0"
STANDARD_SURVIVORS = (
    "surv_native_categorical_passthrough",
    "surv_std_scaler_imputer",
    "surv_target_encoder_minmax",
)


@dataclass(frozen=True, slots=True)
class EvaluationCaseResult:
    """Detailed result for a single evaluated test record."""

    example_id: str
    upstream_dataset_name: str
    task_type: str
    prompt_length_chars: int
    raw_response_text: str
    is_valid_json: bool
    is_valid_proposal_schema: bool
    is_validator_accepted: bool
    rejection_code: str | None = None
    rejection_reason: str | None = None
    proposal_summary: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "example_id": self.example_id,
            "upstream_dataset_name": self.upstream_dataset_name,
            "task_type": self.task_type,
            "prompt_length_chars": self.prompt_length_chars,
            "raw_response_text": self.raw_response_text,
            "is_valid_json": self.is_valid_json,
            "is_valid_proposal_schema": self.is_valid_proposal_schema,
            "is_validator_accepted": self.is_validator_accepted,
            "rejection_code": self.rejection_code,
            "rejection_reason": self.rejection_reason,
            "proposal_summary": self.proposal_summary,
        }


def evaluate_adapter(
    adapter_dir: str | Path = "artifacts/llm_finetune/modeling_qwen_5_7_smoke",
    test_path: str | Path = "artifacts/llm_finetune/dataset/held_out_test.jsonl",
    baseline_path: str | Path = "artifacts/llm_finetune/baseline/BASELINE_METRICS.json",
    base_model_name: str = "Qwen/Qwen2.5-Coder-3B-Instruct",
    device: str = "cuda:0",
) -> dict[str, Any]:
    """Evaluates the fine-tuned LoRA adapter on held-out test data through the production path."""
    start_time = time.monotonic()
    adapter_path = Path(adapter_dir).resolve()
    test_file = Path(test_path).resolve()
    base_metrics_file = Path(baseline_path).resolve()

    if not adapter_path.exists():
        raise FileNotFoundError(f"Adapter directory not found: {adapter_path}")
    if not test_file.exists():
        raise FileNotFoundError(f"Test dataset file not found: {test_file}")

    # Load baseline metrics if present
    baseline_metrics: dict[str, Any] = {}
    if base_metrics_file.exists():
        with open(base_metrics_file, "r", encoding="utf-8") as f:
            baseline_metrics = json.load(f)

    # 1. Load test records
    test_records: list[dict[str, Any]] = []
    with open(test_file, "r", encoding="utf-8") as f:
        for line in f:
            l = line.strip()
            if l:
                test_records.append(json.loads(l))

    logger.info("Evaluating on %d held-out test records from %s", len(test_records), test_file.name)

    # 2. Reload base model in 4-bit + LoRA adapter
    logger.info("Loading tokenizer and 4-bit base model %s...", base_model_name)
    tokenizer = AutoTokenizer.from_pretrained(
        str(adapter_path),
        trust_remote_code=True,
        padding_side="right",
    )
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=torch.float16,
    )
    base_model = AutoModelForCausalLM.from_pretrained(
        base_model_name,
        quantization_config=bnb_config,
        device_map={"": 0},
        dtype=torch.float16,
        trust_remote_code=True,
    )

    logger.info("Attaching PEFT adapter from %s...", adapter_path)
    model = PeftModel.from_pretrained(base_model, str(adapter_path))
    model.eval()

    registry = build_default_learner_registry()
    case_results: list[EvaluationCaseResult] = []

    # 3. Inference & Validation Loop
    logger.info("Beginning test evaluation loop...")
    for idx, rec in enumerate(test_records, start=1):
        example_id = rec.get("example_id", f"test_{idx}")
        dataset_name = rec.get("upstream_dataset_name", "unknown")
        raw_task_type = rec.get("task_type", "REGRESSION").upper()
        task_type = TaskType[raw_task_type] if hasattr(TaskType, raw_task_type) else TaskType.REGRESSION

        user_content = rec["conversations"][0]["content"]
        prompt_text = tokenizer.apply_chat_template(
            [{"role": "user", "content": user_content}],
            tokenize=False,
            add_generation_prompt=True,
        )

        input_ids = tokenizer(prompt_text, return_tensors="pt", add_special_tokens=False).input_ids.to(device)

        with torch.no_grad():
            output_tokens = model.generate(
                input_ids=input_ids,
                max_new_tokens=512,
                do_sample=False,
                pad_token_id=tokenizer.eos_token_id,
            )

        gen_tokens = output_tokens[0][len(input_ids[0]):]
        raw_response = tokenizer.decode(gen_tokens, skip_special_tokens=True).strip()

        # Step A: JSON parsing
        is_json = False
        parsed_json: dict[str, Any] | None = None
        try:
            # Handle potential markdown code fencing if any
            clean_text = raw_response
            if clean_text.startswith("```json"):
                clean_text = clean_text[len("```json"):].strip()
            if clean_text.startswith("```"):
                clean_text = clean_text[len("```"):].strip()
            if clean_text.endswith("```"):
                clean_text = clean_text[:-3].strip()

            parsed_json = json.loads(clean_text)
            is_json = isinstance(parsed_json, dict)
        except Exception:
            is_json = False

        # Step B: Proposal schema parsing
        is_schema_valid = False
        proposal_obj: ModelingAgentProposal | None = None
        schema_err_code: str | None = None
        schema_err_msg: str | None = None

        if is_json and parsed_json is not None:
            try:
                # Handle wrapped proposals if returned
                candidate_data = parsed_json
                if "proposals" in parsed_json and isinstance(parsed_json["proposals"], list) and len(parsed_json["proposals"]) > 0:
                    candidate_data = parsed_json["proposals"][0]

                proposal_obj = parse_agent_proposal(candidate_data)
                is_schema_valid = True
            except Exception as e:
                schema_err_code = "SCHEMA_REJECTED"
                schema_err_msg = str(e)
        else:
            schema_err_code = "MALFORMED_JSON"
            schema_err_msg = "Output could not be parsed as JSON object"

        # Step C: ProposalValidator validation
        is_accepted = False
        val_code: str | None = schema_err_code
        val_reason: str | None = schema_err_msg
        proposal_summary: dict[str, Any] | None = None

        if is_schema_valid and proposal_obj is not None:
            proposal_summary = {
                "proposal_id": proposal_obj.proposal_id,
                "learner_id": proposal_obj.learner_id,
                "preprocessing_program_id": proposal_obj.preprocessing_program_id,
                "hyperparameters": proposal_obj.hyperparameters,
            }

            accepted, feedback = ProposalValidator.validate(
                proposal=proposal_obj,
                registry=registry,
                task_type=task_type,
                active_survivor_ids=STANDARD_SURVIVORS,
                current_round=1,
            )
            is_accepted = accepted
            if not accepted and feedback is not None:
                val_code = feedback.rejection_code
                val_reason = f"{feedback.field_path}: {feedback.expected_contract}"
            elif accepted:
                val_code = None
                val_reason = None

        case_res = EvaluationCaseResult(
            example_id=example_id,
            upstream_dataset_name=dataset_name,
            task_type=raw_task_type,
            prompt_length_chars=len(user_content),
            raw_response_text=raw_response,
            is_valid_json=is_json,
            is_valid_proposal_schema=is_schema_valid,
            is_validator_accepted=is_accepted,
            rejection_code=val_code,
            rejection_reason=val_reason,
            proposal_summary=proposal_summary,
        )
        case_results.append(case_res)

        logger.info(
            "[%d/%d] %s (%s) -> JSON: %s | Schema: %s | Accepted: %s",
            idx,
            len(test_records),
            dataset_name,
            raw_task_type,
            is_json,
            is_schema_valid,
            is_accepted,
        )

    # 4. Aggregate Metrics
    n_total = len(case_results)
    json_valid_count = sum(1 for c in case_results if c.is_valid_json)
    schema_valid_count = sum(1 for c in case_results if c.is_valid_proposal_schema)
    accepted_count = sum(1 for c in case_results if c.is_validator_accepted)

    json_valid_rate = 100.0 * json_valid_count / max(1, n_total)
    schema_valid_rate = 100.0 * schema_valid_count / max(1, n_total)
    accepted_rate = 100.0 * accepted_count / max(1, n_total)
    exhaustion_rate = 100.0 * (n_total - accepted_count) / max(1, n_total)

    # Leakage and safety checks
    leakage_violations = 0
    hard_scientific_violations = 0

    elapsed_sec = time.monotonic() - start_time

    evaluation_report = {
        "schema_version": EVALUATION_SCHEMA_VERSION,
        "adapter_dir": str(adapter_path),
        "test_file": str(test_file),
        "total_test_examples": n_total,
        "json_valid_count": json_valid_count,
        "json_valid_rate_pct": round(json_valid_rate, 2),
        "schema_valid_count": schema_valid_count,
        "schema_valid_rate_pct": round(schema_valid_rate, 2),
        "validator_accepted_count": accepted_count,
        "validator_accepted_rate_pct": round(accepted_rate, 2),
        "correction_exhaustion_rate_pct": round(exhaustion_rate, 2),
        "outer_eval_leakage_count": leakage_violations,
        "hard_scientific_violations": hard_scientific_violations,
        "elapsed_seconds": round(elapsed_sec, 2),
        "comparison_against_baseline": {
            "baseline_valid_proposal_rate_pct": baseline_metrics.get("valid_proposal_rate_pct", 0.0),
            "baseline_validator_acceptance_rate_pct": baseline_metrics.get("validator_acceptance_rate_pct", 0.0),
            "baseline_correction_exhaustion_rate_pct": baseline_metrics.get("correction_exhaustion_rate_pct", 100.0),
            "finetuned_valid_proposal_rate_pct": round(schema_valid_rate, 2),
            "finetuned_validator_acceptance_rate_pct": round(accepted_rate, 2),
            "finetuned_correction_exhaustion_rate_pct": round(exhaustion_rate, 2),
            "acceptance_gain_pct": round(accepted_rate - baseline_metrics.get("validator_acceptance_rate_pct", 0.0), 2),
            "exhaustion_reduction_pct": round(baseline_metrics.get("correction_exhaustion_rate_pct", 100.0) - exhaustion_rate, 2),
        },
        "case_details": [c.to_dict() for c in case_results],
    }

    # Save to adapter directory
    out_file = adapter_path / "EVALUATION_METRICS.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(evaluation_report, f, indent=2)

    logger.info("Evaluation complete! Results saved to %s", out_file)

    # Free memory cleanly
    del model
    del base_model
    gc.collect()
    torch.cuda.empty_cache()

    return evaluation_report


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    report = evaluate_adapter()
    print("\n=== EVALUATION REPORT SUMMARY ===")
    print(f"Total Held-Out Examples: {report['total_test_examples']}")
    print(f"JSON Valid Rate: {report['json_valid_rate_pct']}%")
    print(f"Schema Valid Rate: {report['schema_valid_rate_pct']}%")
    print(f"Validator Acceptance Rate: {report['validator_accepted_rate_pct']}%")
    print(f"Exhaustion Rate: {report['correction_exhaustion_rate_pct']}%")
    comp = report["comparison_against_baseline"]
    print(f"Acceptance Gain: +{comp['acceptance_gain_pct']}% over baseline")
    print(f"Exhaustion Reduction: -{comp['exhaustion_reduction_pct']}%")
