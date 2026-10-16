"""Rights -> parsing -> lineage -> frozen non-overlap -> signed partitions."""
from dataclasses import dataclass, field
from .common import canonical, digest, require, MAX_SOURCE_BYTES
from .profile import current_profile
from .quarantine import validate_source_identifier
from .rights import validate_rights
from .parser import parse_synthetic
from .lineage import build_lineage
from .bridge import verify_synthetic_non_overlap
from .partition import seal_partitions, verify_partitions


@dataclass(frozen=True)
class SyntheticQualification:
    status: str
    source_digest: str
    lineage_head: str
    partition_envelope: object
    source_rights: str = field(default='UNVERIFIED', init=False)
    reserved_examples: str = field(default='832_HOLD', init=False)
    reserved_split_non_overlap: str = field(default='UNVERIFIED', init=False)
    prospective_dataset_admission: str = field(default='BLOCKED', init=False)
    new_training_examples_admitted: int = field(default=0, init=False)


def qualify_synthetic(raw, schema, descriptor, rights_approval, rights_authority,
                      custody_envelope, custody_policy, salt, partition_authority, partition_private_key):
    require(type(raw) is bytes and 0 < len(raw) <= current_profile().source_bytes, "SOURCE_SIZE_LIMIT")
    require(type(descriptor) is dict, "MISSING_RIGHTS_METADATA")
    validate_source_identifier(descriptor.get("source_id"))
    validate_rights(descriptor, rights_approval, rights_authority)
    require(descriptor['raw_digest'] == digest(raw) and descriptor['schema_digest'] == digest(canonical(schema)),
            'DESCRIPTOR_SOURCE_BINDING_MISMATCH')
    parsed = parse_synthetic(raw, schema, descriptor['format'])
    ledger = build_lineage(parsed)
    verify_synthetic_non_overlap(parsed, descriptor['source_id'], custody_envelope, custody_policy)
    envelope = seal_partitions(parsed, ledger, descriptor['source_id'], salt, partition_authority, partition_private_key)
    verify_partitions(envelope, partition_authority, parsed, ledger, descriptor['source_id'], salt)
    return SyntheticQualification('SYNTHETIC_QUALIFICATION_RESULT', parsed.source_digest, ledger.chain_head, envelope)
