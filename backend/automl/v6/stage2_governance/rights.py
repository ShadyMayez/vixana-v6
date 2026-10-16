"""Synthetic policy validation, never source-rights certification or legal review."""
from dataclasses import dataclass, field
from .common import canonical, digest, identifier, require, verify_test, TestEnvelope, TestAuthority

ALLOWED = frozenset({'CC0-1.0', 'CC-BY-4.0', 'ODC-BY-1.0', 'PDDL-1.0'})


@dataclass(frozen=True)
class RightsResult:
    descriptor_digest: str
    status: str = field(default='SYNTHETIC_POLICY_VALIDATION_PASSED', init=False)
    source_rights: str = field(default='UNVERIFIED', init=False)


def validate_rights(descriptor: dict, approval: TestEnvelope, authority: TestAuthority):
    require(type(descriptor) is dict, 'MISSING_RIGHTS_METADATA')
    required = {'synthetic', 'source_id', 'source_version', 'source_uri', 'license_id',
                'terms', 'terms_digest', 'restrictions', 'raw_digest', 'schema_digest', 'format'}
    require(set(descriptor) == required, 'MISSING_RIGHTS_METADATA')
    require(descriptor['synthetic'] is True, 'SYNTHETIC_ONLY')
    identifier(descriptor['source_id'])
    require(descriptor['source_id'].startswith('synth_'), 'SYNTHETIC_ONLY')
    require(type(descriptor['source_version']) is str and 0 < len(descriptor['source_version']) <= 64, 'INVALID_SOURCE_VERSION')
    require(type(descriptor['source_uri']) is str and descriptor['source_uri'].startswith('synthetic://'), 'INVALID_SOURCE_IDENTITY')
    license_id = descriptor['license_id']
    require(type(license_id) is str, 'MISSING_RIGHTS_METADATA')
    require('NC' not in license_id.upper(), 'NON_COMMERCIAL_TERMS_PROHIBITED')
    require('SA' not in license_id.upper() and license_id != 'ODbL-1.0', 'SHARE_ALIKE_POLICY_REJECTED')
    require(license_id in ALLOWED, 'UNSUPPORTED_LICENSE_POLICY')
    require(descriptor['restrictions'] == [], 'CONFLICTING_PERMISSIONS')
    terms = descriptor['terms']
    require(type(terms) is str and 0 < len(terms) <= 4096, 'UNVERIFIABLE_TERMS')
    require(digest(terms.encode()) == descriptor['terms_digest'], 'UNVERIFIABLE_TERMS')
    for field in ('raw_digest', 'schema_digest'):
        value = descriptor[field]
        require(type(value) is str and len(value) == 64 and all(c in '0123456789abcdef' for c in value), 'INVALID_SOURCE_IDENTITY')
    approved = verify_test(approval, 'dataset-rights', authority)
    require(approved == {'descriptor_digest': digest(canonical(descriptor)),
                         'decision': 'SYNTHETIC_POLICY_ONLY'}, 'INDEPENDENT_TEST_APPROVAL_MISMATCH')
    return RightsResult(digest(canonical(descriptor)))
