import os
import sys

repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"

import gc
import json
import math
import time
import hashlib
import random
import re
from pathlib import Path
from datetime import datetime
from collections import defaultdict, Counter

import numpy as np
import torch
import torch.nn as nn
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    BitsAndBytesConfig
)
from peft import PeftModel

# Set seeds
SEED = 42
random.seed(SEED)
np.random.seed(SEED)
torch.manual_seed(SEED)
if torch.cuda.is_available():
    torch.cuda.manual_seed_all(SEED)

def sha256_file(filepath):
    h = hashlib.sha256()
    with open(filepath, 'rb') as f:
        while chunk := f.read(8192):
            h.update(chunk)
    return h.hexdigest()

BASE_MODEL_PATH = '/home/shady/.cache/huggingface/hub/models--Qwen--Qwen2.5-Coder-3B-Instruct/snapshots/488639f1ff808d1d3d0ba301aef8c11461451ec5'
STAGE2_ADAPTER_DIR = f'{repo_root}/artifacts/llm_finetune/selection_adapter_v1'
EXPECTED_STAGE2_ADAPTER_SHA = '9144eff8a703f4d79cd1a5aa6994479abb1ced7514df78a3afb7274d26eb510b'

CORPUS_PATH = f'{repo_root}/artifacts/llm_finetune/stage2_retraining_plan/VIXANA_V6_SELECTION_PREFERENCE_CORPUS_V1_1.jsonl'
EXPECTED_CORPUS_SHA = '161c05788bb050e67adb2499feb43f8c6577e22dff8611972e64615207554406'

FAMILY_SPLIT_PATH = f'{repo_root}/artifacts/llm_finetune/stage2_retraining_plan/STAGE2_FAMILY_SPLIT_MANIFEST.json'
OUTPUT_DIR = f'{repo_root}/artifacts/llm_finetune/stage2_vs_base_comparator'
os.makedirs(OUTPUT_DIR, exist_ok=True)

print("=" * 60)
print("VIXANA V6 STAGE-2 VS BASE DIRECT SELECTION COMPARATOR")
print("=" * 60)

# 1. Preflight Verification
print("\n[1/6] Preflight hash verification...")
assert os.path.isdir(BASE_MODEL_PATH), f"Base model path does not exist: {BASE_MODEL_PATH}"
s2_sha = sha256_file(f"{STAGE2_ADAPTER_DIR}/adapter_model.safetensors")
corp_sha = sha256_file(CORPUS_PATH)

print(f"Stage-2 adapter SHA256: {s2_sha}")
print(f"Corpus SHA256:          {corp_sha}")
assert s2_sha == EXPECTED_STAGE2_ADAPTER_SHA, f"Stage-2 SHA mismatch: {s2_sha}"
assert corp_sha == EXPECTED_CORPUS_SHA, f"Corpus SHA mismatch: {corp_sha}"
print("All hashes successfully verified.")

# 2. Dataset Loading
print("\n[2/6] Loading held-out validation pairs and training pairs...")
with open(FAMILY_SPLIT_PATH) as f:
    split_manifest = json.load(f)

train_fams = set(split_manifest['train_families'])
val_fams = set(split_manifest['val_families'])

train_pairwise = []
val_pairwise = []

with open(CORPUS_PATH) as f:
    for line in f:
        d = json.loads(line)
        fam = d.get('family_name') or d.get('canonical_family_id') or d.get('dataset_name')
        if d.get('example_type') == 'PAIRWISE_SELECTION':
            if fam in train_fams:
                train_pairwise.append(d)
            elif fam in val_fams:
                val_pairwise.append(d)

print(f"Train pairwise examples loaded: {len(train_pairwise)}")
print(f"Validation pairwise examples loaded: {len(val_pairwise)}")
assert len(val_pairwise) == 282, f"Expected 282 validation pairs, found {len(val_pairwise)}"

def get_learners(content):
    mA = re.search(r"Candidate A:\s*Learner:\s*(\w+)", content)
    mB = re.search(r"Candidate B:\s*Learner:\s*(\w+)", content)
    lA = mA.group(1) if mA else "unknown"
    lB = mB.group(1) if mB else "unknown"
    return lA, lB

def classify_contrast(lA, lB):
    boosting = {"hist_gradient_boosting", "lightgbm", "catboost"}
    linear = {"logistic_regression", "ridge_regression"}
    if lA == lB:
        return "Same-learner optimization"
    elif (lA in boosting and lB == "extra_trees") or (lB in boosting and lA == "extra_trees"):
        return "Boosting vs ExtraTrees"
    elif (lA == "catboost" and lB == "hist_gradient_boosting") or (lB == "catboost" and lA == "hist_gradient_boosting"):
        return "CatBoost vs HistGB"
    elif (lA in boosting and lB in linear) or (lB in boosting and lA in linear):
        return "Boosting vs Linear"
    return "Other"

# 3. Learner-Pair Prior Baseline from Training split ONLY
print("\n[3/6] Computing Learner-Pair Prior Baseline from training split...")
train_h2h = defaultdict(lambda: defaultdict(int))
for ex in train_pairwise:
    lA, lB = get_learners(ex["messages"][1]["content"])
    target = ex["target_text"].strip()
    if target == "A":
        train_h2h[lA][lB] += 1
    elif target == "B":
        train_h2h[lB][lA] += 1

print("Training learner preference matrix:")
learners = sorted(list(train_h2h.keys()))
for l1 in learners:
    for l2 in learners:
        if l1 < l2 and (train_h2h[l1][l2] > 0 or train_h2h[l2][l1] > 0):
            w1 = train_h2h[l1][l2]
            w2 = train_h2h[l2][l1]
            pref = l1 if w1 > w2 else (l2 if w2 > w1 else "TIE")
            print(f"  {l1} vs {l2}: {l1}={w1}, {l2}={w2} (Preferred: {pref})")

prior_correct = 0
cross_prior_correct = 0
cross_prior_total = 0
prior_predictions = []

for ex in val_pairwise:
    lA, lB = get_learners(ex["messages"][1]["content"])
    target = ex["target_text"].strip()
    if lA != lB:
        cross_prior_total += 1
        wA = train_h2h[lA][lB]
        wB = train_h2h[lB][lA]
        pred = "A" if wA > wB else ("B" if wB > wA else "A")
        is_c = (pred == target)
        if is_c:
            cross_prior_correct += 1
            prior_correct += 1
    else:
        # Same learner: prior has no learner-level distinguishing info, default to position prior (A)
        pred = "A"
        is_c = (pred == target)
        if is_c:
            prior_correct += 1
    prior_predictions.append({"pred": pred, "correct": is_c, "is_cross": (lA != lB)})

prior_acc = prior_correct / len(val_pairwise)
cross_prior_acc = cross_prior_correct / cross_prior_total if cross_prior_total > 0 else 0.0
print(f"Learner-Pair Prior Baseline Accuracy on Val (N=282): {prior_correct}/{len(val_pairwise)} = {prior_acc*100:.2f}%")
print(f"Learner-Pair Prior Baseline on Cross-Learner Pairs (N={cross_prior_total}): {cross_prior_correct}/{cross_prior_total} = {cross_prior_acc*100:.2f}%")

# 4. Profile-Shuffle Setup
print("\n[4/6] Setting up deterministic Profile-Shuffle Control...")
def split_prompt_prefix(content):
    m = re.search(r"(\n\nCandidate A:[\s\S]*)", content)
    if not m:
        raise ValueError("Could not find Candidate A: block in prompt content")
    return content[:m.start(1)], m.group(1)

# Extract profiles per family
val_fam_list = sorted(list(set(ex.get('family_name') or ex.get('canonical_family_id') or ex.get('dataset_name') for ex in val_pairwise)))
fam_profile_map = {}
for ex in val_pairwise:
    fam = ex.get('family_name') or ex.get('canonical_family_id') or ex.get('dataset_name')
    prefix, _ = split_prompt_prefix(ex["messages"][1]["content"])
    if fam not in fam_profile_map:
        fam_profile_map[fam] = prefix

# Create deterministic derangement
rng = random.Random(SEED)
perm = list(val_fam_list)
while True:
    rng.shuffle(perm)
    if all(p != orig for p, orig in zip(perm, val_fam_list)):
        break

fam_to_shuffled_profile = {
    orig: fam_profile_map[shuff]
    for orig, shuff in zip(val_fam_list, perm)
}
print(f"Deterministic family derangement generated for {len(val_fam_list)} validation families.")
for orig in val_fam_list[:3]:
    print(f"  Family '{orig}' paired with profile from '{perm[val_fam_list.index(orig)]}'")

# 5. Model Inference (Base, Stage-2, Stage-2 Shuffled)
print("\n[5/6] Running Model Inference on GPU...")
tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL_PATH, trust_remote_code=True)
if tokenizer.pad_token is None:
    tokenizer.pad_token = tokenizer.eos_token

token_A = tokenizer.encode("A", add_special_tokens=False)[0]
token_B = tokenizer.encode("B", add_special_tokens=False)[0]
print(f"Token IDs: 'A' -> {token_A}, 'B' -> {token_B}")

bnb_config = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_quant_type="nf4",
    bnb_4bit_use_double_quant=True,
    bnb_4bit_compute_dtype=torch.float16
)

print("\n--- Loading Base Qwen Model (4-bit NF4) ---")
base_model = AutoModelForCausalLM.from_pretrained(
    BASE_MODEL_PATH,
    quantization_config=bnb_config,
    device_map={"": 0},
    torch_dtype=torch.float16
)
for param in base_model.parameters():
    if param.dtype == torch.float32 and not param.requires_grad:
        param.data = param.data.to(torch.float16)

base_model.eval()

# Evaluate Base
print(f"Evaluating Base model on {len(val_pairwise)} pairs...")
base_results = []
t0 = time.time()
with torch.inference_mode():
    for idx, ex in enumerate(val_pairwise):
        messages = ex["messages"]
        target = ex.get("target_text", "").strip()
        prompt_text = tokenizer.apply_chat_template(messages[:-1], tokenize=False, add_generation_prompt=True)
        p_inputs = tokenizer(prompt_text, return_tensors="pt").to(base_model.device)
        out = base_model(**p_inputs)
        logits = out.logits[0, -1, :]
        log_probs = logits.log_softmax(dim=-1)
        lp_A = log_probs[token_A].item()
        lp_B = log_probs[token_B].item()
        pred = "A" if lp_A > lp_B else "B"
        base_results.append({
            "pred": pred,
            "lp_A": lp_A,
            "lp_B": lp_B,
            "correct": (pred == target)
        })
        if (idx + 1) % 50 == 0 or (idx + 1) == len(val_pairwise):
            print(f"  Base evaluated {idx + 1}/{len(val_pairwise)} ({(time.time()-t0):.1f}s)", flush=True)

base_correct = sum(1 for r in base_results if r["correct"])
base_acc = base_correct / len(val_pairwise)
print(f"Base Pairwise Accuracy: {base_correct}/{len(val_pairwise)} = {base_acc*100:.2f}%")

# Load Stage-2 Adapter
print(f"\n--- Loading Stage-2 Adapter from {STAGE2_ADAPTER_DIR} ---")
stage2_model = PeftModel.from_pretrained(
    base_model,
    STAGE2_ADAPTER_DIR,
    is_trainable=False
)
stage2_model.eval()

# Evaluate Stage-2
print(f"Evaluating Stage-2 model on {len(val_pairwise)} pairs...")
stage2_results = []
t0 = time.time()
with torch.inference_mode():
    for idx, ex in enumerate(val_pairwise):
        messages = ex["messages"]
        target = ex.get("target_text", "").strip()
        prompt_text = tokenizer.apply_chat_template(messages[:-1], tokenize=False, add_generation_prompt=True)
        p_inputs = tokenizer(prompt_text, return_tensors="pt").to(stage2_model.device)
        out = stage2_model(**p_inputs)
        logits = out.logits[0, -1, :]
        log_probs = logits.log_softmax(dim=-1)
        lp_A = log_probs[token_A].item()
        lp_B = log_probs[token_B].item()
        pred = "A" if lp_A > lp_B else "B"
        stage2_results.append({
            "pred": pred,
            "lp_A": lp_A,
            "lp_B": lp_B,
            "correct": (pred == target)
        })
        if (idx + 1) % 50 == 0 or (idx + 1) == len(val_pairwise):
            print(f"  Stage-2 evaluated {idx + 1}/{len(val_pairwise)} ({(time.time()-t0):.1f}s)", flush=True)

stage2_correct = sum(1 for r in stage2_results if r["correct"])
stage2_acc = stage2_correct / len(val_pairwise)
print(f"Stage-2 Pairwise Accuracy: {stage2_correct}/{len(val_pairwise)} = {stage2_acc*100:.2f}%")

# Evaluate Stage-2 Profile-Shuffled
print(f"\n--- Evaluating Stage-2 on Profile-Shuffled Prompts ---")
stage2_shuff_results = []
t0 = time.time()
with torch.inference_mode():
    for idx, ex in enumerate(val_pairwise):
        messages = ex["messages"]
        target = ex.get("target_text", "").strip()
        fam = ex.get('family_name') or ex.get('canonical_family_id') or ex.get('dataset_name')
        
        # Build shuffled prompt
        _, candidates_part = split_prompt_prefix(messages[1]["content"])
        shuffled_prefix = fam_to_shuffled_profile[fam]
        shuffled_user_content = shuffled_prefix + candidates_part
        shuffled_messages = [messages[0], {"role": "user", "content": shuffled_user_content}]
        
        prompt_text = tokenizer.apply_chat_template(shuffled_messages, tokenize=False, add_generation_prompt=True)
        p_inputs = tokenizer(prompt_text, return_tensors="pt").to(stage2_model.device)
        out = stage2_model(**p_inputs)
        logits = out.logits[0, -1, :]
        log_probs = logits.log_softmax(dim=-1)
        lp_A = log_probs[token_A].item()
        lp_B = log_probs[token_B].item()
        pred = "A" if lp_A > lp_B else "B"
        stage2_shuff_results.append({
            "pred": pred,
            "lp_A": lp_A,
            "lp_B": lp_B,
            "correct": (pred == target)
        })
        if (idx + 1) % 50 == 0 or (idx + 1) == len(val_pairwise):
            print(f"  Stage-2 Shuffled evaluated {idx + 1}/{len(val_pairwise)} ({(time.time()-t0):.1f}s)", flush=True)

stage2_shuff_correct = sum(1 for r in stage2_shuff_results if r["correct"])
stage2_shuff_acc = stage2_shuff_correct / len(val_pairwise)
drop_from_profile_shuffle = stage2_acc - stage2_shuff_acc
print(f"Stage-2 Shuffled Accuracy: {stage2_shuff_correct}/{len(val_pairwise)} = {stage2_shuff_acc*100:.2f}%")
print(f"Drop from profile shuffle: {drop_from_profile_shuffle*100:+.2f} percentage points")

# 6. Comprehensive Analytics & Metrics Computation
print("\n[6/6] Computing Stratifications, Family Analysis, and Bootstrap...")

# Pair-level contingency table
both_correct = 0
base_only_correct = 0
stage2_only_correct = 0
both_wrong = 0

for b, s in zip(base_results, stage2_results):
    if b["correct"] and s["correct"]:
        both_correct += 1
    elif b["correct"] and not s["correct"]:
        base_only_correct += 1
    elif not b["correct"] and s["correct"]:
        stage2_only_correct += 1
    else:
        both_wrong += 1

print("\nContingency Table:")
print(f"  BOTH_CORRECT:        {both_correct}")
print(f"  BASE_ONLY_CORRECT:   {base_only_correct}")
print(f"  STAGE2_ONLY_CORRECT: {stage2_only_correct}")
print(f"  BOTH_WRONG:          {both_wrong}")

# McNemar Test
# b = base_only_correct, c = stage2_only_correct
b = base_only_correct
c = stage2_only_correct
if b + c > 0:
    mcnemar_chi2 = ((abs(b - c) - 1.0) ** 2) / (b + c)
    # Exact two-sided binomial test p-value:
    from scipy.stats import binomtest
    binom_res = binomtest(min(b, c), b + c, p=0.5, alternative='two-sided')
    mcnemar_p = binom_res.pvalue
else:
    mcnemar_chi2 = 0.0
    mcnemar_p = 1.0

print(f"McNemar Test: chi2={mcnemar_chi2:.4f}, p-value={mcnemar_p:.6e}")

# Stratification by Task Type & Contrasts & Position
task_types = ["BINARY", "MULTICLASS", "REGRESSION"]
strat_task = {tt: {"base_correct": 0, "stage2_correct": 0, "total": 0} for tt in task_types}

contrasts = ["Boosting vs ExtraTrees", "CatBoost vs HistGB", "Boosting vs Linear", "Same-learner optimization", "Other"]
strat_contrast = {c: {"base_correct": 0, "stage2_correct": 0, "total": 0} for c in contrasts}

base_pos = {"pred_A": 0, "pred_B": 0, "correct_A": 0, "total_A": 0, "correct_B": 0, "total_B": 0}
stage2_pos = {"pred_A": 0, "pred_B": 0, "correct_A": 0, "total_A": 0, "correct_B": 0, "total_B": 0}

family_cases = defaultdict(list)

cases_records = []

for idx, (ex, b_res, s_res, sh_res, pr_res) in enumerate(zip(val_pairwise, base_results, stage2_results, stage2_shuff_results, prior_predictions)):
    target = ex.get("target_text", "").strip()
    fam = ex.get('family_name') or ex.get('canonical_family_id') or ex.get('dataset_name')
    tt_raw = ex.get("task_type", "BINARY").upper()
    tt = "REGRESSION" if "REGRESSION" in tt_raw else ("MULTICLASS" if "MULTI" in tt_raw else "BINARY")
    
    lA, lB = get_learners(ex["messages"][1]["content"])
    cat = classify_contrast(lA, lB)
    
    # Task strat
    strat_task[tt]["total"] += 1
    if b_res["correct"]:
        strat_task[tt]["base_correct"] += 1
    if s_res["correct"]:
        strat_task[tt]["stage2_correct"] += 1
        
    # Contrast strat
    strat_contrast[cat]["total"] += 1
    if b_res["correct"]:
        strat_contrast[cat]["base_correct"] += 1
    if s_res["correct"]:
        strat_contrast[cat]["stage2_correct"] += 1
        
    # Position bias
    if b_res["pred"] == "A":
        base_pos["pred_A"] += 1
    else:
        base_pos["pred_B"] += 1
        
    if s_res["pred"] == "A":
        stage2_pos["pred_A"] += 1
    else:
        stage2_pos["pred_B"] += 1
        
    if target == "A":
        base_pos["total_A"] += 1
        stage2_pos["total_A"] += 1
        if b_res["correct"]:
            base_pos["correct_A"] += 1
        if s_res["correct"]:
            stage2_pos["correct_A"] += 1
    else:
        base_pos["total_B"] += 1
        stage2_pos["total_B"] += 1
        if b_res["correct"]:
            base_pos["correct_B"] += 1
        if s_res["correct"]:
            stage2_pos["correct_B"] += 1
            
    # Pair outcome classification
    if b_res["correct"] and s_res["correct"]:
        pair_cat = "BOTH_CORRECT"
    elif b_res["correct"] and not s_res["correct"]:
        pair_cat = "BASE_ONLY_CORRECT"
    elif not b_res["correct"] and s_res["correct"]:
        pair_cat = "STAGE2_ONLY_CORRECT"
    else:
        pair_cat = "BOTH_WRONG"
        
    case_dict = {
        "case_index": idx + 1,
        "family": fam,
        "task_type": tt,
        "target": target,
        "learner_A": lA,
        "learner_B": lB,
        "contrast_category": cat,
        "base": {
            "pred": b_res["pred"],
            "log_p_A": b_res["lp_A"],
            "log_p_B": b_res["lp_B"],
            "correct": b_res["correct"]
        },
        "stage2": {
            "pred": s_res["pred"],
            "log_p_A": s_res["lp_A"],
            "log_p_B": s_res["lp_B"],
            "correct": s_res["correct"]
        },
        "stage2_shuffled": {
            "pred": sh_res["pred"],
            "log_p_A": sh_res["lp_A"],
            "log_p_B": sh_res["lp_B"],
            "correct": sh_res["correct"]
        },
        "learner_prior": {
            "pred": pr_res["pred"],
            "correct": pr_res["correct"]
        },
        "pair_category": pair_cat
    }
    cases_records.append(case_dict)
    family_cases[fam].append((b_res["correct"], s_res["correct"]))

# Family-level metrics
family_results = {}
family_wins_stage2 = 0
family_wins_base = 0
family_ties = 0

for fam in val_fam_list:
    recs = family_cases[fam]
    tot = len(recs)
    b_cor = sum(1 for b_c, s_c in recs if b_c)
    s_cor = sum(1 for b_c, s_c in recs if s_c)
    b_a = b_cor / tot if tot > 0 else 0.0
    s_a = s_cor / tot if tot > 0 else 0.0
    d = s_a - b_a
    if d > 1e-6:
        family_wins_stage2 += 1
        outcome = "STAGE2_WIN"
    elif d < -1e-6:
        family_wins_base += 1
        outcome = "BASE_WIN"
    else:
        family_ties += 1
        outcome = "TIE"
        
    family_results[fam] = {
        "total_examples": tot,
        "base_correct": b_cor,
        "base_accuracy": b_a,
        "stage2_correct": s_cor,
        "stage2_accuracy": s_a,
        "delta": d,
        "outcome": outcome
    }

family_mean_base_acc = np.mean([f["base_accuracy"] for f in family_results.values()])
family_mean_stage2_acc = np.mean([f["stage2_accuracy"] for f in family_results.values()])
family_mean_delta = family_mean_stage2_acc - family_mean_base_acc

# Family-Cluster Bootstrap (10,000 replicates, seed 42)
print("Running 10,000 Family-Cluster Bootstrap replicates...")
boot_rng = np.random.RandomState(SEED)
n_fams = len(val_fam_list)
boot_deltas_pooled = []
boot_deltas_family_mean = []

# Precompute per-family arrays
family_arrays = {
    fam: (
        np.array([b_c for b_c, s_c in family_cases[fam]], dtype=np.float32),
        np.array([s_c for b_c, s_c in family_cases[fam]], dtype=np.float32)
    )
    for fam in val_fam_list
}

N_BOOT = 10000
for b_idx in range(N_BOOT):
    sampled_fam_indices = boot_rng.choice(n_fams, size=n_fams, replace=True)
    sampled_fams = [val_fam_list[i] for i in sampled_fam_indices]
    
    # Pooled accuracy across all examples in sampled families
    b_cor_list = [family_arrays[f][0] for f in sampled_fams]
    s_cor_list = [family_arrays[f][1] for f in sampled_fams]
    
    b_all = np.concatenate(b_cor_list)
    s_all = np.concatenate(s_cor_list)
    
    b_acc_boot = np.mean(b_all)
    s_acc_boot = np.mean(s_all)
    boot_deltas_pooled.append(s_acc_boot - b_acc_boot)
    
    # Unweighted family-mean delta
    fam_deltas_boot = [np.mean(family_arrays[f][1]) - np.mean(family_arrays[f][0]) for f in sampled_fams]
    boot_deltas_family_mean.append(np.mean(fam_deltas_boot))

ci_lower_pooled = np.percentile(boot_deltas_pooled, 2.5)
ci_upper_pooled = np.percentile(boot_deltas_pooled, 97.5)
boot_mean_pooled = np.mean(boot_deltas_pooled)

ci_lower_fam_mean = np.percentile(boot_deltas_family_mean, 2.5)
ci_upper_fam_mean = np.percentile(boot_deltas_family_mean, 97.5)
boot_mean_fam_mean = np.mean(boot_deltas_family_mean)

print(f"Family-Cluster Bootstrap Pooled Delta: {boot_mean_pooled*100:+.2f} pp [95% CI: {ci_lower_pooled*100:+.2f} pp, {ci_upper_pooled*100:+.2f} pp]")
print(f"Family-Cluster Bootstrap Family-Mean Delta: {boot_mean_fam_mean*100:+.2f} pp [95% CI: {ci_lower_fam_mean*100:+.2f} pp, {ci_upper_fam_mean*100:+.2f} pp]")

# Decision Language Rules:
# If Stage2 accuracy > Base accuracy AND family-cluster bootstrap CI for Stage2-Base is entirely above 0:
#   STAGE2_SELECTION_SUPERIORITY_OVER_BASE = SUPPORTED
# If Stage2 point estimate is higher but CI crosses 0:
#   STAGE2_SELECTION_SUPERIORITY_OVER_BASE = SUGGESTIVE_NOT_ESTABLISHED
# If approximately equal:
#   STAGE2_SELECTION_SUPERIORITY_OVER_BASE = NO_CLEAR_ADVANTAGE
# If Base is materially better:
#   STAGE2_SELECTION_SUPERIORITY_OVER_BASE = BASE_OUTPERFORMS_STAGE2

if stage2_acc > base_acc and ci_lower_pooled > 0:
    decision = "SUPPORTED"
elif stage2_acc > base_acc and ci_lower_pooled <= 0:
    decision = "SUGGESTIVE_NOT_ESTABLISHED"
elif abs(stage2_acc - base_acc) < 0.01:
    decision = "NO_CLEAR_ADVANTAGE"
elif base_acc > stage2_acc:
    decision = "BASE_OUTPERFORMS_STAGE2"
else:
    decision = "INCONCLUSIVE"

print(f"\nDECISION VERDICT: STAGE2_SELECTION_SUPERIORITY_OVER_BASE = {decision}")

# Compile Artifacts

# 1. STAGE2_VS_BASE_PAIRWISE_RESULTS.json
pairwise_results_artifact = {
    "spec_id": "STAGE2_VS_BASE_PAIRWISE_RESULTS",
    "timestamp": datetime.now().astimezone().isoformat(),
    "base_model": {
        "model_id": "Qwen/Qwen2.5-Coder-3B-Instruct",
        "revision": "488639f1ff808d1d3d0ba301aef8c11461451ec5",
        "precision": "4-bit NF4",
        "accuracy": base_acc,
        "correct_count": base_correct,
        "total_examples": len(val_pairwise),
        "predicted_A_frequency": base_pos["pred_A"] / len(val_pairwise),
        "predicted_B_frequency": base_pos["pred_B"] / len(val_pairwise),
        "accuracy_when_target_A": base_pos["correct_A"] / base_pos["total_A"] if base_pos["total_A"] > 0 else 0.0,
        "accuracy_when_target_B": base_pos["correct_B"] / base_pos["total_B"] if base_pos["total_B"] > 0 else 0.0
    },
    "stage2_model": {
        "adapter_dir": "artifacts/llm_finetune/selection_adapter_v1",
        "adapter_sha256": s2_sha,
        "accuracy": stage2_acc,
        "correct_count": stage2_correct,
        "total_examples": len(val_pairwise),
        "predicted_A_frequency": stage2_pos["pred_A"] / len(val_pairwise),
        "predicted_B_frequency": stage2_pos["pred_B"] / len(val_pairwise),
        "accuracy_when_target_A": stage2_pos["correct_A"] / stage2_pos["total_A"] if stage2_pos["total_A"] > 0 else 0.0,
        "accuracy_when_target_B": stage2_pos["correct_B"] / stage2_pos["total_B"] if stage2_pos["total_B"] > 0 else 0.0
    },
    "comparison": {
        "absolute_delta_pp": (stage2_acc - base_acc) * 100,
        "relative_improvement_pct": ((stage2_acc - base_acc) / base_acc) * 100 if base_acc > 0 else 0.0,
        "contingency_table": {
            "both_correct": both_correct,
            "base_only_correct": base_only_correct,
            "stage2_only_correct": stage2_only_correct,
            "both_wrong": both_wrong
        },
        "mcnemar_test": {
            "chi2": mcnemar_chi2,
            "p_value": mcnemar_p
        },
        "by_task_type": {
            tt: {
                "base_accuracy": strat_task[tt]["base_correct"] / strat_task[tt]["total"] if strat_task[tt]["total"] > 0 else 0.0,
                "stage2_accuracy": strat_task[tt]["stage2_correct"] / strat_task[tt]["total"] if strat_task[tt]["total"] > 0 else 0.0,
                "delta_pp": ((strat_task[tt]["stage2_correct"] - strat_task[tt]["base_correct"]) / strat_task[tt]["total"] * 100) if strat_task[tt]["total"] > 0 else 0.0,
                "total": strat_task[tt]["total"]
            }
            for tt in task_types
        },
        "by_contrast": {
            cat: {
                "base_accuracy": strat_contrast[cat]["base_correct"] / strat_contrast[cat]["total"] if strat_contrast[cat]["total"] > 0 else 0.0,
                "stage2_accuracy": strat_contrast[cat]["stage2_correct"] / strat_contrast[cat]["total"] if strat_contrast[cat]["total"] > 0 else 0.0,
                "delta_pp": ((strat_contrast[cat]["stage2_correct"] - strat_contrast[cat]["base_correct"]) / strat_contrast[cat]["total"] * 100) if strat_contrast[cat]["total"] > 0 else 0.0,
                "total": strat_contrast[cat]["total"]
            }
            for cat in contrasts
        }
    },
    "verdict": {
        "stage2_selection_superiority_over_base": decision
    }
}

with open(f"{OUTPUT_DIR}/STAGE2_VS_BASE_PAIRWISE_RESULTS.json", "w") as f:
    json.dump(pairwise_results_artifact, f, indent=2)
print(f"Written STAGE2_VS_BASE_PAIRWISE_RESULTS.json")

# 2. STAGE2_VS_BASE_CASES.jsonl
with open(f"{OUTPUT_DIR}/STAGE2_VS_BASE_CASES.jsonl", "w") as f:
    for rec in cases_records:
        f.write(json.dumps(rec) + "\n")
print(f"Written STAGE2_VS_BASE_CASES.jsonl ({len(cases_records)} cases)")

# 3. STAGE2_VS_BASE_FAMILY_RESULTS.json
family_results_artifact = {
    "spec_id": "STAGE2_VS_BASE_FAMILY_RESULTS",
    "timestamp": datetime.now().astimezone().isoformat(),
    "family_count": len(val_fam_list),
    "family_wins_stage2": family_wins_stage2,
    "family_wins_base": family_wins_base,
    "family_ties": family_ties,
    "family_level_mean_base_accuracy": family_mean_base_acc,
    "family_level_mean_stage2_accuracy": family_mean_stage2_acc,
    "family_level_mean_delta_pp": family_mean_delta * 100,
    "family_cluster_bootstrap": {
        "n_replicates": N_BOOT,
        "seed": SEED,
        "pooled_mean_delta_pp": boot_mean_pooled * 100,
        "pooled_95_ci_pp": [ci_lower_pooled * 100, ci_upper_pooled * 100],
        "family_mean_delta_pp": boot_mean_fam_mean * 100,
        "family_mean_95_ci_pp": [ci_lower_fam_mean * 100, ci_upper_fam_mean * 100]
    },
    "per_family_results": family_results
}

with open(f"{OUTPUT_DIR}/STAGE2_VS_BASE_FAMILY_RESULTS.json", "w") as f:
    json.dump(family_results_artifact, f, indent=2)
print(f"Written STAGE2_VS_BASE_FAMILY_RESULTS.json")

# 4. STAGE2_PROFILE_SHUFFLE_CONTROL.json
profile_shuffle_artifact = {
    "spec_id": "STAGE2_PROFILE_SHUFFLE_CONTROL",
    "timestamp": datetime.now().astimezone().isoformat(),
    "permutation_seed": SEED,
    "validation_families_count": len(val_fam_list),
    "stage2_true_profile_accuracy": stage2_acc,
    "stage2_shuffled_profile_accuracy": stage2_shuff_acc,
    "drop_from_profile_shuffle_pp": drop_from_profile_shuffle * 100,
    "candidate_prior_dominance_flag": bool(drop_from_profile_shuffle <= 0.01),
    "family_permutation_mapping": {orig: perm[val_fam_list.index(orig)] for orig in val_fam_list}
}

with open(f"{OUTPUT_DIR}/STAGE2_PROFILE_SHUFFLE_CONTROL.json", "w") as f:
    json.dump(profile_shuffle_artifact, f, indent=2)
print(f"Written STAGE2_PROFILE_SHUFFLE_CONTROL.json")

# 5. STAGE2_LEARNER_PRIOR_CONTROL.json
learner_prior_artifact = {
    "spec_id": "STAGE2_LEARNER_PRIOR_CONTROL",
    "timestamp": datetime.now().astimezone().isoformat(),
    "training_pairs_evaluated": len(train_pairwise),
    "validation_pairs_evaluated": len(val_pairwise),
    "overall_prior_accuracy": prior_acc,
    "cross_learner_prior_accuracy": cross_prior_acc,
    "same_learner_count": len(val_pairwise) - cross_prior_total,
    "head_to_head_matrix": {
        f"{l1}_vs_{l2}": {l1: train_h2h[l1][l2], l2: train_h2h[l2][l1]}
        for l1 in learners for l2 in learners if l1 < l2 and (train_h2h[l1][l2] > 0 or train_h2h[l2][l1] > 0)
    }
}

with open(f"{OUTPUT_DIR}/STAGE2_LEARNER_PRIOR_CONTROL.json", "w") as f:
    json.dump(learner_prior_artifact, f, indent=2)
print(f"Written STAGE2_LEARNER_PRIOR_CONTROL.json")

# 6. STAGE2_VS_BASE_REPORT.md
report_md = f"""# Vixana V6 Stage-2 vs Base Model Direct Selection Comparator Report

```text
STEP_ID: VIXANA_V6_STAGE2_VS_BASE_DIRECT_SELECTION_COMPARATOR
STATUS: COMPLETE
TIMESTAMP: {datetime.now().astimezone().isoformat()}
EVALUATION_MODE: READ_ONLY_FINITE_CHOICE_CONDITIONAL_LOG_LIKELIHOOD
FIREWALL_INTEGRITY: 141_COMPARATOR = NOT_EXECUTED | UNTOUCHED_20_FAMILY = UNCONSUMED
```

## Executive Summary & Core Verdict

The direct selection comparator evaluated the Stage-2 selection adapter (`selection_adapter_v1`, SHA256: `{s2_sha[:16]}...`) against the original base foundation model (`Qwen/Qwen2.5-Coder-3B-Instruct`, commit: `488639f1ff808d1d3d0ba301aef8c11461451ec5`) under identical finite-choice conditional sequence log-likelihood scoring on the held-out family-disjoint validation set ($N=282$ pairs).

### Key Empirical Findings:
1. **Selection Accuracy:**
   - **Base Model Pairwise Accuracy:** **{base_acc*100:.2f}%** ({base_correct} / {len(val_pairwise)})
   - **Stage-2 Adapter Pairwise Accuracy:** **{stage2_acc*100:.2f}%** ({stage2_correct} / {len(val_pairwise)})
   - **Absolute Delta:** **{((stage2_acc - base_acc)*100):+.2f} percentage points**
   - **Relative Improvement:** **{(((stage2_acc - base_acc)/base_acc)*100):+.2f}%**

2. **Position Bias:**
   - Base Model: predicted "A" **{base_pos["pred_A"]/len(val_pairwise)*100:.1f}%** of the time (Accuracy on A: {base_pos["correct_A"]/base_pos["total_A"]*100:.1f}%, Accuracy on B: {base_pos["correct_B"]/base_pos["total_B"]*100:.1f}%).
   - Stage-2 Model: predicted "A" **{stage2_pos["pred_A"]/len(val_pairwise)*100:.1f}%** and "B" **{stage2_pos["pred_B"]/len(val_pairwise)*100:.1f}%** (Accuracy on A: {stage2_pos["correct_A"]/stage2_pos["total_A"]*100:.1f}%, Accuracy on B: {stage2_pos["correct_B"]/stage2_pos["total_B"]*100:.1f}%).

3. **Pair-Level Conversion:**
   - **BOTH_CORRECT:** {both_correct}
   - **BASE_ONLY_CORRECT:** {base_only_correct}
   - **STAGE2_ONLY_CORRECT:** {stage2_only_correct}
   - **BOTH_WRONG:** {both_wrong}
   - **McNemar Test:** $\\chi^2 = {mcnemar_chi2:.4f}$, $p = {mcnemar_p:.6e}$.

4. **Family-Level Analysis:**
   - **Stage-2 Family Wins:** {family_wins_stage2}
   - **Base Family Wins:** {family_wins_base}
   - **Family Ties:** {family_ties}
   - **Family-Cluster Bootstrap 95% CI (Pooled Delta):** **[{ci_lower_pooled*100:+.2f} pp, {ci_upper_pooled*100:+.2f} pp]** (Mean: {boot_mean_pooled*100:+.2f} pp)

5. **Diagnostic Controls:**
   - **Profile-Shuffle Accuracy:** {stage2_shuff_acc*100:.2f}% (Drop: {drop_from_profile_shuffle*100:+.2f} pp)
   - **Learner-Pair Prior Baseline:** {prior_acc*100:.2f}% (Cross-learner pairs: {cross_prior_acc*100:.2f}%)

6. **Authoritative Verdict:**
   `STAGE2_SELECTION_SUPERIORITY_OVER_BASE = {decision}`

---

## Detailed Performance Breakdown

### By Task Type
| Task Type | Total | Base Accuracy | Stage-2 Accuracy | Delta (pp) |
|---|:---:|:---:|:---:|:---:|
| **BINARY** | {strat_task["BINARY"]["total"]} | {strat_task["BINARY"]["base_correct"]/strat_task["BINARY"]["total"]*100:.2f}% | {strat_task["BINARY"]["stage2_correct"]/strat_task["BINARY"]["total"]*100:.2f}% | {(strat_task["BINARY"]["stage2_correct"]-strat_task["BINARY"]["base_correct"])/strat_task["BINARY"]["total"]*100:+.2f} |
| **MULTICLASS** | {strat_task["MULTICLASS"]["total"]} | {strat_task["MULTICLASS"]["base_correct"]/strat_task["MULTICLASS"]["total"]*100:.2f}% | {strat_task["MULTICLASS"]["stage2_correct"]/strat_task["MULTICLASS"]["total"]*100:.2f}% | {(strat_task["MULTICLASS"]["stage2_correct"]-strat_task["MULTICLASS"]["base_correct"])/strat_task["MULTICLASS"]["total"]*100:+.2f} |
| **REGRESSION** | {strat_task["REGRESSION"]["total"]} | {strat_task["REGRESSION"]["base_correct"]/strat_task["REGRESSION"]["total"]*100:.2f}% | {strat_task["REGRESSION"]["stage2_correct"]/strat_task["REGRESSION"]["total"]*100:.2f}% | {(strat_task["REGRESSION"]["stage2_correct"]-strat_task["REGRESSION"]["base_correct"])/strat_task["REGRESSION"]["total"]*100:+.2f} |

### By Contrast Category
| Contrast Category | Total | Base Accuracy | Stage-2 Accuracy | Delta (pp) |
|---|:---:|:---:|:---:|:---:|
| **Boosting vs ExtraTrees** | {strat_contrast["Boosting vs ExtraTrees"]["total"]} | {strat_contrast["Boosting vs ExtraTrees"]["base_correct"]/strat_contrast["Boosting vs ExtraTrees"]["total"]*100:.2f}% | {strat_contrast["Boosting vs ExtraTrees"]["stage2_correct"]/strat_contrast["Boosting vs ExtraTrees"]["total"]*100:.2f}% | {(strat_contrast["Boosting vs ExtraTrees"]["stage2_correct"]-strat_contrast["Boosting vs ExtraTrees"]["base_correct"])/strat_contrast["Boosting vs ExtraTrees"]["total"]*100:+.2f} |
| **CatBoost vs HistGB** | {strat_contrast["CatBoost vs HistGB"]["total"]} | {strat_contrast["CatBoost vs HistGB"]["base_correct"]/strat_contrast["CatBoost vs HistGB"]["total"]*100:.2f}% | {strat_contrast["CatBoost vs HistGB"]["stage2_correct"]/strat_contrast["CatBoost vs HistGB"]["total"]*100:.2f}% | {(strat_contrast["CatBoost vs HistGB"]["stage2_correct"]-strat_contrast["CatBoost vs HistGB"]["base_correct"])/strat_contrast["CatBoost vs HistGB"]["total"]*100:+.2f} |
| **Boosting vs Linear** | {strat_contrast["Boosting vs Linear"]["total"]} | {strat_contrast["Boosting vs Linear"]["base_correct"]/strat_contrast["Boosting vs Linear"]["total"]*100:.2f}% | {strat_contrast["Boosting vs Linear"]["stage2_correct"]/strat_contrast["Boosting vs Linear"]["total"]*100:.2f}% | {(strat_contrast["Boosting vs Linear"]["stage2_correct"]-strat_contrast["Boosting vs Linear"]["base_correct"])/strat_contrast["Boosting vs Linear"]["total"]*100:+.2f} |
| **Same-learner optimization** | {strat_contrast["Same-learner optimization"]["total"]} | {strat_contrast["Same-learner optimization"]["base_correct"]/strat_contrast["Same-learner optimization"]["total"]*100:.2f}% | {strat_contrast["Same-learner optimization"]["stage2_correct"]/strat_contrast["Same-learner optimization"]["total"]*100:.2f}% | {(strat_contrast["Same-learner optimization"]["stage2_correct"]-strat_contrast["Same-learner optimization"]["base_correct"])/strat_contrast["Same-learner optimization"]["total"]*100:+.2f} |
| **Other** | {strat_contrast["Other"]["total"]} | {strat_contrast["Other"]["base_correct"]/max(strat_contrast["Other"]["total"],1)*100:.2f}% | {strat_contrast["Other"]["stage2_correct"]/max(strat_contrast["Other"]["total"],1)*100:.2f}% | {(strat_contrast["Other"]["stage2_correct"]-strat_contrast["Other"]["base_correct"])/max(strat_contrast["Other"]["total"],1)*100:+.2f} |

---

## Benchmark Firewall & Protocol Compliance
- **141 Constrained Comparator Executions:** 0
- **Untouched 20-Family Benchmark Model Inferences:** 0
- **Candidate Model Fits Executed:** 0
- **LoRA Weight Updates or Training Steps:** 0
"""

with open(f"{OUTPUT_DIR}/STAGE2_VS_BASE_REPORT.md", "w") as f:
    f.write(report_md)
print(f"Written STAGE2_VS_BASE_REPORT.md")

print("\n" + "=" * 60)
print("EVALUATION AND ARTIFACT GENERATION COMPLETED SUCCESSFULLY")
print("=" * 60)
