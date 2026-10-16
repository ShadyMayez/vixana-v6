from dataclasses import replace
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from backend.automl.v6.stage2_governance.common import GovernanceError, TestAuthority, canonical, digest, seal_test
from backend.automl.v6.stage2_governance.rights import validate_rights


def approve(c, descriptor):
    return seal_test({'descriptor_digest':digest(canonical(descriptor)), 'decision':'SYNTHETIC_POLICY_ONLY'},
                     'dataset-rights', c['authority'], c['key'])


@pytest.mark.parametrize('license_id', ['CC0-1.0','CC-BY-4.0','ODC-BY-1.0','PDDL-1.0'])
def test_policy_positive_only(case, license_id):
    descriptor = dict(case['descriptor'], license_id=license_id)
    result = validate_rights(descriptor, approve(case, descriptor), case['authority'])
    assert result.status == 'SYNTHETIC_POLICY_VALIDATION_PASSED'
    assert result.source_rights == 'UNVERIFIED'


@pytest.mark.parametrize('change', [
    {'license_id':'CC-BY-NC-4.0'}, {'license_id':'CC-BY-SA-4.0'}, {'license_id':'ODbL-1.0'},
    {'license_id':'MIT'}, {'terms':''}, {'source_version':''}, {'source_uri':'https://invalid.example'},
    {'restrictions':['non-commercial']}, {'terms_digest':'0'*64}, {'synthetic':False},
])
def test_policy_rejects_even_if_test_owner_signed(case, change):
    descriptor = dict(case['descriptor'], **change)
    with pytest.raises(GovernanceError):
        validate_rights(descriptor, approve(case, descriptor), case['authority'])


def test_missing_metadata(case):
    descriptor = dict(case['descriptor']); del descriptor['license_id']
    with pytest.raises(GovernanceError, match='MISSING_RIGHTS_METADATA'):
        validate_rights(descriptor, case['approval'], case['authority'])


def test_allowed_license_substitution_requires_new_approval(case):
    with pytest.raises(GovernanceError, match='APPROVAL_MISMATCH'):
        validate_rights(dict(case['descriptor'], license_id='CC-BY-4.0'), case['approval'], case['authority'])


def test_forged_signature(case):
    with pytest.raises(GovernanceError, match='SIGNATURE_INVALID'):
        validate_rights(case['descriptor'], replace(case['approval'], signature=bytes(64)), case['authority'])


def test_caller_created_authority_cannot_replace_pinned_owner(case):
    key = Ed25519PrivateKey.generate()
    alien = TestAuthority(case['authority'].authority_id, key.public_key().public_bytes_raw())
    fake = seal_test({'descriptor_digest':digest(canonical(case['descriptor'])), 'decision':'SYNTHETIC_POLICY_ONLY'},
                    'dataset-rights', alien, key)
    with pytest.raises(GovernanceError, match='SIGNATURE_INVALID'):
        validate_rights(case['descriptor'], fake, case['authority'])
