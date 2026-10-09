"""Vixana V6 AutoML — Modeling Qwen GPU QLoRA Smoke Trainer.

Milestone: V6-MODELING-FOUNDATION-5.7
Role: Conservative 4-bit QLoRA smoke training on NVIDIA GeForce GTX 1650 (4 GB VRAM).
Strict Invariants:
1. Model Identity Locked: Qwen/Qwen2.5-Coder-3B-Instruct.
2. 100% GPU Execution: Zero CPU model offload or fallback.
3. Strict Dataset Custody: held_out_test.jsonl MUST NEVER be loaded or seen during training.
4. Loss Masking: Causal LM loss computed ONLY on assistant proposal tokens (prompt masked with -100).
5. Standalone Adapter: Merged/GGUF conversion is strictly out of scope; saves PEFT adapter only.
"""

from __future__ import annotations

import gc
import json
import logging
import math
import os
os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(line_buffering=True)
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import torch
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

logger = logging.getLogger(__name__)

# Protocol version
QLORA_SMOKE_SCHEMA_VERSION = "vixana.v6.modeling-qwen-qlora-smoke/1.0"
EXPECTED_BASE_MODEL = "Qwen/Qwen2.5-Coder-3B-Instruct"


class CustodyViolationError(RuntimeError):
    """Raised when training attempts to touch or load held-out test data."""


class HardwareConstraintViolationError(RuntimeError):
    """Raised when hardware requirements or GPU allocations are violated."""


@dataclass(frozen=True, slots=True)
class QLoRASmokeConfig:
    """Immutable configuration for Foundation-5.7 QLoRA Smoke Training."""

    base_model_name: str = EXPECTED_BASE_MODEL
    train_path: str = "artifacts/llm_finetune/dataset/train.jsonl"
    val_path: str = "artifacts/llm_finetune/dataset/validation.jsonl"
    held_out_test_path: str = "artifacts/llm_finetune/dataset/held_out_test.jsonl"
    output_dir: str = "artifacts/llm_finetune/modeling_qwen_5_7_smoke"

    # LoRA parameters
    lora_r: int = 8
    lora_alpha: int = 16
    lora_dropout: float = 0.05
    target_modules: tuple[str, ...] = (
        "q_proj",
        "k_proj",
        "v_proj",
        "o_proj",
        "gate_proj",
        "up_proj",
        "down_proj",
    )
    bias: str = "none"
    task_type: str = "CAUSAL_LM"

    # Optimization parameters (calibrated for GTX 1650 4 GB)
    batch_size: int = 1
    gradient_accumulation_steps: int = 1
    max_steps: int = 25  # Smoke training duration: 25 optimizer steps (~10 minutes)
    learning_rate: float = 2e-4
    weight_decay: float = 0.01
    warmup_steps: int = 5
    max_seq_length: int = 2048
    max_grad_norm: float = 1.0

    # Quantization
    load_in_4bit: bool = True
    bnb_4bit_quant_type: str = "nf4"
    bnb_4bit_use_double_quant: bool = True
    compute_dtype: str = "float16"

    # Schema version
    schema_version: str = QLORA_SMOKE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.base_model_name != EXPECTED_BASE_MODEL:
            raise ValueError(
                f"MODEL_LOCK_VIOLATION: base_model_name must be {EXPECTED_BASE_MODEL!r}, got {self.base_model_name!r}"
            )
        if self.max_seq_length < 512:
            raise ValueError("max_seq_length must be at least 512")
        if self.max_steps < 1 or self.max_steps > 100:
            raise ValueError(f"Smoke training steps should be between 1 and 100, got {self.max_steps}")


def verify_gpu_preflight() -> dict[str, Any]:
    """Strict preflight gate asserting CUDA availability, device name, and free VRAM."""
    if not torch.cuda.is_available():
        raise HardwareConstraintViolationError("GPU_PREFLIGHT_FAILED: CUDA is not available.")

    device_count = torch.cuda.device_count()
    if device_count < 1:
        raise HardwareConstraintViolationError("GPU_PREFLIGHT_FAILED: No CUDA devices found.")

    device_name = torch.cuda.get_device_name(0)
    total_mem = torch.cuda.get_device_properties(0).total_memory
    allocated_mem = torch.cuda.memory_allocated(0)
    free_mem = total_mem - allocated_mem

    total_mb = total_mem / (1024 * 1024)
    free_mb = free_mem / (1024 * 1024)

    logger.info(
        "GPU Preflight: Device 0 = %s, Total VRAM = %.1f MB, Free VRAM = %.1f MB",
        device_name,
        total_mb,
        free_mb,
    )

    # We require at least 2800 MB free for loading 4-bit 3B model + activations
    if free_mb < 2800.0:
        raise HardwareConstraintViolationError(
            f"GPU_PREFLIGHT_FAILED: Insufficient free VRAM ({free_mb:.1f} MB < 2800.0 MB). "
            "Ensure Ollama or other GPU tasks are stopped."
        )

    return {
        "device_name": device_name,
        "total_mb": round(total_mb, 2),
        "free_mb": round(free_mb, 2),
        "cuda_version": torch.version.cuda,
    }


def load_dataset_records(path: str | Path, custody_test_path: str | Path) -> list[dict[str, Any]]:
    """Loads JSONL records while enforcing strict custody against test data."""
    req_path = Path(path).resolve()
    forbidden_path = Path(custody_test_path).resolve()

    if req_path == forbidden_path:
        raise CustodyViolationError(
            f"STRICT_CUSTODY_VIOLATION: Attempted to load held_out_test file {req_path} for training/validation."
        )

    if not req_path.is_file():
        raise FileNotFoundError(f"Dataset file not found: {req_path}")

    records: list[dict[str, Any]] = []
    with open(req_path, "r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            line_str = line.strip()
            if not line_str:
                continue
            record = json.loads(line_str)
            records.append(record)

    logger.info("Loaded %d records from %s", len(records), req_path.name)
    return records


def format_example_tokens(
    tokenizer: Any,
    conversation: list[dict[str, str]],
    max_seq_length: int = 2048,
) -> dict[str, list[int]]:
    """Formats conversation into token IDs and labels with prompt masking.

    Labels for prompt tokens are set to -100 so cross-entropy loss is computed
    strictly on the assistant's proposal response.
    """
    if len(conversation) < 2:
        raise ValueError(f"Conversation must have at least 2 turns (user, assistant), got {len(conversation)}")

    user_turn = [conversation[0]]
    full_conversation = conversation[:2]

    # Full text with assistant answer
    full_text = tokenizer.apply_chat_template(full_conversation, tokenize=False)
    # Prompt text without assistant answer, but with generation prompt prefix (<|im_start|>assistant\n)
    prompt_text = tokenizer.apply_chat_template(user_turn, tokenize=False, add_generation_prompt=True)

    full_ids = tokenizer(full_text, add_special_tokens=False, truncation=True, max_length=max_seq_length).input_ids
    prompt_ids = tokenizer(prompt_text, add_special_tokens=False, truncation=True, max_length=max_seq_length).input_ids

    prompt_len = len(prompt_ids)
    if prompt_len >= len(full_ids):
        # Truncation cut off assistant tokens entirely
        raise ValueError(
            f"Sequence length {len(full_ids)} is not greater than prompt length {prompt_len}. Assistant response truncated."
        )

    # Mask prompt tokens with -100
    labels = [-100] * prompt_len + list(full_ids[prompt_len:])

    return {
        "input_ids": full_ids,
        "attention_mask": [1] * len(full_ids),
        "labels": labels,
        "prompt_len": prompt_len,
    }


class QwenQLoRASmokeTrainer:
    """Manages the lifecycle of QLoRA smoke training on NVIDIA GeForce GTX 1650."""

    def __init__(self, config: QLoRASmokeConfig | None = None) -> None:
        self._config = config or QLoRASmokeConfig()
        self._preflight_info: dict[str, Any] = {}
        self._training_metrics: dict[str, Any] = {}

    @property
    def config(self) -> QLoRASmokeConfig:
        return self._config

    @property
    def training_metrics(self) -> dict[str, Any]:
        return dict(self._training_metrics)

    def run(self) -> dict[str, Any]:
        """Executes the complete QLoRA smoke training run."""
        start_time = time.monotonic()
        logger.info("=== Starting Vixana V6 Modeling Qwen QLoRA Smoke Training ===")

        # 1. Preflight
        self._preflight_info = verify_gpu_preflight()

        # 2. Strict Custody Dataset Loading
        train_records = load_dataset_records(self._config.train_path, self._config.held_out_test_path)
        val_records = load_dataset_records(self._config.val_path, self._config.held_out_test_path)

        if not train_records:
            raise ValueError("Train dataset is empty")
        if not val_records:
            raise ValueError("Validation dataset is empty")

        # 3. Tokenizer
        tokenizer = AutoTokenizer.from_pretrained(
            self._config.base_model_name,
            trust_remote_code=True,
            padding_side="right",
        )
        if tokenizer.pad_token is None:
            tokenizer.pad_token = tokenizer.eos_token

        # 4. Tokenize and mask datasets
        train_tensors = [
            format_example_tokens(tokenizer, rec["conversations"], self._config.max_seq_length)
            for rec in train_records
        ]
        val_tensors = [
            format_example_tokens(tokenizer, rec["conversations"], self._config.max_seq_length)
            for rec in val_records
        ]

        logger.info(
            "Prepared %d train sequences and %d validation sequences.",
            len(train_tensors),
            len(val_tensors),
        )

        # 5. Base Model in 4-bit NF4
        compute_dtype = torch.float16 if self._config.compute_dtype == "float16" else torch.float32
        bnb_config = BitsAndBytesConfig(
            load_in_4bit=self._config.load_in_4bit,
            bnb_4bit_quant_type=self._config.bnb_4bit_quant_type,
            bnb_4bit_use_double_quant=self._config.bnb_4bit_use_double_quant,
            bnb_4bit_compute_dtype=compute_dtype,
        )

        logger.info("Loading base model %s in 4-bit on GPU:0...", self._config.base_model_name)
        model = AutoModelForCausalLM.from_pretrained(
            self._config.base_model_name,
            quantization_config=bnb_config,
            device_map={"": 0},
            dtype=compute_dtype,
            trust_remote_code=True,
        )

        # 6. Verify 100% on GPU (No CPU offload)
        for name, param in model.named_parameters():
            if param.device.type != "cuda":
                raise HardwareConstraintViolationError(
                    f"ZERO_CPU_OFFLOAD_VIOLATION: Parameter {name} is on device {param.device}, expected cuda:0"
                )

        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
        # Revert non-trainable weights upcasted to fp32 back to fp16 to conserve ~600 MB VRAM
        for param in model.parameters():
            if param.dtype == torch.float32 and not param.requires_grad:
                param.data = param.data.to(torch.float16)

        # 7. Configure LoRA
        lora_config = LoraConfig(
            r=self._config.lora_r,
            lora_alpha=self._config.lora_alpha,
            target_modules=list(self._config.target_modules),
            lora_dropout=self._config.lora_dropout,
            bias=self._config.bias,
            task_type=self._config.task_type,
        )
        model = get_peft_model(model, lora_config)
        model.train()

        # Log trainable parameters
        trainable_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
        all_params = sum(p.numel() for p in model.parameters())
        trainable_pct = 100.0 * trainable_params / all_params
        logger.info(
            "LoRA configured: trainable params = %d, total params = %d (%.4f%% trainable)",
            trainable_params,
            all_params,
            trainable_pct,
        )

        # 8. Optimizer: PagedAdamW8bit
        import bitsandbytes as bnb
        trainable_param_list = [p for p in model.parameters() if p.requires_grad]
        optimizer = bnb.optim.PagedAdamW8bit(
            trainable_param_list,
            lr=self._config.learning_rate,
            weight_decay=self._config.weight_decay,
        )

        # 9. Learning rate schedule (linear warmup + cosine decay)
        total_steps = self._config.max_steps
        warmup_steps = self._config.warmup_steps

        def get_lr_factor(current_step: int) -> float:
            if current_step < warmup_steps:
                return float(current_step + 1) / float(max(1, warmup_steps))
            progress = float(current_step - warmup_steps) / float(max(1, total_steps - warmup_steps))
            return max(0.1, 0.5 * (1.0 + math.cos(math.pi * progress)))

        # 10. Training Loop
        model.train()
        step_losses: list[dict[str, Any]] = []
        optimizer_step = 0
        train_idx = 0
        n_train = len(train_tensors)
        running_loss = 0.0
        micro_steps = 0

        logger.info(
            "Starting smoke training loop: max_steps=%d, grad_accum=%d, batch_size=%d",
            self._config.max_steps,
            self._config.gradient_accumulation_steps,
            self._config.batch_size,
        )

        optimizer.zero_grad()
        initial_peak_vram_mb = torch.cuda.max_memory_allocated(0) / (1024 * 1024)

        while optimizer_step < self._config.max_steps:
            # Get next sample (cyclically across training set)
            sample = train_tensors[train_idx % n_train]
            train_idx += 1

            input_ids = torch.tensor([sample["input_ids"]], device="cuda:0")
            attention_mask = torch.tensor([sample["attention_mask"]], device="cuda:0")
            prompt_len = sample["prompt_len"]

            # Memory-efficient forward pass: project only active assistant tokens
            out = model.base_model.model.model(input_ids=input_ids, attention_mask=attention_mask)
            active_hidden = out.last_hidden_state[:, prompt_len - 1 : -1, :]
            lm_head = model.get_output_embeddings()
            active_logits = lm_head(active_hidden)
            target_labels = input_ids[:, prompt_len:]

            raw_loss = torch.nn.functional.cross_entropy(
                active_logits.view(-1, active_logits.size(-1)),
                target_labels.view(-1),
            )
            loss = raw_loss / self._config.gradient_accumulation_steps
            loss.backward()

            running_loss += raw_loss.item()
            micro_steps += 1

            if micro_steps % self._config.gradient_accumulation_steps == 0:
                torch.nn.utils.clip_grad_norm_(trainable_param_list, self._config.max_grad_norm)

                # Set LR
                lr_factor = get_lr_factor(optimizer_step)
                current_lr = self._config.learning_rate * lr_factor
                for param_group in optimizer.param_groups:
                    param_group["lr"] = current_lr

                optimizer.step()
                optimizer.zero_grad()
                optimizer_step += 1

                avg_step_loss = running_loss / self._config.gradient_accumulation_steps
                peak_vram_mb = torch.cuda.max_memory_allocated(0) / (1024 * 1024)

                step_losses.append({
                    "step": optimizer_step,
                    "loss": round(avg_step_loss, 4),
                    "learning_rate": round(current_lr, 7),
                    "peak_vram_mb": round(peak_vram_mb, 1),
                })

                logger.info(
                    "Step %2d/%2d | Loss: %.4f | LR: %.2e | Peak VRAM: %.1f MB",
                    optimizer_step,
                    self._config.max_steps,
                    avg_step_loss,
                    current_lr,
                    peak_vram_mb,
                )

                running_loss = 0.0

        # 11. Validation Loss Evaluation
        model.eval()
        val_losses: list[float] = []
        with torch.no_grad():
            for sample in val_tensors:
                input_ids = torch.tensor([sample["input_ids"]], device="cuda:0")
                attention_mask = torch.tensor([sample["attention_mask"]], device="cuda:0")
                prompt_len = sample["prompt_len"]
                out = model.base_model.model.model(input_ids=input_ids, attention_mask=attention_mask)
                active_hidden = out.last_hidden_state[:, prompt_len - 1 : -1, :]
                lm_head = model.get_output_embeddings()
                active_logits = lm_head(active_hidden)
                target_labels = input_ids[:, prompt_len:]
                v_loss = torch.nn.functional.cross_entropy(
                    active_logits.view(-1, active_logits.size(-1)),
                    target_labels.view(-1),
                )
                val_losses.append(v_loss.item())

        mean_val_loss = sum(val_losses) / len(val_losses) if val_losses else float("nan")
        logger.info("Final Validation Loss: %.4f across %d examples", mean_val_loss, len(val_losses))

        # 12. Save Adapter
        output_path = Path(self._config.output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        logger.info("Saving PEFT adapter to %s...", output_path)
        model.save_pretrained(str(output_path))
        tokenizer.save_pretrained(str(output_path))

        final_peak_vram_mb = torch.cuda.max_memory_allocated(0) / (1024 * 1024)
        elapsed_sec = time.monotonic() - start_time

        self._training_metrics = {
            "schema_version": self._config.schema_version,
            "base_model": self._config.base_model_name,
            "lora_r": self._config.lora_r,
            "lora_alpha": self._config.lora_alpha,
            "target_modules": list(self._config.target_modules),
            "trainable_parameters": trainable_params,
            "total_parameters": all_params,
            "trainable_percentage": round(trainable_pct, 4),
            "optimizer_steps_completed": optimizer_step,
            "initial_loss": step_losses[0]["loss"] if step_losses else None,
            "final_loss": step_losses[-1]["loss"] if step_losses else None,
            "mean_val_loss": round(mean_val_loss, 4),
            "initial_peak_vram_mb": round(initial_peak_vram_mb, 1),
            "peak_vram_mb": round(final_peak_vram_mb, 1),
            "elapsed_seconds": round(elapsed_sec, 2),
            "step_history": step_losses,
            "preflight_info": self._preflight_info,
            "train_samples_count": len(train_records),
            "val_samples_count": len(val_records),
            "held_out_samples_count": 0,  # Strict proof: 0 held out samples seen
        }

        # Save metrics JSON
        metrics_file = output_path / "smoke_training_metrics.json"
        with open(metrics_file, "w", encoding="utf-8") as f:
            json.dump(self._training_metrics, f, indent=2)

        logger.info("Smoke training completed successfully in %.1f seconds!", elapsed_sec)

        # Free GPU memory cleanly
        del model
        del optimizer
        del trainable_param_list
        gc.collect()
        torch.cuda.empty_cache()

        return self._training_metrics


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    trainer = QwenQLoRASmokeTrainer()
    metrics = trainer.run()
    print("\n--- SMOKE TRAINING METRICS SUMMARY ---")
    print(f"Steps: {metrics['optimizer_steps_completed']}")
    print(f"Initial Loss: {metrics['initial_loss']} -> Final Loss: {metrics['final_loss']}")
    print(f"Val Loss: {metrics['mean_val_loss']}")
    print(f"Peak VRAM: {metrics['peak_vram_mb']} MB")
    print(f"Elapsed: {metrics['elapsed_seconds']}s")
