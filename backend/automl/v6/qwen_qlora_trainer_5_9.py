"""Vixana V6 AutoML — Modeling Qwen GPU QLoRA Full Trainer.

Milestone: V6-MODELING-FOUNDATION-5.9
Role: Full controlled GPU QLoRA fine-tuning on NVIDIA GeForce GTX 1650 (4 GB VRAM)
      using the independently verified dataset_v4 candidate.

Strict Invariants:
1. Model Identity Locked: Qwen/Qwen2.5-Coder-3B-Instruct.
2. 100% GPU Execution: Zero CPU model offload or fallback.
3. Strict Dataset Custody: held_out_test.jsonl MUST NEVER be loaded or seen during training or validation.
4. Loss Masking: Causal LM loss computed ONLY on assistant proposal tokens (prompt masked with -100).
5. Standalone Adapter: PEFT adapter only; merge, GGUF, or Ollama replacement is strictly forbidden.
6. Checkpoint Selection: Deterministic selection based on validation.jsonl loss only.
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
from typing import Any, Sequence

import torch
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

logger = logging.getLogger(__name__)

FOUNDATION_5_9_SCHEMA_VERSION = "vixana.v6.modeling-qwen-qlora-5-9/1.0"
EXPECTED_BASE_MODEL = "Qwen/Qwen2.5-Coder-3B-Instruct"


class CustodyViolationError(RuntimeError):
    """Raised when training or validation attempts to touch held-out test data."""


class HardwareConstraintViolationError(RuntimeError):
    """Raised when hardware requirements or GPU memory invariants are violated."""


@dataclass(frozen=True, slots=True)
class QLoRAFoundation59Config:
    """Immutable configuration for Foundation-5.9 full QLoRA training."""

    base_model_name: str = EXPECTED_BASE_MODEL
    train_path: str = "artifacts/llm_finetune/dataset_v4/train.jsonl"
    val_path: str = "artifacts/llm_finetune/dataset_v4/validation.jsonl"
    held_out_test_path: str = "artifacts/llm_finetune/dataset_v4/held_out_test.jsonl"
    output_dir: str = "artifacts/llm_finetune/foundation_5_9"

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

    # Training and optimization parameters
    epochs: int = 3
    batch_size: int = 1
    gradient_accumulation_steps: int = 2
    learning_rate: float = 2e-4
    weight_decay: float = 0.01
    warmup_ratio: float = 0.10
    max_seq_length: int = 2048
    max_grad_norm: float = 1.0
    random_seed: int = 42

    # Quantization
    load_in_4bit: bool = True
    bnb_4bit_quant_type: str = "nf4"
    bnb_4bit_use_double_quant: bool = True
    compute_dtype: str = "float16"

    # Schema version
    schema_version: str = FOUNDATION_5_9_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.base_model_name != EXPECTED_BASE_MODEL:
            raise ValueError(
                f"MODEL_LOCK_VIOLATION: base_model_name must be {EXPECTED_BASE_MODEL!r}, got {self.base_model_name!r}"
            )
        if self.max_seq_length < 512:
            raise ValueError("max_seq_length must be at least 512")
        if self.epochs < 1:
            raise ValueError("epochs must be at least 1")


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

    if free_mb < 2800.0:
        raise HardwareConstraintViolationError(
            f"GPU_PREFLIGHT_FAILED: Insufficient free VRAM ({free_mb:.1f} MB < 2800.0 MB). "
            "Stop other GPU processes before training."
        )

    return {
        "device_name": device_name,
        "total_mb": round(total_mb, 2),
        "free_mb": round(free_mb, 2),
        "cuda_version": torch.version.cuda,
        "torch_version": torch.__version__,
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
        for line in f:
            line_str = line.strip()
            if not line_str:
                continue
            records.append(json.loads(line_str))

    logger.info("Loaded %d records from %s", len(records), req_path.name)
    return records


def format_example_tokens(
    tokenizer: Any,
    conversation: list[dict[str, str]],
    max_seq_length: int = 2048,
) -> dict[str, Any]:
    """Formats conversation into token IDs and labels with prompt masking.

    Labels for prompt tokens are set to -100 so causal LM cross-entropy loss is
    computed strictly on the assistant proposal tokens.
    """
    if len(conversation) < 2:
        raise ValueError(f"Conversation must have at least 2 turns (user, assistant), got {len(conversation)}")

    user_turn = [conversation[0]]
    full_conversation = conversation[:2]

    full_text = tokenizer.apply_chat_template(full_conversation, tokenize=False)
    prompt_text = tokenizer.apply_chat_template(user_turn, tokenize=False, add_generation_prompt=True)

    full_ids = tokenizer(full_text, add_special_tokens=False, truncation=True, max_length=max_seq_length).input_ids
    prompt_ids = tokenizer(prompt_text, add_special_tokens=False, truncation=True, max_length=max_seq_length).input_ids

    prompt_len = len(prompt_ids)
    if prompt_len >= len(full_ids):
        raise ValueError(
            f"Sequence length {len(full_ids)} is not greater than prompt length {prompt_len}. Assistant response truncated."
        )

    labels = [-100] * prompt_len + list(full_ids[prompt_len:])

    return {
        "input_ids": full_ids,
        "attention_mask": [1] * len(full_ids),
        "labels": labels,
        "prompt_len": prompt_len,
    }


class QwenQLoRAFoundation59Trainer:
    """Manages the full lifecycle of Foundation-5.9 GPU QLoRA fine-tuning."""

    def __init__(self, config: QLoRAFoundation59Config | None = None) -> None:
        self._config = config or QLoRAFoundation59Config()
        self._preflight_info: dict[str, Any] = {}
        self._training_metrics: dict[str, Any] = {}
        self._validation_history: list[dict[str, Any]] = []
        self._step_history: list[dict[str, Any]] = []

    @property
    def config(self) -> QLoRAFoundation59Config:
        return self._config

    def run(self) -> dict[str, Any]:
        """Executes full Foundation-5.9 training, validation, and checkpoint selection."""
        start_time = time.monotonic()
        torch.manual_seed(self._config.random_seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(self._config.random_seed)

        logger.info("=== Starting Vixana V6 Foundation-5.9 QLoRA Training ===")

        # 1. Preflight
        self._preflight_info = verify_gpu_preflight()

        # Output dir
        out_dir = Path(self._config.output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        # Save training_config.json
        config_path = out_dir / "training_config.json"
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(asdict(self._config), f, indent=2)

        # 2. Strict Custody Dataset Loading (TRAIN + VAL ONLY)
        train_records = load_dataset_records(self._config.train_path, self._config.held_out_test_path)
        val_records = load_dataset_records(self._config.val_path, self._config.held_out_test_path)

        if len(train_records) != 122:
            raise ValueError(f"Expected 122 train records, found {len(train_records)}")
        if len(val_records) != 22:
            raise ValueError(f"Expected 22 validation records, found {len(val_records)}")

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

        # 9. Schedule calculation
        n_train = len(train_tensors)
        steps_per_epoch = math.ceil(n_train / self._config.gradient_accumulation_steps)
        total_optimizer_steps = steps_per_epoch * self._config.epochs
        warmup_steps = max(1, int(total_optimizer_steps * self._config.warmup_ratio))

        logger.info(
            "Training schedule: %d epochs * %d steps/epoch = %d total optimizer steps (warmup: %d steps)",
            self._config.epochs,
            steps_per_epoch,
            total_optimizer_steps,
            warmup_steps,
        )

        def get_lr_factor(step: int) -> float:
            if step < warmup_steps:
                return float(step + 1) / float(max(1, warmup_steps))
            progress = float(step - warmup_steps) / float(max(1, total_optimizer_steps - warmup_steps))
            return max(0.1, 0.5 * (1.0 + math.cos(math.pi * progress)))

        def evaluate_validation_loss(eval_epoch: int, eval_step: int) -> dict[str, Any]:
            model.eval()
            losses: list[float] = []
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
                    loss_val = torch.nn.functional.cross_entropy(
                        active_logits.view(-1, active_logits.size(-1)),
                        target_labels.view(-1),
                    )
                    losses.append(loss_val.item())

            mean_loss = sum(losses) / len(losses) if losses else float("nan")
            perplexity = math.exp(min(20.0, mean_loss))
            peak_vram_mb = torch.cuda.max_memory_allocated(0) / (1024 * 1024)
            val_stat = {
                "epoch": eval_epoch,
                "step": eval_step,
                "validation_loss": round(mean_loss, 4),
                "perplexity": round(perplexity, 4),
                "val_samples_count": len(losses),
                "peak_vram_mb": round(peak_vram_mb, 1),
            }
            logger.info(
                "--- VALIDATION (Epoch %d, Step %d) --- Loss: %.4f | Perplexity: %.4f | Peak VRAM: %.1f MB",
                eval_epoch,
                eval_step,
                mean_loss,
                perplexity,
                peak_vram_mb,
            )
            model.train()
            return val_stat

        # Initial validation before training
        logger.info("Evaluating baseline validation loss prior to training (Epoch 0, Step 0)...")
        init_val = evaluate_validation_loss(eval_epoch=0, eval_step=0)
        self._validation_history.append(init_val)

        # 10. Training Loop
        optimizer_step = 0
        micro_step = 0
        running_loss = 0.0
        epoch_checkpoints: dict[int, dict[str, Any]] = {}

        metrics_jsonl_path = out_dir / "training_metrics.jsonl"
        metrics_file = open(metrics_jsonl_path, "w", encoding="utf-8")

        for current_epoch in range(1, self._config.epochs + 1):
            logger.info("=== Starting Epoch %d/%d ===", current_epoch, self._config.epochs)
            # Deterministic permutation per epoch based on seed + epoch
            epoch_rng = torch.Generator().manual_seed(self._config.random_seed + current_epoch)
            sample_indices = torch.randperm(n_train, generator=epoch_rng).tolist()

            epoch_loss_accum = 0.0
            epoch_micro_steps = 0

            for sample_idx in sample_indices:
                sample = train_tensors[sample_idx]
                input_ids = torch.tensor([sample["input_ids"]], device="cuda:0")
                attention_mask = torch.tensor([sample["attention_mask"]], device="cuda:0")
                prompt_len = sample["prompt_len"]

                # Forward pass: active assistant tokens only
                out = model.base_model.model.model(input_ids=input_ids, attention_mask=attention_mask)
                active_hidden = out.last_hidden_state[:, prompt_len - 1 : -1, :]
                lm_head = model.get_output_embeddings()
                active_logits = lm_head(active_hidden)
                target_labels = input_ids[:, prompt_len:]

                raw_loss = torch.nn.functional.cross_entropy(
                    active_logits.view(-1, active_logits.size(-1)),
                    target_labels.view(-1),
                )

                if torch.isnan(raw_loss) or torch.isinf(raw_loss):
                    raise RuntimeError(f"RUNAWAY_LOSS_DETECTED: Loss was {raw_loss.item()} at step {optimizer_step}")

                loss = raw_loss / self._config.gradient_accumulation_steps
                loss.backward()

                running_loss += raw_loss.item()
                epoch_loss_accum += raw_loss.item()
                micro_step += 1
                epoch_micro_steps += 1

                # Optimizer step on accumulation boundary or end of epoch
                is_accum_boundary = (micro_step % self._config.gradient_accumulation_steps == 0)
                is_epoch_end = (sample_idx == sample_indices[-1])

                if is_accum_boundary or is_epoch_end:
                    torch.nn.utils.clip_grad_norm_(trainable_param_list, self._config.max_grad_norm)

                    lr_factor = get_lr_factor(optimizer_step)
                    current_lr = self._config.learning_rate * lr_factor
                    for param_group in optimizer.param_groups:
                        param_group["lr"] = current_lr

                    optimizer.step()
                    optimizer.zero_grad()
                    optimizer_step += 1

                    actual_accum = self._config.gradient_accumulation_steps if is_accum_boundary else (micro_step % self._config.gradient_accumulation_steps)
                    actual_accum = max(1, actual_accum)
                    avg_step_loss = running_loss / actual_accum
                    peak_vram_mb = torch.cuda.max_memory_allocated(0) / (1024 * 1024)
                    alloc_vram_mb = torch.cuda.memory_allocated(0) / (1024 * 1024)
                    reserved_vram_mb = torch.cuda.memory_reserved(0) / (1024 * 1024)

                    step_record = {
                        "epoch": current_epoch,
                        "step": optimizer_step,
                        "micro_step": micro_step,
                        "loss": round(avg_step_loss, 4),
                        "learning_rate": round(current_lr, 7),
                        "peak_vram_mb": round(peak_vram_mb, 1),
                        "allocated_vram_mb": round(alloc_vram_mb, 1),
                        "reserved_vram_mb": round(reserved_vram_mb, 1),
                        "elapsed_seconds": round(time.monotonic() - start_time, 2),
                    }
                    self._step_history.append(step_record)
                    metrics_file.write(json.dumps(step_record) + "\n")
                    metrics_file.flush()

                    if optimizer_step % 10 == 0 or is_epoch_end:
                        logger.info(
                            "Epoch %d | Step %3d/%3d | Loss: %.4f | LR: %.2e | Peak VRAM: %.1f MB",
                            current_epoch,
                            optimizer_step,
                            total_optimizer_steps,
                            avg_step_loss,
                            current_lr,
                            peak_vram_mb,
                        )

                    running_loss = 0.0

            # End of epoch: evaluate validation loss and save checkpoint
            val_stat = evaluate_validation_loss(eval_epoch=current_epoch, eval_step=optimizer_step)
            self._validation_history.append(val_stat)

            # Save epoch checkpoint
            ckpt_dir = out_dir / f"checkpoint_epoch_{current_epoch}"
            ckpt_dir.mkdir(parents=True, exist_ok=True)
            logger.info("Saving checkpoint for Epoch %d to %s...", current_epoch, ckpt_dir)
            model.save_pretrained(str(ckpt_dir))
            tokenizer.save_pretrained(str(ckpt_dir))

            epoch_checkpoints[current_epoch] = {
                "checkpoint_dir": str(ckpt_dir),
                "epoch": current_epoch,
                "step": optimizer_step,
                "val_loss": val_stat["validation_loss"],
                "train_epoch_loss": round(epoch_loss_accum / max(1, epoch_micro_steps), 4),
            }

        metrics_file.close()

        # 11. Deterministic Checkpoint Selection
        # Policy: select epoch checkpoint with lowest validation loss
        logger.info("=== Phase 5: Deterministic Checkpoint Selection ===")
        selected_epoch = min(epoch_checkpoints.keys(), key=lambda ep: epoch_checkpoints[ep]["val_loss"])
        selected_info = epoch_checkpoints[selected_epoch]
        logger.info(
            "Selected Epoch %d (Validation Loss: %.4f, Step: %d) under lowest-validation-loss policy.",
            selected_epoch,
            selected_info["val_loss"],
            selected_info["step"],
        )

        # Freeze selected checkpoint into main output_dir
        selected_ckpt_path = Path(selected_info["checkpoint_dir"])
        selected_adapter_weights = selected_ckpt_path / "adapter_model.safetensors"
        selected_adapter_config = selected_ckpt_path / "adapter_config.json"

        # Copy to primary adapter files in output_dir
        import shutil
        import hashlib
        primary_adapter_weights = out_dir / "adapter_model.safetensors"
        primary_adapter_config = out_dir / "adapter_config.json"
        shutil.copy2(selected_adapter_weights, primary_adapter_weights)
        shutil.copy2(selected_adapter_config, primary_adapter_config)
        tokenizer.save_pretrained(str(out_dir))

        adapter_sha256 = hashlib.sha256(primary_adapter_weights.read_bytes()).hexdigest()
        logger.info("Primary adapter frozen in %s with SHA-256: %s", out_dir, adapter_sha256)

        # Write selected checkpoint manifest
        selected_manifest = {
            "schema_version": self._config.schema_version,
            "selected_epoch": selected_epoch,
            "selected_step": selected_info["step"],
            "selection_policy": "MINIMUM_VALIDATION_LOSS",
            "validation_loss": selected_info["val_loss"],
            "training_epoch_loss": selected_info["train_epoch_loss"],
            "adapter_sha256": adapter_sha256,
            "all_epoch_candidates": epoch_checkpoints,
        }
        with open(out_dir / "selected_checkpoint_manifest.json", "w", encoding="utf-8") as f:
            json.dump(selected_manifest, f, indent=2)

        # Write validation_metrics.json
        with open(out_dir / "validation_metrics.json", "w", encoding="utf-8") as f:
            json.dump({
                "schema_version": self._config.schema_version,
                "history": self._validation_history,
                "selected_checkpoint": selected_manifest,
            }, f, indent=2)

        final_peak_vram_mb = torch.cuda.max_memory_allocated(0) / (1024 * 1024)
        elapsed_sec = time.monotonic() - start_time

        # Summary metrics
        self._training_metrics = {
            "schema_version": self._config.schema_version,
            "base_model": self._config.base_model_name,
            "lora_r": self._config.lora_r,
            "lora_alpha": self._config.lora_alpha,
            "target_modules": list(self._config.target_modules),
            "trainable_parameters": trainable_params,
            "total_parameters": all_params,
            "trainable_percentage": round(trainable_pct, 4),
            "epochs_completed": self._config.epochs,
            "optimizer_steps_completed": optimizer_step,
            "initial_step_loss": self._step_history[0]["loss"] if self._step_history else None,
            "final_step_loss": self._step_history[-1]["loss"] if self._step_history else None,
            "initial_val_loss": self._validation_history[0]["validation_loss"],
            "best_val_loss": selected_info["val_loss"],
            "selected_epoch": selected_epoch,
            "selected_step": selected_info["step"],
            "adapter_sha256": adapter_sha256,
            "peak_vram_mb": round(final_peak_vram_mb, 1),
            "elapsed_seconds": round(elapsed_sec, 2),
            "preflight_info": self._preflight_info,
            "train_samples_count": len(train_records),
            "val_samples_count": len(val_records),
            "held_out_samples_count": 0,  # Strict proof: 0 held out samples seen during training/validation
        }

        with open(out_dir / "training_summary.json", "w", encoding="utf-8") as f:
            json.dump(self._training_metrics, f, indent=2)

        # Cleanup GPU
        del model
        del optimizer
        del trainable_param_list
        gc.collect()
        torch.cuda.empty_cache()

        logger.info("=== Full Foundation-5.9 QLoRA Training Completed in %.1f seconds ===", elapsed_sec)
        return self._training_metrics


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    trainer = QwenQLoRAFoundation59Trainer()
    metrics = trainer.run()
    print("\n--- FOUNDATION-5.9 TRAINING SUMMARY ---")
    print(f"Epochs: {metrics['epochs_completed']}, Steps: {metrics['optimizer_steps_completed']}")
    print(f"Initial Step Loss: {metrics['initial_step_loss']} -> Final Step Loss: {metrics['final_step_loss']}")
    print(f"Initial Val Loss: {metrics['initial_val_loss']} -> Best Val Loss: {metrics['best_val_loss']} (Epoch {metrics['selected_epoch']})")
    print(f"Peak VRAM: {metrics['peak_vram_mb']} MB")
    print(f"Adapter SHA-256: {metrics['adapter_sha256']}")
    print(f"Elapsed Time: {metrics['elapsed_seconds']}s")
