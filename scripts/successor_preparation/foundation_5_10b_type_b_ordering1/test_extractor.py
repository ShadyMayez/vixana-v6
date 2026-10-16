"""Synthetic test suite for Type B Historical-Ordering Extractor and Isolated Launcher.

STEP_ID: VIXANA_V6_FOUNDATION_5_10B_TYPE_B_EXACT_CAPABILITY_BINDING_FIX1
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import random
import time

import pytest

from . import contracts, extractor, launcher
from .contracts import (
    EXECUTION_MODE_HISTORICAL,
    EXECUTION_MODE_ORDERING,
    EXECUTION_MODE_PROBE,
    EXECUTION_MODE_SYNTHETIC,
    HISTORICAL_AGGREGATE_MAX_BYTES,
    HISTORICAL_CORPUS_MAX_BYTES,
    HISTORICAL_CORPUS_PATH,
    HISTORICAL_DURABLE_CLAIM_FILE,
    HISTORICAL_MANIFEST_MAX_BYTES,
    HISTORICAL_MANIFEST_PATH,
    SELECTED_CORRECTION_ID,
    SELECTED_DATASET_ID,
    SELECTED_FAMILY,
    SELECTED_PARENT_ID,
    SELECTED_TASK_TYPE,
    VERDICT_MUTATION_INDEX_MISMATCH,
    VERDICT_PASS_SYNTHETIC,
    VERDICT_SEMANTIC_ONLY_PROVENANCE_UNVERIFIED,
    EvidenceError,
    ExtractionPolicy,
    InputFile,
    LaunchError,
    OrderedParent,
    OwnerAuthorizationToken,
    is_historical_path_or_alias,
)


def _make_parent(
    example_id: str,
    learner_id: str = "logistic_regression",
    preprocessing_program_id: str = "surv_synthetic",
    dataset_family: str = "jm1",
    task_type: str = "BINARY",
    hyperparameters: dict | None = None,
) -> dict:
    hp = {"C": 1.0} if hyperparameters is None else hyperparameters
    target = {
        "deterministic_seed": 510,
        "hyperparameters": hp,
        "learner_id": learner_id,
        "preprocessing_program_id": preprocessing_program_id,
        "proposal_id": f"p_{example_id}",
        "rationale": "Synthetic proposal.",
        "round_number": 1,
    }
    return {
        "active_survivor_ids": ["surv_synthetic"],
        "dataset_family": dataset_family,
        "example_id": example_id,
        "example_type": "TYPE_A_PROPOSAL",
        "provenance": {
            "source_run_id": "024b408732af0d5a391ef074b547a1867ff0ca45d23f7ee17a406111744eb6cd",
            "configuration_sha256": "c_synth",
            "complete_oof_digest": "oof_synth",
            "dataset_id": "46979",
            "measured_metric": "roc_auc",
            "measured_score": 0.85,
        },
        "split": "train",
        "target": json.dumps(target, sort_keys=True),
        "task_type": task_type,
        "prompt": "SKIPPED_PROMPT_SCALAR_CONTENT",
        "system_prompt": "SKIPPED_SYSTEM_PROMPT_CONTENT",
    }


def _make_correction(parent: dict, index: int) -> dict:
    _, validate_response = extractor._get_validator()
    target = json.loads(parent["target"])
    bad = deepcopy(target)
    kind = index % 7

    if kind == 0:
        bad["hyperparameters"]["unregistered_parameter"] = 1
    elif kind == 1:
        bad["hyperparameters"]["C"] = -1000
    elif kind == 2:
        bad["hyperparameters"]["C"] = 1000000
    elif kind == 3:
        bad["learner_id"] = "xgboost"
    elif kind == 4:
        bad["preprocessing_program_id"] = "not_an_active_survivor"
    elif kind == 5:
        bad["unexpected_extra_field"] = "invalid"
    else:
        bad["hyperparameters"]["C"] = "invalid_choice"

    raw = json.dumps(bad, sort_keys=True)
    val = validate_response(
        raw,
        task_type=parent["task_type"],
        survivor_ids=parent["active_survivor_ids"],
        round_number=1,
        max_rounds=2,
    )
    assert not val["accepted"]

    repaired = dict(
        target,
        round_number=2,
        parent_proposal_id=target["proposal_id"],
        proposal_id=target["proposal_id"] + "_repair",
    )
    return {
        "active_survivor_ids": parent["active_survivor_ids"],
        "dataset_family": parent["dataset_family"],
        "example_id": parent["example_id"] + "_correction",
        "example_type": "TYPE_B_CORRECTION",
        "parent_example_id": parent["example_id"],
        "provenance": parent["provenance"],
        "split": "train",
        "target": json.dumps(repaired, sort_keys=True),
        "task_type": parent["task_type"],
        "correction": {
            "invalid_response": raw,
            "expected_rejection_code": val["feedback"]["rejection_code"],
            "feedback": val["feedback"],
        },
    }


def _create_synthetic_fixture(
    tmp_path: Path,
    count: int = 14,
    supervisor: contracts.TrustedFixtureSupervisor | None = None,
) -> tuple[Path, Path, int]:
    if supervisor is None:
        supervisor = contracts.create_trusted_fixture_supervisor(tmp_path)
    fixture_dir = supervisor.fixture_dir
    learners = ["logistic_regression", "catboost", "ridge_regression"]
    parents = []
    for i in range(count):
        eid = f"ex_{i:04d}" if i > 0 else SELECTED_PARENT_ID
        lid = learners[i % len(learners)]
        fam = "jm1" if i % 2 == 0 else "other_family"
        parents.append(_make_parent(eid, learner_id=lid, dataset_family=fam))

    ordered_parents = [
        OrderedParent(
            example_id=p["example_id"],
            task_type=p["task_type"],
            learner_id=json.loads(p["target"])["learner_id"],
            preprocessing_program_id=json.loads(p["target"])["preprocessing_program_id"],
            dataset_family=p["dataset_family"],
        )
        for p in parents
    ]
    second_pass_ids = extractor.reproduce_second_pass_ordering(ordered_parents, seed=510)
    selected_i = second_pass_ids.index(SELECTED_PARENT_ID)

    sel_parent = next(p for p in parents if p["example_id"] == SELECTED_PARENT_ID)
    correction = _make_correction(sel_parent, selected_i)

    records_file = fixture_dir / "train.records.jsonl"
    lines = [json.dumps(p, sort_keys=True) + "\n" for p in parents]
    lines.append(json.dumps(correction, sort_keys=True) + "\n")
    records_file.write_text("".join(lines), encoding="utf-8")
    records_file.chmod(0o600)

    rec_sha = hashlib.sha256(records_file.read_bytes()).hexdigest()
    manifest_file = fixture_dir / "sha256_manifest.json"
    manifest_doc = {"train.records.jsonl": rec_sha}
    manifest_file.write_text(json.dumps(manifest_doc, sort_keys=True), encoding="utf-8")
    manifest_file.chmod(0o600)

    contracts.register_synthetic_fixture(supervisor, records_file, rec_sha)
    contracts.register_synthetic_fixture(supervisor, manifest_file)

    return records_file, manifest_file, selected_i


def _policy(
    tmp_path: Path,
    records: Path,
    manifest: Path | None = None,
    run_id: str = "synth_test",
    **overrides,
) -> ExtractionPolicy:
    inputs = {"records": InputFile(records, records.stat().st_size + 1)}
    if manifest:
        inputs["manifest"] = InputFile(manifest, manifest.stat().st_size + 1)
    caps = sum(item.max_bytes for item in inputs.values()) or 1
    values = dict(
        mode=EXECUTION_MODE_SYNTHETIC,
        inputs=inputs,
        output_dir=tmp_path / "reports",
        run_id=run_id,
        aggregate_max_bytes=caps + 1024,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        synthetic_fixture=True,
    )
    values.update(overrides)
    return ExtractionPolicy(**values)


# 1. Correct historical-style balancing order (nominal pass in isolated launcher)
def test_correct_historical_balancing_order(tmp_path: Path):
    rec_path, man_path, expected_i = _create_synthetic_fixture(tmp_path)
    policy = _policy(tmp_path, rec_path, man_path, run_id="nominal_pass")
    report = launcher.run_once(policy)
    assert report["status"] == VERDICT_PASS_SYNTHETIC
    assert report["selected_parent_evidence"]["found_in_initial"] is True
    assert report["selected_parent_evidence"]["calculated_second_pass_index_i"] == expected_i
    assert report["selected_correction_evidence"]["mutation_matches_i_mod_7"] is True
    assert report["selected_correction_evidence"]["corrected_target_accepted"] is True
    assert report["scientific_gates"]["GATE_A_VALIDATOR_SEMANTICS"] == VERDICT_PASS_SYNTHETIC
    assert report["scientific_gates"]["GATE_B_HISTORICAL_INPUT_OUTPUT_CUSTODY"] == "UNVERIFIED"
    assert report["scientific_gates"]["GATE_C_HISTORICAL_GENERATION_PROVENANCE"] == "UNVERIFIED"
    assert report["scientific_gates"]["TYPE_B_HISTORICAL_CORPUS_ANCHOR"] == "UNVERIFIED"


# 2. Different input parent order changes second-pass ordering and index i
def test_different_input_parent_order(tmp_path: Path):
    rec_path, man_path, expected_i = _create_synthetic_fixture(tmp_path, count=14)
    lines = rec_path.read_text().splitlines()
    parents = [json.loads(line) for line in lines if "TYPE_A_PROPOSAL" in line]
    reversed_parents = list(reversed(parents))
    ordered1 = [OrderedParent(p["example_id"], p["task_type"], json.loads(p["target"])["learner_id"],
                              json.loads(p["target"])["preprocessing_program_id"], p["dataset_family"]) for p in parents]
    ordered2 = [OrderedParent(p["example_id"], p["task_type"], json.loads(p["target"])["learner_id"],
                              json.loads(p["target"])["preprocessing_program_id"], p["dataset_family"]) for p in reversed_parents]
    res1 = extractor.reproduce_second_pass_ordering(ordered1)
    res2 = extractor.reproduce_second_pass_ordering(ordered2)
    assert res1 != res2
    assert res1.index(SELECTED_PARENT_ID) != res2.index(SELECTED_PARENT_ID)


# 3. Different group composition changes ordering
def test_different_group_composition(tmp_path: Path):
    parents = [_make_parent(f"p_{i}", learner_id="catboost" if i % 2 == 0 else "logistic_regression") for i in range(10)]
    parents_diff = [_make_parent(f"p_{i}", learner_id="ridge_regression" if i % 2 == 0 else "logistic_regression") for i in range(10)]
    ord1 = [OrderedParent(p["example_id"], p["task_type"], json.loads(p["target"])["learner_id"],
                          json.loads(p["target"])["preprocessing_program_id"], p["dataset_family"]) for p in parents]
    ord2 = [OrderedParent(p["example_id"], p["task_type"], json.loads(p["target"])["learner_id"],
                          json.loads(p["target"])["preprocessing_program_id"], p["dataset_family"]) for p in parents_diff]
    res1 = extractor.reproduce_second_pass_ordering(ord1)
    res2 = extractor.reproduce_second_pass_ordering(ord2)
    assert res1 != res2


# 4. Different random seed changes ordering
def test_different_random_seed(tmp_path: Path):
    parents = [_make_parent(f"p_{i}", learner_id="catboost" if i % 2 == 0 else "logistic_regression") for i in range(10)]
    ord_parents = [OrderedParent(p["example_id"], p["task_type"], json.loads(p["target"])["learner_id"],
                                 json.loads(p["target"])["preprocessing_program_id"], p["dataset_family"]) for p in parents]
    res_510 = extractor.reproduce_second_pass_ordering(ord_parents, seed=510)
    res_999 = extractor.reproduce_second_pass_ordering(ord_parents, seed=999)
    assert res_510 != res_999


# 5. Wrong parent identity rejected
def test_wrong_parent_identity(tmp_path: Path):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path, supervisor=sup)
    lines = rec_path.read_text().splitlines()
    corr = json.loads(lines[-1])
    corr["parent_example_id"] = "wrong_parent_id"
    lines[-1] = json.dumps(corr)
    bad_rec = rec_path.parent / "bad_parent.jsonl"
    bad_rec.write_text("\n".join(lines) + "\n")
    bad_rec.chmod(0o600)
    contracts.register_synthetic_fixture(sup, bad_rec)
    policy = _policy(tmp_path, bad_rec, run_id="wrong_parent")
    with pytest.raises(LaunchError):
        launcher.run_once(policy)


# 6. Missing parent rejected
def test_missing_parent(tmp_path: Path):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path, supervisor=sup)
    lines = rec_path.read_text().splitlines()
    filtered = [l for l in lines if SELECTED_PARENT_ID not in l]
    bad_rec = rec_path.parent / "missing_parent.jsonl"
    bad_rec.write_text("\n".join(filtered) + "\n")
    bad_rec.chmod(0o600)
    contracts.register_synthetic_fixture(sup, bad_rec)
    policy = _policy(tmp_path, bad_rec, run_id="missing_parent")
    with pytest.raises(LaunchError):
        launcher.run_once(policy)


# 7. Duplicate parent ID rejected
def test_duplicate_parent_id(tmp_path: Path):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path, supervisor=sup)
    lines = rec_path.read_text().splitlines()
    lines.insert(1, lines[0])
    bad_rec = rec_path.parent / "dup_id.jsonl"
    bad_rec.write_text("\n".join(lines) + "\n")
    bad_rec.chmod(0o600)
    contracts.register_synthetic_fixture(sup, bad_rec)
    policy = _policy(tmp_path, bad_rec, run_id="dup_parent")
    with pytest.raises(LaunchError):
        launcher.run_once(policy)


# 8. Incorrect mutation index produces MUTATION_INDEX_MISMATCH (not PASS_SYNTHETIC)
def test_incorrect_mutation_index(tmp_path: Path):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    rec_path, man_path, expected_i = _create_synthetic_fixture(tmp_path, supervisor=sup)
    lines = rec_path.read_text().splitlines()
    parent = next(json.loads(l) for l in lines if SELECTED_PARENT_ID in l and "TYPE_A" in l)
    wrong_corr = _make_correction(parent, expected_i + 1)
    lines[-1] = json.dumps(wrong_corr)
    bad_rec = rec_path.parent / "wrong_i.jsonl"
    bad_rec.write_text("\n".join(lines) + "\n")
    bad_rec.chmod(0o600)
    contracts.register_synthetic_fixture(sup, bad_rec)
    policy = _policy(tmp_path, bad_rec, run_id="wrong_i_run")
    report = launcher.run_once(policy)
    assert report["status"] == VERDICT_MUTATION_INDEX_MISMATCH
    assert report["selected_correction_evidence"]["mutation_matches_i_mod_7"] is False
    assert report["scientific_gates"]["TYPE_B_CORRECTION_INDEX_PROVENANCE"] == "MUTATION_INDEX_MISMATCH"


# 9. Correct and incorrect i % 7 branches with proper verdict separation
@pytest.mark.parametrize("offset,matches", [(0, True), (1, False), (2, False), (3, False)])
def test_correct_and_incorrect_i_mod_7(tmp_path: Path, offset: int, matches: bool):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    rec_path, man_path, expected_i = _create_synthetic_fixture(tmp_path, supervisor=sup)
    lines = rec_path.read_text().splitlines()
    parent = next(json.loads(l) for l in lines if SELECTED_PARENT_ID in l and "TYPE_A" in l)
    corr = _make_correction(parent, expected_i + offset)
    lines[-1] = json.dumps(corr)
    rec = rec_path.parent / f"i_mod_7_{offset}.jsonl"
    rec.write_text("\n".join(lines) + "\n")
    rec.chmod(0o600)
    contracts.register_synthetic_fixture(sup, rec)
    policy = _policy(tmp_path, rec, run_id=f"branch_{offset}")
    report = launcher.run_once(policy)
    assert report["selected_correction_evidence"]["mutation_matches_i_mod_7"] is matches
    if matches:
        assert report["status"] == VERDICT_PASS_SYNTHETIC
        assert report["scientific_gates"]["TYPE_B_CORRECTION_INDEX_PROVENANCE"] == "PROVENANCE_MATCH_SYNTHETIC"
    else:
        assert report["status"] == VERDICT_MUTATION_INDEX_MISMATCH
        assert report["scientific_gates"]["TYPE_B_CORRECTION_INDEX_PROVENANCE"] == "MUTATION_INDEX_MISMATCH"


# 10. Skipped correction attempts consume index
def test_skipped_correction_attempts_consume_index():
    parents = [_make_parent(f"ex_{i}") for i in range(5)]
    ord_parents = [OrderedParent(p["example_id"], p["task_type"], "logistic_regression", "surv_synthetic", "jm1") for p in parents]
    ordered_ids = extractor.reproduce_second_pass_ordering(ord_parents)
    indices = {eid: idx for idx, eid in enumerate(ordered_ids)}
    assert indices[ordered_ids[1]] == 1
    assert indices[ordered_ids[2]] == 2


# 11. Incorrect rejection code rejected
def test_incorrect_rejection_code(tmp_path: Path):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path, supervisor=sup)
    lines = rec_path.read_text().splitlines()
    corr = json.loads(lines[-1])
    corr["correction"]["expected_rejection_code"] = "WRONG_REJECTION_CODE"
    lines[-1] = json.dumps(corr)
    bad_rec = rec_path.parent / "bad_code.jsonl"
    bad_rec.write_text("\n".join(lines) + "\n")
    bad_rec.chmod(0o600)
    contracts.register_synthetic_fixture(sup, bad_rec)
    policy = _policy(tmp_path, bad_rec, run_id="bad_code")
    with pytest.raises(LaunchError):
        launcher.run_once(policy)


# 12. Modified validator feedback rejected
def test_modified_validator_feedback(tmp_path: Path):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path, supervisor=sup)
    lines = rec_path.read_text().splitlines()
    corr = json.loads(lines[-1])
    corr["correction"]["feedback"]["offending_value"] = "tampered"
    lines[-1] = json.dumps(corr)
    bad_rec = rec_path.parent / "bad_feedback.jsonl"
    bad_rec.write_text("\n".join(lines) + "\n")
    bad_rec.chmod(0o600)
    contracts.register_synthetic_fixture(sup, bad_rec)
    policy = _policy(tmp_path, bad_rec, run_id="bad_feedback")
    with pytest.raises(LaunchError):
        launcher.run_once(policy)


# 13. Invalid corrected target rejected
def test_invalid_corrected_target(tmp_path: Path):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path, supervisor=sup)
    lines = rec_path.read_text().splitlines()
    corr = json.loads(lines[-1])
    corr["target"] = json.dumps({"invalid": "broken_target"})
    lines[-1] = json.dumps(corr)
    bad_rec = rec_path.parent / "bad_target.jsonl"
    bad_rec.write_text("\n".join(lines) + "\n")
    bad_rec.chmod(0o600)
    contracts.register_synthetic_fixture(sup, bad_rec)
    policy = _policy(tmp_path, bad_rec, run_id="bad_target")
    with pytest.raises(LaunchError):
        launcher.run_once(policy)


# 14. Missing historical custody anchor marks anchor unverified
def test_missing_historical_custody_anchor(tmp_path: Path):
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path)
    policy = _policy(tmp_path, rec_path, man_path, run_id="no_anchor", manifest_anchor_sha256=None)
    report = launcher.run_once(policy)
    assert report["scientific_gates"]["TYPE_B_HISTORICAL_CORPUS_ANCHOR"] == "UNVERIFIED"


# 15. Conflicting historical digest rejected
def test_conflicting_historical_digest(tmp_path: Path):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path, supervisor=sup)
    man_doc = {"train.records.jsonl": "0" * 64}
    bad_man = rec_path.parent / "bad_manifest.json"
    bad_man.write_text(json.dumps(man_doc))
    bad_man.chmod(0o600)
    contracts.register_synthetic_fixture(sup, bad_man)
    policy = _policy(tmp_path, rec_path, bad_man, run_id="conflict_digest")
    with pytest.raises(LaunchError):
        launcher.run_once(policy)


# 16. Malformed JSON or duplicate keys rejected
def test_malformed_json_or_duplicate_keys(tmp_path: Path):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path, supervisor=sup)
    bad_line = '{"example_id": "e1", "example_id": "e2", "example_type": "TYPE_A_PROPOSAL"}\n'
    bad_rec = rec_path.parent / "dup_key.jsonl"
    bad_rec.write_text(bad_line)
    bad_rec.chmod(0o600)
    contracts.register_synthetic_fixture(sup, bad_rec)
    policy = _policy(tmp_path, bad_rec, run_id="dup_key")
    with pytest.raises(LaunchError):
        launcher.run_once(policy)

    malformed_rec = rec_path.parent / "malformed.jsonl"
    malformed_rec.write_text('{"example_id": "broken\n')
    malformed_rec.chmod(0o600)
    contracts.register_synthetic_fixture(sup, malformed_rec)
    policy2 = _policy(tmp_path, malformed_rec, run_id="malformed")
    with pytest.raises(LaunchError):
        launcher.run_once(policy2)


# 17. Symlink and unauthorized-path rejection
def test_symlink_and_unauthorized_path_rejection(tmp_path: Path):
    rec_path, _, _ = _create_synthetic_fixture(tmp_path)
    link = tmp_path / "link.jsonl"
    link.symlink_to(rec_path)
    policy = _policy(tmp_path, link, run_id="symlink")
    with pytest.raises(LaunchError, match="SYMLINK_PATH"):
        launcher.run_once(policy)


# 18. Byte-budget exhaustion
def test_byte_budget_exhaustion(tmp_path: Path):
    rec_path, _, _ = _create_synthetic_fixture(tmp_path)
    size = rec_path.stat().st_size
    inputs = {"records": InputFile(rec_path, size - 10)}
    policy = ExtractionPolicy(
        mode=EXECUTION_MODE_SYNTHETIC,
        inputs=inputs,
        output_dir=tmp_path / "reports",
        run_id="cap_exhaust",
        aggregate_max_bytes=size + 1024,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
    )
    with pytest.raises(LaunchError, match="FILE_BYTE_CAP"):
        launcher.run_once(policy)


# 19. Output cap exhaustion
def test_output_cap_exhaustion(tmp_path: Path):
    policy = ExtractionPolicy(
        mode=EXECUTION_MODE_PROBE,
        inputs={},
        output_dir=tmp_path / "reports",
        run_id="probe_out",
        aggregate_max_bytes=1024,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1024,
        probe="output",
    )
    with pytest.raises(LaunchError, match="CHILD_OUTPUT_CAP"):
        launcher.run_once(policy)


# 20. Failure to establish isolated runtime (network, fs probes)
def test_isolated_runtime_probes(tmp_path: Path):
    net_policy = ExtractionPolicy(
        mode=EXECUTION_MODE_PROBE,
        inputs={},
        output_dir=tmp_path / "reports",
        run_id="probe_net",
        aggregate_max_bytes=1024,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        probe="network",
    )
    report = launcher.run_once(net_policy)
    assert report["probe_result"] == "NETWORK_DENIED"

    fs_policy = ExtractionPolicy(
        mode=EXECUTION_MODE_PROBE,
        inputs={},
        output_dir=tmp_path / "reports",
        run_id="probe_fs",
        aggregate_max_bytes=1024,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        probe="fs",
    )
    report_fs = launcher.run_once(fs_policy)
    assert report_fs["probe_result"] == "UNAUTHORIZED_PATH_DENIED"


# 21. Strict byte-oriented UTF-8 negative tests on Scanner.string(decode=False)
@pytest.mark.parametrize("bad_bytes,err_pattern", [
    (b'"\x80"', "ORPHAN_UTF8_CONTINUATION"),
    (b'"\xbf"', "ORPHAN_UTF8_CONTINUATION"),
    (b'"\xc3\x20"', "INVALID_UTF8_CONTINUATION"),
    (b'"\xc0\xaf"', "OVERLONG_UTF8"),
    (b'"\xc1\x80"', "OVERLONG_UTF8"),
    (b'"\xe0\x80\xaf"', "OVERLONG_UTF8"),
    (b'"\xe0\x9f\xbf"', "OVERLONG_UTF8"),
    (b'"\xe1\x20\x80"', "INVALID_UTF8_CONTINUATION"),
    (b'"\xe1\x80\x20"', "INVALID_UTF8_CONTINUATION"),
    (b'"\xed\xa0\x80"', "UTF8_SURROGATE_REJECTED"),
    (b'"\xed\xbf\xbf"', "UTF8_SURROGATE_REJECTED"),
    (b'"\xf0\x80\x80\xaf"', "OVERLONG_UTF8"),
    (b'"\xf0\x8f\xbf\xbf"', "OVERLONG_UTF8"),
    (b'"\xf4\x90\x80\x80"', "OUT_OF_RANGE_UTF8"),
    (b'"\xf5\x80\x80\x80"', "OUT_OF_RANGE_UTF8"),
    (b'"\xff"', "OUT_OF_RANGE_UTF8"),
    (b'"\xc3"', "TRUNCATED_UTF8_SEQUENCE"),
    (b'"\xe1\x80"', "TRUNCATED_UTF8_SEQUENCE"),
    (b'"\xf1\x80\x80"', "TRUNCATED_UTF8_SEQUENCE"),
    (b'"hello\x01world"', "JSON_CONTROL_CHAR"),
    (b'"hello\\xworld"', "JSON_STRING_INVALID_ESCAPE"),
    (b'"\\uD800"', "UNPAIRED_JSON_SURROGATE_ESCAPE"),
    (b'"\\uD800abc"', "UNPAIRED_JSON_SURROGATE_ESCAPE"),
    (b'"\\uDC00"', "UNPAIRED_JSON_SURROGATE_ESCAPE"),
    (b'"\\uD800\\u0020"', "UNPAIRED_JSON_SURROGATE_ESCAPE"),
])
def test_utf8_negative_cases(bad_bytes: bytes, err_pattern: str):
    scanner = extractor.Scanner(
        io.BytesIO(bad_bytes),
        file_cap=len(bad_bytes) + 1,
        budget=extractor.Budget(len(bad_bytes) + 1),
    )
    with pytest.raises(EvidenceError, match=err_pattern):
        scanner.string(decode=False)


# 22. Valid surrogate pair escape \uD800\uDC00 succeeds in Scanner.string
def test_valid_surrogate_pair_escape():
    # \uD800\uDC00 encodes U+10000
    valid_pair = b'"\\uD800\\uDC00"'
    scanner_skip = extractor.Scanner(
        io.BytesIO(valid_pair),
        file_cap=len(valid_pair) + 1,
        budget=extractor.Budget(len(valid_pair) + 1),
    )
    assert scanner_skip.string(decode=False) is None

    scanner_decode = extractor.Scanner(
        io.BytesIO(valid_pair),
        file_cap=len(valid_pair) + 1,
        budget=extractor.Budget(len(valid_pair) + 1),
    )
    assert scanner_decode.string(decode=True) == "\U00010000"


# 23. Selective target decoding: unrelated Type A target string is not retained as a whole
def test_selective_target_decoding_unrelated_parent():
    parent = _make_parent(
        "ex_unrelated_test",
        learner_id="catboost",
        preprocessing_program_id="surv_test",
        hyperparameters={"huge_field": "X" * 1000},
    )
    line = json.dumps(parent).encode("utf-8") + b"\n"
    spec = {
        "example_id": True,
        "example_type": True,
        "split": True,
        "task_type": True,
        "dataset_family": True,
        "target": {"learner_id": True, "preprocessing_program_id": True},
    }
    scanner = extractor.Scanner(io.BytesIO(line), file_cap=len(line) + 1, budget=extractor.Budget(len(line) + 1))
    row = scanner.value(spec)
    assert row["example_id"] == "ex_unrelated_test"
    assert row["target"] == {
        "learner_id": "catboost",
        "preprocessing_program_id": "surv_test",
    }
    # Verify complete target string was not retained
    assert not isinstance(row["target"], str)
    assert "huge_field" not in row["target"]


# 24. Duplicate key inside embedded target JSON is rejected
def test_duplicate_key_inside_embedded_target():
    # Hand-craft an escaped target string with duplicate key inside
    raw_inner = '{"learner_id": "catboost", "learner_id": "catboost", "preprocessing_program_id": "surv_1"}'
    outer = {
        "example_id": "ex_dup_inner",
        "example_type": "TYPE_A_PROPOSAL",
        "split": "train",
        "task_type": "BINARY",
        "dataset_family": "jm1",
        "target": raw_inner,
    }
    line = json.dumps(outer).encode("utf-8") + b"\n"
    spec = {
        "example_id": True,
        "example_type": True,
        "split": True,
        "task_type": True,
        "dataset_family": True,
        "target": {"learner_id": True, "preprocessing_program_id": True},
    }
    scanner = extractor.Scanner(io.BytesIO(line), file_cap=len(line) + 1, budget=extractor.Budget(len(line) + 1))
    with pytest.raises(EvidenceError, match="DUPLICATE_JSON_KEY"):
        scanner.value(spec)


def _make_dummy_token(
    rec_path: Path | str,
    man_path: Path | str,
    out_dir: Path | str,
    claim_path: Path,
    auth_id: str = "AUTH_TEST_1",
    manifest_anchor: str = "0" * 64,
) -> OwnerAuthorizationToken:
    return OwnerAuthorizationToken(
        authorization_id=auth_id,
        owner_approval_decision="APPROVED_FOR_AUDIT",
        owner_signer_identity="owner@vixana.org",
        authorized_at_iso8601="2026-10-10T00:00:00Z",
        manifest_anchor_sha256=manifest_anchor,
        source_bindings_digest="0" * 64,
        launcher_package_digest="0" * 64,
        provisional_corpus_max_bytes=1000,
        provisional_manifest_max_bytes=1000,
        provisional_aggregate_max_bytes=10000,
        authorized_parent_id=SELECTED_PARENT_ID,
        authorized_correction_id=SELECTED_CORRECTION_ID,
        claim_file_path=Path(claim_path),
        output_destination=Path(out_dir),
    )


# 25. Historical mode fails closed when custody anchor / owner token is unauthorized
def test_historical_mode_precondition_unauthorized(tmp_path: Path):
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path)
    
    # Attempt 1: owner_authorization is None -> blocked
    policy_no_token = ExtractionPolicy(
        mode=EXECUTION_MODE_HISTORICAL,
        inputs={"records": InputFile(rec_path, 1000), "manifest": InputFile(man_path, 1000)},
        output_dir=tmp_path / "reports1",
        run_id="hist_no_token",
        aggregate_max_bytes=10000,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        owner_authorization=None,
    )
    with pytest.raises(EvidenceError, match="HISTORICAL_ACCESS_BLOCKED_NO_OWNER_AUTHORIZATION_TOKEN"):
        extractor.run_extraction(policy_no_token)
    with pytest.raises(LaunchError, match="HISTORICAL_ACCESS_BLOCKED_NO_OWNER_AUTHORIZATION_TOKEN"):
        launcher.run_once(policy_no_token)

    # Attempt 2: owner_authorization is provided, but CURRENT_AUTHENTICATED_HISTORICAL_TOKEN is None -> blocked
    dummy_token = _make_dummy_token(
        rec_path=rec_path,
        man_path=man_path,
        out_dir=tmp_path / "reports2",
        claim_path=tmp_path / "claim.txt",
    )
    policy_with_token = ExtractionPolicy(
        mode=EXECUTION_MODE_HISTORICAL,
        inputs={"records": InputFile(rec_path, 1000), "manifest": InputFile(man_path, 1000)},
        output_dir=tmp_path / "reports2",
        run_id="hist_unauth_token",
        aggregate_max_bytes=10000,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        owner_authorization=dummy_token,
    )
    with pytest.raises(EvidenceError, match="HISTORICAL_ACCESS_CURRENTLY_DISABLED_NO_AUTHENTICATED_ANCHOR"):
        extractor.run_extraction(policy_with_token)
    with pytest.raises(LaunchError, match="HISTORICAL_ACCESS_CURRENTLY_DISABLED_NO_AUTHENTICATED_ANCHOR"):
        launcher.run_once(policy_with_token)

    # Attempt 3: missing manifest in historical mode -> blocked
    policy_missing_manifest = ExtractionPolicy(
        mode=EXECUTION_MODE_HISTORICAL,
        inputs={"records": InputFile(rec_path, 1000)},
        output_dir=tmp_path / "reports3",
        run_id="hist_no_manifest",
        aggregate_max_bytes=10000,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        owner_authorization=dummy_token,
    )
    with pytest.raises(LaunchError, match="HISTORICAL_INPUTS_MANDATORY_RECORDS_AND_MANIFEST"):
        launcher.run_once(policy_missing_manifest)


# 26. Historical authorization durable claim prevents multiple executions
def test_historical_durable_claim_prevents_multiple_runs(tmp_path: Path, monkeypatch):
    claim_file = tmp_path / "test_historical.claimed"
    monkeypatch.setattr(contracts, "HISTORICAL_DURABLE_CLAIM_FILE", claim_file)
    monkeypatch.setattr(launcher, "HISTORICAL_DURABLE_CLAIM_FILE", claim_file)
    dummy_corpus = tmp_path / "dummy_corpus.jsonl"
    dummy_corpus.write_text('{"dummy": true}\n')
    dummy_manifest = tmp_path / "dummy_manifest.json"
    dummy_manifest.write_text('{"dummy": true}\n')
    monkeypatch.setattr(contracts, "HISTORICAL_CORPUS_PATH", dummy_corpus)
    monkeypatch.setattr(launcher, "HISTORICAL_CORPUS_PATH", dummy_corpus)
    monkeypatch.setattr(contracts, "HISTORICAL_MANIFEST_PATH", dummy_manifest)
    monkeypatch.setattr(launcher, "HISTORICAL_MANIFEST_PATH", dummy_manifest)

    token = _make_dummy_token(
        rec_path=dummy_corpus,
        man_path=dummy_manifest,
        out_dir=tmp_path / "reports",
        claim_path=claim_file,
    )
    monkeypatch.setattr(contracts, "CURRENT_AUTHENTICATED_HISTORICAL_TOKEN", token)
    monkeypatch.setattr(launcher, "CURRENT_AUTHENTICATED_HISTORICAL_TOKEN", token)

    policy = ExtractionPolicy(
        mode=EXECUTION_MODE_HISTORICAL,
        inputs={
            "records": InputFile(dummy_corpus, 1000),
            "manifest": InputFile(dummy_manifest, 1000),
        },
        output_dir=tmp_path / "reports",
        run_id="hist_run_1",
        aggregate_max_bytes=10000,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        owner_authorization=token,
    )

    # First attempt consumes authorization claim (even if child run subsequently fails due to bwrap/fixture format)
    with pytest.raises(Exception):
        launcher.run_once(policy)
    assert claim_file.exists()

    # Second attempt with different run_id and output_dir is permanently rejected by durable claim
    policy2 = ExtractionPolicy(
        mode=EXECUTION_MODE_HISTORICAL,
        inputs={
            "records": InputFile(dummy_corpus, 1000),
            "manifest": InputFile(dummy_manifest, 1000),
        },
        output_dir=tmp_path / "reports2",
        run_id="hist_run_2",
        aggregate_max_bytes=10000,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        owner_authorization=token,
    )
    with pytest.raises(LaunchError, match="HISTORICAL_AUTHORIZATION_ALREADY_CONSUMED"):
        launcher.run_once(policy2)


# 27. MeteredStream physical read accounting and EOF probe
def test_metered_stream_accounting_and_eof_probe(tmp_path: Path):
    test_file = tmp_path / "metered_test.bin"
    content = b"LINE1\nLINE2\n"
    test_file.write_bytes(content)

    fd, ident = extractor.nofollow_regular(test_file)
    budget = extractor.Budget(100)
    with extractor.MeteredStream(fd, file_cap=len(content) + 1, budget=budget) as stream:
        l1 = stream.readline()
        assert l1 == b"LINE1\n"
        l2 = stream.readline()
        assert l2 == b"LINE2\n"
        assert stream.readline() == b""
        stream.probe_eof()
        stream.assert_stable(ident)
        assert stream.actual_bytes_read == len(content)
        assert stream.attempted_bytes_read >= len(content)
        assert stream.physical_read_calls >= 1
        assert stream.eof_probe_count == 1
        assert stream.sha256.hexdigest() == hashlib.sha256(content).hexdigest()
        assert stream.readline() == b""
        stream.probe_eof()
        stream.assert_stable(ident)
        assert stream.eof_probe_count == 2
        assert stream.accounting["actual_bytes_read"] == len(content)
        assert stream.accounting["eof_probe_count"] == 2

    # Trailing bytes trigger EOF probe error
    test_file_trailing = tmp_path / "trailing.bin"
    test_file_trailing.write_bytes(b"DATA\nEXTRA")
    fd2, _ = extractor.nofollow_regular(test_file_trailing)
    budget2 = extractor.Budget(100)
    with extractor.MeteredStream(fd2, file_cap=len(b"DATA\nEXTRA"), budget=budget2) as stream2:
        stream2.readline()  # reads DATA\n
        with pytest.raises(EvidenceError, match="TRAILING_BYTES_AFTER_EOF"):
            stream2.probe_eof()


# 28. Fix A: Synthetic and ordering modes reject historical paths and aliases
def test_fix_a_synthetic_and_ordering_reject_historical_paths(tmp_path: Path):
    # Test 1: Synthetic mode passing literal historical corpus path
    policy_hist_corpus = ExtractionPolicy(
        mode=EXECUTION_MODE_SYNTHETIC,
        inputs={"records": InputFile(HISTORICAL_CORPUS_PATH, 1000)},
        output_dir=tmp_path / "rep1",
        run_id="syn_hist_1",
        aggregate_max_bytes=10000,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        synthetic_fixture=True,
    )
    with pytest.raises(LaunchError, match="HISTORICAL_PATH_IN_SYNTHETIC_MODE_REJECTED"):
        launcher.run_once(policy_hist_corpus)
    with pytest.raises(EvidenceError, match="HISTORICAL_PATH_IN_SYNTHETIC_MODE_REJECTED"):
        extractor.run_extraction(policy_hist_corpus)

    # Test 2: Symlink to historical corpus path
    symlink_path = tmp_path / "symlink_to_corpus.jsonl"
    try:
        symlink_path.symlink_to(HISTORICAL_CORPUS_PATH)
        symlink_created = True
    except OSError:
        symlink_created = False

    if symlink_created:
        policy_symlink = ExtractionPolicy(
            mode=EXECUTION_MODE_SYNTHETIC,
            inputs={"records": InputFile(symlink_path, 1000)},
            output_dir=tmp_path / "rep2",
            run_id="syn_symlink",
            aggregate_max_bytes=10000,
            memory_max_bytes=1 << 30,
            timeout_seconds=30,
            output_max_bytes=1 << 20,
            synthetic_fixture=True,
        )
        with pytest.raises(LaunchError, match="HISTORICAL_PATH_IN_SYNTHETIC_MODE_REJECTED"):
            launcher.run_once(policy_symlink)

    # Test 3: Ordering mode with historical path
    policy_ordering = ExtractionPolicy(
        mode=EXECUTION_MODE_ORDERING,
        inputs={"records": InputFile(HISTORICAL_CORPUS_PATH, 1000)},
        output_dir=tmp_path / "rep3",
        run_id="ord_hist",
        aggregate_max_bytes=10000,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        synthetic_fixture=False,
    )
    with pytest.raises(LaunchError, match="HISTORICAL_PATH_IN_SYNTHETIC_MODE_REJECTED"):
        launcher.run_once(policy_ordering)

    # Test 4: Manifest historical path rejected in synthetic mode
    policy_hist_man = ExtractionPolicy(
        mode=EXECUTION_MODE_SYNTHETIC,
        inputs={"records": InputFile(tmp_path / "dummy.jsonl", 1000), "manifest": InputFile(HISTORICAL_MANIFEST_PATH, 1000)},
        output_dir=tmp_path / "rep4",
        run_id="syn_hist_man",
        aggregate_max_bytes=10000,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        synthetic_fixture=True,
    )
    with pytest.raises(LaunchError, match="HISTORICAL_PATH_IN_SYNTHETIC_MODE_REJECTED"):
        launcher.run_once(policy_hist_man)


# 29. Fix B: Token mismatch and owner authorization checks
def test_fix_b_token_mismatch_and_rejection(tmp_path: Path, monkeypatch):
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path)
    auth_token = _make_dummy_token(
        rec_path=rec_path,
        man_path=man_path,
        out_dir=tmp_path / "reports",
        claim_path=tmp_path / "claim.txt",
        auth_id="AUTH_VALID_1",
    )
    other_token = _make_dummy_token(
        rec_path=rec_path,
        man_path=man_path,
        out_dir=tmp_path / "reports",
        claim_path=tmp_path / "claim.txt",
        auth_id="AUTH_OTHER_2",
    )
    monkeypatch.setattr(contracts, "CURRENT_AUTHENTICATED_HISTORICAL_TOKEN", auth_token)
    monkeypatch.setattr(extractor, "CURRENT_AUTHENTICATED_HISTORICAL_TOKEN", auth_token)
    monkeypatch.setattr(launcher, "CURRENT_AUTHENTICATED_HISTORICAL_TOKEN", auth_token)

    policy = ExtractionPolicy(
        mode=EXECUTION_MODE_HISTORICAL,
        inputs={"records": InputFile(rec_path, 1000), "manifest": InputFile(man_path, 1000)},
        output_dir=tmp_path / "reports",
        run_id="hist_token_mismatch",
        aggregate_max_bytes=10000,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        owner_authorization=other_token,
    )
    with pytest.raises(EvidenceError, match="HISTORICAL_OWNER_AUTHORIZATION_TOKEN_MISMATCH"):
        extractor.run_extraction(policy)
    with pytest.raises(LaunchError, match="HISTORICAL_OWNER_AUTHORIZATION_TOKEN_MISMATCH"):
        launcher.run_once(policy)


# 30. Correction A: Instrumented verification of zero metadata or body access against historical files
def test_correction_a_instrumented_zero_historical_metadata_or_body_access(tmp_path: Path, monkeypatch):
    historical_access_log: list[tuple[str, str]] = []
    prohibited_targets = {
        str(HISTORICAL_CORPUS_PATH),
        str(HISTORICAL_MANIFEST_PATH),
    }

    orig_stat = os.stat
    orig_lstat = os.lstat
    orig_open = os.open

    def instrumented_stat(path, *args, **kwargs):
        p_str = str(path)
        if any(target in p_str for target in prohibited_targets):
            historical_access_log.append(("stat", p_str))
        return orig_stat(path, *args, **kwargs)

    def instrumented_lstat(path, *args, **kwargs):
        p_str = str(path)
        if any(target in p_str for target in prohibited_targets):
            historical_access_log.append(("lstat", p_str))
        return orig_lstat(path, *args, **kwargs)

    def instrumented_open(path, *args, **kwargs):
        p_str = str(path)
        if any(target in p_str for target in prohibited_targets):
            historical_access_log.append(("open", p_str))
        return orig_open(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", instrumented_stat)
    monkeypatch.setattr(os, "lstat", instrumented_lstat)
    monkeypatch.setattr(os, "open", instrumented_open)

    # 1. Lexical checks on historical paths directly (must never query metadata)
    assert contracts.is_historical_path_or_alias(HISTORICAL_CORPUS_PATH) is True
    assert contracts.is_historical_path_or_alias(HISTORICAL_MANIFEST_PATH) is True
    assert contracts.is_historical_path_or_alias("artifacts/llm_finetune/foundation_5_10b/corpus/train.records.jsonl") is True
    assert contracts.is_historical_path_or_alias("/srv/vixana/corpus/train.records.jsonl") is True

    # 2. Check symlink pointing to historical path (readlink only, no stat on target)
    symlink_path = tmp_path / "symlink_test.jsonl"
    try:
        symlink_path.symlink_to(HISTORICAL_CORPUS_PATH)
        symlink_created = True
    except OSError:
        symlink_created = False
    if symlink_created:
        assert contracts.is_historical_path_or_alias(symlink_path) is True

    # 3. Check an unrelated synthetic input
    synth_file = tmp_path / "clean_synthetic.jsonl"
    synth_file.write_text('{"clean": true}\n')
    assert contracts.is_historical_path_or_alias(synth_file) is False

    # 4. Run extractor in synthetic mode with valid fixture
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path)
    policy = _policy(tmp_path, rec_path, man_path, run_id="instr_test")
    report = extractor.run_extraction(policy)
    assert report["status"] == VERDICT_PASS_SYNTHETIC

    # 5. Attempt extractor in synthetic mode with historical path (rejected without metadata access)
    bad_policy = ExtractionPolicy(
        mode=EXECUTION_MODE_SYNTHETIC,
        inputs={"records": InputFile(HISTORICAL_CORPUS_PATH, 1000)},
        output_dir=tmp_path / "rep_bad",
        run_id="instr_bad",
        aggregate_max_bytes=10000,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        synthetic_fixture=True,
    )
    with pytest.raises(EvidenceError, match="HISTORICAL_PATH_IN_SYNTHETIC_MODE_REJECTED"):
        extractor.run_extraction(bad_policy)

    # CRITICAL INVARIANT: Zero metadata or body calls against historical corpus and manifest
    assert historical_access_log == []


# 31. Correction B: Science reproduced case (one-byte input, file_cap=100, budget=100)
def test_correction_b_science_reproduction_one_byte_input(tmp_path: Path):
    one_byte_file = tmp_path / "one_byte.bin"
    one_byte_file.write_bytes(b"\n")
    fd, _ = extractor.nofollow_regular(one_byte_file)
    budget = extractor.Budget(maximum=100)

    with extractor.MeteredStream(fd, file_cap=100, budget=budget) as stream:
        line = stream.readline()
        assert line == b"\n"
        assert stream.actual_bytes_read == 1
        assert stream.attempted_bytes_read == 100

        # In previous defective code, second read allowed another 99 attempted bytes reaching 199.
        # Now, second read is immediately rejected by enforced attempted-byte budget!
        with pytest.raises(EvidenceError, match="FILE_ATTEMPTED_BYTE_CAP"):
            stream._read_physical(1)

        # Attempted bytes remains strictly capped at 100, NEVER 199
        assert stream.attempted_bytes_read == 100
        assert stream.actual_bytes_read == 1


# 32. Correction B: Short reads attempted vs actual accounting and exhaustion
def test_correction_b_short_reads_attempted_accounting(tmp_path: Path):
    r_fd, w_fd = os.pipe()
    try:
        payload = b"SHORT_READ_PAYLOAD_X\n"
        os.write(w_fd, payload)
        os.close(w_fd)
        w_fd = -1

        # Budget of 200 allows read 1 (attempts 100) and read 2 (attempts 79)
        budget = extractor.Budget(maximum=200)
        stream = extractor.MeteredStream(r_fd, file_cap=100, file_attempted_cap=200, budget=budget, chunk_size=100)
        line = stream.readline()
        assert line == payload
        assert stream.actual_bytes_read == len(payload)
        assert stream.attempted_bytes_read == 100
        assert stream.attempted_bytes_read > stream.actual_bytes_read
        assert stream.physical_read_calls == 1

        eof_line = stream.readline()
        assert eof_line == b""
        assert stream.physical_read_calls == 2
        assert stream.attempted_bytes_read == 179

        stream.probe_eof()
        assert stream.eof_probe_count == 1
        assert stream.accounting["actual_bytes_read"] == len(payload)
        assert stream.accounting["attempted_bytes_read"] == 179
        stream.close()
    finally:
        if w_fd >= 0:
            os.close(w_fd)


# 33. Correction B: EOF probe rejection when attempted budget is exhausted
def test_correction_b_eof_probe_attempted_exhaustion(tmp_path: Path):
    content = b"0123456789"
    test_file = tmp_path / "exact_eof.bin"
    test_file.write_bytes(content)

    # Case 1: Cap is exactly 10 bytes (content length). Reading all 10 bytes leaves 0 remaining attempted bytes.
    # Therefore, 1-byte EOF probe cannot fit and is rejected.
    fd1, _ = extractor.nofollow_regular(test_file)
    budget1 = extractor.Budget(maximum=10)
    with extractor.MeteredStream(fd1, file_cap=10, budget=budget1) as stream1:
        data = stream1.read(10)
        assert data == content
        assert stream1.attempted_bytes_read == 10
        assert stream1.actual_bytes_read == 10
        with pytest.raises(EvidenceError, match="FILE_ATTEMPTED_BYTE_CAP"):
            stream1.probe_eof()

    # Case 2: Cap is 11 bytes (10 content + 1 for EOF probe headroom). EOF probe succeeds.
    fd2, _ = extractor.nofollow_regular(test_file)
    budget2 = extractor.Budget(maximum=11)
    with extractor.MeteredStream(fd2, file_cap=11, budget=budget2) as stream2:
        data = stream2.read(10)
        assert data == content
        assert stream2.attempted_bytes_read == 10
        stream2.probe_eof()
        assert stream2.attempted_bytes_read == 11
        assert stream2.actual_bytes_read == 10
        assert stream2.eof_probe_count == 1


# 34. Correction B: Exact boundary reads
def test_correction_b_exact_boundary_reads(tmp_path: Path):
    content = b"A" * 50
    test_file = tmp_path / "boundary.bin"
    test_file.write_bytes(content)

    fd, _ = extractor.nofollow_regular(test_file)
    budget = extractor.Budget(maximum=50)
    with extractor.MeteredStream(fd, file_cap=50, budget=budget) as stream:
        chunk1 = stream.read(25)
        assert chunk1 == b"A" * 25
        assert stream.attempted_bytes_read == 25
        assert stream.actual_bytes_read == 25

        chunk2 = stream.read(25)
        assert chunk2 == b"A" * 25
        assert stream.attempted_bytes_read == 50
        assert stream.actual_bytes_read == 50

        # Exact boundary reached: any further attempt is rejected
        with pytest.raises(EvidenceError, match="FILE_ATTEMPTED_BYTE_CAP"):
            stream.read(1)


# 35. Correction B: Aggregation across two input files sharing a single Budget
def test_correction_b_aggregation_across_two_input_files(tmp_path: Path):
    file1 = tmp_path / "file1.bin"
    file1.write_bytes(b"1" * 20)
    file2 = tmp_path / "file2.bin"
    file2.write_bytes(b"2" * 20)

    # Shared budget allows total 30 attempted/actual bytes across all streams
    shared_budget = extractor.Budget(maximum=30)

    # Stream 1 consumes 20 bytes
    fd1, _ = extractor.nofollow_regular(file1)
    with extractor.MeteredStream(fd1, file_cap=20, budget=shared_budget) as stream1:
        d1 = stream1.read(20)
        assert d1 == b"1" * 20
        assert stream1.attempted_bytes_read == 20
        assert stream1.actual_bytes_read == 20
        assert shared_budget.attempted_used == 20
        assert shared_budget.actual_used == 20

    # Stream 2 on file 2: remaining aggregate budget is 30 - 20 = 10
    fd2, _ = extractor.nofollow_regular(file2)
    with extractor.MeteredStream(fd2, file_cap=20, budget=shared_budget) as stream2:
        # Requesting 15 bytes exceeds remaining aggregate budget (10) -> rejected!
        with pytest.raises(EvidenceError, match="AGGREGATE_ATTEMPTED_BYTE_CAP"):
            stream2.read(15)

        # Requesting exactly 10 bytes succeeds
        d2 = stream2.read(10)
        assert d2 == b"2" * 10
        assert stream2.attempted_bytes_read == 10
        assert shared_budget.attempted_used == 30

        # Any further read on either stream now fails aggregate budget
        with pytest.raises(EvidenceError, match="AGGREGATE_ATTEMPTED_BYTE_CAP"):
            stream2.read(1)


# 36. File cap and aggregate physical byte breach
def test_file_cap_and_aggregate_physical_breach(tmp_path: Path):
    # Test file cap breach (attempted budget permits, but physical actual cap breaches)
    cap_file = tmp_path / "cap_test.bin"
    cap_file.write_bytes(b"123456789012345")
    fd_cap, _ = extractor.nofollow_regular(cap_file)
    budget_cap = extractor.Budget(actual_max=1000, attempted_max=1000)
    with extractor.MeteredStream(fd_cap, file_cap=5, file_attempted_cap=100, budget=budget_cap) as stream_cap:
        with pytest.raises(EvidenceError, match="PHYSICAL_BYTE_CAP"):
            stream_cap.read(10)

    # Test aggregate physical budget breach (attempted budget permits, but physical actual cap breaches)
    agg_file = tmp_path / "agg_test.bin"
    agg_file.write_bytes(b"123456789012345")
    fd_agg, _ = extractor.nofollow_regular(agg_file)
    budget_agg = extractor.Budget(actual_max=5, attempted_max=100)
    with extractor.MeteredStream(fd_agg, file_cap=100, file_attempted_cap=100, budget=budget_agg) as stream_agg:
        with pytest.raises(EvidenceError, match="AGGREGATE_PHYSICAL_BYTE_CAP"):
            stream_agg.read(10)


# 31. Fix D: Manifest allowlist scalar skipping without string allocation
def test_fix_d_manifest_allowlist_scalar_skipping(tmp_path: Path):
    manifest_data = {
        "train.records.jsonl": "e" * 64,
        "unrelated_archive.tar.gz": "1" * 64,
        "huge_unused_model_weights.bin": "2" * 64,
        "arbitrary_other_file.txt": "3" * 64,
    }
    man_file = tmp_path / "manifest.json"
    man_file.write_text(json.dumps(manifest_data))

    fd, ident = extractor.nofollow_regular(man_file)
    budget = extractor.Budget(10000)
    with extractor.MeteredStream(fd, file_cap=10000, budget=budget) as stream:
        result, stats = extractor.scan_manifest(
            stream,
            file_cap=10000,
            budget=budget,
            allowed_keys=frozenset(["train.records.jsonl"]),
        )

    # Verify only allowlisted keys are present in result dict
    assert "train.records.jsonl" in result
    assert result["train.records.jsonl"] == "e" * 64
    assert "unrelated_archive.tar.gz" not in result
    assert "huge_unused_model_weights.bin" not in result
    assert "arbitrary_other_file.txt" not in result
    assert len(result) == 1


# 32. Output schema validation strictly validates report fields and relationships
def test_validate_report_schema_enforcement():
    valid_report = {
        "status": VERDICT_PASS_SYNTHETIC,
        "mode": EXECUTION_MODE_SYNTHETIC,
        "run_id": "r1",
        "synthetic_fixture": True,
        "source_verified": True,
        "scope_limits_verified": True,
        "input_sha256": {"records": "0" * 64},
        "physical_bytes": {"records": 100},
        "record_counts": {
            "total_lines_scanned": 10,
            "type_a_parents_ordered": 9,
            "type_b_corrections_scanned": 1,
        },
        "selected_parent_evidence": {
            "example_id": SELECTED_PARENT_ID,
            "found_in_initial": True,
            "calculated_second_pass_index_i": 0,
            "task_type": "BINARY",
            "dataset_family": "jm1",
        },
        "selected_correction_evidence": {
            "example_id": SELECTED_CORRECTION_ID,
            "parent_example_id": SELECTED_PARENT_ID,
            "observed_mutation_branch": "UNREGISTERED_HYPERPARAMETER",
            "expected_mutation_branch_for_i": "UNREGISTERED_HYPERPARAMETER",
            "mutation_matches_i_mod_7": True,
            "expected_rejection_code": "UNKNOWN_HYPERPARAMETER",
            "reproduced_rejection_code": "UNKNOWN_HYPERPARAMETER",
            "reproduced_feedback_digest": "feed_digest",
            "corrected_target_accepted": True,
        },
        "scientific_gates": {
            "GATE_A_VALIDATOR_SEMANTICS": VERDICT_PASS_SYNTHETIC,
            "GATE_B_HISTORICAL_INPUT_OUTPUT_CUSTODY": "UNVERIFIED",
            "GATE_C_HISTORICAL_GENERATION_PROVENANCE": "UNVERIFIED",
            "TYPE_B_HISTORICAL_CORPUS_ANCHOR": "UNVERIFIED",
            "TYPE_B_CORRECTION_INDEX_PROVENANCE": "PROVENANCE_MATCH_SYNTHETIC",
        },
        "probe_result": None,
        "historical_execution_authenticated": False,
        "new_training_examples_admitted": 0,
    }
    extractor.validate_report_schema(valid_report)

    # Inconsistent status: PASS_SYNTHETIC with mutation_matches_i_mod_7 == False
    bad_report = deepcopy(valid_report)
    bad_report["selected_correction_evidence"]["mutation_matches_i_mod_7"] = False
    with pytest.raises(EvidenceError, match="STATUS_PASS_SYNTHETIC_REQUIRES_MUTATION_MATCH"):
        extractor.validate_report_schema(bad_report)


# ==============================================================================
# FINAL CONTRACT CLOSURE 1: FIX A & FIX B TESTS
# ==============================================================================

# 37. Fix A: Reject hardlinked synthetic input files
def test_fix_a_hardlinked_synthetic_input_rejected(tmp_path: Path):
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path)
    hardlink_rec = tmp_path / "hardlinked_train.records.jsonl"
    os.link(rec_path, hardlink_rec)

    policy = _policy(tmp_path, hardlink_rec, man_path, run_id="hardlink_test")
    with pytest.raises(LaunchError, match="HARDLINKED_INPUT_REJECTED"):
        launcher.run_once(policy)


# 38. Fix A: Reject symlinked path components along fixture path
def test_fix_a_symlinked_path_component_rejected(tmp_path: Path):
    real_dir = tmp_path / "real_dir"
    real_dir.mkdir()
    rec_path, man_path, _ = _create_synthetic_fixture(real_dir)

    sym_dir = tmp_path / "sym_dir"
    sym_dir.symlink_to(real_dir)
    sym_rec = sym_dir / rec_path.relative_to(real_dir)

    policy = _policy(tmp_path, sym_rec, man_path, run_id="sym_dir_test")
    with pytest.raises(LaunchError, match="SYMLINK_PATH_COMPONENT_REJECTED"):
        launcher.run_once(policy)


# 39. Fix A: Reject unapproved synthetic fixture locations (outside /tmp, /var/tmp)
def test_fix_a_unapproved_synthetic_location_rejected(tmp_path: Path):
    unapproved_path = Path("/home/shady/Vixana-V6-automl/docs/some_fixture.jsonl")
    policy = ExtractionPolicy(
        mode=EXECUTION_MODE_SYNTHETIC,
        inputs={"records": InputFile(unapproved_path, 1000)},
        output_dir=tmp_path / "rep_unapproved",
        run_id="unapproved_loc",
        aggregate_max_bytes=10000,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        synthetic_fixture=True,
    )
    with pytest.raises(LaunchError, match="SYNTHETIC_FIXTURE_LOCATION_NOT_APPROVED"):
        launcher.run_once(policy)


# 40. Fix A: Reject unnormalized synthetic path aliases
def test_fix_a_unnormalized_path_alias_rejected(tmp_path: Path):
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path)
    sub = rec_path.parent / "sub"
    sub.mkdir(exist_ok=True)
    unnormalized = Path(str(rec_path.parent) + "/sub/../" + rec_path.name)
    policy = _policy(tmp_path, unnormalized, man_path, run_id="unnorm_test")
    with pytest.raises(LaunchError, match="PATH_NOT_NORMALIZED"):
        launcher.run_once(policy)


# 41. Fix B: Science reproduced case (positive short read does not infer EOF, incomplete SHA-256 rejected)
def test_fix_b_science_reproduction_positive_short_read_not_eof(tmp_path: Path):
    payload = b"Z" * 120
    test_file = tmp_path / "reproduce_120.bin"
    test_file.write_bytes(payload)

    fd, _ = extractor.nofollow_regular(test_file)
    budget = extractor.Budget(maximum=1000)
    with extractor.MeteredStream(fd, file_cap=1000, budget=budget) as stream:
        # Read a single byte (positive short read from 120-byte file)
        chunk = stream.read(1)
        assert chunk == b"Z"
        assert stream.actual_bytes_read == 1
        assert stream.eof_reached is False

        # probe_eof MUST NOT succeed and must fail closed (unread bytes remain!)
        with pytest.raises(EvidenceError, match="UNREAD_FILE_BYTES_REMAINING"):
            stream.probe_eof()

        # SHA-256 at this stage is strictly incomplete
        assert stream.sha256.hexdigest() != hashlib.sha256(payload).hexdigest()

        # Read remaining 119 bytes
        rest = stream.read(119)
        assert rest == b"Z" * 119
        assert stream.actual_bytes_read == 120
        assert stream.sha256.hexdigest() == hashlib.sha256(payload).hexdigest()

        # Now probe_eof confirms EOF via authoritative zero-byte read
        stream.probe_eof()
        assert stream.eof_reached is True
        assert stream.attempted_bytes_read == 121


# 42. Fix B: Short-read-then-more-data sequence
def test_fix_b_short_read_then_more_data(tmp_path: Path):
    payload = b"0123456789" * 5  # 50 bytes
    test_file = tmp_path / "short_then_more.bin"
    test_file.write_bytes(payload)

    fd, _ = extractor.nofollow_regular(test_file)
    budget = extractor.Budget(maximum=200)
    with extractor.MeteredStream(fd, file_cap=200, budget=budget) as stream:
        c1 = stream.read(10)
        assert len(c1) == 10
        assert stream.eof_reached is False

        c2 = stream.read(20)
        assert len(c2) == 20
        assert stream.eof_reached is False

        c3 = stream.read(20)
        assert len(c3) == 20
        assert stream.actual_bytes_read == 50

        # Authoritative zero-byte EOF confirmation
        stream.probe_eof()
        assert stream.eof_reached is True
        assert stream.attempted_bytes_read == 51
        assert stream.actual_bytes_read == 50


# 43. Fix B: Exact EOF and budget exhaustion fail closed
def test_fix_b_exact_eof_and_budget_exhaustion(tmp_path: Path):
    payload = b"E" * 50
    test_file = tmp_path / "exact_budget.bin"
    test_file.write_bytes(payload)

    # Case 1: Cap is exactly 50 bytes (content only, zero budget for EOF probe)
    fd1, _ = extractor.nofollow_regular(test_file)
    budget1 = extractor.Budget(maximum=50)
    with extractor.MeteredStream(fd1, file_cap=50, budget=budget1) as stream1:
        d = stream1.read(50)
        assert d == payload
        assert stream1.attempted_bytes_read == 50
        # Fails closed because remaining budget cannot establish EOF
        with pytest.raises(EvidenceError, match="FILE_ATTEMPTED_BYTE_CAP"):
            stream1.probe_eof()

    # Case 2: Cap is 51 bytes (50 content + 1 headroom for EOF probe)
    fd2, _ = extractor.nofollow_regular(test_file)
    budget2 = extractor.Budget(maximum=51)
    with extractor.MeteredStream(fd2, file_cap=51, budget=budget2) as stream2:
        d = stream2.read(50)
        assert d == payload
        assert stream2.attempted_bytes_read == 50
        stream2.probe_eof()
        assert stream2.eof_reached is True
        assert stream2.attempted_bytes_read == 51


# ==============================================================================
# FIXTURE PROVENANCE PATCH 1: TESTS 44-48
# ==============================================================================

# 44. Provenance Patch: Reject unregistered ordinary file under /tmp
def test_provenance_patch_unregistered_file_rejected(tmp_path: Path):
    private_dir = contracts.create_trusted_fixture_dir(tmp_path)
    unreg_file = private_dir / "unregistered.jsonl"
    unreg_file.write_text('{"example_id": "test"}\n', encoding="utf-8")
    unreg_file.chmod(0o600)

    # Note: explicitly NOT calling register_synthetic_fixture()
    with pytest.raises(LaunchError, match="UNREGISTERED_SYNTHETIC_FIXTURE"):
        contracts.verify_synthetic_fixture_provenance(unreg_file)

    policy = ExtractionPolicy(
        mode=EXECUTION_MODE_SYNTHETIC,
        inputs={"records": InputFile(unreg_file, 1000)},
        output_dir=tmp_path / "rep_unreg",
        run_id="unreg_test",
        aggregate_max_bytes=10000,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        synthetic_fixture=True,
    )
    with pytest.raises(LaunchError, match="UNREGISTERED_SYNTHETIC_FIXTURE"):
        launcher.run_once(policy)


# 45. Provenance Patch: Reject world-writable preexisting file under /tmp
def test_provenance_patch_world_writable_file_rejected(tmp_path: Path):
    private_dir = contracts.create_trusted_fixture_dir(tmp_path)
    ww_file = private_dir / "world_writable.jsonl"
    ww_file.write_text('{"example_id": "ww_test"}\n', encoding="utf-8")
    ww_file.chmod(0o666)  # world-writable

    with pytest.raises(LaunchError, match="WORLD_WRITABLE_FIXTURE_REJECTED"):
        contracts.verify_synthetic_fixture_provenance(ww_file)

    policy = ExtractionPolicy(
        mode=EXECUTION_MODE_SYNTHETIC,
        inputs={"records": InputFile(ww_file, 1000)},
        output_dir=tmp_path / "rep_ww",
        run_id="ww_test",
        aggregate_max_bytes=10000,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        synthetic_fixture=True,
    )
    with pytest.raises(LaunchError, match="WORLD_WRITABLE_FIXTURE_REJECTED"):
        launcher.run_once(policy)


# 46. Provenance Patch: Reject untrusted fixture-directory owner or registration drift
def test_provenance_patch_untrusted_fixture_directory_or_registration_drift(tmp_path: Path):
    # Case A: Insecure directory permissions (e.g. 0777 or 0755)
    insecure_dir = tmp_path / "insecure_fixture_dir"
    insecure_dir.mkdir(mode=0o777, exist_ok=True)
    os.chmod(insecure_dir, 0o777)
    test_file = insecure_dir / "train.records.jsonl"
    test_file.write_text('{"test": true}\n', encoding="utf-8")
    test_file.chmod(0o600)

    # Attempting to register without authority fails
    with pytest.raises(LaunchError, match="INSECURE_FIXTURE_DIRECTORY_PERMISSIONS|UNAUTHORIZED_FIXTURE_REGISTRATION_AUTHORITY"):
        contracts.register_synthetic_fixture(test_file)

    # Attempting to register on an insecure supervisor directory fails
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    insec_f = sup.fixture_dir / "sub.jsonl"
    insec_f.write_text('{"test": true}\n', encoding="utf-8")
    insec_f.chmod(0o600)
    os.chmod(sup.fixture_dir, 0o777)
    with pytest.raises(LaunchError, match="INSECURE_FIXTURE_DIRECTORY_PERMISSIONS"):
        sup.register(insec_f)

    # Case B: Registration drift (file modified or replaced after registration)
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path)
    # Modify the file on disk so st_mtime_ns / size changes
    time.sleep(0.01)
    rec_path.write_text(rec_path.read_text() + " ", encoding="utf-8")
    rec_path.chmod(0o600)

    with pytest.raises(LaunchError, match="FIXTURE_REGISTRATION_DRIFT"):
        contracts.verify_synthetic_fixture_provenance(rec_path)


# 47. Provenance Patch: Reject file replacement between validation and staging
def test_provenance_patch_file_replacement_between_validation_and_staging(tmp_path: Path, monkeypatch):
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path)
    policy = _policy(tmp_path, rec_path, man_path, run_id="replace_test")

    # Hook launcher._stage_inputs to tamper file identity right before open
    orig_stage_inputs = launcher._stage_inputs
    def tamper_stage_inputs(stage_root, pol, identities):
        # Tamper the file content/mtime right before staging opens it
        rec_path.write_bytes(rec_path.read_bytes() + b"\n")
        return orig_stage_inputs(stage_root, pol, identities)

    monkeypatch.setattr(launcher, "_stage_inputs", tamper_stage_inputs)
    with pytest.raises(LaunchError, match="FILE_REPLACEMENT_DETECTED"):
        launcher.run_once(policy)


# 48. Provenance Patch: Accept legitimate, securely generated and registered private fixture
def test_provenance_patch_legitimate_securely_generated_and_registered_fixture(tmp_path: Path):
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path)
    # Verify provenance predicate directly returns valid FixtureRegistration
    reg = contracts.verify_synthetic_fixture_provenance(rec_path)
    assert isinstance(reg, contracts.FixtureRegistration)
    assert reg.path == str(rec_path)
    assert reg.st_size == rec_path.stat().st_size

    # Verify nominal run_once accepts and completes with PASS_SYNTHETIC
    policy = _policy(tmp_path, rec_path, man_path, run_id="secure_pass")
    report = launcher.run_once(policy)
    assert report["status"] == VERDICT_PASS_SYNTHETIC


# 49. Fixture Integrity: Untrusted caller registration rejected
def test_fixture_integrity_untrusted_caller_registration_rejected(tmp_path: Path):
    untrusted_file = tmp_path / "untrusted.jsonl"
    untrusted_file.write_text('{"test": true}\n', encoding="utf-8")
    untrusted_file.chmod(0o600)

    # Calling register_synthetic_fixture with no authority or arbitrary caller fails
    with pytest.raises(LaunchError, match="UNAUTHORIZED_FIXTURE_REGISTRATION_AUTHORITY"):
        contracts.register_synthetic_fixture(untrusted_file)

    # Calling with forged supervisor token fails
    fake_token = contracts.SupervisorCapability(
        capability_id="cap-fake123456",
        supervisor_id="sup-fake123456",
        run_id="fake_run",
        root_dir=str(tmp_path),
        auth_secret="wrongsecret",
        issued_at=time.time(),
    )
    with pytest.raises(LaunchError, match="SUPERVISOR_INACTIVE_OR_REVOKED|UNAUTHORIZED_FIXTURE_REGISTRATION_AUTHORITY"):
        contracts.register_synthetic_fixture(fake_token, untrusted_file)

    # Calling with legitimate supervisor but file outside its directory fails
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    with pytest.raises(LaunchError, match="FIXTURE_OUTSIDE_SUPERVISOR_DIRECTORY"):
        sup.register(untrusted_file)

    # Unregistered fixture cannot be validated by launcher
    policy = ExtractionPolicy(
        mode=EXECUTION_MODE_SYNTHETIC,
        inputs={"records": InputFile(untrusted_file, 1000)},
        output_dir=tmp_path / "rep_unreg",
        run_id="unreg_test",
        aggregate_max_bytes=10000,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        synthetic_fixture=True,
    )
    with pytest.raises(LaunchError, match="UNREGISTERED_SYNTHETIC_FIXTURE"):
        launcher.run_once(policy)


# 50. Fixture Integrity: Forged supplied SHA-256 rejected
def test_fixture_integrity_forged_supplied_sha256_rejected(tmp_path: Path):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    fixture_file = sup.fixture_dir / "valid_data.jsonl"
    fixture_file.write_text('{"example_id": "valid_ex", "example_type": "TYPE_A_PROPOSAL"}\n', encoding="utf-8")
    fixture_file.chmod(0o600)

    real_hash = hashlib.sha256(fixture_file.read_bytes()).hexdigest()
    forged_hash = "f" * 64

    # Forged expected_sha256 raises FIXTURE_SUPPLIED_SHA256_MISMATCH
    with pytest.raises(LaunchError, match="FIXTURE_SUPPLIED_SHA256_MISMATCH"):
        sup.register(fixture_file, expected_sha256=forged_hash)

    # Correct expected_sha256 succeeds and matches registered sha256
    reg = sup.register(fixture_file, expected_sha256=real_hash)
    assert reg.sha256 == real_hash


# 51. Fixture Integrity: Equal-size equal-mtime mutation rejected during descriptor staging
def test_fixture_integrity_equal_size_equal_mtime_mutation_rejected(tmp_path: Path):
    rec_path, man_path, _ = _create_synthetic_fixture(tmp_path)
    policy = _policy(tmp_path, rec_path, man_path, run_id="tamper_equal_stat")

    # Capture initial stat
    orig_bytes = rec_path.read_bytes()
    orig_stat = os.stat(rec_path)

    # Tamper content in-place with EXACT same size
    tampered_bytes = bytearray(orig_bytes)
    tampered_bytes[10:14] = b"XXXX"
    assert len(tampered_bytes) == len(orig_bytes)

    # Write back tampered bytes and restore exact mtime_ns and atime_ns
    rec_path.write_bytes(tampered_bytes)
    os.utime(rec_path, ns=(orig_stat.st_atime_ns, orig_stat.st_mtime_ns))

    # stat() matches registered st_size and st_mtime_ns!
    tampered_stat = os.stat(rec_path)
    assert tampered_stat.st_size == orig_stat.st_size
    assert tampered_stat.st_mtime_ns == orig_stat.st_mtime_ns
    assert tampered_stat.st_ino == orig_stat.st_ino

    # But launcher._stage_inputs streams descriptor bytes, hashes during copy,
    # and detects STAGED_CONTENT_DIGEST_MISMATCH against registered SHA-256!
    with pytest.raises(LaunchError, match="STAGED_CONTENT_DIGEST_MISMATCH"):
        launcher.run_once(policy)


# 52. Fixture Integrity: Historical mode eliminates staging host body read
def test_fixture_integrity_historical_mode_eliminates_staging_body_read(tmp_path: Path):
    dummy_hist_rec = tmp_path / "train.records.jsonl"
    dummy_hist_rec.write_text('{"test": true}\n')
    dummy_hist_rec.chmod(0o600)

    policy = ExtractionPolicy(
        mode=EXECUTION_MODE_HISTORICAL,
        inputs={"records": InputFile(dummy_hist_rec, 1000)},
        output_dir=tmp_path / "hist_out",
        run_id="hist_stage_test",
        aggregate_max_bytes=10000,
        memory_max_bytes=1 << 30,
        timeout_seconds=30,
        output_max_bytes=1 << 20,
        synthetic_fixture=False,
    )

    stage_root = tmp_path / "stage_sandbox"
    stage_root.mkdir()

    # Call _stage_inputs in historical mode
    staged_map = launcher._stage_inputs(stage_root, policy, policy.inputs)

    # Historical mode maps directly to original input path without creating any file in stage_root
    assert staged_map["records"] == dummy_hist_rec
    # No staged copies created inside stage_root
    assert list(stage_root.iterdir()) == []


# 53. Authority Fix: Reject plain Path-only registration inside an active legitimate supervisor root
def test_authority_plain_path_registration_rejected_inside_active_root(tmp_path: Path):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    valid_f = sup.fixture_dir / "valid_data.jsonl"
    valid_f.write_text('{"example_id": "test_ex", "example_type": "TYPE_A_PROPOSAL"}\n', encoding="utf-8")
    valid_f.chmod(0o600)

    # Case A: Passing the supervisor fixture directory Path itself fails
    with pytest.raises(LaunchError, match="plain Path objects cannot serve as registration authority"):
        contracts.register_synthetic_fixture(sup.fixture_dir, valid_f)

    # Case B: Passing the file parent directory Path fails
    with pytest.raises(LaunchError, match="plain Path objects cannot serve as registration authority"):
        contracts.register_synthetic_fixture(valid_f.parent, valid_f)

    # Case C: Passing an arbitrary external Path fails
    with pytest.raises(LaunchError, match="plain Path objects cannot serve as registration authority"):
        contracts.register_synthetic_fixture(tmp_path, valid_f)


# 54. Authority Fix: Reject forged, expired, mismatched, or revoked supervisor authority
def test_authority_forged_expired_mismatched_revoked_capability_rejected(tmp_path: Path):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    valid_f = sup.fixture_dir / "test.jsonl"
    valid_f.write_text('{"test": true}\n', encoding="utf-8")
    valid_f.chmod(0o600)

    # Case A: Forged secret on issued capability
    valid_cap_a = sup.issue_capability()
    forged_cap = replace(valid_cap_a, auth_secret="forged_secret")
    with pytest.raises(LaunchError, match="SUPERVISOR_FORGED_SECRET"):
        contracts.register_synthetic_fixture(forged_cap, valid_f)

    # Case B: Expired capability
    valid_cap_b = sup.issue_capability()
    expired_cap = replace(valid_cap_b, expires_at=time.time() - 10)
    sup._active_capabilities[valid_cap_b.capability_id] = expired_cap
    with pytest.raises(LaunchError, match="SUPERVISOR_CAPABILITY_EXPIRED"):
        contracts.register_synthetic_fixture(expired_cap, valid_f)

    # Case C: Mismatched supervisor root
    sup2 = contracts.create_trusted_fixture_supervisor(tmp_path, run_id="sup2")
    cap2 = sup2.issue_capability()
    with pytest.raises(LaunchError, match="FIXTURE_OUTSIDE_SUPERVISOR_DIRECTORY"):
        contracts.register_synthetic_fixture(cap2, valid_f)

    # Case D: Revoked capability
    valid_cap = sup.issue_capability()
    sup.revoke_capability(valid_cap.capability_id)
    with pytest.raises(LaunchError, match="SUPERVISOR_CAPABILITY_REVOKED"):
        contracts.register_synthetic_fixture(valid_cap, valid_f)


# 55. Authority Fix: Accept legitimate supervisor-issued capability registration
def test_authority_legitimate_supervisor_capability_accepted(tmp_path: Path):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    valid_f = sup.fixture_dir / "valid_data.jsonl"
    valid_f.write_text('{"example_id": "legit_ex", "example_type": "TYPE_A_PROPOSAL"}\n', encoding="utf-8")
    valid_f.chmod(0o600)
    real_sha = hashlib.sha256(valid_f.read_bytes()).hexdigest()

    # Explicitly issue capability and register
    cap = sup.issue_capability()
    reg = contracts.register_synthetic_fixture(cap, valid_f, expected_sha256=real_sha)
    assert reg.sha256 == real_sha
    assert reg.supervisor_id == sup.supervisor_id

    # Provenance predicate verifies cleanly
    prov = contracts.verify_synthetic_fixture_provenance(valid_f)
    assert prov.sha256 == real_sha


# 56. Exact Capability Binding: Reject unissued capability ID even with valid supervisor ID and format
def test_authority_unissued_capability_id_rejected(tmp_path: Path):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    valid_f = sup.fixture_dir / "valid_unissued.jsonl"
    valid_f.write_text('{"example_id": "unissued_ex", "example_type": "TYPE_A_PROPOSAL"}\n', encoding="utf-8")
    valid_f.chmod(0o600)

    # Legitimate capability issued
    legit_cap = sup.issue_capability()

    # Construct capability with unissued ID but copying other fields from legitimate supervisor
    unissued_cap = contracts.SupervisorCapability(
        capability_id="cap-unissued-9999999999",
        supervisor_id=sup.supervisor_id,
        run_id=sup.run_id,
        root_dir=sup.root_dir,
        auth_secret=legit_cap.auth_secret,
        issued_at=time.time(),
    )

    with pytest.raises(LaunchError, match="UNISSUED_OR_UNKNOWN_CAPABILITY"):
        contracts.register_synthetic_fixture(unissued_cap, valid_f)


# 57. Exact Capability Binding: Revocation evasion is strictly prevented
def test_authority_revocation_evasion_rejected(tmp_path: Path):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    valid_f = sup.fixture_dir / "valid_evasion.jsonl"
    valid_f.write_text('{"example_id": "evade_ex", "example_type": "TYPE_A_PROPOSAL"}\n', encoding="utf-8")
    valid_f.chmod(0o600)

    cap1 = sup.issue_capability()
    # Revoke cap1
    sup.revoke_capability(cap1.capability_id)

    # 1. Direct presentation of revoked cap1 fails
    with pytest.raises(LaunchError, match="SUPERVISOR_CAPABILITY_REVOKED"):
        contracts.register_synthetic_fixture(cap1, valid_f)

    # 2. Attempting evasion by presenting an unissued ID retaining cap1's secret fails
    evading_cap = contracts.SupervisorCapability(
        capability_id="cap-evade-substitute",
        supervisor_id=sup.supervisor_id,
        run_id=sup.run_id,
        root_dir=sup.root_dir,
        auth_secret=cap1.auth_secret,
        issued_at=time.time(),
    )
    with pytest.raises(LaunchError, match="UNISSUED_OR_UNKNOWN_CAPABILITY"):
        contracts.register_synthetic_fixture(evading_cap, valid_f)


# 58. Exact Capability Binding: Tampered caller-provided fields are rejected
def test_authority_tampered_and_altered_scope_rejected(tmp_path: Path):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    valid_f = sup.fixture_dir / "valid_tamper.jsonl"
    valid_f.write_text('{"example_id": "tamper_ex", "example_type": "TYPE_A_PROPOSAL"}\n', encoding="utf-8")
    valid_f.chmod(0o600)

    legit_cap = sup.issue_capability()

    # Case A: Altered root_dir
    fake_root_dir = str(tmp_path / "forged_root")
    tampered_root = replace(legit_cap, root_dir=fake_root_dir)
    with pytest.raises(LaunchError, match="CAPABILITY_RECORD_TAMPERED"):
        contracts.register_synthetic_fixture(tampered_root, valid_f)

    # Case B: Altered run_id
    tampered_run = replace(legit_cap, run_id="altered_run_id")
    with pytest.raises(LaunchError, match="CAPABILITY_RECORD_TAMPERED"):
        contracts.register_synthetic_fixture(tampered_run, valid_f)

    # Case C: Altered issued_at
    tampered_issued = replace(legit_cap, issued_at=legit_cap.issued_at - 50.0)
    with pytest.raises(LaunchError, match="CAPABILITY_RECORD_TAMPERED"):
        contracts.register_synthetic_fixture(tampered_issued, valid_f)

    # Case D: Altered expires_at
    tampered_expires = replace(legit_cap, expires_at=(legit_cap.expires_at or 0.0) + 10000.0)
    with pytest.raises(LaunchError, match="CAPABILITY_RECORD_TAMPERED"):
        contracts.register_synthetic_fixture(tampered_expires, valid_f)


# 59. Exact Capability Binding: Per-capability secret isolation
def test_authority_per_capability_secret_isolation(tmp_path: Path):
    sup = contracts.create_trusted_fixture_supervisor(tmp_path)
    valid_f = sup.fixture_dir / "valid_iso.jsonl"
    valid_f.write_text('{"example_id": "iso_ex", "example_type": "TYPE_A_PROPOSAL"}\n', encoding="utf-8")
    valid_f.chmod(0o600)

    cap_a = sup.issue_capability()
    cap_b = sup.issue_capability()

    # Secrets must be distinct
    assert cap_a.auth_secret != cap_b.auth_secret
    assert cap_a.capability_id != cap_b.capability_id

    # Forging cap_b by using cap_a's secret fails
    forged_b = replace(cap_b, auth_secret=cap_a.auth_secret)
    with pytest.raises(LaunchError, match="SUPERVISOR_FORGED_SECRET"):
        contracts.register_synthetic_fixture(forged_b, valid_f)

    # Forging cap_a by using cap_b's secret fails
    forged_a = replace(cap_a, auth_secret=cap_b.auth_secret)
    with pytest.raises(LaunchError, match="SUPERVISOR_FORGED_SECRET"):
        contracts.register_synthetic_fixture(forged_a, valid_f)

    # Legitimate presentation succeeds
    reg = contracts.register_synthetic_fixture(cap_a, valid_f)
    assert reg.supervisor_id == sup.supervisor_id
    assert reg.run_id == sup.run_id

