"""Local development Ed25519 signer for validated governance payloads."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from .canonical import canonicalize


KEY_PATH_ENV = "VIXANA_GOVERNANCE_SIGNING_KEY_PATH"
TRUSTED_KEYS_PATH_ENV = "VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH"
DOMAIN_PREFIX = b"vixana_governance_wp1:"


class SigningConfigurationError(RuntimeError):
    """Signer configuration is absent or unsafe; no key details are exposed."""

    def __init__(self, reason_code: str, message: str) -> None:
        super().__init__(message)
        self.reason_code = reason_code


CAPABILITY_DOMAIN_PREFIX = b"vixana_governance_capability:"
DEFAULT_CAPABILITY_TTL_MS = 15 * 60 * 1000


@dataclass(frozen=True, slots=True)
class SigningCapability:
    """An ATTRIBUTABLE, expiring capability required to invoke the signer.

    ⛔ EVERY FIELD IS REQUIRED, AND THE ATTESTATION IS VERIFIED BEFORE SIGNING. The
    previous version was a dataclass with NO fields, so `SigningCapability()`
    constructed one and `sign_payload`'s isinstance() gate was a type assertion any
    caller satisfied by naming the class. Holding it proved the caller could type.

    Holding this one proves the claims below were attested by the PROVISIONED key:

        principal      who is signing
        issuer         what issued the capability
        expires_at_ms  when it stops being one
        issuer_key_id  which trusted key attested it
        attestation    Ed25519 over the canonical claims, verified against the
                       trusted registry — not against key material carried here

    ⛔ THIS MAKES THE MINT ATTRIBUTABLE. IT DOES NOT MAKE IT UNREACHABLE. Any caller
    inside this interpreter that can read the provisioned key can issue itself a
    capability naming any principal it likes. That is M-5/M-6/M-7 and it is UNCHANGED
    — same interpreter, same uid, readable key. See docs/v8/V8B-CEILING.md.
    """

    principal: str
    issuer: str
    expires_at_ms: int
    issuer_key_id: str
    attestation: bytes


class CapabilityError(SigningConfigurationError):
    """A capability was absent, malformed, expired, or not attested."""


def _capability_claims(principal: str, issuer: str, expires_at_ms: int,
                       issuer_key_id: str) -> bytes:
    """The exact bytes the attestation covers. Domain-separated from payload signing."""
    return CAPABILITY_DOMAIN_PREFIX + json.JSONEncoder(sort_keys=True).encode({
        "principal": principal,
        "issuer": issuer,
        "expires_at_ms": expires_at_ms,
        "issuer_key_id": issuer_key_id,
    }).encode("utf-8")


def _now_ms() -> int:
    return time.time_ns() // 1_000_000


def issue_signing_capability(*, principal: str, issuer: str,
                             ttl_ms: int = DEFAULT_CAPABILITY_TTL_MS) -> SigningCapability:
    """Attest a capability with the PROVISIONED key.

    ⛔ REQUIRES PROVISIONED MATERIAL. It loads and verifies; it never creates a key and
    never registers one. If the host has not been provisioned by its owner this raises
    rather than bootstrapping itself into authority.
    """
    if not isinstance(principal, str) or not principal.strip():
        raise CapabilityError("CAPABILITY_PRINCIPAL_REQUIRED",
                              "a signing capability must name its principal")
    if not isinstance(issuer, str) or not issuer.strip():
        raise CapabilityError("CAPABILITY_ISSUER_REQUIRED",
                              "a signing capability must name its issuer")
    if not isinstance(ttl_ms, int) or not (0 < ttl_ms <= DEFAULT_CAPABILITY_TTL_MS):
        raise CapabilityError("CAPABILITY_TTL_INVALID",
                              f"ttl_ms must be in (0, {DEFAULT_CAPABILITY_TTL_MS}]")
    key_id = trusted_key_id()
    expires_at_ms = _now_ms() + ttl_ms
    attestation = _private_key().sign(
        _capability_claims(principal, issuer, expires_at_ms, key_id))
    return SigningCapability(principal=principal, issuer=issuer,
                             expires_at_ms=expires_at_ms, issuer_key_id=key_id,
                             attestation=attestation)


def verify_capability(capability: Any) -> SigningCapability:
    """Verify shape, expiry and attestation. Raises; never returns a bool to ignore."""
    if not isinstance(capability, SigningCapability):
        raise CapabilityError(
            "SIGNING_CAPABILITY_REQUIRED",
            "An attested signing capability is required for governance signing")
    for field_name in ("principal", "issuer", "issuer_key_id"):
        value = getattr(capability, field_name)
        if not isinstance(value, str) or not value.strip():
            raise CapabilityError("CAPABILITY_CLAIM_MALFORMED",
                                  f"capability.{field_name} must be a non-empty string")
    if not isinstance(capability.expires_at_ms, int):
        raise CapabilityError("CAPABILITY_CLAIM_MALFORMED",
                              "capability.expires_at_ms must be milliseconds since epoch")
    if capability.expires_at_ms <= _now_ms():
        raise CapabilityError("CAPABILITY_EXPIRED",
                              "the signing capability has expired")
    # ⛔ THE ATTESTING KEY MUST BE IN THE TRUSTED REGISTRY — never a key the capability
    # carries. A capability that vouches for itself is the self-populating registry
    # defect wearing a different shape.
    registry = _load_trusted_key_registry()
    raw_public_key = registry.get(capability.issuer_key_id)
    if raw_public_key is None:
        raise CapabilityError("CAPABILITY_ISSUER_UNTRUSTED",
                              "the capability's issuer key is not in the trusted registry")
    try:
        Ed25519PublicKey.from_public_bytes(raw_public_key).verify(
            capability.attestation,
            _capability_claims(capability.principal, capability.issuer,
                               capability.expires_at_ms, capability.issuer_key_id))
    except (InvalidSignature, ValueError, TypeError) as exc:
        raise CapabilityError("CAPABILITY_ATTESTATION_INVALID",
                              "the signing capability is not attested by its issuer") from exc
    return capability


@dataclass(frozen=True)
class SignedPayload:
    """Portable evidence emitted by the runtime signing boundary."""

    schema_name: str
    canonical_bytes: bytes
    signature: bytes
    evaluator_key_id: str


@dataclass(frozen=True)
class VerificationResult:
    """The verification outcome with a stable, non-secret reason code."""

    verified: bool
    reason_code: str

    def __bool__(self) -> bool:
        return self.verified


def _key_path_from_environment() -> Path:
    key_path = os.environ.get(KEY_PATH_ENV)
    if not key_path:
        raise SigningConfigurationError(
            "SIGNING_KEY_ENV_UNSET",
            f"{KEY_PATH_ENV} must be set for local governance signing",
        )
    return Path(key_path)


def _trusted_keys_path_from_environment() -> Path:
    registry_path = os.environ.get(TRUSTED_KEYS_PATH_ENV)
    if not registry_path:
        raise SigningConfigurationError(
            "TRUSTED_KEYS_ENV_UNSET",
            f"{TRUSTED_KEYS_PATH_ENV} must be set for governance verification",
        )
    return Path(registry_path)


def _generate_and_store_key(key_path: Path) -> Ed25519PrivateKey:
    private_key = Ed25519PrivateKey.generate()
    raw_private_key = private_key.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    try:
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return _load_private_key(key_path)
    try:
        os.write(fd, raw_private_key)
        os.fsync(fd)
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    return private_key


def _load_private_key(key_path: Path) -> Ed25519PrivateKey:
    try:
        key_mode = stat.S_IMODE(key_path.stat().st_mode)
        if key_mode & 0o077:
            raise SigningConfigurationError(
                "SIGNING_KEY_FILE_PERMISSIONS",
                f"{KEY_PATH_ENV} must reference an owner-only key file",
            )
        raw_private_key = key_path.read_bytes()
        return Ed25519PrivateKey.from_private_bytes(raw_private_key)
    except SigningConfigurationError:
        raise
    except (OSError, ValueError) as exc:
        raise SigningConfigurationError(
            "SIGNING_KEY_FILE_INVALID",
            f"{KEY_PATH_ENV} must reference a valid local development key file",
        ) from exc


def _private_key() -> Ed25519PrivateKey:
    """Load the PROVISIONED key. ⛔ NEVER GENERATES ONE.

    The previous version fell through to _generate_and_store_key when the file was
    absent, so the authority to sign was not HELD by anyone — it was issued to
    whichever caller asked first. Provisioning is now an explicit owner action.
    """
    key_path = _key_path_from_environment()
    if not key_path.exists():
        raise SigningConfigurationError(
            "SIGNING_KEY_NOT_PROVISIONED",
            f"{KEY_PATH_ENV} references no key file. Governance signing material must "
            f"be provisioned explicitly by the host owner "
            f"(backend.governance.signer.provision_signing_material, or "
            f"`python -m backend.governance.init_custody --provision`). A mint path "
            f"must never create it.",
        )
    return _load_private_key(key_path)


def derive_evaluator_key_id(raw_public_key: bytes) -> str:
    """Return the deterministic identifier for a raw Ed25519 public key."""
    return "key_" + hashlib.sha256(raw_public_key).hexdigest()


def _load_trusted_key_registry() -> dict[str, bytes]:
    """Load and validate the configured trusted public-key registry."""
    registry_path = _trusted_keys_path_from_environment()
    try:
        raw_registry = registry_path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise SigningConfigurationError(
            "TRUSTED_KEYS_FILE_MISSING",
            f"{TRUSTED_KEYS_PATH_ENV} must reference an existing trusted-key registry",
        ) from exc
    except OSError as exc:
        raise SigningConfigurationError(
            "TRUSTED_KEYS_FILE_UNREADABLE",
            f"{TRUSTED_KEYS_PATH_ENV} must reference a readable trusted-key registry",
        ) from exc

    try:
        registry = json.loads(raw_registry)
    except json.JSONDecodeError as exc:
        raise SigningConfigurationError(
            "TRUSTED_KEYS_FILE_UNPARSEABLE",
            f"{TRUSTED_KEYS_PATH_ENV} must reference a JSON trusted-key registry",
        ) from exc

    if not isinstance(registry, dict):
        raise SigningConfigurationError(
            "TRUSTED_KEYS_ENTRY_MALFORMED",
            f"{TRUSTED_KEYS_PATH_ENV} must reference a trusted-key registry object",
        )

    parsed: dict[str, bytes] = {}
    for key_id, raw_public_key_hex in registry.items():
        if not isinstance(key_id, str) or not isinstance(raw_public_key_hex, str):
            raise SigningConfigurationError(
                "TRUSTED_KEYS_ENTRY_MALFORMED",
                f"{TRUSTED_KEYS_PATH_ENV} contains a malformed trusted-key entry",
            )
        try:
            raw_public_key = bytes.fromhex(raw_public_key_hex)
            Ed25519PublicKey.from_public_bytes(raw_public_key)
        except ValueError as exc:
            raise SigningConfigurationError(
                "TRUSTED_KEYS_ENTRY_MALFORMED",
                f"{TRUSTED_KEYS_PATH_ENV} contains a malformed trusted-key entry",
            ) from exc
        if derive_evaluator_key_id(raw_public_key) != key_id:
            raise SigningConfigurationError(
                "TRUSTED_KEYS_ENTRY_MALFORMED",
                f"{TRUSTED_KEYS_PATH_ENV} contains a malformed trusted-key entry",
            )
        parsed[key_id] = raw_public_key
    return parsed


def _write_trusted_key_registry(registry: dict[str, bytes]) -> None:
    """Write a public-key-only registry atomically with owner-only permissions."""
    registry_path = _trusted_keys_path_from_environment()
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.JSONEncoder(sort_keys=True).encode(
        {key_id: raw_public_key.hex() for key_id, raw_public_key in sorted(registry.items())}
    ).encode("utf-8")
    temporary_path = registry_path.with_name(f".{registry_path.name}.{os.getpid()}.tmp")
    try:
        fd = os.open(temporary_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, serialized)
            os.fsync(fd)
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        os.replace(temporary_path, registry_path)
        os.chmod(registry_path, 0o600)
    except OSError as exc:
        try:
            temporary_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise SigningConfigurationError(
            "TRUSTED_KEYS_FILE_WRITE_FAILED",
            f"{TRUSTED_KEYS_PATH_ENV} must reference a writable trusted-key registry",
        ) from exc


def _raw_public_key(private_key: Ed25519PrivateKey) -> bytes:
    return private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )


def provision_signing_material() -> str:
    """⛔ OWNER/ADMIN ONLY. The ONLY function that creates a key or writes the registry.

    This is the trust root. Everything else in this module LOADS AND VERIFIES. Keeping
    creation in exactly one explicitly-invoked place is what makes "the mint cannot
    bootstrap its own authority" a checkable property rather than a convention.

    ⛔ IT DOES NOT MAKE THE ROOT UNREACHABLE. It runs as the same uid as everything
    else on this host. What changed is that authority is now PROVISIONED and
    ATTRIBUTABLE, not that it is isolated. See docs/v8/V8B-CEILING.md.
    """
    key_path = _key_path_from_environment()
    private_key = (_load_private_key(key_path) if key_path.exists()
                   else _generate_and_store_key(key_path))
    raw_public_key = _raw_public_key(private_key)
    key_id = derive_evaluator_key_id(raw_public_key)
    registry_path = _trusted_keys_path_from_environment()
    registry = _load_trusted_key_registry() if registry_path.exists() else {}
    registry[key_id] = raw_public_key
    _write_trusted_key_registry(registry)
    return key_id


def trusted_key_id() -> str:
    """The provisioned key's id. LOAD AND VERIFY ONLY — never registers.

    ⛔ THIS REPLACES register_local_development_key ON EVERY MINT PATH. The recon at
    df0c338 found seven production minters calling that function immediately BEFORE
    signing, so each one wrote its own public key into the trusted registry and then
    produced signatures the verifier accepted. A trust anchor that admits whoever asks
    is a list, not an anchor.
    """
    key_id = derive_evaluator_key_id(_raw_public_key(_private_key()))
    if key_id not in _load_trusted_key_registry():
        raise SigningConfigurationError(
            "SIGNING_KEY_NOT_TRUSTED",
            "the configured signing key is not in the trusted registry; provision this "
            "host explicitly rather than self-registering at signing time",
        )
    return key_id


def register_local_development_key() -> str:
    """⛔ REMOVED. Self-registration at mint time was the WP1 trust-anchor breach.

    Retained as a loud failure rather than deleted, so that any caller still on the old
    path — including the frozen WP1/WP2/WP3 attack scripts, whose key-bootstrap step is
    SUPERSEDED by this authorised change — fails with a reason instead of an
    AttributeError or, worse, silently keeps working.
    """
    raise SigningConfigurationError(
        "SELF_REGISTRATION_REMOVED",
        "register_local_development_key() minted trust at signing time and has been "
        "removed. Call provision_signing_material() once, as the host owner, and use "
        "trusted_key_id() on mint paths.",
    )


def sign_payload(
    payload: Any,
    schema_name: str,
    capability: SigningCapability | None = None,
) -> SignedPayload:
    """Schema-validate, canonicalize, and sign, under a VERIFIED attributable capability."""
    # ⛔ VERIFIED, NOT TYPE-CHECKED. The previous gate was isinstance() against a
    # fieldless class, which any caller satisfied by naming it. This checks expiry and
    # the issuer's attestation against the TRUSTED REGISTRY.
    verify_capability(capability)
    canonical_bytes = canonicalize(payload, schema_name)
    private_key = _private_key()
    signature = private_key.sign(DOMAIN_PREFIX + canonical_bytes)
    raw_public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return SignedPayload(
        schema_name,
        canonical_bytes,
        signature,
        derive_evaluator_key_id(raw_public_key),
    )


def verify_payload(payload: Any, signed_payload: SignedPayload) -> VerificationResult:
    """Verify using only the configured trusted-key registry, never payload key material."""
    try:
        canonical_bytes = canonicalize(payload, signed_payload.schema_name)
        if canonical_bytes != signed_payload.canonical_bytes:
            return VerificationResult(False, "PAYLOAD_MISMATCH")
        registry = _load_trusted_key_registry()
        raw_public_key = registry.get(signed_payload.evaluator_key_id)
        if raw_public_key is None:
            return VerificationResult(False, "UNKNOWN_KEY_ID")
        public_key = Ed25519PublicKey.from_public_bytes(raw_public_key)
        public_key.verify(signed_payload.signature, DOMAIN_PREFIX + canonical_bytes)
        return VerificationResult(True, "VERIFIED")
    except SigningConfigurationError as exc:
        return VerificationResult(False, exc.reason_code)
    except InvalidSignature:
        return VerificationResult(False, "SIGNATURE_INVALID")
    except ValueError:
        return VerificationResult(False, "SIGNATURE_INVALID")
