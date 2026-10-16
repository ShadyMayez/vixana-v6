"""Generated-only qualification entry point. Accepts specifications, never bytes/paths."""
from dataclasses import dataclass, asdict
import resource
import time
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from .common import canonical, digest, require, TestAuthority
from .profile import QualificationProfile, qualification_profile
from .parser import parse_synthetic
from .lineage import build_lineage
from .partition import seal_partitions, verify_partitions
from .bridge import prospective_manifest


@dataclass(frozen=True)
class GeneratorSpec:
    rows: int = 3810
    features: int = 7
    padded_bytes: int = 417600
    format: str = 'WEKA_ARFF'


def generate(spec, profile):
    require(type(spec) is GeneratorSpec, 'GENERATED_SPEC_REQUIRED')
    require(type(profile) is QualificationProfile, 'TYPED_QUALIFICATION_PROFILE_REQUIRED')
    profile.validate()
    for name in ('rows', 'features', 'padded_bytes'):
        require(type(getattr(spec, name)) is int, 'INVALID_GENERATOR_SPEC')
    require(profile.min_rows <= spec.rows <= profile.rows, 'RECORD_COUNT_LIMIT')
    require(profile.min_features <= spec.features <= profile.features, 'INVALID_SCHEMA')
    require(0 <= spec.padded_bytes <= profile.source_bytes, 'SOURCE_SIZE_LIMIT')
    require(spec.format in ('CSV', 'WEKA_ARFF'), 'UNSUPPORTED_FORMAT')
    schema = {'columns': [{'name': f'f{i}', 'type': 'numeric', 'role': 'feature'}
                          for i in range(spec.features)] +
                         [{'name': 'target', 'type': 'numeric', 'role': 'target'}]}
    if spec.format == 'WEKA_ARFF':
        header = '@relation generated_only_v1\n' + ''.join(
            f"@attribute {c['name']} numeric\n" for c in schema['columns']) + '@data\n'
    else:
        header = ','.join(c['name'] for c in schema['columns']) + '\n'
    # Distinct first feature; other features are small deterministic integers.
    # Labels are artificial and no publisher distribution or values are used.
    chunks = [header.encode()]
    size = len(chunks[0])
    for i in range(spec.rows):
        values = ([f'{i}.12500000000'] + [f'{(i+j) % 9}.25000000000' for j in range(1, spec.features)]
                  if spec.padded_bytes else [str(i)] + [str((i+j) % 9) for j in range(1, spec.features)])
        line = (','.join(values + [str(i % 2)]) + '\n').encode()
        size += len(line)
        require(size <= profile.source_bytes, 'SOURCE_SIZE_LIMIT')
        chunks.append(line)
    raw = b''.join(chunks)
    # ARFF comments provide declared byte-load without mimicking real values.
    if spec.padded_bytes > len(raw):
        require(spec.format == 'WEKA_ARFF', 'CSV_PADDING_NOT_SUPPORTED')
        gap = spec.padded_bytes - len(raw)
        require(gap >= 2, 'INVALID_PADDING_SIZE')
        raw = b'%' + b'x' * (gap - 2) + b'\n' + raw
    return raw, schema


def check_declared_size(raw, declared_size, profile):
    require(type(raw) is bytes and type(declared_size) is int, 'INVALID_SOURCE_SIZE')
    require(0 < declared_size <= profile.source_bytes, 'SOURCE_SIZE_LIMIT')
    require(len(raw) == declared_size, 'SOURCE_SIZE_MISMATCH')


def qualify_generated(spec, profile=QualificationProfile()):
    """No user bytes, URIs, publisher metadata or credentials accepted here."""
    start = time.monotonic()
    raw, schema = generate(spec, profile)
    with qualification_profile(profile):
        check_declared_size(raw, len(raw), profile)
        parsed = parse_synthetic(raw, schema, spec.format)
        ledger = build_lineage(parsed)
        manifest = prospective_manifest(parsed, 'synth_generated_v1')
        manifest_bytes = len(canonical(manifest))
        key = Ed25519PrivateKey.generate()
        authority = TestAuthority('synthetic-test-only:generated', key.public_key().public_bytes_raw())
        envelope = seal_partitions(parsed, ledger, 'synth_generated_v1', 'qualification-v1', authority, key)
        partitions = verify_partitions(envelope, authority, parsed, ledger, 'synth_generated_v1', 'qualification-v1')
        return {'status': 'GENERATED_SCALE_QUALIFIED', 'scope': 'SYNTHETIC_TEST_ONLY',
                'generator_version': 'generated_only_v1', 'spec': asdict(spec), 'profile': asdict(profile),
                'source_bytes': len(raw), 'source_sha256': digest(raw), 'rows': len(parsed.records),
                'features': spec.features, 'prospective_manifest_bytes': manifest_bytes,
                'partition_manifest_bytes': len(envelope.payload), 'class_counts': partitions['class_counts'],
                'wall_seconds': time.monotonic() - start,
                'peak_rss_kib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                'source_rights': 'UNVERIFIED', 'reserved_examples': '832_HOLD',
                'reserved_split_non_overlap': 'UNVERIFIED', 'prospective_dataset_admission': 'BLOCKED',
                'new_training_examples_admitted': 0}
