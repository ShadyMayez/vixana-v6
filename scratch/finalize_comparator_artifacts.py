#!/usr/bin/env python3
import json
import os
import random
import re
from collections import defaultdict
from datetime import datetime
import numpy as np
from scipy.stats import binomtest

CASES_PATH = "artifacts/llm_finetune/stage2_vs_base_comparator/STAGE2_VS_BASE_CASES.jsonl"
PAIRWISE_RESULTS_PATH = "artifacts/llm_finetune/stage2_vs_base_comparator/STAGE2_VS_BASE_PAIRWISE_RESULTS.json"
OUTPUT_DIR = "artifacts/llm_finetune/stage2_vs_base_comparator"
CORPUS_PATH = "artifacts/llm_finetune/stage2_retraining_plan/VIXANA_V6_SELECTION_PREFERENCE_CORPUS_V1_1.jsonl"
FAMILY_SPLIT_PATH = "artifacts/llm_finetune/stage2_retraining_plan/STAGE2_FAMILY_SPLIT_MANIFEST.json"
STAGE2_ADAPTER_DIR = "artifacts/llm_finetune/selection_adapter_v1"

SEED = 42

print("Loading cases from STAGE2_VS_BASE_CASES.jsonl...")
cases = []
with open(CASES_PATH) as f:
    for line in f:
        line = line.strip()
        if line:
            cases.append(json.loads(line))

print(f"Loaded {len(cases)} cases.")
assert len(cases) == 282, f"Expected 282 cases, found {len(cases)}"

with open(PAIRWISE_RESULTS_PATH) as f:
    pairwise_results_artifact = json.load(f)

# Load train pairs for prior artifact
with open(FAMILY_SPLIT_PATH) as f:
    split_manifest = json.load(f)

train_fams = set(split_manifest['train_families'])

train_pairwise = []
with open(CORPUS_PATH) as f:
    for line in f:
        d = json.loads(line)
        fam = d.get('family_name') or d.get('canonical_family_id') or d.get('dataset_name')
        if d.get('example_type') == 'PAIRWISE_SELECTION' and fam in train_fams:
            train_pairwise.append(d)

print(f"Train pairwise examples loaded: {len(train_pairwise)}")

def get_learners(content):
    mA = re.search(r"Candidate A:\s*Learner:\s*(\w+)", content)
    mB = re.search(r"Candidate B:\s*Learner:\s*(\w+)", content)
    lA = mA.group(1) if mA else "unknown"
    lB = mB.group(1) if mB else "unknown"
    return lA, lB

train_h2h = defaultdict(lambda: defaultdict(int))
for ex in train_pairwise:
    lA, lB = get_learners(ex["messages"][1]["content"])
    target = ex["target_text"].strip()
    if target == "A":
        train_h2h[lA][lB] += 1
    elif target == "B":
        train_h2h[lB][lA] += 1

learners = sorted(list(train_h2h.keys()))

val_fam_list = sorted(list(set(c["family"] for c in cases)))
print(f"Validation families count: {len(val_fam_list)}")

# Family-level aggregation
family_cases = defaultdict(list)
for c in cases:
    fam = c["family"]
    b_cor = c["base"]["correct"]
    s_cor = c["stage2"]["correct"]
    family_cases[fam].append((b_cor, s_cor))

family_results = {}
family_wins_stage2 = 0
family_wins_base = 0
family_ties = 0

for fam in val_fam_list:
    recs = family_cases[fam]
    tot = len(recs)
    b_cor = sum(1 for b_c, s_c in recs if b_c)
    s_cor = sum(1 for b_c, s_c in recs if s_c)
    b_a = float(b_cor / tot) if tot > 0 else 0.0
    s_a = float(s_cor / tot) if tot > 0 else 0.0
    d = float(s_a - b_a)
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

family_mean_base_acc = float(np.mean([f["base_accuracy"] for f in family_results.values()]))
family_mean_stage2_acc = float(np.mean([f["stage2_accuracy"] for f in family_results.values()]))
family_mean_delta = float(family_mean_stage2_acc - family_mean_base_acc)

# Family-Cluster Bootstrap (10,000 replicates, seed 42)
print("Running 10,000 Family-Cluster Bootstrap replicates...")
boot_rng = np.random.RandomState(SEED)
n_fams = len(val_fam_list)
boot_deltas_pooled = []
boot_deltas_family_mean = []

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
    
    b_cor_list = [family_arrays[f][0] for f in sampled_fams]
    s_cor_list = [family_arrays[f][1] for f in sampled_fams]
    
    b_all = np.concatenate(b_cor_list)
    s_all = np.concatenate(s_cor_list)
    
    b_acc_boot = np.mean(b_all)
    s_acc_boot = np.mean(s_all)
    boot_deltas_pooled.append(float(s_acc_boot - b_acc_boot))
    
    fam_deltas_boot = [np.mean(family_arrays[f][1]) - np.mean(family_arrays[f][0]) for f in sampled_fams]
    boot_deltas_family_mean.append(float(np.mean(fam_deltas_boot)))

ci_lower_pooled = float(np.percentile(boot_deltas_pooled, 2.5))
ci_upper_pooled = float(np.percentile(boot_deltas_pooled, 97.5))
boot_mean_pooled = float(np.mean(boot_deltas_pooled))

ci_lower_fam_mean = float(np.percentile(boot_deltas_family_mean, 2.5))
ci_upper_fam_mean = float(np.percentile(boot_deltas_family_mean, 97.5))
boot_mean_fam_mean = float(np.mean(boot_deltas_family_mean))

print(f"Family-Cluster Bootstrap Pooled Delta: {boot_mean_pooled*100:+.2f} pp [95% CI: {ci_lower_pooled*100:+.2f} pp, {ci_upper_pooled*100:+.2f} pp]")
print(f"Family-Cluster Bootstrap Family-Mean Delta: {boot_mean_fam_mean*100:+.2f} pp [95% CI: {ci_lower_fam_mean*100:+.2f} pp, {ci_upper_fam_mean*100:+.2f} pp]")

# Deterministic derangement for profile-shuffle
rng = random.Random(SEED)
perm = list(val_fam_list)
while True:
    rng.shuffle(perm)
    if all(p != orig for p, orig in zip(perm, val_fam_list)):
        break

# Profile shuffle results
stage2_acc = float(sum(1 for c in cases if c["stage2"]["correct"]) / len(cases))
stage2_shuff_acc = float(sum(1 for c in cases if c["stage2_shuffled"]["correct"]) / len(cases))
drop_from_profile_shuffle = float(stage2_acc - stage2_shuff_acc)

# Learner prior results
prior_correct = sum(1 for c in cases if c["learner_prior"]["correct"])
prior_acc = float(prior_correct / len(cases))

cross_cases = [c for c in cases if c["learner_A"] != c["learner_B"]]
cross_prior_correct = sum(1 for c in cross_cases if c["learner_prior"]["correct"])
cross_prior_acc = float(cross_prior_correct / len(cross_cases)) if cross_cases else 0.0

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
print("Written STAGE2_VS_BASE_FAMILY_RESULTS.json")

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
print("Written STAGE2_PROFILE_SHUFFLE_CONTROL.json")

# 5. STAGE2_LEARNER_PRIOR_CONTROL.json
learner_prior_artifact = {
    "spec_id": "STAGE2_LEARNER_PRIOR_CONTROL",
    "timestamp": datetime.now().astimezone().isoformat(),
    "training_pairs_evaluated": len(train_pairwise),
    "validation_pairs_evaluated": len(cases),
    "overall_prior_accuracy": prior_acc,
    "cross_learner_prior_accuracy": cross_prior_acc,
    "same_learner_count": len(cases) - len(cross_cases),
    "head_to_head_matrix": {
        f"{l1}_vs_{l2}": {l1: train_h2h[l1][l2], l2: train_h2h[l2][l1]}
        for l1 in learners for l2 in learners if l1 < l2 and (train_h2h[l1][l2] > 0 or train_h2h[l2][l1] > 0)
    }
}

with open(f"{OUTPUT_DIR}/STAGE2_LEARNER_PRIOR_CONTROL.json", "w") as f:
    json.dump(learner_prior_artifact, f, indent=2)
print("Written STAGE2_LEARNER_PRIOR_CONTROL.json")

# 6. STAGE2_VS_BASE_REPORT.md
p = pairwise_results_artifact
base_acc = p["base_model"]["accuracy"]
base_correct = p["base_model"]["correct_count"]
s2_sha = p["stage2_model"]["adapter_sha256"]
base_pos_A = p["base_model"]["predicted_A_frequency"]
stage2_pos_A = p["stage2_model"]["predicted_A_frequency"]
stage2_pos_B = p["stage2_model"]["predicted_B_frequency"]
both_correct = p["comparison"]["contingency_table"]["both_correct"]
base_only_correct = p["comparison"]["contingency_table"]["base_only_correct"]
stage2_only_correct = p["comparison"]["contingency_table"]["stage2_only_correct"]
both_wrong = p["comparison"]["contingency_table"]["both_wrong"]
mcnemar_chi2 = p["comparison"]["mcnemar_test"]["chi2"]
mcnemar_p = p["comparison"]["mcnemar_test"]["p_value"]
decision = p["verdict"]["stage2_selection_superiority_over_base"]
strat_task = p["comparison"]["by_task_type"]
strat_contrast = p["comparison"]["by_contrast"]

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
   - **Base Model Pairwise Accuracy:** **{base_acc*100:.2f}%** ({base_correct} / {len(cases)})
   - **Stage-2 Adapter Pairwise Accuracy:** **{stage2_acc*100:.2f}%** ({sum(1 for c in cases if c['stage2']['correct'])} / {len(cases)})
   - **Absolute Delta:** **{((stage2_acc - base_acc)*100):+.2f} percentage points**
   - **Relative Improvement:** **{(((stage2_acc - base_acc)/base_acc)*100):+.2f}%**

2. **Position Bias:**
   - Base Model: predicted "A" **{base_pos_A*100:.1f}%** of the time (Accuracy on A: {p['base_model']['accuracy_when_target_A']*100:.1f}%, Accuracy on B: {p['base_model']['accuracy_when_target_B']*100:.1f}%).
   - Stage-2 Model: predicted "A" **{stage2_pos_A*100:.1f}%** and "B" **{stage2_pos_B*100:.1f}%** (Accuracy on A: {p['stage2_model']['accuracy_when_target_A']*100:.1f}%, Accuracy on B: {p['stage2_model']['accuracy_when_target_B']*100:.1f}%).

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
| **BINARY** | {strat_task["BINARY"]["total"]} | {strat_task["BINARY"]["base_accuracy"]*100:.2f}% | {strat_task["BINARY"]["stage2_accuracy"]*100:.2f}% | {strat_task["BINARY"]["delta_pp"]:+.2f} |
| **MULTICLASS** | {strat_task["MULTICLASS"]["total"]} | {strat_task["MULTICLASS"]["base_accuracy"]*100:.2f}% | {strat_task["MULTICLASS"]["stage2_accuracy"]*100:.2f}% | {strat_task["MULTICLASS"]["delta_pp"]:+.2f} |
| **REGRESSION** | {strat_task["REGRESSION"]["total"]} | {strat_task["REGRESSION"]["base_accuracy"]*100:.2f}% | {strat_task["REGRESSION"]["stage2_accuracy"]*100:.2f}% | {strat_task["REGRESSION"]["delta_pp"]:+.2f} |

### By Contrast Category
| Contrast Category | Total | Base Accuracy | Stage-2 Accuracy | Delta (pp) |
|---|:---:|:---:|:---:|:---:|
| **Boosting vs ExtraTrees** | {strat_contrast["Boosting vs ExtraTrees"]["total"]} | {strat_contrast["Boosting vs ExtraTrees"]["base_accuracy"]*100:.2f}% | {strat_contrast["Boosting vs ExtraTrees"]["stage2_accuracy"]*100:.2f}% | {strat_contrast["Boosting vs ExtraTrees"]["delta_pp"]:+.2f} |
| **CatBoost vs HistGB** | {strat_contrast["CatBoost vs HistGB"]["total"]} | {strat_contrast["CatBoost vs HistGB"]["base_accuracy"]*100:.2f}% | {strat_contrast["CatBoost vs HistGB"]["stage2_accuracy"]*100:.2f}% | {strat_contrast["CatBoost vs HistGB"]["delta_pp"]:+.2f} |
| **Boosting vs Linear** | {strat_contrast["Boosting vs Linear"]["total"]} | {strat_contrast["Boosting vs Linear"]["base_accuracy"]*100:.2f}% | {strat_contrast["Boosting vs Linear"]["stage2_accuracy"]*100:.2f}% | {strat_contrast["Boosting vs Linear"]["delta_pp"]:+.2f} |
| **Same-learner optimization** | {strat_contrast["Same-learner optimization"]["total"]} | {strat_contrast["Same-learner optimization"]["base_accuracy"]*100:.2f}% | {strat_contrast["Same-learner optimization"]["stage2_accuracy"]*100:.2f}% | {strat_contrast["Same-learner optimization"]["delta_pp"]:+.2f} |
| **Other** | {strat_contrast["Other"]["total"]} | {strat_contrast["Other"]["base_accuracy"]*100:.2f}% | {strat_contrast["Other"]["stage2_accuracy"]*100:.2f}% | {strat_contrast["Other"]["delta_pp"]:+.2f} |

---

## Benchmark Firewall & Protocol Compliance
- **141 Constrained Comparator Executions:** 0
- **Untouched 20-Family Benchmark Model Inferences:** 0
- **Candidate Model Fits Executed:** 0
- **LoRA Weight Updates or Training Steps:** 0
"""

with open(f"{OUTPUT_DIR}/STAGE2_VS_BASE_REPORT.md", "w") as f:
    f.write(report_md)
print("Written STAGE2_VS_BASE_REPORT.md")

print("\n" + "=" * 60)
print("ALL COMPARATOR ARTIFACTS SUCCESSFULLY GENERATED")
print("=" * 60)
