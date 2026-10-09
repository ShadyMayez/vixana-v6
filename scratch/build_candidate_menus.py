import hashlib
import json
import random
from pathlib import Path
from unittest.mock import MagicMock

from backend.automl.v6.contracts import TaskType
from backend.automl.v6.modeling_search import DeterministicModelingCandidateGenerator
from backend.automl.v6.modeling_agent_boundary import ProposalValidator, ModelingAgentProposal
from backend.automl.v6.modeling_registry import DEFAULT_LEARNER_CAPABILITY_REGISTRY

PROTOCOL_FIXED_SEED = "VIXANA_V6_CONSTRAINED_BASE_COMPARATOR_SEED_20261003"
OUTPUT_DIR = Path("artifacts/llm_finetune/constrained_comparator")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Build survivors descriptors
d_std = hashlib.sha256(b"surv_standard_ordinal").hexdigest()
d_rob = hashlib.sha256(b"surv_robust_ordinal").hexdigest()
d_nat = hashlib.sha256(b"surv_native_categorical").hexdigest()

s_std = MagicMock(candidate_id="surv_standard_ordinal", program_digest=d_std)
s_rob = MagicMock(candidate_id="surv_robust_ordinal", program_digest=d_rob)
s_nat = MagicMock(candidate_id="surv_native_categorical", program_digest=d_nat)
survivors = [s_std, s_rob, s_nat]
surv_map = {d_std: "surv_standard_ordinal", d_rob: "surv_robust_ordinal", d_nat: "surv_native_categorical"}
active_survivors = ["surv_standard_ordinal", "surv_robust_ordinal", "surv_native_categorical"]

with open("artifacts/llm_finetune/sealed_v2_1_final/SEALED_TASK_MAP_V2.json") as f:
    task_map_data = json.load(f)
tasks = task_map_data["task_map"]

manifest_lines = []
total_candidates_generated = 0
total_candidates_validated = 0
menu_audit_records = []

for task in tasks:
    family_id = task["canonical_family_id"]
    task_type_str = task["task_type"]
    task_type = TaskType(task_type_str)
    metric = task["canonical_metric"]
    metric_direction = "MAXIMIZE" if metric in ("roc_auc", "accuracy", "f1") else "MINIMIZE"

    # 1. Deterministic candidate generation from production generator
    raw_candidates = DeterministicModelingCandidateGenerator.generate_candidates(
        survivors=survivors,
        task_type=task_type,
        seed=42,
        max_candidates=36
    )

    validated_candidates = []
    for c in raw_candidates:
        surv_id = surv_map[c.preprocessing_recipe_digest]
        prop = ModelingAgentProposal(
            proposal_id=c.candidate_id,
            learner_id=c.learner_id,
            preprocessing_program_id=surv_id,
            hyperparameters=c.hyperparameters,
            deterministic_seed=c.seed,
            rationale="Deterministic menu candidate",
            round_number=1,
            parent_proposal_id=None
        )
        is_valid, feedback = ProposalValidator.validate(
            proposal=prop,
            registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
            task_type=task_type,
            active_survivor_ids=active_survivors
        )
        assert is_valid, f"Validation failure on {family_id} - {c.candidate_id}: {feedback}"
        total_candidates_validated += 1
        validated_candidates.append({
            "generator_candidate_id": c.candidate_id,
            "learner_id": c.learner_id,
            "preprocessing_program_id": surv_id,
            "hyperparameters": c.hyperparameters,
            "deterministic_seed": c.seed,
            "search_origin": c.search_origin,
        })

    # 2. Deterministic presentation shuffling (seed = SHA256(family_id + PROTOCOL_FIXED_SEED))
    seed_str = f"{family_id}:{PROTOCOL_FIXED_SEED}"
    seed_hash = hashlib.sha256(seed_str.encode("utf-8")).hexdigest()
    seed_int = int(seed_hash[:8], 16)
    rng = random.Random(seed_int)

    shuffled = list(validated_candidates)
    rng.shuffle(shuffled)

    # 3. Assign opaque candidate IDs C000 .. C035
    menu = []
    for idx, item in enumerate(shuffled):
        menu_id = f"C{idx:03d}"
        c_entry = dict(item)
        c_entry["candidate_menu_id"] = menu_id
        menu.append(c_entry)

    # 4. Compute presentation order hash
    order_repr = json.dumps([
        {"id": c["candidate_menu_id"], "l": c["learner_id"], "p": c["preprocessing_program_id"], "hp": c["hyperparameters"]}
        for c in menu
    ], sort_keys=True)
    presentation_order_hash = hashlib.sha256(order_repr.encode("utf-8")).hexdigest()

    # 5. Build prompt representation
    menu_lines = []
    for c in menu:
        hp_str = ", ".join(f"{k}={v}" for k, v in sorted(c["hyperparameters"].items()))
        menu_lines.append(f"- {c['candidate_menu_id']}: learner={c['learner_id']}, preprocessing={c['preprocessing_program_id']}, hyperparameters={{{hp_str}}}")

    prompt_text = (
        f"Task: Select the optimal machine learning modeling candidate for the specified tabular dataset.\n\n"
        f"Dataset Profile:\n"
        f"- Family ID: {family_id}\n"
        f"- Task Type: {task_type.value}\n"
        f"- Rows: {task.get('rows', 'Unknown')}\n"
        f"- Features: {task.get('features', 'Unknown')}\n"
        f"- Classes: {task.get('class_count', 0)}\n"
        f"- Evaluation Metric: {metric} (Direction: {metric_direction})\n\n"
        f"Available Candidates Menu:\n"
        + "\n".join(menu_lines) + "\n\n"
        f"Instruction:\n"
        f"Evaluate the characteristics of this dataset and select the single candidate identifier from the menu above that you predict will achieve the best out-of-fold performance.\n"
        f"Respond strictly with the single 4-character candidate identifier (e.g., C000).\n\n"
        f"Selected Candidate: "
    )
    prompt_sha256 = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()

    # Collect audit summary
    learners_in_menu = sorted(list(set(c["learner_id"] for c in menu)))
    preprocs_in_menu = sorted(list(set(c["preprocessing_program_id"] for c in menu)))
    pairs_in_menu = sorted(list(set((c["learner_id"], c["preprocessing_program_id"]) for c in menu)))

    task_record = {
        "canonical_family_id": family_id,
        "task_id": task["source_task_id"],
        "task_type": task_type.value,
        "canonical_metric": metric,
        "metric_direction": metric_direction,
        "candidate_count": len(menu),
        "validator_pass_count": len(menu),
        "validator_fail_count": 0,
        "presentation_seed_int": seed_int,
        "presentation_order_hash": presentation_order_hash,
        "prompt_sha256": prompt_sha256,
        "learner_coverage": learners_in_menu,
        "preprocessing_coverage": preprocs_in_menu,
        "unique_learner_preprocessing_pairs_count": len(pairs_in_menu),
        "prompt_text": prompt_text,
        "candidates": menu,
    }
    manifest_lines.append(task_record)
    total_candidates_generated += len(menu)

    menu_audit_records.append({
        "canonical_family_id": family_id,
        "task_type": task_type.value,
        "candidate_count": len(menu),
        "learner_count": len(learners_in_menu),
        "preprocessing_count": len(preprocs_in_menu),
        "pairs_count": len(pairs_in_menu),
        "presentation_order_hash": presentation_order_hash,
        "prompt_sha256": prompt_sha256,
    })

manifest_path = OUTPUT_DIR / "CONSTRAINED_CANDIDATE_MENU_MANIFEST.jsonl"
with open(manifest_path, "w") as f:
    for rec in manifest_lines:
        f.write(json.dumps(rec) + "\n")

audit_path = OUTPUT_DIR / "CONSTRAINED_CANDIDATE_MENU_GENERATOR_AUDIT.json"
audit_data = {
    "schema_version": "vixana.v6.constrained-candidate-menu-generator-audit/1.0",
    "timestamp": "2026-10-03T13:15:00Z",
    "generator_class": "backend.automl.v6.modeling_search.DeterministicModelingCandidateGenerator",
    "validator_class": "backend.automl.v6.modeling_agent_boundary.ProposalValidator",
    "protocol_fixed_seed": PROTOCOL_FIXED_SEED,
    "total_families": len(tasks),
    "total_candidates_generated": total_candidates_generated,
    "total_candidates_validated": total_candidates_validated,
    "invalid_candidates_in_menu": 0,
    "candidate_count_per_task": 36,
    "opaque_id_format": "C000 to C035 (strictly 4 characters, 4 tokens in Qwen tokenizer)",
    "task_summaries": menu_audit_records,
}
with open(audit_path, "w") as f:
    json.dump(audit_data, f, indent=2)

print(f"Generated {len(manifest_lines)} task menus with {total_candidates_generated} total valid candidates.")
print(f"Wrote manifest to {manifest_path}")
print(f"Wrote audit to {audit_path}")
