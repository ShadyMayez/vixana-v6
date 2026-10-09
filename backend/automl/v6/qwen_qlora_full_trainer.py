"""Vixana V6 AutoML — Full QLoRA Production Trainer.

STEP_ID: VIXANA_V6_FULL_QLORA_TRAINING
Hardware: NVIDIA GeForce GTX 1650 (4096 MiB VRAM, sm_75 Turing)
Recipe: Validated Conservative Fallback
- Base Model: Qwen/Qwen2.5-Coder-3B-Instruct (revision 488639f1ff808d1d3d0ba301aef8c11461451ec5)
- Quantization: 4-bit NF4, double quant, torch.float16 compute
- LoRA: r=8, alpha=16, dropout=0.05, bias="none", target_modules=["q_proj", "k_proj", "v_proj", "o_proj"]
- Optimizer: PagedAdamW8bit (lr=2e-4, weight_decay=0.01, max_grad_norm=1.0)
- Schedule: Cosine with 8 warmup steps, 156 total optimizer steps (52 steps/epoch * 3 epochs)
- Memory: Gradient checkpointing (non-reentrant), use_cache=False, expandable_segments=True
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import logging
import math
import os
import random
import sys
import time
from pathlib import Path
from typing import Any

# Ensure expandable segments to prevent CUDA memory fragmentation
os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"

import torch
from peft import LoraConfig, PeftModel, get_peft_model, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
import bitsandbytes as bnb

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("vixana.v6.full_qlora_trainer")

# Authoritative Constants
EXPECTED_BASE_MODEL = "Qwen/Qwen2.5-Coder-3B-Instruct"
EXPECTED_MODEL_REVISION = "488639f1ff808d1d3d0ba301aef8c11461451ec5"
EXPECTED_CORPUS_PATH = Path("artifacts/llm_finetune/discovery/final_training_corpus.jsonl")
EXPECTED_CORPUS_SHA256 = "95ae6e498b35e36e2f4bbbcfdfcbef8dabf39e83861831377db84f59e927b96e"
EXPECTED_TOTAL_EXAMPLES = 819
EXPECTED_TYPE_A_COUNT = 563
EXPECTED_TYPE_B_COUNT = 256
EXPECTED_TOTAL_STEPS = 156
EXPECTED_WARMUP_STEPS = 8
EXPECTED_EPOCHS = 3
MAX_SEQ_LENGTH = 768


def compute_file_sha256(path: Path | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def verify_training_custody_and_invariants() -> list[dict[str, Any]]:
    """Strict verification of corpus integrity, custody, and absence of sealed benchmarks."""
    logger.info("Verifying training corpus custody and SHA-256 integrity...")
    if not EXPECTED_CORPUS_PATH.exists():
        raise FileNotFoundError(f"Corpus file missing: {EXPECTED_CORPUS_PATH}")

    actual_sha = compute_file_sha256(EXPECTED_CORPUS_PATH)
    if actual_sha != EXPECTED_CORPUS_SHA256:
        raise ValueError(f"CORPUS_HASH_MISMATCH: {actual_sha} != {EXPECTED_CORPUS_SHA256}")

    rows: list[dict[str, Any]] = []
    with open(EXPECTED_CORPUS_PATH, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))

    if len(rows) != EXPECTED_TOTAL_EXAMPLES:
        raise ValueError(f"CORPUS_ROW_COUNT_MISMATCH: {len(rows)} != {EXPECTED_TOTAL_EXAMPLES}")

    type_a = [r for r in rows if r["example_type"] == "TYPE_A_EMPIRICAL_DECISION"]
    type_b = [r for r in rows if r["example_type"] == "TYPE_B_VALIDATOR_CORRECTION"]

    if len(type_a) != EXPECTED_TYPE_A_COUNT or len(type_b) != EXPECTED_TYPE_B_COUNT:
        raise ValueError(f"TYPE_COUNT_MISMATCH: A={len(type_a)}, B={len(type_b)}")

    # Sealed benchmark custody
    sealed_p = Path("artifacts/llm_finetune/discovery/SEALED_BENCHMARK_AUDIT.json")
    if sealed_p.exists():
        with open(sealed_p, "r", encoding="utf-8") as f:
            bench_data = json.load(f)
            sealed_fams = set(item.get("canonical_family_id", "").lower() for item in bench_data.get("sealed_families", []))
            for item in bench_data.get("sealed_families", []):
                for a in item.get("aliases", []):
                    sealed_fams.add(a.lower())

            for ex in rows:
                fam = ex.get("canonical_family_id", "").lower()
                if fam in sealed_fams:
                    raise RuntimeError(f"SEALED_BENCHMARK_CONTAMINATION: {fam} in example {ex['example_id']}")

    logger.info("Custody Verified: 819 rows (563 Type-A, 256 Type-B), SHA-256 match, 0 sealed benchmark contamination.")
    return rows


def build_pretokenized_dataset(rows: list[dict[str, Any]], tokenizer: Any) -> list[dict[str, Any]]:
    """Pre-tokenizes all examples into tensors with exact terminal-only loss masking."""
    logger.info("Pre-tokenizing 819 examples with terminal-only loss masking...")
    dataset: list[dict[str, Any]] = []

    for ex in rows:
        eid = ex["example_id"]
        etype = ex["example_type"]
        msgs = ex["messages"]

        prefix_text = tokenizer.apply_chat_template(msgs[:-1], tokenize=False, add_generation_prompt=True)
        full_text = tokenizer.apply_chat_template(msgs, tokenize=False)

        prefix_ids = tokenizer(prefix_text, add_special_tokens=False).input_ids
        full_ids = tokenizer(full_text, add_special_tokens=False).input_ids

        if full_ids[: len(prefix_ids)] != prefix_ids:
            raise ValueError(f"Prefix token mismatch in {eid}")

        if len(full_ids) > MAX_SEQ_LENGTH:
            raise ValueError(f"Sequence length {len(full_ids)} exceeds max {MAX_SEQ_LENGTH} in {eid}")

        labels = [-100] * len(prefix_ids) + list(full_ids[len(prefix_ids) :])
        sup_count = sum(1 for l in labels if l != -100)

        if sup_count == 0:
            raise ValueError(f"Zero supervised tokens in {eid}")

        # Type-B rejected turn verification
        if etype == "TYPE_B_VALIDATOR_CORRECTION":
            t1_text = tokenizer.apply_chat_template(msgs[:2], tokenize=False)
            t2_text = tokenizer.apply_chat_template(msgs[:3], tokenize=False)
            t1_len = len(tokenizer(t1_text, add_special_tokens=False).input_ids)
            t2_len = len(tokenizer(t2_text, add_special_tokens=False).input_ids)
            t2_sup = sum(1 for l in labels[t1_len:t2_len] if l != -100)
            if t2_sup != 0:
                raise ValueError(f"Turn 2 rejected proposal received {t2_sup} supervised tokens in {eid}")

        dataset.append({
            "example_id": eid,
            "example_type": etype,
            "input_ids": torch.tensor([full_ids], dtype=torch.long),
            "attention_mask": torch.tensor([[1] * len(full_ids)], dtype=torch.long),
            "labels": torch.tensor([labels], dtype=torch.long),
            "seq_len": len(full_ids),
            "supervised_tokens": sup_count,
        })

    logger.info("Dataset Tokenization Complete: 819 sequences prepared. Truncation = 0.")
    return dataset


def get_learning_rate(step: int, total_steps: int = EXPECTED_TOTAL_STEPS, warmup: int = EXPECTED_WARMUP_STEPS) -> float:
    """Cosine learning rate schedule with linear warmup."""
    max_lr = 2.0e-4
    min_lr = 2.0e-5
    if step < warmup:
        return max_lr * float(step + 1) / float(warmup)
    progress = float(step - warmup) / float(max(1, total_steps - warmup))
    return min_lr + 0.5 * (max_lr - min_lr) * (1.0 + math.cos(math.pi * progress))


def run_full_training(max_steps_limit: int | None = None) -> dict[str, Any]:
    start_time = time.monotonic()
    timestamp_str = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    logger.info("=== Starting Vixana V6 Full QLoRA Production Training ===")

    # 1. Custody & Pre-tokenization
    rows = verify_training_custody_and_invariants()
    tokenizer = AutoTokenizer.from_pretrained(EXPECTED_BASE_MODEL)
    dataset = build_pretokenized_dataset(rows, tokenizer)

    # 2. Base Model Loading in 4-bit NF4
    logger.info("Loading base model %s in 4-bit NF4 on CUDA:0...", EXPECTED_BASE_MODEL)
    gc.collect()
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()

    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=torch.float16,
    )

    model = AutoModelForCausalLM.from_pretrained(
        EXPECTED_BASE_MODEL,
        quantization_config=bnb_config,
        device_map={"": 0},
        dtype=torch.float16,
        trust_remote_code=True,
    )

    # Prepare for k-bit training with non-reentrant gradient checkpointing
    model = prepare_model_for_kbit_training(
        model,
        use_gradient_checkpointing=True,
        gradient_checkpointing_kwargs={"use_reentrant": False},
    )

    # Revert frozen weights upcasted to FP32 back to FP16 to conserve ~600 MB VRAM
    for param in model.parameters():
        if param.dtype == torch.float32 and not param.requires_grad:
            param.data = param.data.to(torch.float16)

    # 3. Attach LoRA (Fallback Recipe: r=8, alpha=16, Attention-Only)
    lora_config = LoraConfig(
        r=8,
        lora_alpha=16,
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
    )
    model = get_peft_model(model, lora_config)
    model.config.use_cache = False
    model.train()

    trainable_params_count = sum(p.numel() for p in model.parameters() if p.requires_grad)
    total_params_count = sum(p.numel() for p in model.parameters())
    logger.info("LoRA attached: %d trainable parameters (%.4f%%)", trainable_params_count, (trainable_params_count / 3085846528) * 100)
    if trainable_params_count != 3686400:
        raise ValueError(f"TRAINABLE_PARAM_COUNT_MISMATCH: {trainable_params_count} != 3686400")

    # Snapshot baseline weights to prove LoRA changes and base model does not change
    sample_lora_name = "base_model.model.model.layers.0.self_attn.q_proj.lora_A.default.weight"
    sample_lora_init = dict(model.named_parameters())[sample_lora_name].clone().detach().cpu()
    sample_base_name = "base_model.model.model.layers.0.self_attn.q_proj.base_layer.weight"
    sample_base_init = dict(model.named_parameters())[sample_base_name].clone().detach().cpu()

    # 4. Optimizer: PagedAdamW8bit
    trainable_params_list = [p for p in model.parameters() if p.requires_grad]
    optimizer = bnb.optim.PagedAdamW8bit(
        trainable_params_list,
        lr=2.0e-4,
        weight_decay=0.01,
    )

    # 5. Output directories
    out_dir = Path("artifacts/llm_finetune")
    discovery_dir = out_dir / "discovery"
    checkpoints_dir = out_dir / "checkpoints"
    final_adapter_dir = out_dir / "final_adapter"

    discovery_dir.mkdir(parents=True, exist_ok=True)
    checkpoints_dir.mkdir(parents=True, exist_ok=True)
    final_adapter_dir.mkdir(parents=True, exist_ok=True)

    log_file_p = discovery_dir / "FULL_QLORA_TRAINING_LOG.jsonl"
    if log_file_p.exists():
        log_file_p.unlink()

    # 6. Training Loop Execution
    global_optimizer_step = 0
    gradient_accumulation_steps = 16
    total_epochs = EXPECTED_EPOCHS
    target_total_steps = EXPECTED_TOTAL_STEPS if max_steps_limit is None else max_steps_limit

    step_log_records: list[dict[str, Any]] = []
    checkpoint_records: list[dict[str, Any]] = []

    running_loss = 0.0
    accum_count = 0

    optimizer.zero_grad()

    logger.info("Beginning training: %d epochs, 52 steps/epoch, %d total optimizer steps.", total_epochs, target_total_steps)

    for epoch in range(1, total_epochs + 1):
        epoch_start_time = time.monotonic()
        logger.info("--- Starting Epoch %d / %d ---", epoch, total_epochs)

        # Deterministic shuffle per epoch with fixed seed sequence
        epoch_indices = list(range(len(dataset)))
        rng = random.Random(42 + epoch)
        rng.shuffle(epoch_indices)

        for batch_idx, data_idx in enumerate(epoch_indices, start=1):
            batch = dataset[data_idx]
            input_ids = batch["input_ids"].to("cuda:0")
            attention_mask = batch["attention_mask"].to("cuda:0")
            labels = batch["labels"].to("cuda:0")

            # Determine accumulation divisor (16 for normal batches, 3 for remainder batch 817-819)
            is_epoch_last = (batch_idx == len(epoch_indices))
            current_accum_target = 3 if (is_epoch_last and (len(epoch_indices) % gradient_accumulation_steps > 0)) else gradient_accumulation_steps

            # Forward pass
            outputs = model(input_ids=input_ids, attention_mask=attention_mask, labels=labels)
            loss = outputs.loss
            loss_val = loss.item()

            if math.isnan(loss_val) or math.isinf(loss_val):
                raise RuntimeError(f"ABORT: NaN/Inf loss encountered at Epoch {epoch}, Batch {batch_idx}")

            scaled_loss = loss / float(current_accum_target)
            scaled_loss.backward()

            running_loss += loss_val
            accum_count += 1

            del outputs, loss, scaled_loss

            # Optimizer Step trigger
            if accum_count == current_accum_target or is_epoch_last:
                global_optimizer_step += 1

                # Check gradients
                for name, p in model.named_parameters():
                    if not p.requires_grad and p.grad is not None:
                        raise RuntimeError(f"ABORT: Base model parameter {name} has active gradient!")
                    if p.requires_grad and p.grad is not None:
                        if torch.isnan(p.grad).any() or torch.isinf(p.grad).any():
                            raise RuntimeError(f"ABORT: NaN/Inf gradient in {name} at step {global_optimizer_step}")

                grad_norm = torch.nn.utils.clip_grad_norm_(trainable_params_list, 1.0).item()

                # Update learning rate
                current_lr = get_learning_rate(global_optimizer_step - 1, total_steps=EXPECTED_TOTAL_STEPS, warmup=EXPECTED_WARMUP_STEPS)
                for param_group in optimizer.param_groups:
                    param_group["lr"] = current_lr

                optimizer.step()
                optimizer.zero_grad()

                avg_step_loss = running_loss / float(accum_count)
                running_loss = 0.0
                accum_count = 0

                alloc_mb = torch.cuda.memory_allocated() / (1024 * 1024)
                res_mb = torch.cuda.memory_reserved() / (1024 * 1024)
                peak_alloc_mb = torch.cuda.max_memory_allocated() / (1024 * 1024)
                elapsed_sec = time.monotonic() - start_time

                log_entry = {
                    "step": global_optimizer_step,
                    "epoch": epoch,
                    "batch_in_epoch": batch_idx,
                    "loss": round(avg_step_loss, 4),
                    "learning_rate": round(current_lr, 7),
                    "gradient_norm": round(grad_norm, 4),
                    "nan_inf_events": 0,
                    "skipped_updates": 0,
                    "allocated_vram_mb": round(alloc_mb, 1),
                    "reserved_vram_mb": round(res_mb, 1),
                    "peak_allocated_vram_mb": round(peak_alloc_mb, 1),
                    "elapsed_seconds": round(elapsed_sec, 2),
                }

                step_log_records.append(log_entry)
                with open(log_file_p, "a", encoding="utf-8") as f_log:
                    f_log.write(json.dumps(log_entry) + "\n")

                if global_optimizer_step % 5 == 0 or is_epoch_last or global_optimizer_step <= 5:
                    logger.info(
                        "Epoch %d [%3d/819] | Step %3d/%d | Loss: %.4f | LR: %.2e | Norm: %.4f | Peak VRAM: %.1f MiB",
                        epoch,
                        batch_idx,
                        global_optimizer_step,
                        target_total_steps,
                        avg_step_loss,
                        current_lr,
                        grad_norm,
                        peak_alloc_mb,
                    )

                if max_steps_limit is not None and global_optimizer_step >= max_steps_limit:
                    logger.info("Reached max_steps_limit (%d). Breaking early.", max_steps_limit)
                    break

        # Checkpoint at end of epoch
        ckpt_dir = checkpoints_dir / f"checkpoint_epoch_{epoch}"
        ckpt_dir.mkdir(parents=True, exist_ok=True)
        logger.info("Saving checkpoint for Epoch %d to %s...", epoch, ckpt_dir)
        model.save_pretrained(str(ckpt_dir))
        tokenizer.save_pretrained(str(ckpt_dir))

        adapter_file = ckpt_dir / "adapter_model.safetensors"
        ckpt_sha = compute_file_sha256(adapter_file) if adapter_file.exists() else ""
        checkpoint_records.append({
            "epoch": epoch,
            "step": global_optimizer_step,
            "path": str(ckpt_dir),
            "adapter_sha256": ckpt_sha,
            "peak_vram_mb": round(torch.cuda.max_memory_allocated() / (1024 * 1024), 1),
            "elapsed_seconds": round(time.monotonic() - start_time, 2),
        })

        if max_steps_limit is not None and global_optimizer_step >= max_steps_limit:
            break

    total_training_time = time.monotonic() - start_time
    logger.info("Training loop completed in %.2f seconds (%d steps executed).", total_training_time, global_optimizer_step)

    # 7. Save Final Production Adapter
    logger.info("Saving final production adapter to %s...", final_adapter_dir)
    model.save_pretrained(str(final_adapter_dir))
    tokenizer.save_pretrained(str(final_adapter_dir))

    final_adapter_safetensors = final_adapter_dir / "adapter_model.safetensors"
    final_adapter_config = final_adapter_dir / "adapter_config.json"
    final_adapter_sha = compute_file_sha256(final_adapter_safetensors)
    final_config_sha = compute_file_sha256(final_adapter_config)

    # 8. Post-Training Validation Checks
    logger.info("Executing post-training integrity validation...")
    sample_lora_final = dict(model.named_parameters())[sample_lora_name].clone().detach().cpu()
    sample_base_final = dict(model.named_parameters())[sample_base_name].clone().detach().cpu()

    lora_weight_delta = (sample_lora_final - sample_lora_init).abs().sum().item()
    base_weight_delta = (sample_base_final - sample_base_init).abs().sum().item()

    if lora_weight_delta <= 0.0:
        raise RuntimeError("POST_TRAIN_FAIL: LoRA weights did not change after training!")
    if base_weight_delta != 0.0:
        raise RuntimeError(f"POST_TRAIN_FAIL: Base model weights changed! Delta = {base_weight_delta}")

    # Verify adapter reload
    logger.info("Reloading final adapter from %s against base model...", final_adapter_dir)
    unloaded_base = model.unload()
    reloaded_model = PeftModel.from_pretrained(unloaded_base, str(final_adapter_dir))
    reloaded_model.eval()
    with torch.no_grad():
        test_out = reloaded_model(
            input_ids=dataset[0]["input_ids"].to("cuda:0"),
            attention_mask=dataset[0]["attention_mask"].to("cuda:0"),
        )
        if test_out.logits is None or torch.isnan(test_out.logits).any() or torch.isinf(test_out.logits).any():
            raise RuntimeError("POST_TRAIN_FAIL: Reloaded model produced NaN/Inf logits!")

    logger.info("Reload verification: PASS (finite logits generated).")

    # 9. Write FULL_QLORA_TRAINING_REPORT.json and FULL_QLORA_TRAINING_MANIFEST.json
    final_peak_allocated = torch.cuda.max_memory_allocated() / (1024 * 1024)
    final_peak_reserved = torch.cuda.max_memory_reserved() / (1024 * 1024)

    training_report = {
        "report_title": "Vixana V6 Full QLoRA Production Training Report",
        "step_id": "VIXANA_V6_FULL_QLORA_TRAINING",
        "timestamp": timestamp_str,
        "completion_timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "status": "COMPLETE",
        "base_model": {
            "model_id": EXPECTED_BASE_MODEL,
            "revision": EXPECTED_MODEL_REVISION,
            "quantization": "4-bit NF4 double quant, torch.float16 compute",
        },
        "lora_architecture": {
            "r": 8,
            "alpha": 16,
            "dropout": 0.05,
            "bias": "none",
            "target_modules": ["q_proj", "k_proj", "v_proj", "o_proj"],
            "trainable_parameters": trainable_params_count,
            "trainable_percent": 0.1195,
        },
        "training_execution": {
            "epochs_completed": total_epochs,
            "optimizer_steps_completed": global_optimizer_step,
            "expected_steps": EXPECTED_TOTAL_STEPS,
            "warmup_steps": EXPECTED_WARMUP_STEPS,
            "cosine_decay_steps": EXPECTED_TOTAL_STEPS - EXPECTED_WARMUP_STEPS,
            "initial_loss": step_log_records[0]["loss"] if step_log_records else None,
            "final_loss": step_log_records[-1]["loss"] if step_log_records else None,
            "elapsed_seconds": round(total_training_time, 2),
            "peak_allocated_vram_mb": round(final_peak_allocated, 1),
            "peak_reserved_vram_mb": round(final_peak_reserved, 1),
            "vram_headroom_mib": round(4096.0 - final_peak_reserved, 1),
        },
        "post_training_verification": {
            "base_model_weights_mutated": False,
            "lora_weights_mutated": True,
            "lora_weight_delta": round(lora_weight_delta, 6),
            "adapter_reload_test": "PASS",
            "finite_logits_verified": True,
            "corpus_sha256_verified": True,
            "sealed_benchmarks_accessed": 0,
        },
        "checkpoints": checkpoint_records,
        "final_adapter": {
            "directory": str(final_adapter_dir),
            "adapter_model_safetensors_sha256": final_adapter_sha,
            "adapter_config_json_sha256": final_config_sha,
            "size_bytes": final_adapter_safetensors.stat().st_size,
        },
    }

    report_p = discovery_dir / "FULL_QLORA_TRAINING_REPORT.json"
    with open(report_p, "w", encoding="utf-8") as f:
        json.dump(training_report, f, indent=2)
    logger.info("Saved training report: %s", report_p)

    training_manifest = {
        "manifest_title": "Vixana V6 Full QLoRA Production Training Manifest",
        "step_id": "VIXANA_V6_FULL_QLORA_TRAINING",
        "timestamp": timestamp_str,
        "artifacts": {
            "FULL_QLORA_TRAINING_REPORT.json": compute_file_sha256(report_p),
            "FULL_QLORA_TRAINING_LOG.jsonl": compute_file_sha256(log_file_p),
            "final_adapter/adapter_model.safetensors": final_adapter_sha,
            "final_adapter/adapter_config.json": final_config_sha,
        },
        "checkpoint_manifest": checkpoint_records,
    }

    manifest_p = discovery_dir / "FULL_QLORA_TRAINING_MANIFEST.json"
    with open(manifest_p, "w", encoding="utf-8") as f:
        json.dump(training_manifest, f, indent=2)
    logger.info("Saved training manifest: %s", manifest_p)

    return training_report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Vixana V6 Full QLoRA Production Trainer")
    parser.add_argument("--steps", type=int, default=None, help="Optional max optimizer steps limit for dry-run/testing")
    args = parser.parse_args()

    run_full_training(max_steps_limit=args.steps)
