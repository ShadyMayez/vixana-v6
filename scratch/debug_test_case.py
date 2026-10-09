import json
from backend.automl.v6.modeling_agent_boundary import parse_agent_proposal, ProposalValidator
from backend.automl.v6.modeling_registry import build_default_learner_registry
from backend.automl.v6.contracts import TaskType

registry = build_default_learner_registry()
STANDARD_SURVIVORS = [
    "surv_native_categorical_passthrough",
    "surv_std_scaler_imputer",
    "surv_target_encoder_minmax",
    "surv_standard_ordinal",
    "surv_robust_ordinal",
    "surv_standard_onehot"
]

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

cases = []
with open('artifacts/llm_finetune/stage2_retraining_plan/STAGE2_OPERATIONAL_RAW_GENERATIONS.jsonl') as f:
    for line in f:
        cases.append(json.loads(line))

valid_count = 0
allow_count = 0
parseable_count = 0

for i, c in enumerate(cases):
    gen = c['raw_generation']
    tt_str = c['task_type']
    tt = TaskType.REGRESSION if "REGRESSION" in tt_str else (TaskType.MULTICLASS if "MULTI" in tt_str else TaskType.BINARY)
    try:
        props = extract_and_parse_proposals(gen)
        parseable_count += 1
        all_allowed = all(registry.is_available(p.learner_id) for p in props)
        if all_allowed:
            allow_count += 1
        all_v = True
        for p in props:
            survs = STANDARD_SURVIVORS + [p.preprocessing_program_id]
            is_v, fb = ProposalValidator.validate(p, registry, tt, survs)
            if not is_v:
                all_v = False
                print(f"Case {c['case_id']} REJECTED: {fb.error_message if fb else 'no fb'}")
                break
        if all_v:
            valid_count += 1
    except Exception as e:
        print(f"Case {c['case_id']} PARSE/OTHER EXCEPTION: {e}")

print(f"\n==================================================")
print(f"TOTAL CASES: {len(cases)}")
print(f"PARSEABLE: {parseable_count}/{len(cases)} ({parseable_count/len(cases)*100:.1f}%)")
print(f"ALLOWLIST COMPLIANT: {allow_count}/{len(cases)} ({allow_count/len(cases)*100:.1f}%)")
print(f"VALID PROPOSALS: {valid_count}/{len(cases)} ({valid_count/len(cases)*100:.1f}%)")
print(f"==================================================")
