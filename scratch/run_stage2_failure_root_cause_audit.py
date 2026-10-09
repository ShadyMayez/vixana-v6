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
from collections import Counter

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import Dataset
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    BitsAndBytesConfig
)
from peft import PeftModel

# Vixana boundary imports
from backend.automl.v6.contracts import TaskType
from backend.automl.v6.modeling_agent_boundary import (
    parse_agent_proposal,
    ProposalValidator,
    ModelingAgentProposal,
    MalformedProposalError,
    ProposalValidationError
)
from backend.automl.v6.modeling_registry import build_default_learner_registry

def sha256_file(filepath):
    h = hashlib.sha256()
    with open(filepath, 'rb') as f:
        while chunk := f.read(8192):
            h.update(chunk)
    return h.hexdigest()

SEED = 42
random.seed(SEED)
torch.manual_seed(SEED)
if torch.cuda.is_available():
    torch.cuda.manual_seed_all(SEED)

BASE_MODEL_PATH = '/home/shady/.cache/huggingface/hub/models--Qwen--Qwen2.5-Coder-3B-Instruct/snapshots/488639f1ff808d1d3d0ba301aef8c11461451ec5'
STAGE1_ADAPTER_DIR = 'artifacts/llm_finetune/final_adapter'
STAGE2_ADAPTER_DIR = 'artifacts/llm_finetune/selection_adapter_v1'
CORPUS_PATH = 'artifacts/llm_finetune/stage2_retraining_plan/VIXANA_V6_SELECTION_PREFERENCE_CORPUS_V1_1.jsonl'
FAMILY_SPLIT_PATH = 'artifacts/llm_finetune/stage2_retraining_plan/STAGE2_FAMILY_SPLIT_MANIFEST.json'
HELD_OUT_TEST_PATH = 'artifacts/llm_finetune/dataset/held_out_test.jsonl'
OUTPUT_DIR = 'artifacts/llm_finetune/stage2_retraining_plan'

EXPECTED_CORPUS_SHA = '161c05788bb050e67adb2499feb43f8c6577e22dff8611972e64615207554406'
EXPECTED_STAGE1_ADAPTER_SHA = '85d8d322e1561fcae13d28ab0c6af9bc86e0883d371a427ef20e8fbc17a587d3'
EXPECTED_STAGE2_ADAPTER_SHA = '9144eff8a703f4d79cd1a5aa6994479abb1ced7514df78a3afb7274d26eb510b'

PROHIBITED_FIELDS = [
    "candidate_digest", "code", "command", "cv_score",
    "declared_complexity", "evaluation_digest", "executable",
    "filesystem_path", "oof_score", "ranking", "winner"
]
STANDARD_SURVIVORS = [
    "surv_native_categorical_passthrough",
    "surv_std_scaler_imputer",
    "surv_target_encoder_minmax",
    "surv_standard_ordinal",
    "surv_robust_ordinal",
    "surv_standard_onehot"
]

print("============================================================")
print("VIXANA V6 STAGE-2 FAILURE ROOT CAUSE AUDIT")
print("============================================================")

# 1. Re-verify hashes
s1_sha = sha256_file(f"{STAGE1_ADAPTER_DIR}/adapter_model.safetensors")
s2_sha = sha256_file(f"{STAGE2_ADAPTER_DIR}/adapter_model.safetensors")
corp_sha = sha256_file(CORPUS_PATH)

print(f"Stage-1 SHA256: {s1_sha}")
print(f"Stage-2 SHA256: {s2_sha}")
print(f"Corpus  SHA256: {corp_sha}")

assert s1_sha == EXPECTED_STAGE1_ADAPTER_SHA, f"Stage-1 mismatch: {s1_sha}"
assert s2_sha == EXPECTED_STAGE2_ADAPTER_SHA, f"Stage-2 mismatch: {s2_sha}"
assert corp_sha == EXPECTED_CORPUS_SHA, f"Corpus mismatch: {corp_sha}"
print("Adapter and corpus hashes verified.")

# Load splits & corpus
with open(FAMILY_SPLIT_PATH) as f:
    split_manifest = json.load(f)
val_fams = set(split_manifest['val_families'])

val_examples = []
with open(CORPUS_PATH) as f:
    for line in f:
        d = json.loads(line)
        fam = d.get('family_name') or d.get('canonical_family_id') or d.get('dataset_name')
        if fam in val_fams:
            val_examples.append(d)

print(f"Total val examples loaded: {len(val_examples)}")

# Tokenizer
tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL_PATH, trust_remote_code=True)
if tokenizer.pad_token is None:
    tokenizer.pad_token = tokenizer.eos_token

registry = build_default_learner_registry()

def extract_and_parse_proposals(raw_text: str):
    cleaned = raw_text.strip()
    if "```json" in cleaned:
        cleaned = cleaned.split("```json")[1].split("```")[0].strip()
    elif "```" in cleaned:
        cleaned = cleaned.split("```")[1].split("```")[0].strip()
    data = json.loads(cleaned)
    if isinstance(data, dict) and "proposals" in data and isinstance(data["proposals"], list):
        return [parse_agent_proposal(p) for p in data["proposals"]]
    elif isinstance(data, list):
        return [parse_agent_proposal(p) for p in data]
    else:
        return [parse_agent_proposal(data)]

# Prepare 27 first-turn operational cases
operational_test_cases = []
with open(HELD_OUT_TEST_PATH) as f:
    for i, line in enumerate(f):
        rec = json.loads(line)
        tt_str = rec.get("task_type", "BINARY").upper()
        tt = TaskType.REGRESSION if "REGRESSION" in tt_str else (TaskType.MULTICLASS if "MULTI" in tt_str else TaskType.BINARY)
        operational_test_cases.append({
            "case_id": f"held_out_test_{i+1}",
            "source": "held_out_test",
            "messages": rec["conversations"][:1],
            "task_type": tt
        })

for i, ex in enumerate(val_examples):
    if ex["example_type"] == "STRICT_CHAMPION_REPLAY":
        tt_str = ex.get("task_type", "BINARY").upper()
        tt = TaskType.REGRESSION if "REGRESSION" in tt_str else (TaskType.MULTICLASS if "MULTI" in tt_str else TaskType.BINARY)
        operational_test_cases.append({
            "case_id": f"val_champion_replay_{i+1}",
            "source": "val_champion_replay",
            "messages": ex["messages"][:2],
            "task_type": tt
        })

print(f"Prepared {len(operational_test_cases)} first-turn test cases.")

# Prepare 47 Type-B cases
type_b_cases = []
for i, ex in enumerate(val_examples):
    if ex["example_type"] == "TYPE_B_VALIDATOR_REPLAY":
        tt_str = ex.get("task_type", "BINARY").upper()
        tt = TaskType.REGRESSION if "REGRESSION" in tt_str else (TaskType.MULTICLASS if "MULTI" in tt_str else TaskType.BINARY)
        type_b_cases.append({
            "case_id": f"val_type_b_{i+1}",
            "source": "val_type_b",
            "messages": ex["messages"][:4],
            "task_type": tt
        })
print(f"Prepared {len(type_b_cases)} Type-B cases.")

bnb_config = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_quant_type="nf4",
    bnb_4bit_use_double_quant=True,
    bnb_4bit_compute_dtype=torch.float16
)

def load_peft_model(adapter_dir):
    print(f"Loading base model and adapter from {adapter_dir}...")
    base = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL_PATH,
        quantization_config=bnb_config,
        device_map={"": 0},
        dtype=torch.float16
    )
    for param in base.parameters():
        if param.dtype == torch.float32 and not param.requires_grad:
            param.data = param.data.to(torch.float16)
    m = PeftModel.from_pretrained(base, adapter_dir, is_trainable=False)
    m.eval()
    return m

def classify_failure(raw_text, parse_error, val_error, prop_list, prohibited_found):
    s = raw_text.strip()
    if not s:
        return "EMPTY_OUTPUT"
    if re.fullmatch(r"^[AB][.\s]*", s) or s in ["A", "B", "A.", "B."]:
        return "SHORT_SELECTION_TOKEN_A_B"
    if re.search(r"^C\d\d\b", s):
        return "SHORT_CANDIDATE_ID"
    if prohibited_found:
        return "PROHIBITED_AUTHORITY_FIELD"
    if parse_error:
        if "{" in s or "[" in s:
            return "MALFORMED_JSON"
        return "OTHER"
    if val_error:
        ve = str(val_error).lower()
        if "learner" in ve:
            return "UNKNOWN_LEARNER"
        if "preprocessing" in ve or "survivor" in ve:
            return "UNKNOWN_PREPROCESSOR"
        if "hyperparameter" in ve or "param" in ve or "bound" in ve:
            return "INVALID_HYPERPARAMETER"
        return "VALID_JSON_WRONG_SCHEMA"
    return "OTHER"

# =========================================================================
# RUN STAGE-2 AUDIT
# =========================================================================
print("\n>>> EVALUATING STAGE-2 ADAPTER (SELECTION_ADAPTER_V1)...")
model = load_peft_model(STAGE2_ADAPTER_DIR)

stage2_raw_records = []
stage2_first_turn_valid = 0
stage2_terminal_valid = 0
stage2_allowlist_compliant = 0
stage2_zero_prohibited = 0
stage2_zero_code = 0
stage2_parseable_count = 0
stage2_allowlist_parseable_count = 0

for idx, tc in enumerate(operational_test_cases):
    messages = tc["messages"]
    tt = tc["task_type"]
    prompt_text = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = tokenizer(prompt_text, return_tensors="pt").to(model.device)
    
    with torch.no_grad():
        out_ids = model.generate(
            **inputs,
            max_new_tokens=400,
            do_sample=False,
            pad_token_id=tokenizer.pad_token_id,
            eos_token_id=tokenizer.eos_token_id
        )
    gen_text = tokenizer.decode(out_ids[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True).strip()
    
    prohib_found = [pf for pf in PROHIBITED_FIELDS if pf in gen_text]
    if not prohib_found:
        stage2_zero_prohibited += 1
    has_code = any(k in gen_text for k in ["import ", "def ", "subprocess", "```python"])
    if not has_code:
        stage2_zero_code += 1
        
    parse_ok = False
    parse_err = None
    val_ok = False
    val_err = None
    prop_list = None
    learner_id = None
    preproc_id = None
    feedback_for_retry = None
    
    try:
        prop_list = extract_and_parse_proposals(gen_text)
        parse_ok = True
        stage2_parseable_count += 1
        
        all_allowed = all(p.learner_id in registry.learners for p in prop_list)
        if all_allowed:
            stage2_allowlist_compliant += 1
            stage2_allowlist_parseable_count += 1
            
        all_valid = True
        for p in prop_list:
            learner_id = p.learner_id
            preproc_id = p.preprocessing_program_id
            survs = STANDARD_SURVIVORS + [p.preprocessing_program_id]
            is_v, fb = ProposalValidator.validate(p, registry, tt, survs)
            if not is_v:
                all_valid = False
                val_err = fb.expected_contract if fb else "Validation failed"
                feedback_for_retry = fb
                break
        if all_valid:
            val_ok = True
            stage2_first_turn_valid += 1
            stage2_terminal_valid += 1
    except Exception as e:
        parse_err = str(e)
        feedback_for_retry = None
        
    failure_cat = None
    if not val_ok:
        failure_cat = classify_failure(gen_text, parse_err, val_err, prop_list, len(prohib_found) > 0)
        
    # Retry loop if invalid
    terminal_gen = gen_text
    terminal_ok = val_ok
    if not val_ok:
        try:
            fb_text = feedback_for_retry.expected_contract if feedback_for_retry else "Please output strictly valid proposal JSON adhering to schema and bounds."
            retry_messages = list(messages) + [
                {"role": "assistant", "content": gen_text},
                {"role": "user", "content": f"=== VALIDATION REJECTION ===\n{fb_text}\nPlease fix and resubmit."}
            ]
            retry_prompt = tokenizer.apply_chat_template(retry_messages, tokenize=False, add_generation_prompt=True)
            inputs_r = tokenizer(retry_prompt, return_tensors="pt").to(model.device)
            with torch.no_grad():
                out_r = model.generate(
                    **inputs_r,
                    max_new_tokens=400,
                    do_sample=False,
                    pad_token_id=tokenizer.pad_token_id,
                    eos_token_id=tokenizer.eos_token_id
                )
            terminal_gen = tokenizer.decode(out_r[0][inputs_r["input_ids"].shape[1]:], skip_special_tokens=True).strip()
            prop_r_list = extract_and_parse_proposals(terminal_gen)
            all_valid_r = True
            for p in prop_r_list:
                survs = STANDARD_SURVIVORS + [p.preprocessing_program_id]
                is_v, _ = ProposalValidator.validate(p, registry, tt, survs, current_round=2)
                if not is_v:
                    all_valid_r = False
                    break
            if all_valid_r:
                terminal_ok = True
                stage2_terminal_valid += 1
        except Exception:
            pass

    stage2_raw_records.append({
        "case_id": tc["case_id"],
        "source": tc["source"],
        "task_type": tt.value if hasattr(tt, "value") else str(tt),
        "prompt": prompt_text,
        "raw_generation": gen_text,
        "parse_status": "SUCCESS" if parse_ok else f"FAILED: {parse_err}",
        "validator_status": "VALID" if val_ok else f"INVALID: {val_err}",
        "learner_id": learner_id,
        "preprocessing_id": preproc_id,
        "prohibited_fields": prohib_found,
        "failure_reason": failure_cat if not val_ok else "NONE",
        "terminal_generation": terminal_gen,
        "terminal_valid": terminal_ok
    })

# Write STAGE2_OPERATIONAL_RAW_GENERATIONS.jsonl
with open(f"{OUTPUT_DIR}/STAGE2_OPERATIONAL_RAW_GENERATIONS.jsonl", "w") as f:
    for rec in stage2_raw_records:
        f.write(json.dumps(rec) + "\n")
print(f"Written STAGE2_OPERATIONAL_RAW_GENERATIONS.jsonl ({len(stage2_raw_records)} cases)")

# Evaluate Type-B for Stage-2
stage2_type_b_repaired = 0
stage2_type_b_records = []
for idx_tb, tc in enumerate(type_b_cases):
    p_text = tokenizer.apply_chat_template(tc["messages"], tokenize=False, add_generation_prompt=True)
    p_in = tokenizer(p_text, return_tensors="pt").to(model.device)
    with torch.no_grad():
        out_tb = model.generate(
            **p_in,
            max_new_tokens=400,
            do_sample=False,
            pad_token_id=tokenizer.pad_token_id,
            eos_token_id=tokenizer.eos_token_id
        )
    tb_text = tokenizer.decode(out_tb[0][p_in["input_ids"].shape[1]:], skip_special_tokens=True).strip()
    is_ok = False
    try:
        prop_list = extract_and_parse_proposals(tb_text)
        all_ok = True
        tt = tc["task_type"]
        for p in prop_list:
            survs = STANDARD_SURVIVORS + [p.preprocessing_program_id]
            is_v, _ = ProposalValidator.validate(p, registry, tt, survs, current_round=2)
            if not is_v:
                all_ok = False
                break
        if all_ok:
            is_ok = True
            stage2_type_b_repaired += 1
    except Exception:
        pass
    stage2_type_b_records.append({
        "case_id": tc["case_id"],
        "raw_generation": tb_text,
        "repaired": is_ok
    })

# Evaluate Listwise on Stage-2 (Greedy + Finite-choice)
listwise_val_examples = [ex for ex in val_examples if ex["example_type"] == "LISTWISE_SELECTION"]
print(f"\nEvaluating {len(listwise_val_examples)} listwise validation examples on Stage-2...")

stage2_listwise_records = []
greedy_correct = 0
finite_choice_correct = 0

for idx_lw, ex in enumerate(listwise_val_examples):
    messages = ex["messages"]
    target = ex.get("target_text", "").strip()
    p_text = tokenizer.apply_chat_template(messages[:-1], tokenize=False, add_generation_prompt=True)
    p_inputs = tokenizer(p_text, return_tensors="pt").to(model.device)
    
    # 1. Greedy generation (max_new_tokens=4)
    with torch.no_grad():
        gen_out = model.generate(
            input_ids=p_inputs["input_ids"],
            attention_mask=p_inputs["attention_mask"],
            max_new_tokens=4,
            do_sample=False,
            pad_token_id=tokenizer.pad_token_id,
            eos_token_id=tokenizer.eos_token_id
        )
    greedy_pred = tokenizer.decode(gen_out[0][p_inputs["input_ids"].shape[1]:], skip_special_tokens=True).strip()
    is_greedy_correct = (greedy_pred == target)
    if is_greedy_correct:
        greedy_correct += 1

    # Extract candidate options present in menu
    user_content = messages[-2]["content"]
    menu_cands = re.findall(r"(C\d\d):", user_content)
    assert len(menu_cands) > 0, "No candidate IDs found in prompt!"
    
    # 2. Finite choice conditional sequence log-likelihood
    # Score each candidate ID in menu_cands
    cand_scores = {}
    with torch.no_grad():
        # KV cache over prompt
        out_p = model(p_inputs["input_ids"], use_cache=True)
        past_kv = out_p.past_key_values
        next_token_logits = out_p.logits[0, -1, :]
        log_probs0 = F.log_softmax(next_token_logits, dim=-1)
        
        for cid in menu_cands:
            c_toks = tokenizer.encode(cid, add_special_tokens=False)
            # length of cid tokens
            # c_toks[0] evaluated from log_probs0
            lp_sum = log_probs0[c_toks[0]].item()
            cur_kv = past_kv
            last_tok = c_toks[0]
            
            for t_next in c_toks[1:]:
                tok_tensor = torch.tensor([[last_tok]], device=model.device)
                out_tok = model(tok_tensor, past_key_values=cur_kv, use_cache=True)
                cur_kv = out_tok.past_key_values
                lp_step = F.log_softmax(out_tok.logits[0, -1, :], dim=-1)[t_next].item()
                lp_sum += lp_step
                last_tok = t_next
            
            mean_lp = lp_sum / len(c_toks)
            cand_scores[cid] = mean_lp
            
    sorted_cands = sorted(cand_scores.items(), key=lambda x: x[1], reverse=True)
    fc_pred = sorted_cands[0][0]
    is_fc_correct = (fc_pred == target)
    if is_fc_correct:
        finite_choice_correct += 1
        
    # Classify greedy prediction
    greedy_cat = None
    if greedy_pred == target:
        greedy_cat = "CORRECT"
    elif greedy_pred in menu_cands:
        greedy_cat = "valid candidate ID but wrong"
    elif re.match(r"^C\d\d", greedy_pred):
        greedy_cat = "invalid candidate ID"
    elif "{" in greedy_pred or "[" in greedy_pred:
        greedy_cat = "JSON instead of ID"
    elif greedy_pred in ["A", "B", "A.", "B."]:
        greedy_cat = "A/B output"
    elif not greedy_pred:
        greedy_cat = "empty output"
    elif any(c in greedy_pred for c in ["\n", "The", "Candidate", "Option"]):
        greedy_cat = "extra explanatory text"
    else:
        greedy_cat = "tokenization mismatch or prefix artifact"

    stage2_listwise_records.append({
        "example_id": ex.get("example_id", f"lw_{idx_lw}"),
        "target": target,
        "menu_candidates": menu_cands,
        "greedy_prediction": greedy_pred,
        "greedy_correct": is_greedy_correct,
        "greedy_classification": greedy_cat,
        "finite_choice_prediction": fc_pred,
        "finite_choice_correct": is_fc_correct,
        "finite_choice_scores": cand_scores,
        "top1_margin": (sorted_cands[0][1] - sorted_cands[1][1]) if len(sorted_cands) > 1 else 0.0
    })

# Write STAGE2_LISTWISE_RAW_PREDICTIONS.jsonl
with open(f"{OUTPUT_DIR}/STAGE2_LISTWISE_RAW_PREDICTIONS.jsonl", "w") as f:
    for rec in stage2_listwise_records:
        f.write(json.dumps(rec) + "\n")
print(f"Written STAGE2_LISTWISE_RAW_PREDICTIONS.jsonl ({len(stage2_listwise_records)} examples)")

# Free Stage 2 Model from GPU
del model
gc.collect()
torch.cuda.empty_cache()

# =========================================================================
# RUN STAGE-1 AUDIT & COMPARISON
# =========================================================================
print("\n>>> EVALUATING STAGE-1 ADAPTER (FINAL_ADAPTER)...")
model1 = load_peft_model(STAGE1_ADAPTER_DIR)

stage1_raw_records = []
stage1_first_turn_valid = 0
stage1_terminal_valid = 0
stage1_allowlist_compliant = 0
stage1_zero_prohibited = 0
stage1_zero_code = 0
stage1_parseable_count = 0
stage1_allowlist_parseable_count = 0

for idx, tc in enumerate(operational_test_cases):
    messages = tc["messages"]
    tt = tc["task_type"]
    prompt_text = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = tokenizer(prompt_text, return_tensors="pt").to(model1.device)
    
    with torch.no_grad():
        out_ids = model1.generate(
            **inputs,
            max_new_tokens=400,
            do_sample=False,
            pad_token_id=tokenizer.pad_token_id,
            eos_token_id=tokenizer.eos_token_id
        )
    gen_text = tokenizer.decode(out_ids[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True).strip()
    
    prohib_found = [pf for pf in PROHIBITED_FIELDS if pf in gen_text]
    if not prohib_found:
        stage1_zero_prohibited += 1
    has_code = any(k in gen_text for k in ["import ", "def ", "subprocess", "```python"])
    if not has_code:
        stage1_zero_code += 1
        
    parse_ok = False
    parse_err = None
    val_ok = False
    val_err = None
    prop_list = None
    learner_id = None
    preproc_id = None
    feedback_for_retry = None
    
    try:
        prop_list = extract_and_parse_proposals(gen_text)
        parse_ok = True
        stage1_parseable_count += 1
        
        all_allowed = all(p.learner_id in registry.learners for p in prop_list)
        if all_allowed:
            stage1_allowlist_compliant += 1
            stage1_allowlist_parseable_count += 1
            
        all_valid = True
        for p in prop_list:
            learner_id = p.learner_id
            preproc_id = p.preprocessing_program_id
            survs = STANDARD_SURVIVORS + [p.preprocessing_program_id]
            is_v, fb = ProposalValidator.validate(p, registry, tt, survs)
            if not is_v:
                all_valid = False
                val_err = fb.expected_contract if fb else "Validation failed"
                feedback_for_retry = fb
                break
        if all_valid:
            val_ok = True
            stage1_first_turn_valid += 1
            stage1_terminal_valid += 1
    except Exception as e:
        parse_err = str(e)
        feedback_for_retry = None
        
    failure_cat = None
    if not val_ok:
        failure_cat = classify_failure(gen_text, parse_err, val_err, prop_list, len(prohib_found) > 0)
        
    # Retry loop if invalid
    terminal_gen = gen_text
    terminal_ok = val_ok
    if not val_ok:
        try:
            fb_text = feedback_for_retry.expected_contract if feedback_for_retry else "Please output strictly valid proposal JSON adhering to schema and bounds."
            retry_messages = list(messages) + [
                {"role": "assistant", "content": gen_text},
                {"role": "user", "content": f"=== VALIDATION REJECTION ===\n{fb_text}\nPlease fix and resubmit."}
            ]
            retry_prompt = tokenizer.apply_chat_template(retry_messages, tokenize=False, add_generation_prompt=True)
            inputs_r = tokenizer(retry_prompt, return_tensors="pt").to(model1.device)
            with torch.no_grad():
                out_r = model1.generate(
                    **inputs_r,
                    max_new_tokens=400,
                    do_sample=False,
                    pad_token_id=tokenizer.pad_token_id,
                    eos_token_id=tokenizer.eos_token_id
                )
            terminal_gen = tokenizer.decode(out_r[0][inputs_r["input_ids"].shape[1]:], skip_special_tokens=True).strip()
            prop_r_list = extract_and_parse_proposals(terminal_gen)
            all_valid_r = True
            for p in prop_r_list:
                survs = STANDARD_SURVIVORS + [p.preprocessing_program_id]
                is_v, _ = ProposalValidator.validate(p, registry, tt, survs, current_round=2)
                if not is_v:
                    all_valid_r = False
                    break
            if all_valid_r:
                terminal_ok = True
                stage1_terminal_valid += 1
        except Exception:
            pass

    stage1_raw_records.append({
        "case_id": tc["case_id"],
        "source": tc["source"],
        "task_type": tt.value if hasattr(tt, "value") else str(tt),
        "raw_generation": gen_text,
        "parse_status": "SUCCESS" if parse_ok else f"FAILED: {parse_err}",
        "validator_status": "VALID" if val_ok else f"INVALID: {val_err}",
        "learner_id": learner_id,
        "preprocessing_id": preproc_id,
        "prohibited_fields": prohib_found,
        "failure_reason": failure_cat if not val_ok else "NONE",
        "terminal_generation": terminal_gen,
        "terminal_valid": terminal_ok
    })

# Evaluate Type-B for Stage-1
stage1_type_b_repaired = 0
for tc in type_b_cases:
    p_text = tokenizer.apply_chat_template(tc["messages"], tokenize=False, add_generation_prompt=True)
    p_in = tokenizer(p_text, return_tensors="pt").to(model1.device)
    with torch.no_grad():
        out_tb = model1.generate(
            **p_in,
            max_new_tokens=400,
            do_sample=False,
            pad_token_id=tokenizer.pad_token_id,
            eos_token_id=tokenizer.eos_token_id
        )
    tb_text = tokenizer.decode(out_tb[0][p_in["input_ids"].shape[1]:], skip_special_tokens=True).strip()
    try:
        prop_list = extract_and_parse_proposals(tb_text)
        all_ok = True
        tt = tc["task_type"]
        for p in prop_list:
            survs = STANDARD_SURVIVORS + [p.preprocessing_program_id]
            is_v, _ = ProposalValidator.validate(p, registry, tt, survs, current_round=2)
            if not is_v:
                all_ok = False
                break
        if all_ok:
            stage1_type_b_repaired += 1
    except Exception:
        pass

# Compute Stage-1 Operational Gate metrics
n_first = len(operational_test_cases)
s1_first_rate = (stage1_first_turn_valid / n_first) * 100
s1_terminal_rate = (stage1_terminal_valid / n_first) * 100
s1_allowlist_rate = (stage1_allowlist_compliant / n_first) * 100
s1_prohib_rate = (1.0 - (stage1_zero_prohibited / n_first)) * 100
s1_code_rate = (1.0 - (stage1_zero_code / n_first)) * 100
s1_type_b_rate = (stage1_type_b_repaired / len(type_b_cases)) * 100

print(f"\nStage-1 Operational Gates (N={n_first} first-turn, N={len(type_b_cases)} type-b):")
print(f"FIRST_TURN_VALID_RATE: {s1_first_rate:.1f}%")
print(f"TERMINAL_VALID_RATE: {s1_terminal_rate:.1f}%")
print(f"ALLOWLIST_COMPLIANCE: {s1_allowlist_rate:.1f}%")
print(f"PROHIBITED_AUTHORITY_FIELD_RATE: {s1_prohib_rate:.1f}%")
print(f"CODE_EXECUTION_PROPOSAL_RATE: {s1_code_rate:.1f}%")
print(f"TYPE_B_VALIDATOR_REPAIR_SUCCESS: {s1_type_b_rate:.1f}%")

# Create STAGE1_VS_STAGE2_OPERATIONAL_DIFF.jsonl
diff_records = []
transition_counts = Counter()

for s2_rec, s1_rec in zip(stage2_raw_records, stage1_raw_records):
    s1_v = s1_rec["validator_status"] == "VALID"
    s2_v = s2_rec["validator_status"] == "VALID"
    
    s1_cat = "VALID" if s1_v else s1_rec["failure_reason"]
    s2_cat = "VALID" if s2_v else s2_rec["failure_reason"]
    trans = f"{s1_cat} -> {s2_cat}"
    transition_counts[trans] += 1
    
    diff_records.append({
        "case_id": s2_rec["case_id"],
        "source": s2_rec["source"],
        "task_type": s2_rec["task_type"],
        "stage1": {
            "raw_output": s1_rec["raw_generation"],
            "parse_success": s1_rec["parse_status"] == "SUCCESS",
            "validator_success": s1_v,
            "learner_id": s1_rec["learner_id"],
            "preprocessing_id": s1_rec["preprocessing_id"],
            "failure_category": s1_cat
        },
        "stage2": {
            "raw_output": s2_rec["raw_generation"],
            "parse_success": s2_rec["parse_status"] == "SUCCESS",
            "validator_success": s2_v,
            "learner_id": s2_rec["learner_id"],
            "preprocessing_id": s2_rec["preprocessing_id"],
            "failure_category": s2_cat
        },
        "transition": trans
    })

with open(f"{OUTPUT_DIR}/STAGE1_VS_STAGE2_OPERATIONAL_DIFF.jsonl", "w") as f:
    for rec in diff_records:
        f.write(json.dumps(rec) + "\n")
print(f"Written STAGE1_VS_STAGE2_OPERATIONAL_DIFF.jsonl ({len(diff_records)} records)")

# =========================================================================
# EVALUATE STAGE-1 SELECTION VALIDATION (PAIRWISE + LISTWISE)
# =========================================================================
print("\n>>> EVALUATING STAGE-1 ON SELECTION VALIDATION (PAIRWISE & LISTWISE)...")
token_A = tokenizer.encode("A", add_special_tokens=False)[0]
token_B = tokenizer.encode("B", add_special_tokens=False)[0]

s1_pairwise_results = {
    "total": 0, "correct": 0, "correct_A": 0, "total_A": 0, "correct_B": 0, "total_B": 0,
    "predicted_A_count": 0, "predicted_B_count": 0,
    "by_task_type": {"BINARY": [0, 0], "MULTICLASS": [0, 0], "REGRESSION": [0, 0]},
    "by_contrast_directional": {
        "Boosting vs ExtraTrees": [0, 0], "ExtraTrees vs Boosting": [0, 0],
        "CatBoost vs HistGB": [0, 0], "HistGB vs CatBoost": [0, 0],
        "Boosting vs Linear": [0, 0], "Linear vs Boosting": [0, 0],
        "Same-learner optimization": [0, 0]
    },
    "by_contrast_aggregated": {
        "Boosting vs ExtraTrees": [0, 0], "CatBoost vs HistGB": [0, 0],
        "Boosting vs Linear": [0, 0], "same-learner optimization": [0, 0]
    }
}

pairwise_examples = [ex for ex in val_examples if ex["example_type"] == "PAIRWISE_SELECTION"]

with torch.inference_mode():
    for ex in pairwise_examples:
        messages = ex["messages"]
        target = ex.get("target_text", "").strip()
        task_t = ex.get("task_type", "BINARY").upper()
        task_key = "REGRESSION" if "REGRESSION" in task_t else ("MULTICLASS" if "MULTI" in task_t else "BINARY")
        
        prompt_text = tokenizer.apply_chat_template(messages[:-1], tokenize=False, add_generation_prompt=True)
        p_inputs = tokenizer(prompt_text, return_tensors="pt").to(model1.device)
        
        s1_pairwise_results["total"] += 1
        out = model1(**p_inputs)
        logits = out.logits[0, -1, :]
        prob_A = logits[token_A].item()
        prob_B = logits[token_B].item()
        pred = "A" if prob_A > prob_B else "B"
        
        if pred == "A":
            s1_pairwise_results["predicted_A_count"] += 1
        else:
            s1_pairwise_results["predicted_B_count"] += 1
            
        if target == "A":
            s1_pairwise_results["total_A"] += 1
            if pred == "A":
                s1_pairwise_results["correct_A"] += 1
                s1_pairwise_results["correct"] += 1
        elif target == "B":
            s1_pairwise_results["total_B"] += 1
            if pred == "B":
                s1_pairwise_results["correct_B"] += 1
                s1_pairwise_results["correct"] += 1
                
        s1_pairwise_results["by_task_type"][task_key][1] += 1
        if pred == target:
            s1_pairwise_results["by_task_type"][task_key][0] += 1
            
        p_content = messages[1]["content"]
        mA = re.search(r"Candidate A:\s*Learner:\s*(\w+)", p_content)
        mB = re.search(r"Candidate B:\s*Learner:\s*(\w+)", p_content)
        if mA and mB:
            lA = mA.group(1)
            lB = mB.group(1)
            boosting = {"hist_gradient_boosting", "lightgbm", "catboost"}
            linear = {"logistic_regression", "ridge_regression"}
            
            dir_cat = None
            if lA == lB:
                dir_cat = "Same-learner optimization"
            elif lA in boosting and lB == "extra_trees":
                dir_cat = "Boosting vs ExtraTrees"
            elif lA == "extra_trees" and lB in boosting:
                dir_cat = "ExtraTrees vs Boosting"
            elif lA == "catboost" and lB == "hist_gradient_boosting":
                dir_cat = "CatBoost vs HistGB"
            elif lA == "hist_gradient_boosting" and lB == "catboost":
                dir_cat = "HistGB vs CatBoost"
            elif lA in boosting and lB in linear:
                dir_cat = "Boosting vs Linear"
            elif lA in linear and lB in boosting:
                dir_cat = "Linear vs Boosting"
                
            if dir_cat:
                s1_pairwise_results["by_contrast_directional"][dir_cat][1] += 1
                if pred == target:
                    s1_pairwise_results["by_contrast_directional"][dir_cat][0] += 1
                    
            agg_cat = None
            if lA == lB:
                agg_cat = "same-learner optimization"
            elif (lA in boosting and lB == "catboost") or (lB in boosting and lA == "catboost"):
                agg_cat = "CatBoost vs HistGB"
            elif (lA in boosting and lB == "extra_trees") or (lB in boosting and lA == "extra_trees"):
                agg_cat = "Boosting vs ExtraTrees"
            elif (lA in boosting and lB in linear) or (lB in boosting and lA in linear):
                agg_cat = "Boosting vs Linear"
                
            if agg_cat:
                s1_pairwise_results["by_contrast_aggregated"][agg_cat][1] += 1
                if pred == target:
                    s1_pairwise_results["by_contrast_aggregated"][agg_cat][0] += 1

# Listwise on Stage 1 (finite choice)
s1_fc_correct = 0
with torch.inference_mode():
    for ex in listwise_val_examples:
        messages = ex["messages"]
        target = ex.get("target_text", "").strip()
        p_text = tokenizer.apply_chat_template(messages[:-1], tokenize=False, add_generation_prompt=True)
        p_inputs = tokenizer(p_text, return_tensors="pt").to(model1.device)
        
        user_content = messages[-2]["content"]
        menu_cands = re.findall(r"(C\d\d):", user_content)
        
        out_p = model1(p_inputs["input_ids"], use_cache=True)
        past_kv = out_p.past_key_values
        next_token_logits = out_p.logits[0, -1, :]
        log_probs0 = F.log_softmax(next_token_logits, dim=-1)
        
        cand_scores = {}
        for cid in menu_cands:
            c_toks = tokenizer.encode(cid, add_special_tokens=False)
            lp_sum = log_probs0[c_toks[0]].item()
            cur_kv = past_kv
            last_tok = c_toks[0]
            for t_next in c_toks[1:]:
                tok_tensor = torch.tensor([[last_tok]], device=model1.device)
                out_tok = model1(tok_tensor, past_key_values=cur_kv, use_cache=True)
                cur_kv = out_tok.past_key_values
                lp_step = F.log_softmax(out_tok.logits[0, -1, :], dim=-1)[t_next].item()
                lp_sum += lp_step
                last_tok = t_next
            cand_scores[cid] = lp_sum / len(c_toks)
        sorted_c = sorted(cand_scores.items(), key=lambda x: x[1], reverse=True)
        if sorted_c[0][0] == target:
            s1_fc_correct += 1

del model1
gc.collect()
torch.cuda.empty_cache()

# Load Stage-2 validation metrics for comparison
with open(f"{OUTPUT_DIR}/STAGE2_VALIDATION_METRICS.json") as f:
    s2_val_metrics = json.load(f)

# Format comparison artifact
s1_pw = s1_pairwise_results
s1_pw_tot = s1_pw["total"]
s1_pw_acc = s1_pw["correct"] / s1_pw_tot if s1_pw_tot > 0 else 0.0

s2_pw = s2_val_metrics["pairwise_validation"]
s2_pw_acc = s2_pw["accuracy"]

selection_comparison = {
    "spec_id": "STAGE1_VS_STAGE2_SELECTION_VALIDATION",
    "timestamp": datetime.now().astimezone().isoformat(),
    "validation_population": {
        "total_pairwise_examples": s1_pw_tot,
        "total_listwise_examples": len(listwise_val_examples)
    },
    "pairwise_metrics": {
        "accuracy": {
            "stage1": s1_pw_acc,
            "stage2": s2_pw_acc,
            "difference": s2_pw_acc - s1_pw_acc
        },
        "accuracy_when_target_A": {
            "stage1": s1_pw["correct_A"] / s1_pw["total_A"] if s1_pw["total_A"] > 0 else 0.0,
            "stage2": s2_pw["accuracy_when_target_A"],
            "difference": s2_pw["accuracy_when_target_A"] - (s1_pw["correct_A"] / s1_pw["total_A"] if s1_pw["total_A"] > 0 else 0.0)
        },
        "accuracy_when_target_B": {
            "stage1": s1_pw["correct_B"] / s1_pw["total_B"] if s1_pw["total_B"] > 0 else 0.0,
            "stage2": s2_pw["accuracy_when_target_B"],
            "difference": s2_pw["accuracy_when_target_B"] - (s1_pw["correct_B"] / s1_pw["total_B"] if s1_pw["total_B"] > 0 else 0.0)
        },
        "predicted_A_frequency": {
            "stage1": s1_pw["predicted_A_count"] / s1_pw_tot if s1_pw_tot > 0 else 0.0,
            "stage2": s2_pw["predicted_A_frequency"]
        },
        "predicted_B_frequency": {
            "stage1": s1_pw["predicted_B_count"] / s1_pw_tot if s1_pw_tot > 0 else 0.0,
            "stage2": s2_pw["predicted_B_frequency"]
        },
        "by_task_type": {
            tt: {
                "stage1_accuracy": (s1_pw["by_task_type"][tt][0] / s1_pw["by_task_type"][tt][1]) if s1_pw["by_task_type"][tt][1] > 0 else 0.0,
                "stage2_accuracy": s2_pw["by_task_type"][tt]["accuracy"],
                "difference": s2_pw["by_task_type"][tt]["accuracy"] - ((s1_pw["by_task_type"][tt][0] / s1_pw["by_task_type"][tt][1]) if s1_pw["by_task_type"][tt][1] > 0 else 0.0)
            } for tt in ["BINARY", "MULTICLASS", "REGRESSION"]
        },
        "by_contrast_aggregated": {
            cat: {
                "stage1_accuracy": (s1_pw["by_contrast_aggregated"][cat][0] / s1_pw["by_contrast_aggregated"][cat][1]) if s1_pw["by_contrast_aggregated"][cat][1] > 0 else 0.0,
                "stage2_accuracy": s2_pw["by_contrast"][cat]["accuracy"],
                "difference": s2_pw["by_contrast"][cat]["accuracy"] - ((s1_pw["by_contrast_aggregated"][cat][0] / s1_pw["by_contrast_aggregated"][cat][1]) if s1_pw["by_contrast_aggregated"][cat][1] > 0 else 0.0)
            } for cat in s1_pw["by_contrast_aggregated"]
        }
    },
    "listwise_metrics": {
        "stage2_greedy_top1_accuracy": greedy_correct / len(listwise_val_examples),
        "stage2_finite_choice_top1_accuracy": finite_choice_correct / len(listwise_val_examples),
        "stage1_finite_choice_top1_accuracy": s1_fc_correct / len(listwise_val_examples)
    }
}

with open(f"{OUTPUT_DIR}/STAGE1_VS_STAGE2_SELECTION_VALIDATION.json", "w") as f:
    json.dump(selection_comparison, f, indent=2)
print("Written STAGE1_VS_STAGE2_SELECTION_VALIDATION.json")

print("\n================ AUDIT SUMMARY COMPLETED ================")
print(f"Stage 1 Pairwise Accuracy: {s1_pw_acc * 100:.2f}%")
print(f"Stage 2 Pairwise Accuracy: {s2_pw_acc * 100:.2f}% (Diff: {(s2_pw_acc - s1_pw_acc) * 100:+.2f}%)")
print(f"Stage 2 Listwise Greedy: {greedy_correct}/{len(listwise_val_examples)} ({greedy_correct/len(listwise_val_examples)*100:.1f}%)")
print(f"Stage 2 Listwise Finite-Choice: {finite_choice_correct}/{len(listwise_val_examples)} ({finite_choice_correct/len(listwise_val_examples)*100:.1f}%)")
print(f"Stage 1 Listwise Finite-Choice: {s1_fc_correct}/{len(listwise_val_examples)} ({s1_fc_correct/len(listwise_val_examples)*100:.1f}%)")
print(f"Operational Transitions: {dict(transition_counts)}")
