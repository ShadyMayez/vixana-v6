"""Separately authorized synthetic content review, never real admission."""
from dataclasses import asdict
import hashlib
import json
import os
import time
from backend.automl.v6.stage2_governance.common import (
    TestAuthority, TestEnvelope, require, canonical, digest, verify_test, seal_test, GovernanceError)
from backend.automl.v6.stage2_governance.profile import QualificationProfile, qualification_profile
from backend.automl.v6.stage2_governance.parser import parse_synthetic
from backend.automl.v6.stage2_governance.lineage import build_lineage
from backend.automl.v6.stage2_governance.frozen import load_verifier, SOURCE
from backend.automl.v6.stage2_governance.native import kernel_evidence, host_preflight
from . import linux
from .staging import GeneratedStage, verified_snapshot

MAX_METADATA = 16384
_runtime = None
DATASET = 'uci:545'
SCOPE = 'SYNTHETIC_FILES_ONLY'


def _metadata(envelope, domain, authority):
    require(type(envelope) is TestEnvelope and type(envelope.payload) is bytes and len(envelope.payload) <= MAX_METADATA,
            'REVIEW_MANIFEST_SIZE_LIMIT')
    require(type(authority) is TestAuthority, 'SYNTHETIC_AUTHORITY_REQUIRED')
    return verify_test(envelope, domain, authority)


def acquisition_payload(stage):
    require(type(stage) is GeneratedStage, 'GENERATED_STAGE_REQUIRED')
    return {'scope': SCOPE, 'dataset_id': DATASET, 'source_kind': 'GENERATED_NOT_PUBLISHER',
            'acquired_at': stage.acquired_at, 'stage_identity': stage.root_identity, 'schema_sha256': digest(canonical(stage.schema)),
            'generator': asdict(stage.spec), 'files': stage.files}


def make_test_evidence(stage, authority, private_key):
    """Harness helper: no genuine authority claims or source metadata promotion."""
    acquired = seal_test(acquisition_payload(stage), 'synthetic-acquisition', authority, private_key)
    now = int(time.time())
    auth = seal_test({'scope': SCOPE, 'dataset_id': DATASET,
                      'acquisition_sha256': digest(acquired.payload), 'issued_at': now,
                      'expires_at': now + 300, 'action': 'CONTENT_REVIEW_ONLY'},
                     'synthetic-review-authorization', authority, private_key)
    return acquired, auth


def verify_evidence(stage, acquired, authorization, authority):
    require(type(stage) is GeneratedStage, 'GENERATED_STAGE_REQUIRED')
    record = _metadata(acquired, 'synthetic-acquisition', authority)
    auth = _metadata(authorization, 'synthetic-review-authorization', authority)
    require(type(auth) is dict and set(auth) == {'scope','dataset_id','acquisition_sha256','issued_at','expires_at','action'},
            'MALFORMED_REVIEW_AUTHORIZATION')
    require(auth['scope'] == SCOPE and auth['action'] == 'CONTENT_REVIEW_ONLY', 'REVIEW_SCOPE_NOT_AUTHORIZED')
    require(auth['dataset_id'] == DATASET, 'REVIEW_DATASET_MISMATCH')
    require(type(auth['issued_at']) is int and type(auth['expires_at']) is int and
            auth['issued_at'] <= time.time() < auth['expires_at'] <= auth['issued_at'] + 3600,
            'EXPIRED_OR_INVALID_REVIEW_AUTHORIZATION')
    require(auth['acquisition_sha256'] == digest(acquired.payload), 'ACQUISITION_AUTHORIZATION_MISMATCH')
    require(type(record) is dict and record == acquisition_payload(stage), 'ACQUISITION_BINDING_MISMATCH')
    return record


def arm_runtime(stage, unit, parent_net):
    """Called once in the dedicated single-threaded native parser child."""
    global _runtime
    _runtime = None
    require(type(stage) is GeneratedStage, 'GENERATED_STAGE_REQUIRED')
    stage.validate_root()
    evidence = {'kernel': kernel_evidence(unit, parent_net), 'host': host_preflight()}
    load_verifier()  # Verify and compile before restricting the filesystem.
    runtime_fd = os.open(SOURCE, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC)
    # No inherited data-readable FDs beyond stdio pipes, staging and exact source.
    allowed = {0,1,2,stage.root_fd,stage.parent_fd,stage._container_fd,runtime_fd}
    for name in os.listdir('/proc/self/fd'):
        fd = int(name)
        if fd not in allowed:
            try:
                os.close(fd)
            except OSError:
                pass  # /proc listing's own transient FD may already be closed.
    try:
        evidence['filesystem'] = linux.restrict_filesystem(stage.root_fd, runtime_fd)
    finally:
        os.close(runtime_fd)
    _runtime = (os.getpid(), tuple(stage.root_identity), evidence)
    return evidence


def review_synthetic(stage, acquired, authorization, authority):
    record = verify_evidence(stage, acquired, authorization, authority)
    require(_runtime is not None and _runtime[0] == os.getpid() and
            _runtime[1] == tuple(stage.root_identity) and linux.isolation_active(), 'REVIEW_KERNEL_BOUNDARY_REQUIRED')
    snapshots = []
    try:
        # Every source and notice passes custody before any parser sees a byte.
        for item in record['files']:
            snapshots.append((item, verified_snapshot(stage, item)))
        content = {}
        for item, fd in snapshots:
            raw = os.read(fd, item['size'] + 1)
            require(len(raw) == item['size'] and hashlib.sha256(raw).hexdigest() == item['sha256'], 'SNAPSHOT_READ_MISMATCH')
            content[item['name']] = raw
        verify_evidence(stage, acquired, authorization, authority)
        with qualification_profile(QualificationProfile()):
            parsed = parse_synthetic(content[stage.source_name], stage.schema, stage.spec.format)
            ledger = build_lineage(parsed)
        verify_evidence(stage, acquired, authorization, authority)
        span_counts = {}
        for span in parsed.spans:
            span_counts[span.kind] = span_counts.get(span.kind, 0) + span.end - span.start
        return {'status': 'SYNTHETIC_CONTROLLED_REVIEW_QUALIFIED', 'scope': SCOPE,
                'dataset_id': DATASET, 'source_kind': 'GENERATED_NOT_PUBLISHER',
                'source_sha256': parsed.source_digest, 'schema_sha256': digest(parsed.schema_json),
                'physical_rows': len(parsed.records), 'span_byte_counts': span_counts,
                'span_count': len(parsed.spans), 'schema_declarations': json.loads(parsed.schema_json),
                'lineage_chain': ledger.chain_head, 'snapshot_sealed': True,
                'ancillary_notice': {'sha256': digest(content['notice.txt']), 'bytes': len(content['notice.txt']),
                                     'review': 'SYNTHETIC_NOTICE_EVIDENCE_ONLY'},
                'privacy': 'SYNTHETIC_SCHEMA_EVIDENCE_ONLY', 'source_rights': 'UNVERIFIED',
                'physical_row_hr1': 'NOT_ACCEPTED', 'reserved_examples': '832_HOLD',
                'reserved_split_non_overlap': 'UNVERIFIED', 'prospective_dataset_admission': 'BLOCKED',
                'new_training_examples_admitted': 0, 'stage3': 'NOT_AUTHORIZED', 'fine_tuning': 'NOT_AUTHORIZED'}
    finally:
        for _, fd in snapshots:
            os.close(fd)


def real_content_review(*args, **kwargs):
    raise GovernanceError('REAL_CONTENT_REVIEW_NOT_AUTHORIZED')


def promote_test_authority(*args, **kwargs):
    raise GovernanceError('SYNTHETIC_AUTHORITY_PROMOTION_PROHIBITED')
