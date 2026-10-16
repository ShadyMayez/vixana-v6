"""Typed test-only custody bridge to the unchanged scientific verifier."""
from dataclasses import dataclass, field
import json
from .common import (CANONICAL_VERSION, TestAuthority, GovernanceError, canonical,
                     decode, digest, require, real_admission)
from .frozen import load_verifier, EXPECTED_SHA256
from .parser import ParsedSource, verify_parsed


@dataclass(frozen=True)
class SyntheticCustodyEnvelope:
    """A synthetic fixture inventory. Never a claim about historical examples."""
    envelope_json: bytes
    source_manifests_json: bytes
    scope: str = 'SYNTHETIC_TEST_ONLY'


@dataclass(frozen=True)
class SyntheticCustodyPolicy:
    """Separately configured harness pins, not caller-declared Science authority."""
    authority: TestAuthority
    inventory_commitment: str
    source_commitments_json: bytes
    prospective_commitments_json: bytes
    verifier_digest: str = EXPECTED_SHA256
    scope: str = 'SYNTHETIC_TEST_ONLY'


@dataclass(frozen=True)
class NonOverlapResult:
    synthetic_status: str
    source_digest: str
    reserved_status: str = field(default='832_HOLD', init=False)
    reserved_split_non_overlap: str = field(default='UNVERIFIED', init=False)
    prospective_dataset_admission: str = field(default='BLOCKED', init=False)


def prospective_manifest(parsed: ParsedSource, source_id: str):
    verify_parsed(parsed)
    verifier = load_verifier()
    schema = json.loads(parsed.schema_json)
    # Scientific record boundaries are those of the unchanged verifier.
    out = verifier.parse_authoritative_logical_records(parsed.raw, CANONICAL_VERSION, schema, parsed.format)
    rows = []
    for record in out['records']:
        start, end = record['byte_span']
        rows.append({'source_row_index': record['source_row_index'],
                     'raw_row_sha256': record['raw_row_sha256'],
                     'canonical_feature_hash': record['canonical_feature_hash'],
                     'row_lineage': {'source_id': source_id, 'raw_source_digest': parsed.source_digest,
                                    'record_index': record['source_row_index'],
                                    'byte_span_start': start, 'byte_span_end': end}})
    bound = {'source_id': source_id, 'version': 1, 'raw_dataset_digest': parsed.source_digest,
             'record_count': len(rows), 'canonicalization_version': CANONICAL_VERSION,
             'rows': rows, 'schema': schema, 'format': parsed.format}
    return dict(bound, manifest_commitment_sha256=digest(canonical(bound)), raw_dataset_size_bytes=len(parsed.raw))


def verify_synthetic_non_overlap(parsed, source_id, envelope, policy):
    require(type(envelope) is SyntheticCustodyEnvelope and type(policy) is SyntheticCustodyPolicy,
            'TYPED_CUSTODY_ENVELOPE_REQUIRED')
    require(envelope.scope == policy.scope == 'SYNTHETIC_TEST_ONLY' and
            type(policy.authority) is TestAuthority, 'TEST_AUTHORITY_REQUIRED')
    require(policy.verifier_digest == EXPECTED_SHA256, 'FROZEN_VERIFIER_CHECKSUM_MISMATCH')
    verifier = load_verifier()
    raw_envelope = decode(envelope.envelope_json)
    require(type(raw_envelope) is dict and type(raw_envelope.get('custody_authority')) is dict, 'MALFORMED_CUSTODY_ENVELOPE')
    require(raw_envelope['custody_authority'].get('authority_id') == policy.authority.authority_id,
            'AUTHORITY_SUBSTITUTION')
    manifest = prospective_manifest(parsed, source_id)
    try:
        result = verifier.evaluate_prospective_admission_gate(
            raw_envelope, policy.inventory_commitment, policy.authority.public_key,
            decode(envelope.source_manifests_json), decode(policy.source_commitments_json),
            prospective_dataset_manifest=manifest,
            trusted_prospective_commitments=decode(policy.prospective_commitments_json),
            raw_dataset_bytes=parsed.raw)
    except Exception as exc:
        raise GovernanceError('FROZEN_VERIFIER_REJECTED', str(exc)) from exc
    require(result.get('gate_status') == 'GATE_PASSED', 'FROZEN_VERIFIER_BLOCKED')
    # Never export synthetic internal VERIFIED/ADMITTED as a real-world status.
    return NonOverlapResult('SYNTHETIC_NON_OVERLAP_PASSED', parsed.source_digest)


def admit_real_dataset(*args, **kwargs):
    return real_admission(*args, **kwargs)
