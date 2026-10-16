"""Synthetic signatures remain distinct from real Science authority."""
import copy
from dataclasses import replace
import time
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from backend.automl.v6.stage2_governance.common import TestAuthority, GovernanceError, canonical, decode, digest, seal_test, real_admission
from backend.automl.v6.controlled_review.staging import create_generated_stage
from backend.automl.v6.controlled_review.interface import make_test_evidence, verify_evidence, review_synthetic, real_content_review, promote_test_authority


@pytest.fixture
def case():
    with create_generated_stage() as stage:
        key=Ed25519PrivateKey.generate()
        authority=TestAuthority('synthetic-test-only:review-fixture',key.public_key().public_bytes_raw())
        acquired,auth=make_test_evidence(stage,authority,key)
        yield stage,key,authority,acquired,auth


def test_authentic_fixture_still_requires_kernel_boundary(case):
    stage,key,authority,acquired,auth=case
    assert verify_evidence(stage,acquired,auth,authority)['source_kind']=='GENERATED_NOT_PUBLISHER'
    with pytest.raises(GovernanceError,match='REVIEW_KERNEL_BOUNDARY_REQUIRED'):
        review_synthetic(stage,acquired,auth,authority)


@pytest.mark.parametrize('attack',['missing_digest','wrong_digest','dataset','schema','root','source_kind','extra_field','missing_file'])
def test_even_valid_test_signature_cannot_change_bindings(case,attack):
    stage,key,authority,acquired,auth=case
    payload=decode(acquired.payload)
    if attack=='missing_digest': del payload['files'][0]['sha256']
    elif attack=='wrong_digest': payload['files'][0]['sha256']='0'*64
    elif attack=='dataset': payload['dataset_id']='uci:999'
    elif attack=='schema': payload['schema_sha256']='0'*64
    elif attack=='root': payload['stage_identity']=['0','0']
    elif attack=='source_kind': payload['source_kind']='REAL_PUBLISHER'
    elif attack=='extra_field': payload['real_admission']=True
    else: payload['files'].pop()
    forged=seal_test(payload,'synthetic-acquisition',authority,key)
    authorized=decode(auth.payload);authorized['acquisition_sha256']=digest(forged.payload)
    auth=seal_test(authorized,'synthetic-review-authorization',authority,key)
    with pytest.raises(GovernanceError,match='ACQUISITION_BINDING_MISMATCH'):
        review_synthetic(stage,forged,auth,authority)


@pytest.mark.parametrize('attack',['signature','wrong_key','missing_auth','oversized','replay_other_record','wrong_domain'])
def test_custody_envelope_rejections(case,attack):
    stage,key,authority,acquired,auth=case
    if attack=='signature': acquired=replace(acquired,signature=b'0'*64)
    elif attack=='wrong_key': authority=TestAuthority('synthetic-test-only:review-fixture',Ed25519PrivateKey.generate().public_key().public_bytes_raw())
    elif attack=='missing_auth': auth=None
    elif attack=='oversized': acquired=replace(acquired,payload=b'x'*16385)
    elif attack=='replay_other_record':
        payload=decode(auth.payload);payload['acquisition_sha256']='0'*64
        auth=seal_test(payload,'synthetic-review-authorization',authority,key)
    else: acquired=replace(acquired,domain='real-acquisition')
    with pytest.raises(GovernanceError): review_synthetic(stage,acquired,auth,authority)


@pytest.mark.parametrize('field,value',[('scope','REAL_CONTENT_REVIEW'),('action','ADMIT'),('dataset_id','uci:999'),
    ('expires_at',0),('issued_at',4102444800),('expires_at',4102444800),('issued_at',True)])
def test_expired_or_unauthorized_review(case,field,value):
    stage,key,authority,acquired,auth=case
    payload=decode(auth.payload);payload[field]=value
    forged=seal_test(payload,'synthetic-review-authorization',authority,key)
    with pytest.raises(GovernanceError): review_synthetic(stage,acquired,forged,authority)


def test_real_authority_and_admission_never_available(case):
    stage,key,authority,acquired,auth=case
    for fn in (real_content_review,promote_test_authority,real_admission):
        with pytest.raises(GovernanceError): fn(acquired,auth,authority,synthetic=True)
    with pytest.raises(GovernanceError): TestAuthority('production-science-root',authority.public_key)
    with pytest.raises(GovernanceError): review_synthetic(stage,acquired,auth,object())


def test_bad_authorization_never_reaches_file_or_parser(case,monkeypatch):
    import backend.automl.v6.controlled_review.interface as interface
    stage,key,authority,acquired,auth=case
    def trap(*args,**kwargs): raise AssertionError('unauthorized data path reached')
    monkeypatch.setattr(interface,'verified_snapshot',trap)
    monkeypatch.setattr(interface,'parse_synthetic',trap)
    with pytest.raises(GovernanceError): review_synthetic(stage,acquired,None,authority)


def test_actual_schema_changed_after_signature(case):
    stage,key,authority,acquired,auth=case
    stage.schema['columns'][0]['name']='changed'
    with pytest.raises(GovernanceError,match='ACQUISITION_BINDING_MISMATCH'):
        review_synthetic(stage,acquired,auth,authority)
