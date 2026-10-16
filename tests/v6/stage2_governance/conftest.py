"""Ephemeral synthetic test credentials; never authentic Science authority."""
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from backend.automl.v6.stage2_governance.common import TestAuthority, canonical, digest, seal_test
from backend.automl.v6.stage2_governance.parser import parse_synthetic
from backend.automl.v6.stage2_governance.lineage import build_lineage
from backend.automl.v6.stage2_governance.bridge import SyntheticCustodyEnvelope, SyntheticCustodyPolicy, prospective_manifest
from tests.v6.test_prospective_protocol_synthetic import make_custody_fixture


@pytest.fixture
def case():
    schema = {'columns': [
        {'name': 'f1', 'type': 'numeric', 'role': 'feature'},
        {'name': 'f2', 'type': 'numeric', 'role': 'feature'},
        {'name': 'target', 'type': 'numeric', 'role': 'target'},
    ]}
    raw = ('f1,f2,target\r\n' + ''.join(f'{1000+i},{2000+i},{i%2}\r\n' for i in range(20))).encode()
    parsed = parse_synthetic(raw, schema, 'CSV')
    ledger = build_lineage(parsed)
    key = Ed25519PrivateKey.generate()
    authority = TestAuthority('synthetic-test-only:owner', key.public_key().public_bytes_raw())
    descriptor = {'synthetic': True, 'source_id': 'synth_prospective', 'source_version': 'fixture-1',
                  'source_uri': 'synthetic://fixture-1', 'license_id': 'CC0-1.0',
                  'terms': 'Synthetic policy fixture, not real legal terms.',
                  'restrictions': [], 'raw_digest': digest(raw), 'schema_digest': digest(canonical(schema)), 'format': 'CSV'}
    descriptor['terms_digest'] = digest(descriptor['terms'].encode())
    approval = seal_test({'descriptor_digest': digest(canonical(descriptor)), 'decision':'SYNTHETIC_POLICY_ONLY'},
                         'dataset-rights', authority, key)
    envelope, commitment, pub, custody_key, manifests, commitments, _ = make_custody_fixture(
        832, source_id='synth_reserved_fixture', schema=schema)
    custody_authority = TestAuthority('synthetic-test-only:custody', pub)
    envelope['custody_authority']['authority_id'] = custody_authority.authority_id
    custody = SyntheticCustodyEnvelope(canonical(envelope), canonical(manifests))
    manifest = prospective_manifest(parsed, descriptor['source_id'])
    policy = SyntheticCustodyPolicy(custody_authority, commitment, canonical(commitments),
                                    canonical({descriptor['source_id']:manifest['manifest_commitment_sha256']}))
    return locals()
