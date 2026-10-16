"""Bounded values and explicitly test-only signature interfaces."""
from dataclasses import dataclass
import hashlib
import json
import re
import rfc8785
from .profile import current_profile
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

CANONICAL_VERSION = 'vixana-canonical-tabular/1'
MAX_SOURCE_BYTES = 65536
MAX_ENVELOPE_BYTES = 2 * 1024 * 1024
MAX_ROWS = 2048


class GovernanceError(ValueError):
    def __init__(self, code, detail=''):
        self.code = code
        super().__init__(f'{code}: {detail}')


def require(condition, code, detail=''):
    if not condition:
        raise GovernanceError(code, detail)


def canonical(value):
    # Bound traversal before serialization (including cyclic caller objects).
    budget = current_profile()
    pending = [(value, 0)]
    nodes = 0
    text_bytes = 0
    while pending:
        item, depth = pending.pop()
        require(depth <= 32, 'CANONICAL_DEPTH_LIMIT')
        nodes += 1
        require(nodes <= budget.traversal_nodes, 'CANONICAL_STRUCTURE_LIMIT')
        if isinstance(item, str):
            require(len(item) <= budget.source_bytes, 'CANONICAL_STRING_LIMIT')
            try:
                text_bytes += len(item.encode('utf-8'))
            except UnicodeError as exc:
                raise GovernanceError('INVALID_CANONICAL_VALUE') from exc
            require(text_bytes <= current_profile().manifest_bytes, 'ENVELOPE_SIZE_LIMIT')
        elif isinstance(item, dict):
            require(len(item) <= budget.traversal_nodes, 'CANONICAL_STRUCTURE_LIMIT')
            pending.extend((v, depth + 1) for v in item.keys())
            pending.extend((v, depth + 1) for v in item.values())
        elif isinstance(item, (list, tuple)):
            require(len(item) <= budget.traversal_nodes, 'CANONICAL_STRUCTURE_LIMIT')
            pending.extend((v, depth + 1) for v in item)
        require(len(pending) <= budget.traversal_nodes, 'CANONICAL_STRUCTURE_LIMIT')
    try:
        raw = rfc8785.dumps(value)
        require(len(raw) <= current_profile().manifest_bytes, 'ENVELOPE_SIZE_LIMIT')
        return raw
    except (ValueError, TypeError, OverflowError, RecursionError) as exc:
        if isinstance(exc, GovernanceError):
            raise
        raise GovernanceError('INVALID_CANONICAL_VALUE', str(exc)) from exc


def digest(value: bytes):
    return hashlib.sha256(value).hexdigest()


def decode(raw: bytes):
    require(type(raw) is bytes and len(raw) <= current_profile().manifest_bytes, 'ENVELOPE_SIZE_LIMIT')
    def pairs(items):
        obj = {}
        for key, value in items:
            require(key not in obj, 'DUPLICATE_JSON_KEY')
            obj[key] = value
        return obj
    try:
        result = json.loads(raw, object_pairs_hook=pairs,
                            parse_constant=lambda _: (_ for _ in ()).throw(GovernanceError('NON_FINITE_JSON')))
    except (ValueError, UnicodeError, RecursionError) as exc:
        if isinstance(exc, GovernanceError):
            raise
        raise GovernanceError('MALFORMED_JSON', str(exc)) from exc
    require(canonical(result) == raw, 'NON_CANONICAL_ENCODING')
    return result


def identifier(value):
    require(type(value) is str and re.fullmatch(r'[A-Za-z0-9_-]{1,80}', value), 'INVALID_IDENTIFIER')
    return value


@dataclass(frozen=True)
class TestAuthority:
    """Harness-configured pin. Never a production Science trust root."""
    __test__ = False
    authority_id: str
    public_key: bytes

    def __post_init__(self):
        require(type(self.authority_id) is str and len(self.authority_id) <= 128 and self.authority_id.startswith('synthetic-test-only:'), 'TEST_AUTHORITY_REQUIRED')
        require(type(self.public_key) is bytes and len(self.public_key) == 32, 'INVALID_TEST_KEY')


@dataclass(frozen=True)
class TestEnvelope:
    __test__ = False
    domain: str
    authority_id: str
    payload: bytes
    signature: bytes


def signing_bytes(domain, authority_id, payload):
    return canonical({'scope': 'SYNTHETIC_TEST_ONLY', 'domain': domain,
                      'authority_id': authority_id, 'payload_sha256': digest(payload)})


def seal_test(payload, domain, authority: TestAuthority, private_key):
    """Explicit test-only sealing; private keys must be supplied by the test harness."""
    require(type(authority) is TestAuthority, 'TEST_AUTHORITY_REQUIRED')
    require(private_key.public_key().public_bytes_raw() == authority.public_key, 'AUTHORITY_SUBSTITUTION')
    raw = canonical(payload)
    require(len(raw) <= current_profile().manifest_bytes, 'ENVELOPE_SIZE_LIMIT')
    return TestEnvelope(domain, authority.authority_id, raw,
                        private_key.sign(signing_bytes(domain, authority.authority_id, raw)))


def verify_test(envelope: TestEnvelope, domain, authority: TestAuthority):
    require(type(envelope) is TestEnvelope and type(authority) is TestAuthority, 'TYPED_TEST_ENVELOPE_REQUIRED')
    require(envelope.domain == domain and envelope.authority_id == authority.authority_id, 'AUTHORITY_SUBSTITUTION')
    require(type(envelope.payload) is bytes and len(envelope.payload) <= current_profile().manifest_bytes, 'ENVELOPE_SIZE_LIMIT')
    try:
        Ed25519PublicKey.from_public_bytes(authority.public_key).verify(
            envelope.signature, signing_bytes(domain, authority.authority_id, envelope.payload))
    except Exception as exc:
        raise GovernanceError('TEST_SIGNATURE_INVALID') from exc
    return decode(envelope.payload)


def real_admission(*args, **kwargs):
    raise GovernanceError('REAL_DATASET_ADMISSION_NOT_AUTHORIZED')
