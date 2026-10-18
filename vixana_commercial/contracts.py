"""Versioned, immutable and strictly decoded commercial wire contracts."""
from __future__ import annotations
from dataclasses import asdict, dataclass, fields
import hashlib
import json
import re
from typing import Any

class Refused(ValueError):
    """A closed boundary; callers must not retry with weaker settings."""

HEX = re.compile(r'^[0-9a-f]{64}$')
IDENT = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$')
NAMESPACES = ('commercial-production/1', 'commercial-qualification/1')

def canonical(value: Any) -> bytes:
    if hasattr(value, '__dataclass_fields__'):
        value = asdict(value)
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False, ensure_ascii=True).encode()

def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()

def strict_json(raw: bytes, limit: int = 65536) -> Any:
    if len(raw) > limit:
        raise Refused('request too large')
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise Refused('duplicate JSON field')
            result[key] = value
        return result
    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=lambda _: (_ for _ in ()).throw(Refused('nonfinite JSON')))
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise Refused('invalid JSON') from exc

def exact(value: Any, names) -> dict:
    if type(value) is not dict or set(value) != set(names):
        raise Refused('missing or unknown fields')
    return value

def identifier(value: str) -> None:
    if type(value) is not str or not IDENT.fullmatch(value):
        raise Refused('invalid identifier')

def sha(value: str) -> None:
    if type(value) is not str or not HEX.fullmatch(value):
        raise Refused('invalid digest')

def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise Refused('integer outside bounds')

@dataclass(frozen=True)
class ResourcePolicyV1:
    memory_bytes: int = 6 * 1024**3
    cpu_micros: int = 400000
    threads: int = 4
    pids: int = 256
    scratch_bytes: int = 1024**3
    output_bytes: int = 1024**3
    file_bytes: int = 256 * 1024**2
    log_bytes: int = 32 * 1024**2
    nofile: int = 1024
    deadline_seconds: int = 3600
    def __post_init__(self):
        maxima = {'memory_bytes':6*1024**3,'cpu_micros':400000,'threads':4,'pids':256,
                  'scratch_bytes':1024**3,'output_bytes':1024**3,'file_bytes':256*1024**2,
                  'log_bytes':32*1024**2,'nofile':1024,'deadline_seconds':3600}
        for name, maximum in maxima.items():
            integer(getattr(self,name),1,maximum)
        if self.scratch_bytes > self.memory_bytes or self.file_bytes > self.output_bytes:
            raise Refused('inconsistent resource policy')
    @classmethod
    def parse(cls, value):
        return cls(**exact(value, (f.name for f in fields(cls))))

@dataclass(frozen=True)
class CommercialExecutionPlanV1:
    namespace: str
    deployment_id: str
    tenant_id: str
    run_id: str
    attempt_id: str
    operation: str
    input_handle: str
    input_digest: str
    recipe_id: str
    policy_digest: str
    source_digest: str
    image_digest: str
    profile_digest: str
    resources: ResourcePolicyV1
    schema: str = 'vixana.commercial.plan/1'
    def __post_init__(self):
        if self.schema != 'vixana.commercial.plan/1' or self.namespace not in NAMESPACES:
            raise Refused('unsupported plan schema/namespace')
        for name in ('deployment_id','tenant_id','run_id','attempt_id','input_handle','recipe_id'):
            identifier(getattr(self,name))
        for name in ('input_digest','policy_digest','source_digest','image_digest','profile_digest'):
            sha(getattr(self,name))
        if self.operation not in ('inert','fit','predict','import'):
            raise Refused('unsupported operation')
        if type(self.resources) is not ResourcePolicyV1:
            raise Refused('typed resources required')
    @classmethod
    def parse(cls, value):
        value = dict(exact(value, (f.name for f in fields(cls))))
        value['resources'] = ResourcePolicyV1.parse(value['resources'])
        return cls(**value)
    @property
    def digest(self):
        return digest(self)

@dataclass(frozen=True)
class ScopedExecutionGrantV1:
    namespace: str
    issuer: str
    audience: str
    plan_digest: str
    nonce: str
    issued_at: int
    expires_at: int
    operation: str
    signature: str
    schema: str = 'vixana.commercial.grant/1'
    def __post_init__(self):
        if self.schema != 'vixana.commercial.grant/1' or self.namespace not in NAMESPACES:
            raise Refused('unsupported grant')
        for name in ('issuer','audience','nonce'): identifier(getattr(self,name))
        sha(self.plan_digest)
        integer(self.issued_at,0,2**63-1)
        integer(self.expires_at,self.issued_at+1,self.issued_at+60)
        if self.operation not in ('inert','fit','predict','import') or type(self.signature) is not str:
            raise Refused('invalid grant')
    def unsigned(self):
        value = asdict(self); value.pop('signature'); return value
    @classmethod
    def parse(cls, value):
        return cls(**exact(value, (f.name for f in fields(cls))))

@dataclass(frozen=True)
class RuntimeObservationV1:
    attempt_id: str
    container_id: str
    plan_digest: str
    config_digest: str
    cgroup_path: str
    observed_at: int
    state: str
    controls_verified: bool
    descendants: int
    exit_code: int | None
    evidence_digest: str
    def __post_init__(self):
        identifier(self.attempt_id); sha(self.container_id); sha(self.plan_digest)
        sha(self.config_digest); sha(self.evidence_digest)
        integer(self.observed_at,0,2**63-1); integer(self.descendants,0,2**31-1)
        if type(self.controls_verified) is not bool or self.state not in ('gated','running','exited','unknown'):
            raise Refused('invalid observation')
        if type(self.cgroup_path) is not str or not self.cgroup_path.startswith('/') or '..' in self.cgroup_path.split('/'):
            raise Refused('invalid cgroup path')
        if self.exit_code is not None: integer(self.exit_code,0,255)
    @classmethod
    def parse(cls,value): return cls(**exact(value,(f.name for f in fields(cls))))

@dataclass(frozen=True)
class CommercialCompletionReceiptV1:
    namespace: str
    tenant_id: str
    run_id: str
    attempt_id: str
    plan_digest: str
    grant_digest: str
    observation_digest: str
    artifacts_digest: str
    completion_state: str
    scientific_evidence: bool = False
    evidence_scope: str = 'inert-security-only'
    schema: str = 'vixana.commercial.completion/1'
    def __post_init__(self):
        if self.namespace not in NAMESPACES or self.schema != 'vixana.commercial.completion/1': raise Refused('invalid receipt')
        for name in ('tenant_id','run_id','attempt_id'): identifier(getattr(self,name))
        for name in ('plan_digest','grant_digest','observation_digest','artifacts_digest'): sha(getattr(self,name))
        if self.completion_state not in ('COMPLETED','CANCELLED','FAILED','INCOMPLETE_FINALIZATION'): raise Refused('invalid completion')
        if self.scientific_evidence is not False or self.evidence_scope != 'inert-security-only': raise Refused('scientific execution unavailable')

@dataclass(frozen=True)
class AuthorityCompletionProofV1:
    namespace: str
    issuer: str
    audience: str
    plan_digest: str
    attempt_id: str
    grant_digest: str
    receipt_digest: str
    completion_state: str
    committed_at: int
    signature: str = ''
    schema: str = 'vixana.commercial.authority_proof/1'
    def __post_init__(self):
        if self.namespace not in NAMESPACES or self.schema != 'vixana.commercial.authority_proof/1': raise Refused('invalid authority proof')
        for name in ('issuer','audience','attempt_id'): identifier(getattr(self,name))
        for name in ('plan_digest','grant_digest','receipt_digest'): sha(getattr(self,name))
        integer(self.committed_at,0,2**63-1)
        if self.completion_state not in ('COMPLETED','CANCELLED','FAILED','INCOMPLETE_FINALIZATION'): raise Refused('invalid completion state in proof')
        if type(self.signature) is not str: raise Refused('invalid signature')
    def unsigned(self):
        v=asdict(self); v.pop('signature'); return v
    @classmethod
    def parse(cls,value): return cls(**exact(value,(f.name for f in fields(cls))))
