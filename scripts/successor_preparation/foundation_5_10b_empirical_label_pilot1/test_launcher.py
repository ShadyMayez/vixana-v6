"""Synthetic-only launcher and frozen production-validator qualification."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

import pytest

from . import launcher
from .test_verifier import fixture


BASE = {
    'proposal_id': 'p_synthetic', 'learner_id': 'logistic_regression',
    'preprocessing_program_id': 'surv_synthetic', 'hyperparameters': {'C': 1.0},
    'deterministic_seed': 510, 'round_number': 1, 'rationale': 'Synthetic proposal.',
}
BRANCHES = (
    ('UNKNOWN_HYPERPARAMETER', 'hyperparameters.unregistered_parameter', 'unregistered_parameter',
     "Allowed parameters: ['C', 'max_iter', 'penalty', 'solver']",
     '56a49b79d38ed4da5e6a3a9daea83596ff8ef763db9f6e1c7813263d86bce793',
     'b1b50342a2db12fedb5928180b8169087c4d8762fd4c4f183450a3d47164b75b'),
    ('PARAMETER_BELOW_MIN', 'hyperparameters.C', '-1000', 'C must be >= 0.001 (got -1000)',
     '92cb52449c7395f867643536f42d0a6e9034862b5f2fd13455a3f378261f232c',
     '1867ed780b5ab2e9dc48eeab5bfb8a9d4e1df3d2850b8bfa62aa1fd2a45b4541'),
    ('PARAMETER_ABOVE_MAX', 'hyperparameters.C', '1000000', 'C must be <= 100.0 (got 1000000)',
     '358fe75026d22b6825bd9a6e5595fb5ffd036b4f272c63faf6a10478608b89d2',
     '3d9c3f216f780b1fa5517876682c6825f7d1f5b0add72d88f2c1d4a2f112026b'),
    ('STUB_LEARNER_NOT_AVAILABLE', 'learner_id', 'xgboost',
     'Learner is registered as STUB and lacks a functional production adapter',
     '754cbab5ccba4e7717c229ba79fcc2176e749a45e243452235310ad0684e09fe',
     '9ca7999e0474773a5f0087ddc8ca7a721209cab3d769ad8d1bae1ee8629bdeb4'),
    ('UNKNOWN_PREPROCESSING_PROGRAM', 'preprocessing_program_id', 'not_an_active_survivor',
     "Must reference one of active survivors: ['surv_synthetic']",
     'ce3230e5f15c2259cfc0e5f08245e001d9d1e87f2e0df6175c9376f307c5c080',
     '183463812cb1ff68dec9c98e058f77be06a82f831b743a497d39dae6af79ea9d'),
    ('PARSE_OR_SCHEMA_ERROR', None, None,
     "UNKNOWN_FIELD: unrecognized proposal field 'unexpected_extra_field'", None,
     '52f20273989d2b41baccbbf92a4d8d7cb9b057049642bfd0dfe1bcef676c834c'),
    ('INVALID_PARAMETER_TYPE', 'hyperparameters.C', 'invalid_choice',
     'C must be float in [0.001, 100.0]',
     '96a527c0316484bae2fb3edac083f234946a6ed7bdee87dc45d69a8e913ba73c',
     'dab585487b02fa411da7c883497d6fa3c59ba23e22d101706798ae133181d708'),
)


def _feedback(index: int) -> dict:
    code, field, offending, expected, nested_digest, _ = BRANCHES[index]
    if index == 5:
        return {'rejection_code': code, 'expected_contract': expected, 'round_number': 1,
                'hard_stop': False, 'recoverable': True, 'remaining_correction_rounds': 1}
    return {'proposal_id': 'p_synthetic', 'round_number': 1,
            'status': 'RECOVERABLE_AGENT_PROPOSAL_FAILURE', 'rejection_code': code,
            'field_path': field, 'offending_value': offending, 'expected_contract': expected,
            'recoverable': True, 'hard_stop': False, 'remaining_correction_rounds': 1,
            'schema_version': 'vixana.v6.agent-feedback/1.0', 'feedback_digest': nested_digest}


def _bundle(index: int) -> dict:
    bad = deepcopy(BASE)
    if index == 0:
        bad['hyperparameters']['unregistered_parameter'] = 1
    elif index == 1:
        bad['hyperparameters']['C'] = -1000
    elif index == 2:
        bad['hyperparameters']['C'] = 1000000
    elif index == 3:
        bad['learner_id'] = 'xgboost'
    elif index == 4:
        bad['preprocessing_program_id'] = 'not_an_active_survivor'
    elif index == 5:
        bad['unexpected_extra_field'] = 'invalid'
    else:
        bad['hyperparameters']['C'] = 'invalid_choice'
    repaired = dict(BASE, round_number=2, parent_proposal_id='p_synthetic', proposal_id='p_synthetic_repair')
    code, _, _, _, nested_digest, feedback_sha = BRANCHES[index]
    return {
        'parent': {'example_id': 'synthetic_parent', 'example_type': 'TYPE_A_PROPOSAL',
                   'target': json.dumps(BASE, sort_keys=True), 'task_type': 'BINARY',
                   'active_survivor_ids': ['surv_synthetic']},
        'correction': {'example_id': 'synthetic_correction', 'example_type': 'TYPE_B_CORRECTION',
                       'parent_example_id': 'synthetic_parent', 'target': json.dumps(repaired, sort_keys=True),
                       'correction': {'invalid_response': json.dumps(bad, sort_keys=True),
                                      'expected_rejection_code': code, 'feedback': _feedback(index),
                                      'feedback_digest': nested_digest, 'feedback_sha256': feedback_sha}},
    }


def _policy(tmp_path: Path, mode: str, inputs: dict[str, launcher.Input], run_id: str,
            **overrides) -> launcher.RunPolicy:
    caps = sum(item.max_bytes for item in inputs.values()) or 1
    values = dict(mode=mode, inputs=inputs, output_dir=tmp_path / 'reports', run_id=run_id,
                  aggregate_max_bytes=caps, memory_max_bytes=1 << 30, timeout_seconds=35,
                  output_max_bytes=1 << 20)
    values.update(overrides)
    return launcher.RunPolicy(**values)


def _bundle_policy(tmp_path: Path, bundle: dict, run_id: str) -> launcher.RunPolicy:
    path = tmp_path / (run_id + '.json')
    path.write_text(json.dumps(bundle, sort_keys=True))
    return _policy(tmp_path, 'type_b', {'bundle': launcher.Input(path, path.stat().st_size + 1)}, run_id)


def test_fixed_pilot_one_shot_and_batch_authenticity_remains_unverified(tmp_path: Path):
    receipt, records, oof = fixture()
    a, b = tmp_path / 'receipt.json', tmp_path / 'records.jsonl'
    a.write_bytes(json.dumps(receipt, separators=(',', ':')).encode())
    b.write_bytes(b''.join(json.dumps(row, separators=(',', ':')).encode()+b'\n' for row in records))
    policy = _policy(tmp_path, 'pilot', {'receipt': launcher.Input(a, a.stat().st_size+1),
                                         'records': launcher.Input(b, b.stat().st_size+1)},
                     'pilot_once', expected_oof=oof, synthetic_fixture=True)
    report = launcher.run_once(policy)
    assert report['status'] == 'PASS_SYNTHETIC'
    assert report['scientific_gates']['FOLD_AND_OOF_EVIDENCE_AUTHENTICITY'] == 'UNVERIFIED'
    assert report['historical_execution_authenticated'] is False
    assert report['memory_events']['oom_kill'] == 0
    assert (policy.output_dir / 'pilot_once.json').exists()
    with pytest.raises(FileExistsError):
        launcher.run_once(policy)


@pytest.mark.parametrize('batch_map', [None, {'../../unauthorized.json': '0'*64},
                                       {'artifacts/llm_finetune/foundation_5_10b/batches/46979/00000.json': 'wrong'}])
def test_missing_or_inconsistent_batch_references_fail(tmp_path: Path, batch_map):
    receipt, records, oof = fixture()
    if batch_map is None:
        del receipt['batch_receipt_sha256']
    else:
        receipt['batch_receipt_sha256'] = batch_map
    a, b = tmp_path / 'receipt.json', tmp_path / 'records.jsonl'
    a.write_text(json.dumps(receipt))
    b.write_bytes(b''.join(json.dumps(row).encode()+b'\n' for row in records))
    policy = _policy(tmp_path, 'pilot', {'receipt': launcher.Input(a, a.stat().st_size+1),
                                         'records': launcher.Input(b, b.stat().st_size+1)},
                     'batch_bad', expected_oof=oof, synthetic_fixture=True)
    with pytest.raises(launcher.LaunchError):
        launcher.run_once(policy)
    assert not (policy.output_dir / 'batch_bad.json').exists()


@pytest.mark.parametrize('index', range(7))
def test_real_frozen_production_validator_seven_synthetic_branches(tmp_path: Path, index: int):
    policy = _bundle_policy(tmp_path, _bundle(index), f'branch_{index}')
    report = launcher.run_once(policy)
    assert report['scientific_gates']['TYPE_B_VALIDATOR_SEMANTIC_REPLAY'] == 'PASS_SYNTHETIC'
    assert report['scientific_gates']['TYPE_B_CORRECTION_INDEX_PROVENANCE'] == 'UNVERIFIED'


@pytest.mark.parametrize('mutation', [
    lambda b: b['correction']['correction']['feedback'].update(rejection_code='WRONG'),
    lambda b: b['correction']['correction'].update(expected_rejection_code='WRONG'),
    lambda b: b['correction'].update(parent_example_id='wrong'),
    lambda b: b['correction'].update(target='not json'),
    lambda b: b['correction']['correction'].update(invalid_response='{broken'),
])
def test_type_b_conflicts_fail_without_report(tmp_path: Path, mutation):
    bundle = _bundle(0)
    mutation(bundle)
    policy = _bundle_policy(tmp_path, bundle, 'bad_bundle')
    with pytest.raises(launcher.LaunchError):
        launcher.run_once(policy)
    assert not (policy.output_dir / 'bad_bundle.json').exists()
    assert (policy.output_dir / 'bad_bundle.claimed').exists()


def test_wrong_verifier_and_frozen_source_pins(tmp_path: Path, monkeypatch):
    policy = _policy(tmp_path, 'probe', {}, 'source_probe', probe='network')
    monkeypatch.setattr(launcher, 'VERIFIER_SHA256', '0'*64)
    with pytest.raises(launcher.LaunchError, match='VERIFIER_SHA256_MISMATCH'):
        launcher.run_once(policy)
    monkeypatch.setattr(launcher, 'VERIFIER_SHA256', launcher._sha(launcher.HERE/'verifier.py'))
    wrong_manifest = tmp_path / 'wrong_source_manifest.json'
    wrong_manifest.write_text(json.dumps({'sources': {'backend/automl/v6/modeling_search.py': '0'*64}}))
    monkeypatch.setattr(launcher, 'FROZEN_MANIFEST', wrong_manifest)
    with pytest.raises(ValueError, match='FROZEN_SOURCE_HASH'):
        launcher.run_once(policy)


def test_input_allowlist_missing_symlink_and_caps(tmp_path: Path):
    file = tmp_path / 'synthetic.json'
    file.write_text('{}')
    invalid = {'bundle': launcher.Input(file, 4), 'extra': launcher.Input(file, 4)}
    with pytest.raises(launcher.LaunchError, match='INPUT_ALLOWLIST'):
        launcher.run_once(_policy(tmp_path, 'type_b', invalid, 'extra'))
    with pytest.raises(launcher.LaunchError, match='INPUT_ALLOWLIST'):
        launcher.run_once(_policy(tmp_path, 'type_b', {}, 'missing'))
    symlink = tmp_path / 'link.json'
    symlink.symlink_to(file)
    with pytest.raises(launcher.LaunchError, match='SYMLINK_PATH'):
        launcher.run_once(_policy(tmp_path, 'type_b', {'bundle': launcher.Input(symlink, 4)}, 'symlink'))
    with pytest.raises(launcher.LaunchError, match='FILE_BYTE_CAP'):
        launcher.run_once(_policy(tmp_path, 'type_b', {'bundle': launcher.Input(file, 2)}, 'small'))
    with pytest.raises(launcher.LaunchError, match='AGGREGATE_BYTE_CAP'):
        launcher.run_once(_policy(tmp_path, 'type_b', {'bundle': launcher.Input(file, 4)}, 'aggregate',
                                  aggregate_max_bytes=3))


def test_historical_oof_reference_override_forbidden(tmp_path: Path):
    receipt = tmp_path / 'receipt.json'
    records = tmp_path / 'records.jsonl'
    receipt.write_text('{}')
    records.write_text('{}\n')
    policy = _policy(tmp_path, 'pilot', {
        'receipt': launcher.Input(receipt, 4), 'records': launcher.Input(records, 5)},
        'oof_override', expected_oof=('0'*64, '1'*64))
    with pytest.raises(launcher.LaunchError, match='HISTORICAL_OOF_OVERRIDE_FORBIDDEN'):
        launcher.run_once(policy)


def test_file_identity_drift_after_scope_preflight(tmp_path: Path, monkeypatch):
    file = tmp_path / 'synthetic.json'
    file.write_text('{}')
    policy = _policy(tmp_path, 'type_b', {'bundle': launcher.Input(file, 64)}, 'drift')
    original = launcher._property

    def changed(unit, name):
        result = original(unit, name)
        if name == 'AllowedCPUs':
            file.write_text('{"changed":true}')
        return result

    monkeypatch.setattr(launcher, '_property', changed)
    with pytest.raises(launcher.LaunchError, match='INPUT_IDENTITY_DRIFT'):
        launcher.run_once(policy)
    assert not (policy.output_dir / 'drift.json').exists()


@pytest.mark.parametrize('probe, expected', [('network', 'NETWORK_DENIED'), ('fs', 'UNAUTHORIZED_PATH_DENIED')])
def test_isolation_probes(tmp_path: Path, probe: str, expected: str):
    report = launcher.run_once(_policy(tmp_path, 'probe', {}, probe, probe=probe))
    assert report['probe_result'] == expected
    assert report['scope_limits_verified'] is True


@pytest.mark.parametrize('probe, reason, limits', [
    ('memory', 'KERNEL_OOM_KILL_PROVEN', {'memory_max_bytes': 128 << 20}),
    ('timeout', 'TIMEOUT', {'timeout_seconds': 1}),
    ('output', 'CHILD_OUTPUT_CAP', {'output_max_bytes': 4096}),
    ('interrupt', 'CHILD_VERDICT_FAIL', {}),
])
def test_failure_controls_and_atomic_cleanup(tmp_path: Path, probe: str, reason: str, limits: dict):
    policy = _policy(tmp_path, 'probe', {}, probe, probe=probe, **limits)
    with pytest.raises(launcher.LaunchError, match=reason):
        launcher.run_once(policy)
    assert list(policy.output_dir.glob('*.tmp')) == []
    assert not (policy.output_dir / f'{probe}.json').exists()
    assert (policy.output_dir / f'{probe}.claimed').exists()

