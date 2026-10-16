"""Generated synthetic policy boundaries; never publisher dataset contents."""
from dataclasses import replace
import json
import pytest
from backend.automl.v6.stage2_governance.common import GovernanceError, canonical, decode, real_admission
from backend.automl.v6.stage2_governance.profile import QualificationProfile, qualification_profile, current_profile
from backend.automl.v6.stage2_governance.generated import GeneratorSpec, generate, qualify_generated, check_declared_size
from backend.automl.v6.stage2_governance.parser import parse_synthetic, verify_parsed
from backend.automl.v6.stage2_governance.lineage import build_lineage, verify_lineage, canonical_features
from backend.automl.v6.stage2_governance.partition import partition_payload

PROFILE = QualificationProfile()


@pytest.fixture
def generated():
    return generate(GeneratorSpec(500, 5, 0), PROFILE)


@pytest.mark.parametrize('spec,code', [
    (GeneratorSpec(10001, 7, 0), 'RECORD_COUNT_LIMIT'),
    (GeneratorSpec(499, 7, 0), 'RECORD_COUNT_LIMIT'),
    (GeneratorSpec(500, 51, 0), 'INVALID_SCHEMA'),
    (GeneratorSpec(500, 4, 0), 'INVALID_SCHEMA'),
    (GeneratorSpec(500, 7, 524289), 'SOURCE_SIZE_LIMIT'),
    (GeneratorSpec(True, 7, 0), 'INVALID_GENERATOR_SPEC'),
])
def test_generator_boundaries(spec, code):
    with pytest.raises(GovernanceError, match=code):
        generate(spec, PROFILE)


@pytest.mark.parametrize('field,value', [('rows',10001),('features',51),('source_bytes',1310721),
    ('manifest_bytes',12582913),('traversal_nodes',600001),('rows',True),('min_rows',1),('min_features',1)])
def test_profile_cannot_expand_authorization(field,value):
    with pytest.raises(GovernanceError):
        with qualification_profile(replace(PROFILE, **{field:value})):
            pass


def test_profiles_restore_even_on_error():
    original = current_profile()
    with pytest.raises(RuntimeError):
        with qualification_profile(PROFILE):
            assert current_profile().rows == 10000
            raise RuntimeError()
    assert current_profile() is original


def test_metadata_and_arbitrary_bytes_not_generator_inputs(generated):
    for value in ({'synthetic':True, 'raw':generated[0]}, generated[0], 'https://publisher.example/data'):
        with pytest.raises(GovernanceError, match='GENERATED_SPEC_REQUIRED'):
            qualify_generated(value)
    with pytest.raises(GovernanceError, match='REAL_DATASET_ADMISSION_NOT_AUTHORIZED'):
        real_admission(synthetic=True, profile=PROFILE)


def test_observed_size_and_source_limit(generated):
    raw, schema = generated
    with pytest.raises(GovernanceError, match='SOURCE_SIZE_MISMATCH'):
        check_declared_size(raw, len(raw)+1, PROFILE)
    with qualification_profile(PROFILE):
        with pytest.raises(GovernanceError, match='SOURCE_SIZE_LIMIT'):
            parse_synthetic(b'x'*(PROFILE.source_bytes+1), schema, 'WEKA_ARFF')


@pytest.mark.parametrize('mutation', ['truncated','unsupported','broken_quote','wrong_count'])
def test_bad_arff(generated, mutation):
    raw,schema=generated
    if mutation=='truncated': raw=raw[:raw.index(b'@data')]+b'@dat'
    elif mutation=='unsupported': raw=raw.replace(b'f0 numeric',b'f0 string')
    elif mutation=='broken_quote': raw=raw.replace(b'f0 numeric',b'f0 {\'broken}')
    else: raw=raw[:-2]
    with qualification_profile(PROFILE), pytest.raises(GovernanceError):
        parse_synthetic(raw,schema,'WEKA_ARFF')


@pytest.mark.parametrize('token', [b'NaN',b'Infinity',b'-Infinity',b'1e999'])
def test_nonfinite_rejected(generated,token):
    raw,schema=generated
    raw=raw.replace(b'@data\n0,',b'@data\n'+token+b',',1)
    with qualification_profile(PROFILE), pytest.raises(GovernanceError):
        build_lineage(parse_synthetic(raw,schema,'WEKA_ARFF'))


def test_actual_overlimit_row_not_truncated(generated):
    raw,schema=generated
    header,body=raw.split(b'@data\n')
    raw=header+b'@data\n'+body*20+body.splitlines(keepends=True)[0]
    with qualification_profile(PROFILE), pytest.raises(GovernanceError,match='RECORD_COUNT_LIMIT'):
        parse_synthetic(raw,schema,'WEKA_ARFF')


def test_wrong_mapping_and_target(generated):
    raw,schema=generated
    with qualification_profile(PROFILE):
        parsed=parse_synthetic(raw,schema,'WEKA_ARFF')
        with pytest.raises(GovernanceError,match='NON_BIJECTIVE_MAPPING'):
            canonical_features(parsed.records[0].values,schema,{'f0':'f1'})
        wrong=json.loads(json.dumps(schema));wrong['columns'][-1]['role']='feature'
        with pytest.raises(GovernanceError,match='INVALID_TARGET_SCHEMA'):
            parse_synthetic(raw,wrong,'WEKA_ARFF')
        altered=raw.replace(b'@data\n0,1,2,3,4,0',b'@data\n0,1,2,3,4,2')
        p=parse_synthetic(altered,schema,'WEKA_ARFF');ledger=build_lineage(p)
        with pytest.raises(GovernanceError,match='BINARY_TARGET_REQUIRED'):
            partition_payload(p,ledger,'synth_generated_v1','fixed')


def test_duplicates_conflicts_and_mutations(generated):
    raw,schema=generated
    first=raw.split(b'@data\n')[1].splitlines(keepends=True)[0]
    with qualification_profile(PROFILE):
        parsed=parse_synthetic(raw+first,schema,'WEKA_ARFF');ledger=build_lineage(parsed)
        payload=partition_payload(parsed,ledger,'synth_generated_v1','fixed')
        assignments={m['row_index']:m['partition'] for m in payload['membership']}
        assert assignments[0]==assignments[500]=='development'
        # Verification recomputes the signed membership, already covered by existing tests.
        from backend.automl.v6.stage2_governance.common import TestAuthority, seal_test
        from backend.automl.v6.stage2_governance.partition import verify_partitions
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        key=Ed25519PrivateKey.generate();authority=TestAuthority('synthetic-test-only:mutation',key.public_key().public_bytes_raw())
        payload['membership'][500]['partition']='validation'
        forged=seal_test(payload,'outer-partition',authority,key)
        with pytest.raises(GovernanceError,match='PARTITION_MANIFEST_MISMATCH'):
            verify_partitions(forged,authority,parsed,ledger,'synth_generated_v1','fixed')
        with pytest.raises(GovernanceError,match='CONTRADICTORY_OBSERVATION_REJECTED'):
            build_lineage(parse_synthetic(raw+first[:-2]+b'1\n',schema,'WEKA_ARFF'))
        with pytest.raises(GovernanceError,match='SOURCE_DIGEST_MISMATCH'):
            verify_parsed(replace(parsed,raw=parsed.raw.replace(b'@relation',b'@relatioX',1)))
        changed=replace(ledger.rows[0],feature_digest='0'*64)
        with pytest.raises(GovernanceError,match='LINEAGE_COMMITMENT_MISMATCH'):
            verify_lineage(parsed,replace(ledger,rows=(changed,)+ledger.rows[1:]))


def test_manifest_and_traversal_limits():
    with qualification_profile(replace(PROFILE,manifest_bytes=32)):
        with pytest.raises(GovernanceError,match='ENVELOPE_SIZE_LIMIT'):
            canonical({'a':'x'*40})
        with pytest.raises(GovernanceError,match='ENVELOPE_SIZE_LIMIT'):
            decode(b' '*33)
    with qualification_profile(replace(PROFILE,traversal_nodes=20)):
        with pytest.raises(GovernanceError,match='CANONICAL_STRUCTURE_LIMIT'):
            canonical([0]*21)
    value=[];value.append(value)
    with qualification_profile(PROFILE), pytest.raises(GovernanceError,match='CANONICAL_DEPTH_LIMIT'):
        canonical(value)


def test_generated_small_csv_complete():
    result=qualify_generated(GeneratorSpec(500,5,0,'CSV'))
    assert result['rows']==500 and result['prospective_dataset_admission']=='BLOCKED'
    assert result['reserved_split_non_overlap']=='UNVERIFIED'
    assert result['new_training_examples_admitted']==0


def test_cached_lineage_does_not_accept_record_or_schema_mutation(generated):
    from backend.automl.v6.stage2_governance.profile import _lineage_cache
    raw,schema=generated
    with qualification_profile(PROFILE):
        parsed=parse_synthetic(raw,schema,'WEKA_ARFF')
        ledger=build_lineage(parsed)
        assert build_lineage(parsed)==ledger and len(_lineage_cache.get())==1
        altered=replace(parsed.records[0],values=('999',)+parsed.records[0].values[1:])
        with pytest.raises(GovernanceError,match='PARSER_EVIDENCE_MISMATCH'):
            build_lineage(replace(parsed,records=(altered,)+parsed.records[1:]))
        with pytest.raises(GovernanceError):
            build_lineage(replace(parsed,schema_json=b'{"columns":[]}'))
    assert _lineage_cache.get() is None
