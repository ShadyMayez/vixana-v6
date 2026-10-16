"""Generated-only fixtures for the fixed, read-only evidence selector."""

from __future__ import annotations

from copy import deepcopy
import io
import json
from pathlib import Path

import pytest

from . import verifier as v


def fixture():
    development = list(range(6))
    targets = ["0", "1", "0", "1", "0", "1"]
    predictions = [[0.9, 0.1] if target == "0" else [0.1, 0.9] for target in targets]
    folds = []
    for index in range(3):
        val = [f"r{2*index}", f"r{2*index+1}"]
        folds.append({"fold_idx": index, "fold_id": f"fold_{index}", "fold_digest": f"fold_digest_{index}",
                      "fold_train_row_ids": [f"r{i}" for i in range(6) if f"r{i}" not in val],
                      "fold_val_row_ids": val})
    evaluations = []
    records = []
    oof_digests = []
    for index, experiment in enumerate(v.EXPERIMENTS):
        candidate = {"candidate_id": f"c_{index}", "learner_id": "logistic_regression", "task_type": "BINARY",
                     "hyperparameters": {"C": index + 1}, "preprocessing_recipe_digest": "a"*64,
                     "seed": 510, "schema_version": "synthetic-candidate/1"}
        candidate["candidate_digest"] = v.canonical_digest({
            "learner_id": candidate["learner_id"], "task_type": "BINARY", "hyperparameters": candidate["hyperparameters"],
            "preprocessing_recipe_digest": "a"*64, "seed": 510, "output_contract": "PROBABILITY",
            "schema_version": candidate["schema_version"]})
        results = []
        for fold in folds:
            ids = fold["fold_val_row_ids"]
            results.append({"fold_id": fold["fold_id"], "fold_digest": fold["fold_digest"],
                            "modeling_program_digest": "b"*64, "preprocessing_program_digest": "a"*64,
                            "fitted_preprocessing_pipeline_digest": "c"*64, "fitted_model_digest": "d"*64,
                            "learner_id": candidate["learner_id"], "prediction_row_ids": ids,
                            "prediction_kind": "PROBABILITY", "predictions": [predictions[int(r[1:])] for r in ids],
                            "class_order": ["0", "1"], "task_type": "BINARY", "schema_version": "synthetic-fold/1"})
        oof = {"candidate_digest": candidate["candidate_digest"], "evaluation_digest": experiment,
               "row_ids": [f"r{i}" for i in development], "predictions": predictions, "true_targets": targets,
               "task_type": "BINARY", "metric_name": "roc_auc", "primary_metric_score": 1.0,
               "class_order": ["0", "1"], "schema_version": "synthetic-oof/1"}
        oof["digest"] = v.canonical_digest(oof)
        oof_digests.append(oof["digest"])
        evaluations.append({"candidate": candidate, "candidate_digest": candidate["candidate_digest"],
                            "evaluation_digest": experiment, "status": "COMPLETED", "primary_oof_metric": 1.0,
                            "per_fold_metrics": [1.0]*3, "fold_results": results, "oof_artifact": oof})
        target = {"proposal_id": "p_"+experiment[:16], "learner_id": candidate["learner_id"],
                  "preprocessing_program_id": "surv_synthetic", "hyperparameters": candidate["hyperparameters"],
                  "deterministic_seed": 510, "round_number": 1,
                  "rationale": "Explore a registered configuration with the available development features and preprocessing recipe."}
        records.append({"example_id": v.EXAMPLES[0 if index == 0 else 2], "example_type": "TYPE_A_PROPOSAL",
                        "dataset_family": "jm1", "split": "train", "task_type": "BINARY", "target": json.dumps(target),
                        "active_survivor_ids": ["surv_synthetic"],
                        "provenance": {"source_run_id": experiment, "configuration_sha256": candidate["candidate_digest"],
                                       "complete_oof_digest": oof["digest"]}})
    correction = deepcopy(records[0])
    correction["example_id"] = v.EXAMPLES[1]
    correction["example_type"] = "TYPE_B_CORRECTION"
    correction["parent_example_id"] = v.EXAMPLES[0]
    repaired = json.loads(correction["target"])
    repaired.update(round_number=2, parent_proposal_id=repaired["proposal_id"], proposal_id=repaired["proposal_id"]+"_repair")
    correction["target"] = json.dumps(repaired)
    correction["correction"] = {"invalid_response": "{\"learner_id\":\"wrong\"}",
                                "expected_rejection_code": "UNKNOWN_LEARNER",
                                "feedback": {"rejection_code": "UNKNOWN_LEARNER", "hard_stop": False}}
    records.insert(1, correction)
    receipt = {"schema_version": "vixana.5.10b.batch-aggregate/1", "dataset_id": "46979",
               "dataset_sha256": "e"*64, "acquisition_manifest_sha256": "f"*64,
               "evaluation_plan_sha256": "1"*64, "batch_receipt_sha256": {},
               "development_indices": development, "protected_outer_indices": [6, 7],
               "descriptor": {"dataset_id": "46979", "dataset_sha256": "e"*64, "family": "jm1", "split": "train"},
               "provenance": {"dataset_fingerprint": "2"*64, "outer_train_fingerprint": "3"*64,
                              "inner_cv_manifest_digest": "4"*64},
               "inner_folds": folds,
               "preprocessing_survivors": [{"candidate_id": "surv_synthetic", "program_digest": "a"*64}],
               "all_evaluations": evaluations}
    return receipt, records, tuple(oof_digests)


def scan(receipt, records):
    raw_receipt = json.dumps(receipt, separators=(",", ":")).encode()
    raw_records = b"".join(json.dumps(record, separators=(",", ":")).encode()+b"\n" for record in records)
    budget = v.Budget(len(raw_receipt)+len(raw_records)+2)
    selected_receipt, _ = v.scan_receipt(io.BytesIO(raw_receipt), file_cap=len(raw_receipt)+1, budget=budget)
    selected_records, _ = v.scan_records(io.BytesIO(raw_records), file_cap=len(raw_records)+1, budget=budget)
    return selected_receipt, selected_records


def verify(receipt, records, digests):
    return v.verify_selected(*scan(receipt, records), expected_oof=digests)


def test_valid_fixed_pilot_and_type_b_injected_replay():
    receipt, records, digests = fixture()
    result = verify(receipt, records, digests)
    assert result["receipt_internal_consistency"] is True
    assert result["dataset_receipt_authenticated"] is False
    assert result["new_training_examples_admitted"] == 0
    by_id = {record["example_id"]: record for record in records}
    assert v.replay_type_b_synthetic(by_id[v.EXAMPLES[0]], by_id[v.EXAMPLES[1]], validator=lambda *_: {
        "accepted": False, "feedback": {"rejection_code": "UNKNOWN_LEARNER", "hard_stop": False}})


@pytest.mark.parametrize("mutation, code", [
    (lambda r, x: r["all_evaluations"].pop(), "MISSING_FIXED_EXPERIMENT"),
    (lambda r, x: r["all_evaluations"].append(deepcopy(r["all_evaluations"][0])), "EXPERIMENT_IDENTITY_DUPLICATE_OR_MISSING"),
    (lambda r, x: r["inner_folds"].pop(), "FOLD_COUNT"),
    (lambda r, x: r["inner_folds"][0]["fold_train_row_ids"].append("r0"), "FOLD_TRAIN_VALIDATION_OVERLAP"),
    (lambda r, x: r["all_evaluations"][0]["oof_artifact"]["row_ids"].pop(), "OOF_ROW_OR_TASK_IDENTITY"),
    (lambda r, x: r["all_evaluations"][0]["oof_artifact"].update(digest="0"*64), "OOF_DIGEST_MISMATCH"),
    (lambda r, x: r["all_evaluations"][0].update(primary_oof_metric=0.4), "EVALUATION_METRIC_MISMATCH"),
    (lambda r, x: r["preprocessing_survivors"].clear(), "PREPROCESSING_IDENTITY"),
    (lambda r, x: r.update(protected_outer_targets=["secret"]), "PROTECTED_OUTCOME_FIELD"),
    (lambda r, x: x[1].update(parent_example_id="wrong"), "TYPE_B_PARENT_IDENTITY"),
])
def test_mutations_fail_closed(mutation, code):
    receipt, records, digests = fixture()
    mutation(receipt, records)
    with pytest.raises(v.EvidenceError, match=code):
        verify(receipt, records, digests)


@pytest.mark.parametrize("mutation, code", [
    (lambda c: c["correction"].update(expected_rejection_code="WRONG"), "TYPE_B_REJECTION_CODE"),
    (lambda c: c["correction"].update(feedback={"rejection_code": "DIFFERENT"}), "TYPE_B_FEEDBACK_MISMATCH"),
    (lambda c: c.update(parent_example_id="different"), "TYPE_B_PARENT_IDENTITY"),
    (lambda c: c["correction"].pop("invalid_response"), "TYPE_B_INPUT_MISSING"),
])
def test_type_b_replay_rejects_conflicts(mutation, code):
    _, records, _ = fixture()
    correction = records[1]
    mutation(correction)
    with pytest.raises(v.EvidenceError, match=code):
        v.replay_type_b_synthetic(records[0], correction, validator=lambda *_: {
            "accepted": False, "feedback": {"rejection_code": "UNKNOWN_LEARNER", "hard_stop": False}})


@pytest.mark.parametrize("raw", [b'{"a":1,"a":2}', b'{"a": [1,}', b'{"a": tru}', b'{"a": 01}', b'{"a": 1} trailing'])
def test_parser_rejects_duplicate_or_malformed_json(raw):
    scanner = v.Scanner(io.BytesIO(raw), file_cap=len(raw)+1, budget=v.Budget(len(raw)+1))
    with pytest.raises(v.EvidenceError):
        scanner.value()
        scanner.finish()


def test_physical_caps_and_output_cap():
    receipt, _, _ = fixture()
    raw = json.dumps(receipt).encode()
    with pytest.raises(v.EvidenceError, match="PHYSICAL_BYTE_CAP"):
        v.scan_receipt(io.BytesIO(raw), file_cap=10, budget=v.Budget(100))
    with pytest.raises(v.EvidenceError, match="OUTPUT_BUDGET_EXHAUSTED"):
        v.bounded_report({"long": "x"*100}, max_bytes=10)


def test_nofollow_and_identity_drift(tmp_path: Path):
    source = tmp_path / "fixture.txt"
    source.write_text("synthetic")
    link = tmp_path / "link.txt"
    link.symlink_to(source)
    with pytest.raises(v.EvidenceError, match="NONREGULAR_OR_SYMLINK"):
        v.nofollow_regular(link)
    stream, identity = v.nofollow_regular(source)
    with stream:
        source.write_text("changed synthetic fixture")
        with pytest.raises(v.EvidenceError, match="FILE_IDENTITY_DRIFT"):
            v.assert_stable(stream, identity)


def test_frozen_source_pins_fail_closed(tmp_path: Path):
    name = "backend/automl/v6/modeling_search.py"
    source = tmp_path / "snapshot" / name
    source.parent.mkdir(parents=True)
    source.write_text("synthetic source")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"sources": {name: "0"*64}}))
    with pytest.raises(v.EvidenceError, match="FROZEN_SOURCE_HASH"):
        v.verify_frozen_sources(manifest, tmp_path / "snapshot", (name,))

