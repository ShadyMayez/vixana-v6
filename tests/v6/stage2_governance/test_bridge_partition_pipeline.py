from dataclasses import replace
import copy
import json
import pytest
from backend.automl.v6.stage2_governance.common import GovernanceError, canonical, digest, seal_test
from backend.automl.v6.stage2_governance.bridge import verify_synthetic_non_overlap, admit_real_dataset
from backend.automl.v6.stage2_governance.partition import seal_partitions, verify_partitions, partition_view
from backend.automl.v6.stage2_governance.pipeline import qualify_synthetic
from backend.automl.v6.stage2_governance.parser import parse_synthetic
from backend.automl.v6.stage2_governance.lineage import build_lineage
from backend.automl.v6.stage2_governance.frozen import verifier_bytes, EXPECTED_SHA256


def verify(c, envelope=None, policy=None):
    return verify_synthetic_non_overlap(c['parsed'], c['descriptor']['source_id'],
                                        envelope or c['custody'], policy or c['policy'])


def resign_inventory(c, envelope, manifests=None):
    # Explicit synthetic harness authority: lets tests reach membership checks.
    commitment = digest(canonical(envelope['inventory_payload']))
    envelope['payload_digest_sha256'] = commitment
    envelope['custody_authority']['signature_hex'] = c['custody_key'].sign(commitment.encode()).hex()
    policy = replace(c['policy'], inventory_commitment=commitment)
    custody = replace(c['custody'], envelope_json=canonical(envelope))
    if manifests is not None:
        commitments = {}
        for source_id, manifest in manifests.items():
            body = {k:v for k,v in manifest.items() if k != 'manifest_commitment_sha256'}
            commitments[source_id] = digest(canonical(body))
            manifest['manifest_commitment_sha256'] = commitments[source_id]
        custody = replace(custody, source_manifests_json=canonical(manifests))
        policy = replace(policy, source_commitments_json=canonical(commitments))
    return custody, policy


def test_frozen_bridge_positive_is_never_real_admission(case):
    result = verify(case)
    assert result.synthetic_status == 'SYNTHETIC_NON_OVERLAP_PASSED'
    assert result.reserved_status == '832_HOLD'
    assert result.reserved_split_non_overlap == 'UNVERIFIED'
    assert result.prospective_dataset_admission == 'BLOCKED'
    assert digest(verifier_bytes()) == EXPECTED_SHA256
    with pytest.raises(GovernanceError, match='NOT_AUTHORIZED'):
        admit_real_dataset(case['custody'], case['policy'])


@pytest.mark.parametrize('attack', ['missing','source','signature','authority','version','stale','checksum','production'])
def test_custody_negative_controls(case, attack):
    env = json.loads(case['custody'].envelope_json)
    custody, policy = case['custody'], case['policy']
    if attack == 'missing':
        env['inventory_payload']['reserved_examples'].pop()
        custody, policy = resign_inventory(case, env)
    elif attack == 'source':
        env['inventory_payload']['physical_observations'][0]['source_id'] = 'synth_alien'
        custody, policy = resign_inventory(case, env)
    elif attack == 'signature':
        env['custody_authority']['signature_hex'] = '00'*64
        custody = replace(custody, envelope_json=canonical(env))
    elif attack == 'authority':
        env['custody_authority']['public_key_hex'] = '00'*32
        custody = replace(custody, envelope_json=canonical(env))
    elif attack == 'version':
        manifests = json.loads(custody.source_manifests_json)
        manifests['synth_reserved_fixture']['canonicalization_version'] = 'wrong/2'
        custody, policy = resign_inventory(case, env, manifests)
    elif attack == 'stale': policy = replace(policy, inventory_commitment='0'*64)
    elif attack == 'checksum': policy = replace(policy, verifier_digest='0'*64)
    else: policy = replace(policy, scope='SCIENCE_PRODUCTION')
    with pytest.raises(GovernanceError): verify(case, custody, policy)


def test_overlap_reaches_actual_frozen_rejection(case):
    env = json.loads(case['custody'].envelope_json)
    manifests = json.loads(case['custody'].source_manifests_json)
    collision = case['ledger'].rows[0].feature_digest
    env['inventory_payload']['physical_observations'][0]['canonical_feature_representation']['canonical_feature_hash'] = collision
    manifests['synth_reserved_fixture']['rows']['0']['canonical_feature_hash'] = collision
    custody, policy = resign_inventory(case, env, manifests)
    with pytest.raises(GovernanceError, match='PROSPECTIVE_CANONICAL_FEATURE_COLLISION'):
        verify(case, custody, policy)


def test_modified_frozen_source_rejected_without_execution(tmp_path, monkeypatch):
    from backend.automl.v6.stage2_governance import frozen
    decoy = tmp_path/'verifier.py'; decoy.write_bytes(frozen.SOURCE.read_bytes()+b'\n')
    # Mutation inside the frozen region, never edit the actual verifier.
    decoy.write_text(decoy.read_text().replace('def canonical_json(obj):', 'def canonical_json( obj):', 1))
    monkeypatch.setattr(frozen, 'SOURCE', decoy)
    with pytest.raises(GovernanceError, match='CHECKSUM_MISMATCH'):
        frozen.load_verifier()


def partitions(c, salt='fixed-test-salt'):
    return seal_partitions(c['parsed'], c['ledger'], c['descriptor']['source_id'], salt, c['authority'], c['key'])


def test_partitions_repeat_rounding_and_consumer_access(case):
    envelope = partitions(case)
    assert envelope == partitions(case)
    payload = verify_partitions(envelope, case['authority'], case['parsed'], case['ledger'], 'synth_prospective', 'fixed-test-salt')
    assert payload['class_counts']['0'] == {'development':7,'validation':1,'sealed_final_test':2}
    worker = partition_view(envelope, case['authority'], case['parsed'], case['ledger'], 'synth_prospective', 'fixed-test-salt', 'worker')
    selection = partition_view(envelope, case['authority'], case['parsed'], case['ledger'], 'synth_prospective', 'fixed-test-salt', 'candidate-selection')
    assert len(worker) == 14 and len(selection) == 2 and not set(worker) & set(selection)
    with pytest.raises(GovernanceError, match='FINAL_TEST_ACCESS_PROHIBITED'):
        partition_view(envelope, case['authority'], case['parsed'], case['ledger'], 'synth_prospective', 'fixed-test-salt', 'sealed_final_test')


@pytest.mark.parametrize('attack', ['overlap','drop','partition','class','seed','manifest','signature'])
def test_partition_forgery_rejected_even_with_valid_test_signature(case, attack):
    envelope = partitions(case)
    payload = json.loads(envelope.payload)
    if attack == 'overlap': payload['membership'][1]['row_index'] = 0
    elif attack == 'drop': payload['membership'].pop()
    elif attack == 'partition': payload['membership'][0]['partition'] = 'public_test'
    elif attack == 'class': payload['class_counts']['0']['validation'] = 5
    elif attack == 'seed': payload['salt'] = 'substituted'
    elif attack == 'manifest': payload['source_digest'] = '0'*64
    if attack != 'signature': envelope = seal_test(payload, 'outer-partition', case['authority'], case['key'])
    else: envelope = replace(envelope, signature=bytes(64))
    with pytest.raises(GovernanceError):
        verify_partitions(envelope, case['authority'], case['parsed'], case['ledger'], 'synth_prospective', 'fixed-test-salt')


def test_duplicate_groups_stay_in_development_and_infeasible_groups_reject(case):
    raw = case['raw'] + b'1000,2000,0\r\n'
    parsed = parse_synthetic(raw, case['schema'], 'CSV'); ledger = build_lineage(parsed)
    envelope = seal_partitions(parsed, ledger, 'synth_duplicates', 'fixed', case['authority'], case['key'])
    payload = verify_partitions(envelope, case['authority'], parsed, ledger, 'synth_duplicates', 'fixed')
    assert payload['membership'][0]['partition'] == payload['membership'][-1]['partition'] == 'development'
    payload['membership'][-1]['partition'] = 'validation'
    forged = seal_test(payload, 'outer-partition', case['authority'], case['key'])
    with pytest.raises(GovernanceError):
        verify_partitions(forged, case['authority'], parsed, ledger, 'synth_duplicates', 'fixed')
    raw = b'f1,f2,target\n' + b'1,2,0\n'*10 + b'3,4,1\n'*10
    parsed = parse_synthetic(raw, case['schema'], 'CSV'); ledger = build_lineage(parsed)
    with pytest.raises(GovernanceError, match='DUPLICATE_GROUPING_INFEASIBLE'):
        seal_partitions(parsed, ledger, 'synth_infeasible', 'fixed', case['authority'], case['key'])


@pytest.mark.parametrize('salt', [None, '', 42, float('nan')])
def test_nondeterministic_or_untyped_salt_rejected(case, salt):
    with pytest.raises(GovernanceError, match='SALT_REQUIRED'): partitions(case, salt)


def test_synthetic_pipeline_complete(case):
    result = qualify_synthetic(case['raw'], case['schema'], case['descriptor'], case['approval'], case['authority'],
                               case['custody'], case['policy'], 'fixed-test-salt', case['authority'], case['key'])
    assert result.status == 'SYNTHETIC_QUALIFICATION_RESULT'
    assert result.new_training_examples_admitted == 0
    assert result.source_rights == result.reserved_split_non_overlap == 'UNVERIFIED'
    assert result.prospective_dataset_admission == 'BLOCKED'


def test_pipeline_does_not_replace_failed_upstream_evidence(case):
    with pytest.raises(GovernanceError):
        qualify_synthetic(case['raw'], case['schema'], case['descriptor'], None, case['authority'],
                          case['custody'], case['policy'], 'fixed', case['authority'], case['key'])

@pytest.mark.parametrize('attack', ['truncated', 'oversized', 'protected_identifier'])
def test_pipeline_rejects_source_substitution_before_qualification(case, attack):
    from backend.automl.v6.stage2_governance.common import MAX_SOURCE_BYTES
    raw, descriptor = case['raw'], case['descriptor']
    if attack == 'truncated': raw = raw[:-4]
    elif attack == 'oversized': raw = b'x'*(MAX_SOURCE_BYTES+1)
    else: descriptor = dict(descriptor, source_id='synth_foundation_5_10b_decoy')
    with pytest.raises(GovernanceError):
        qualify_synthetic(raw, case['schema'], descriptor, case['approval'], case['authority'],
                          case['custody'], case['policy'], 'fixed', case['authority'], case['key'])


def test_multiple_explicit_seeds_each_repeat_deterministically(case):
    for salt in ('seed-a', 'seed-b', 'seed-c'):
        assert partitions(case, salt) == partitions(case, salt)

@pytest.mark.parametrize('payload', [[], {}, {'custody_authority':[]}])
def test_malformed_custody_has_explicit_error_type(case, payload):
    with pytest.raises(GovernanceError, match='MALFORMED_CUSTODY_ENVELOPE'):
        verify(case, replace(case['custody'], envelope_json=canonical(payload)))
