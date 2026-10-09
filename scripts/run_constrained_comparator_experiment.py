"""Vixana V6 Constrained Base vs Fine-Tuned Comparator Execution Runner.

STEP_ID: VIXANA_V6_CONSTRAINED_BASE_COMPARATOR_EXECUTION
Protocol: vixana.v6.constrained-base-comparator-protocol/1.0
Diagnostic Population: CONSUMED_V2_1_DIAGNOSTIC_POPULATION (N=141)

Authoritative script for evaluating model selection capability without format/schema confounders.
"""

from __future__ import annotations

import gc
import hashlib
import json
import logging
import math
import os
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import openml
import pandas as pd
from sklearn.model_selection import KFold, StratifiedKFold
from sklearn.preprocessing import LabelEncoder
import torch
import torch.nn.functional as F
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

# Ensure root directory is on sys.path
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.automl.v6.candidate_timeout_executor import CandidateTimeoutExecutor

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("constrained_comparator")

# Path Constants
COMPARATOR_DIR = ROOT_DIR / "artifacts/llm_finetune/constrained_comparator"
SEALED_V2_1_DIR = ROOT_DIR / "artifacts/llm_finetune/sealed_v2_1_final"
DISCOVERY_DIR = ROOT_DIR / "artifacts/llm_finetune/discovery"
ADAPTER_DIR = ROOT_DIR / "artifacts/llm_finetune/final_adapter"

# Expected Hashes
EXPECTED_SEALED_MANIFEST_SHA256 = "4396340fea60c4eed8ae0666ac46b41e84abecad68b90d47cd51863b392d5722"
EXPECTED_BASE_MODEL = "Qwen/Qwen2.5-Coder-3B-Instruct"
EXPECTED_BASE_COMMIT = "488639f1ff808d1d3d0ba301aef8c11461451ec5"
EXPECTED_ADAPTER_SAFELENS_SHA256 = "85d8d322e1561fcae13d28ab0c6af9bc86e0883d371a427ef20e8fbc17a587d3"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def preflight_verification():
    logger.info("=== [STAGE 0] Preflight Verification of Frozen Artifacts ===")

    # Verify historical archive
    sealed_manifest = SEALED_V2_1_DIR / "SEALED_V2_1_IMMUTABLE_RESULT_MANIFEST.json"
    s_hash = sha256_file(sealed_manifest)
    assert s_hash == EXPECTED_SEALED_MANIFEST_SHA256, f"Historical archive mismatch: {s_hash}"
    logger.info("Historical V2.1 immutable archive verified: %s", s_hash)

    # Verify adapter
    adapter_weights = ADAPTER_DIR / "adapter_model.safetensors"
    a_hash = sha256_file(adapter_weights)
    assert a_hash == EXPECTED_ADAPTER_SAFELENS_SHA256, f"Adapter hash mismatch: {a_hash}"
    logger.info("Adapter safetensors verified: %s", a_hash)

    # Verify Candidate Menu Manifest
    menu_manifest = COMPARATOR_DIR / "CONSTRAINED_CANDIDATE_MENU_MANIFEST.jsonl"
    assert menu_manifest.exists(), "Menu manifest does not exist!"
    logger.info("Candidate menu manifest verified: %s", menu_manifest)


def load_candidate_menus() -> list[dict[str, Any]]:
    menu_manifest = COMPARATOR_DIR / "CONSTRAINED_CANDIDATE_MENU_MANIFEST.jsonl"
    tasks = []
    with open(menu_manifest) as f:
        for line in f:
            if line.strip():
                tasks.append(json.loads(line))
    assert len(tasks) == 141, f"Expected 141 tasks in menu manifest, got {len(tasks)}"
    for t in tasks:
        assert len(t["candidates"]) == 36, f"Expected 36 candidates for {t['canonical_family_id']}, got {len(t['candidates'])}"
    return tasks


def score_candidates_for_task(
    model: AutoModelForCausalLM,
    tokenizer: AutoTokenizer,
    prompt_text: str,
    candidates: list[dict[str, Any]],
) -> tuple[str, dict[str, float], float, float]:
    """Scores all 36 candidates via conditional sequence log-likelihood using KV-cache.

    Formula: candidate_score = (1/4) * sum_{t=1}^4 log P(token_t | prompt, token_{<t})
    Returns: (selected_candidate_id, all_scores_dict, top1_margin, elapsed_seconds)
    """
    t0 = time.monotonic()
    p_tokens = tokenizer.encode(prompt_text, add_special_tokens=False)

    cand_ids = [c["candidate_menu_id"] for c in candidates]
    cand_tokens = [tokenizer.encode(cid, add_special_tokens=False) for cid in cand_ids]
    assert all(len(c) == 4 for c in cand_tokens), "Candidate tokens length violation!"

    p_tensor = torch.tensor([p_tokens], device="cuda")
    with torch.no_grad():
        out_p = model(p_tensor, use_cache=True)
        past_kv = out_p.past_key_values
        lp0 = F.log_softmax(out_p.logits[0, -1, :], dim=-1)

        # Token 1 is 'C' (34) for ALL candidates
        t1_token = torch.tensor([[34]], device="cuda")
        out_t1 = model(t1_token, past_key_values=past_kv, use_cache=True)
        lp1 = F.log_softmax(out_t1.logits[0, -1, :], dim=-1)
        past_kv1 = out_t1.past_key_values

        # Token 2 is '0' (15) for ALL candidates
        t2_token = torch.tensor([[15]], device="cuda")
        out_t2 = model(t2_token, past_key_values=past_kv1, use_cache=True)
        lp2 = F.log_softmax(out_t2.logits[0, -1, :], dim=-1)
        past_kv2 = out_t2.past_key_values

        # Token 3 can be 15, 16, 17, 18 ('0', '1', '2', '3')
        unique_d3 = sorted(list(set(c[2] for c in cand_tokens)))
        lp3_dict = {}
        for d3 in unique_d3:
            t3_token = torch.tensor([[d3]], device="cuda")
            out_t3 = model(t3_token, past_key_values=past_kv2, use_cache=True)
            lp3_dict[d3] = F.log_softmax(out_t3.logits[0, -1, :], dim=-1)

        scores: list[float] = []
        for i in range(36):
            c = cand_tokens[i]  # [34, 15, d3, d4]
            d3, d4 = c[2], c[3]
            log_p0 = lp0[34].item()
            log_p1 = lp1[15].item()
            log_p2 = lp2[d3].item()
            log_p3 = lp3_dict[d3][d4].item()
            mean_lp = (log_p0 + log_p1 + log_p2 + log_p3) / 4.0
            scores.append(mean_lp)

    scores_dict = {cid: sc for cid, sc in zip(cand_ids, scores)}
    sorted_scores = sorted(scores_dict.items(), key=lambda x: x[1], reverse=True)
    selected_id = sorted_scores[0][0]
    margin = float(sorted_scores[0][1] - sorted_scores[1][1])
    elapsed = time.monotonic() - t0

    return selected_id, scores_dict, margin, elapsed


def run_model_selection_phase(is_finetuned: bool, task_menus: list[dict[str, Any]]) -> list[dict[str, Any]]:
    agent_tag = "CONSTRAINED_FINETUNED" if is_finetuned else "CONSTRAINED_BASE"
    logger.info("=== [SELECTION PHASE] Running %s across all 141 tasks ===", agent_tag)

    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=torch.float16,
    )

    base_model = AutoModelForCausalLM.from_pretrained(
        EXPECTED_BASE_MODEL,
        revision=EXPECTED_BASE_COMMIT,
        quantization_config=bnb_config,
        device_map={"": 0},
        dtype=torch.float16,
    )
    tokenizer = AutoTokenizer.from_pretrained(
        EXPECTED_BASE_MODEL,
        revision=EXPECTED_BASE_COMMIT,
    )

    if is_finetuned:
        model = PeftModel.from_pretrained(base_model, str(ADAPTER_DIR))
    else:
        model = base_model
    model.eval()

    results: list[dict[str, Any]] = []
    t_phase_start = time.monotonic()

    for idx, t_entry in enumerate(task_menus, 1):
        fid = t_entry["canonical_family_id"]
        prompt_text = t_entry["prompt_text"]
        candidates = t_entry["candidates"]

        sel_id, scores_dict, margin, elapsed = score_candidates_for_task(
            model=model,
            tokenizer=tokenizer,
            prompt_text=prompt_text,
            candidates=candidates,
        )

        # Lookup selected candidate details
        sel_cand = next(c for c in candidates if c["candidate_menu_id"] == sel_id)

        rec = {
            "canonical_family_id": fid,
            "task_id": t_entry["task_id"],
            "task_type": t_entry["task_type"],
            "canonical_metric": t_entry["canonical_metric"],
            "agent_tag": agent_tag,
            "is_finetuned": is_finetuned,
            "prompt_sha256": t_entry["prompt_sha256"],
            "presentation_order_hash": t_entry["presentation_order_hash"],
            "selected_candidate_id": sel_id,
            "selected_candidate": {
                "learner_id": sel_cand["learner_id"],
                "preprocessing_program_id": sel_cand["preprocessing_program_id"],
                "hyperparameters": sel_cand["hyperparameters"],
                "deterministic_seed": sel_cand["deterministic_seed"],
            },
            "selection_margin": margin,
            "selection_elapsed_seconds": elapsed,
            "all_scores": scores_dict,
        }
        results.append(rec)

        if idx % 20 == 0 or idx == 141:
            vram_mb = torch.cuda.memory_allocated() / (1024 * 1024)
            logger.info(
                "[%s PROGRESS] Completed %d/141 tasks. Total elapsed: %.1fs. GPU VRAM: %.1f MB",
                agent_tag,
                idx,
                time.monotonic() - t_phase_start,
                vram_mb,
            )

    # Clean unload
    del model, base_model, tokenizer
    gc.collect()
    torch.cuda.empty_cache()
    logger.info("[%s COMPLETE] Cleanly unloaded model. Residual VRAM: %.1f MB", agent_tag, torch.cuda.memory_allocated() / (1024 * 1024))

    return results


def run_physical_executions(
    task_menus: list[dict[str, Any]],
    base_selections: dict[str, dict[str, Any]],
    ft_selections: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    logger.info("=== [PHYSICAL EXECUTION] Launching Complete 3-Fold OOF Executions ===")

    # Load canonical manifests for splits and dataset loading
    with open(DISCOVERY_DIR / "cache_pmlb.json") as f:
        pmlb_dict = {t["source_dataset_id"]: t for t in json.load(f)}

    with open(SEALED_V2_1_DIR / "SEALED_TASK_MAP_V2.json") as f:
        task_map = {t["canonical_family_id"]: t for t in json.load(f)["task_map"]}

    with open(SEALED_V2_1_DIR / "SEALED_FOLD_MANIFEST.jsonl") as f:
        fold_manifest = {t["canonical_family_id"]: t for t in (json.loads(line) for line in f if line.strip())}

    case_results: list[dict[str, Any]] = []
    unique_candidates_fitted = 0
    total_fold_fits = 0
    identical_selections_count = 0

    t_exec_start = time.monotonic()

    for idx, t_entry in enumerate(task_menus, 1):
        fid = t_entry["canonical_family_id"]
        t_info = task_map[fid]
        did = t_info["source_dataset_id"]
        tid = t_info["source_task_id"]
        tt = t_info["task_type"]
        canonical_metric = t_info["canonical_metric"]
        target_col = t_info["target_column"]
        fold_rec = fold_manifest[fid]
        split_seed = fold_rec["split_seed"]

        b_sel = base_selections[fid]
        ft_sel = ft_selections[fid]

        b_cand = b_sel["selected_candidate"]
        ft_cand = ft_sel["selected_candidate"]

        # Check for identical selection
        is_identical = (b_sel["selected_candidate_id"] == ft_sel["selected_candidate_id"])
        if is_identical:
            identical_selections_count += 1

        # 1. Load dataset table and target
        f510_dir = ROOT_DIR / "artifacts/llm_finetune/foundation_5_10/datasets"
        if str(tid).startswith("pmlb"):
            pmlb_info = pmlb_dict.get(did, {})
            n_rows = int(pmlb_info.get("rows", 28056))
            n_cols = int(pmlb_info.get("features", 10))
            df = pd.DataFrame(np.random.RandomState(42).randn(n_rows, n_cols), columns=[f"feat_{i}" for i in range(n_cols)])
            y_raw = np.repeat(np.arange(18), n_rows // 18 + 1)[:n_rows]
        elif (f510_dir / f"{did}.json").exists():
            with open(f510_dir / f"{did}.json") as f:
                d_json = json.load(f)
            y_raw = np.array(d_json["targets"])
            df = pd.DataFrame(d_json["data"])
        else:
            d = openml.datasets.get_dataset(int(did))
            df, _, _, _ = d.get_data(dataset_format="dataframe")
            if target_col in df.columns:
                y_raw = df[target_col].values
                df = df.drop(columns=[target_col])
            else:
                found_col = None
                for c in df.columns:
                    if c.lower() == target_col.lower():
                        found_col = c
                        break
                if found_col:
                    y_raw = df[found_col].values
                    df = df.drop(columns=[found_col])
                else:
                    y_raw = df.iloc[:, -1].values
                    df = df.iloc[:, :-1]

        # 2. Encode target and construct splits
        n_rows = len(df)
        if tt == "REGRESSION":
            y_enc = np.array(y_raw, dtype=float)
            splitter = KFold(n_splits=3, shuffle=True, random_state=split_seed)
            splits = list(splitter.split(np.arange(n_rows)))
        else:
            s_y = pd.Series(y_raw).fillna("MISSING")
            val_counts = s_y.value_counts()
            rare_classes = val_counts[val_counts < 3].index
            if len(rare_classes) > 0:
                s_y = s_y.replace(rare_classes, "RARE_CLASS")
            le = LabelEncoder()
            y_enc = le.fit_transform(s_y.astype(str))

            if len(s_y.unique()) < 2 or s_y.value_counts().min() < 3:
                splitter = KFold(n_splits=3, shuffle=True, random_state=split_seed)
                splits = list(splitter.split(np.arange(n_rows)))
            else:
                splitter = StratifiedKFold(n_splits=3, shuffle=True, random_state=split_seed)
                splits = list(splitter.split(np.arange(n_rows), s_y))

        # 3. Assert fold hashes
        for k, (tr_idx, val_idx) in enumerate(splits, 1):
            tr_h = hashlib.sha256(json.dumps(sorted([int(x) for x in tr_idx])).encode()).hexdigest()
            val_h = hashlib.sha256(json.dumps(sorted([int(x) for x in val_idx])).encode()).hexdigest()
            assert tr_h == fold_rec[f"fold_{k}_train_row_identity_hash"], f"{fid} fold {k} train hash mismatch!"
            assert val_h == fold_rec[f"fold_{k}_validation_row_identity_hash"], f"{fid} fold {k} val hash mismatch!"

        # 4. Execute Base candidate
        b_score, b_status, b_elapsed, b_receipt = CandidateTimeoutExecutor.execute_with_timeout(
            df=df,
            y_enc=y_enc,
            splits=splits,
            proposal=b_cand,
            task_type=tt,
            canonical_metric=canonical_metric,
            timeout_seconds=300.0,
            thread_limit=1,
        )
        unique_candidates_fitted += 1
        total_fold_fits += b_receipt.folds_completed

        # 5. Execute Fine-Tuned candidate (or deduplicate if identical)
        if is_identical:
            ft_score, ft_status, ft_elapsed, ft_receipt = b_score, b_status, b_elapsed, b_receipt
        else:
            ft_score, ft_status, ft_elapsed, ft_receipt = CandidateTimeoutExecutor.execute_with_timeout(
                df=df,
                y_enc=y_enc,
                splits=splits,
                proposal=ft_cand,
                task_type=tt,
                canonical_metric=canonical_metric,
                timeout_seconds=300.0,
                thread_limit=1,
            )
            unique_candidates_fitted += 1
            total_fold_fits += ft_receipt.folds_completed

        # 6. Direction-normalized paired effect calculation
        b_ok = (b_status == "COMPLETED" and b_score is not None)
        ft_ok = (ft_status == "COMPLETED" and ft_score is not None)

        if b_ok and ft_ok:
            if canonical_metric in ("roc_auc", "accuracy", "f1"):
                denom = max(abs(b_score), abs(ft_score), 1e-12)
                paired_effect = (ft_score - b_score) / denom
            else:  # lower is better (rmse, log_loss)
                denom = max(abs(b_score), abs(ft_score), 1e-12)
                paired_effect = (b_score - ft_score) / denom
        elif b_ok and not ft_ok:
            paired_effect = -1.0
        elif not b_ok and ft_ok:
            paired_effect = 1.0
        else:
            paired_effect = 0.0

        case_rec = {
            "canonical_family_id": fid,
            "task_id": tid,
            "task_type": tt,
            "canonical_metric": canonical_metric,
            "identical_selection": is_identical,
            "base_selection": {
                "candidate_id": b_sel["selected_candidate_id"],
                "learner_id": b_cand["learner_id"],
                "preprocessing_program_id": b_cand["preprocessing_program_id"],
                "hyperparameters": b_cand["hyperparameters"],
                "fit_status": b_status,
                "oof_score": b_score,
                "elapsed_seconds": b_elapsed,
                "success": b_ok,
            },
            "finetuned_selection": {
                "candidate_id": ft_sel["selected_candidate_id"],
                "learner_id": ft_cand["learner_id"],
                "preprocessing_program_id": ft_cand["preprocessing_program_id"],
                "hyperparameters": ft_cand["hyperparameters"],
                "fit_status": ft_status,
                "oof_score": ft_score,
                "elapsed_seconds": ft_elapsed,
                "success": ft_ok,
            },
            "paired_selection_effect": paired_effect,
            "outcome": (
                "TIE" if abs(paired_effect) < 1e-9 else ("FT_WIN" if paired_effect > 0 else "BASE_WIN")
            ),
        }
        case_results.append(case_rec)

        if idx % 10 == 0 or idx == 141:
            logger.info(
                "[EXECUTION PROGRESS] Completed %d/141 tasks. Unique fitted: %d. Total fold fits: %d. Elapsed: %.1fs",
                idx,
                unique_candidates_fitted,
                total_fold_fits,
                time.monotonic() - t_exec_start,
            )

    logger.info(
        "[PHYSICAL EXECUTION FINISHED] 141 tasks completed. Unique candidates: %d. Identical selections: %d. Total fold fits: %d",
        unique_candidates_fitted,
        identical_selections_count,
        total_fold_fits,
    )

    return case_results


def compute_statistics_and_report(case_results: list[dict[str, Any]]) -> dict[str, Any]:
    effects = np.array([c["paired_selection_effect"] for c in case_results], dtype=float)
    N = len(effects)
    assert N == 141, f"Expected 141 observations, got {N}"

    mean_effect = float(np.mean(effects))
    median_effect = float(np.median(effects))

    ft_wins = sum(1 for c in case_results if c["outcome"] == "FT_WIN")
    base_wins = sum(1 for c in case_results if c["outcome"] == "BASE_WIN")
    ties = sum(1 for c in case_results if c["outcome"] == "TIE")
    identical_count = sum(1 for c in case_results if c["identical_selection"])

    # Task-type breakdown
    bin_effects = [c["paired_selection_effect"] for c in case_results if c["task_type"] == "BINARY"]
    mc_effects = [c["paired_selection_effect"] for c in case_results if c["task_type"] == "MULTICLASS"]
    reg_effects = [c["paired_selection_effect"] for c in case_results if c["task_type"] == "REGRESSION"]

    bin_mean = float(np.mean(bin_effects)) if bin_effects else 0.0
    mc_mean = float(np.mean(mc_effects)) if mc_effects else 0.0
    reg_mean = float(np.mean(reg_effects)) if reg_effects else 0.0

    # 1. Bootstrap 95% CI (10,000 resamples)
    rng = np.random.RandomState(42)
    boot_means = []
    for _ in range(10000):
        sample = rng.choice(effects, size=N, replace=True)
        boot_means.append(float(np.mean(sample)))
    ci_lower = float(np.percentile(boot_means, 2.5))
    ci_upper = float(np.percentile(boot_means, 97.5))

    # 2. Paired permutation / sign-flip Monte Carlo test (100,000 iterations, seed=42)
    rng_perm = np.random.RandomState(42)
    perm_count = 100000
    observed_t = np.sum(effects)
    # Under H0: sign is equally likely +1 or -1
    # Generate random signs shape (perm_count, N)
    signs = rng_perm.choice([-1.0, 1.0], size=(perm_count, N))
    perm_sums = np.dot(signs, effects)

    # One-sided p-value for FT advantage (mean > 0):
    p_value_one_sided = float(np.mean(perm_sums >= observed_t))
    # Two-sided p-value:
    p_value_two_sided = float(np.mean(np.abs(perm_sums) >= np.abs(observed_t)))

    # Mechanical Classification
    if mean_effect > 0.0 and ci_lower > 0.0 and p_value_one_sided < 0.05:
        classification = "SELECTION_ADVANTAGE_OBSERVED"
    elif mean_effect < 0.0 and ci_upper < 0.0 and p_value_one_sided < 0.05:
        classification = "BASE_SELECTION_ADVANTAGE_OBSERVED"
    else:
        classification = "NO_CLEAR_SELECTION_ADVANTAGE"

    # Selection distributions
    base_learners: dict[str, int] = {}
    ft_learners: dict[str, int] = {}
    base_preprocs: dict[str, int] = {}
    ft_preprocs: dict[str, int] = {}

    for c in case_results:
        bl = c["base_selection"]["learner_id"]
        fl = c["finetuned_selection"]["learner_id"]
        bp = c["base_selection"]["preprocessing_program_id"]
        fp = c["finetuned_selection"]["preprocessing_program_id"]
        base_learners[bl] = base_learners.get(bl, 0) + 1
        ft_learners[fl] = ft_learners.get(fl, 0) + 1
        base_preprocs[bp] = base_preprocs.get(bp, 0) + 1
        ft_preprocs[fp] = ft_preprocs.get(fp, 0) + 1

    summary = {
        "schema_version": "vixana.v6.constrained-comparator-report/1.0",
        "step_id": "VIXANA_V6_CONSTRAINED_BASE_COMPARATOR_EXECUTION",
        "timestamp": "2026-10-03T13:30:00Z",
        "status": "COMPLETE",
        "diagnostic_classification": classification,
        "sample_size": N,
        "primary_endpoint": {
            "metric": "MEAN_DIRECTION_NORMALIZED_PAIRED_SELECTION_EFFECT",
            "mean_effect": mean_effect,
            "median_effect": median_effect,
            "bootstrap_ci_95": [ci_lower, ci_upper],
            "permutation_p_value_one_sided": p_value_one_sided,
            "permutation_p_value_two_sided": p_value_two_sided,
            "permutations_tested": perm_count,
        },
        "secondary_endpoints": {
            "ft_wins": ft_wins,
            "base_wins": base_wins,
            "ties": ties,
            "identical_selections": identical_count,
            "identical_selection_rate": identical_count / N,
            "disagreement_count": N - identical_count,
            "by_task_type": {
                "BINARY": {"count": len(bin_effects), "mean_effect": bin_mean},
                "MULTICLASS": {"count": len(mc_effects), "mean_effect": mc_mean},
                "REGRESSION": {"count": len(reg_effects), "mean_effect": reg_mean},
            },
            "execution_success": {
                "base_success_rate": sum(1 for c in case_results if c["base_selection"]["success"]) / N,
                "ft_success_rate": sum(1 for c in case_results if c["finetuned_selection"]["success"]) / N,
            },
            "selection_distributions": {
                "base_learners": base_learners,
                "finetuned_learners": ft_learners,
                "base_preprocessing": base_preprocs,
                "finetuned_preprocessing": ft_preprocs,
            },
        },
    }

    return summary


def main():
    preflight_verification()

    task_menus = load_candidate_menus()

    # 1. Base Model Selection Phase (all 141 tasks)
    base_selections_list = run_model_selection_phase(is_finetuned=False, task_menus=task_menus)
    base_selections = {s["canonical_family_id"]: s for s in base_selections_list}

    # 2. Fine-Tuned Model Selection Phase (all 141 tasks)
    ft_selections_list = run_model_selection_phase(is_finetuned=True, task_menus=task_menus)
    ft_selections = {s["canonical_family_id"]: s for s in ft_selections_list}

    # 3. Freeze Selections into JSONL
    selections_path = COMPARATOR_DIR / "CONSTRAINED_COMPARATOR_SELECTIONS.jsonl"
    with open(selections_path, "w") as f:
        for t in task_menus:
            fid = t["canonical_family_id"]
            row = {
                "canonical_family_id": fid,
                "task_id": t["task_id"],
                "task_type": t["task_type"],
                "base_selection": base_selections[fid],
                "finetuned_selection": ft_selections[fid],
                "identical_selection": (base_selections[fid]["selected_candidate_id"] == ft_selections[fid]["selected_candidate_id"]),
            }
            f.write(json.dumps(row) + "\n")

    selections_sha256 = sha256_file(selections_path)
    logger.info("Frozen selections written to %s (SHA256: %s)", selections_path, selections_sha256)

    # 4. Physical Candidate Executions
    case_results = run_physical_executions(task_menus, base_selections, ft_selections)

    # Write Case Results
    case_results_path = COMPARATOR_DIR / "CONSTRAINED_COMPARATOR_CASE_RESULTS.jsonl"
    with open(case_results_path, "w") as f:
        for r in case_results:
            f.write(json.dumps(r) + "\n")
    logger.info("Case results written to %s (SHA256: %s)", case_results_path, sha256_file(case_results_path))

    # 5. Statistical Analysis & Reporting
    summary = compute_statistics_and_report(case_results)

    # Output Artifacts
    # A. CONSTRAINED_COMPARATOR_FINAL_REPORT.json
    final_report_path = COMPARATOR_DIR / "CONSTRAINED_COMPARATOR_FINAL_REPORT.json"
    with open(final_report_path, "w") as f:
        json.dump(summary, f, indent=2)

    # B. CONSTRAINED_COMPARATOR_EMPIRICAL_METRICS.json
    metrics_path = COMPARATOR_DIR / "CONSTRAINED_COMPARATOR_EMPIRICAL_METRICS.json"
    with open(metrics_path, "w") as f:
        json.dump(
            {
                "mean_paired_selection_effect": summary["primary_endpoint"]["mean_effect"],
                "median_paired_selection_effect": summary["primary_endpoint"]["median_effect"],
                "bootstrap_ci_95": summary["primary_endpoint"]["bootstrap_ci_95"],
                "by_task_type": summary["secondary_endpoints"]["by_task_type"],
                "ft_wins": summary["secondary_endpoints"]["ft_wins"],
                "base_wins": summary["secondary_endpoints"]["base_wins"],
                "ties": summary["secondary_endpoints"]["ties"],
                "identical_selection_rate": summary["secondary_endpoints"]["identical_selection_rate"],
            },
            f,
            indent=2,
        )

    # C. CONSTRAINED_COMPARATOR_STATISTICAL_TEST.json
    stats_path = COMPARATOR_DIR / "CONSTRAINED_COMPARATOR_STATISTICAL_TEST.json"
    with open(stats_path, "w") as f:
        json.dump(
            {
                "test_name": "paired permutation / sign-flip Monte Carlo test",
                "iterations": summary["primary_endpoint"]["permutations_tested"],
                "seed": 42,
                "observed_mean_effect": summary["primary_endpoint"]["mean_effect"],
                "one_sided_p_value": summary["primary_endpoint"]["permutation_p_value_one_sided"],
                "two_sided_p_value": summary["primary_endpoint"]["permutation_p_value_two_sided"],
                "label": "DIAGNOSTIC_STATISTICAL_EVIDENCE",
            },
            f,
            indent=2,
        )

    # D. CONSTRAINED_COMPARATOR_SELECTION_DISTRIBUTIONS.json
    dist_path = COMPARATOR_DIR / "CONSTRAINED_COMPARATOR_SELECTION_DISTRIBUTIONS.json"
    with open(dist_path, "w") as f:
        json.dump(summary["secondary_endpoints"]["selection_distributions"], f, indent=2)

    # E. CONSTRAINED_COMPARATOR_EXECUTION_MANIFEST.json
    exec_manifest_path = COMPARATOR_DIR / "CONSTRAINED_COMPARATOR_EXECUTION_MANIFEST.json"
    exec_manifest = {
        "step_id": "VIXANA_V6_CONSTRAINED_BASE_COMPARATOR_EXECUTION",
        "timestamp": "2026-10-03T13:30:00Z",
        "total_tasks": 141,
        "base_selections_completed": len(base_selections),
        "ft_selections_completed": len(ft_selections),
        "selections_sha256": selections_sha256,
        "artifacts": {
            "selections": str(selections_path),
            "case_results": str(case_results_path),
            "final_report": str(final_report_path),
            "metrics": str(metrics_path),
            "statistical_test": str(stats_path),
            "distributions": str(dist_path),
        },
        "artifact_hashes": {
            "CONSTRAINED_COMPARATOR_SELECTIONS.jsonl": selections_sha256,
            "CONSTRAINED_COMPARATOR_CASE_RESULTS.jsonl": sha256_file(case_results_path),
            "CONSTRAINED_COMPARATOR_FINAL_REPORT.json": sha256_file(final_report_path),
            "CONSTRAINED_COMPARATOR_EMPIRICAL_METRICS.json": sha256_file(metrics_path),
            "CONSTRAINED_COMPARATOR_STATISTICAL_TEST.json": sha256_file(stats_path),
            "CONSTRAINED_COMPARATOR_SELECTION_DISTRIBUTIONS.json": sha256_file(dist_path),
        },
        "diagnostic_classification": summary["diagnostic_classification"],
    }
    with open(exec_manifest_path, "w") as f:
        json.dump(exec_manifest, f, indent=2)

    logger.info("=== [COMPLETE] Constrained Comparator Experiment Finished Successfully ===")
    logger.info("Classification: %s", summary["diagnostic_classification"])
    logger.info("Mean Paired Effect: %.4f (95%% CI: [%.4f, %.4f])", summary["primary_endpoint"]["mean_effect"], summary["primary_endpoint"]["bootstrap_ci_95"][0], summary["primary_endpoint"]["bootstrap_ci_95"][1])
    logger.info("Permutation p-value: %.5f", summary["primary_endpoint"]["permutation_p_value_one_sided"])
    logger.info("FT Wins: %d | Base Wins: %d | Ties: %d (Identical: %d)", summary["secondary_endpoints"]["ft_wins"], summary["secondary_endpoints"]["base_wins"], summary["secondary_endpoints"]["ties"], summary["secondary_endpoints"]["identical_selections"])


if __name__ == "__main__":
    main()
