"""Contracts, types, and fixed constants for the Type B Ordering Extractor.

STEP_ID: VIXANA_V6_FOUNDATION_5_10B_TYPE_B_EXACT_CAPABILITY_BINDING_FIX1

TRUST BOUNDARY SPECIFICATION:
In-process Python capabilities and registration tokens provide logical isolation and contract enforcement
within the cooperative Python runtime. They defend against accidental misuse, scope leakage, and unauthorized
callers within a cooperative Python process. Strong adversarial isolation and defense against hostile code
or memory tampering require out-of-process operating system and container confinement (such as Bubblewrap
bwrap sandboxing, unshare namespaces, read-only bind mounts, and minimal /tmp tmpfs).
"""

from __future__ import annotations

STEP_ID = "VIXANA_V6_FOUNDATION_5_10B_TYPE_B_EXACT_CAPABILITY_BINDING_FIX1"

from dataclasses import dataclass, field
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import stat
import tempfile
import time
from typing import Any, Mapping, Sequence
import uuid

# Fixed historical subject identities
SELECTED_DATASET_ID = "46979"
SELECTED_FAMILY = "jm1"
SELECTED_TASK_TYPE = "BINARY"
SELECTED_PARENT_ID = "ex_024b408732af0d5a391e"
SELECTED_CORRECTION_ID = "ex_024b408732af0d5a391e_correction"
SELECTED_EXPERIMENT_DIGEST = "024b408732af0d5a391ef074b547a1867ff0ca45d23f7ee17a406111744eb6cd"

# Frozen source SHA-256 identities
FROZEN_CORPUS_RENDER_5_10B_SHA256 = "0bee8d823ead67b26709e438ccaa8da2dba526a07c1c62248e3afc060af7f604"
FROZEN_CORPUS_RENDER_5_10_SHA256 = "8f11d2c297631dca11d2084a2303a8a1af103bbdb55b1d5d9310ec1fcf3897b3"
FROZEN_MODELING_EVALUATION_EVIDENCE_SHA256 = "21209d53e4f5d54fdd2afe95f41069dfc91420971690de596e36cdaeb7c184c5"

# Execution modes
EXECUTION_MODE_SYNTHETIC = "synthetic"
EXECUTION_MODE_HISTORICAL = "historical"
EXECUTION_MODE_PROBE = "probe"
EXECUTION_MODE_ORDERING = "ordering"

# Scientific verdict statuses
VERDICT_PASS_SYNTHETIC = "PASS_SYNTHETIC"
VERDICT_MUTATION_INDEX_MISMATCH = "MUTATION_INDEX_MISMATCH"
VERDICT_SEMANTIC_ONLY_PROVENANCE_UNVERIFIED = "SEMANTIC_ONLY_PROVENANCE_UNVERIFIED"
VERDICT_BLOCKED = "BLOCKED"
VERDICT_FAIL = "FAIL"

# Fixed historical input paths and provisional ceilings
HISTORICAL_CORPUS_PATH = Path("/home/shady/Vixana-V6-automl/artifacts/llm_finetune/foundation_5_10b/corpus/train.records.jsonl")
HISTORICAL_MANIFEST_PATH = Path("/home/shady/Vixana-V6-automl/artifacts/llm_finetune/foundation_5_10b/corpus/sha256_manifest.json")
HISTORICAL_CORPUS_MAX_BYTES = 241_846_774
HISTORICAL_MANIFEST_MAX_BYTES = 1_048_576
HISTORICAL_AGGREGATE_MAX_BYTES = 242_895_350
HISTORICAL_DURABLE_CLAIM_FILE = Path("/home/shady/.vixana_type_b_historical_ordering_authorization.claimed")
HISTORICAL_OUTPUT_DIR = Path("/home/shady/Vixana-V6-automl/docs/architecture/v6/audits/foundation_5_10b_type_b_ordering_execution")

# Selective decoding allowlists
UNRELATED_TYPE_A_ALLOWED_FIELDS = frozenset((
    "example_id",
    "example_type",
    "split",
    "task_type",
    "dataset_family",
    "target",
))
UNRELATED_TYPE_A_TARGET_ALLOWED_KEYS = frozenset((
    "learner_id",
    "preprocessing_program_id",
))
UNRELATED_TYPE_B_ALLOWED_FIELDS = frozenset((
    "example_id",
    "example_type",
    "parent_example_id",
    "split",
    "task_type",
    "dataset_family",
))

# Mutation kinds (0 to 6) for make_correction
MUTATION_BRANCH_NAMES = {
    0: "UNREGISTERED_HYPERPARAMETER",
    1: "PARAMETER_BELOW_MIN",
    2: "PARAMETER_ABOVE_MAX",
    3: "STUB_LEARNER_NOT_AVAILABLE",
    4: "UNKNOWN_PREPROCESSING_PROGRAM",
    5: "PARSE_OR_SCHEMA_ERROR",
    6: "INVALID_PARAMETER_TYPE",
}

EXPECTED_REJECTION_CODES = {
    0: "UNKNOWN_HYPERPARAMETER",
    1: "PARAMETER_BELOW_MIN",
    2: "PARAMETER_ABOVE_MAX",
    3: "STUB_LEARNER_NOT_AVAILABLE",
    4: "UNKNOWN_PREPROCESSING_PROGRAM",
    5: "PARSE_OR_SCHEMA_ERROR",
    6: "INVALID_PARAMETER_TYPE",
}

# Protected fields that must never appear in raw or decoded form
FORBIDDEN_PROTECTED_KEYS = frozenset((
    "protected_outer_targets",
    "protected_targets",
    "protected_outcomes",
    "held_out_targets",
    "heldout_targets",
    "outer_test_targets",
    "outer_test_predictions",
))


PROHIBITED_HISTORICAL_SUBSTRINGS = frozenset((
    "artifacts/llm_finetune/foundation_5_10b",
    "/srv/vixana/corpus",
    "foundation_5_10b/corpus",
))


def is_historical_path_or_alias(path: Path | str) -> bool:
    """Lexical detection of historical corpus or manifest assets or aliases.

    CRITICAL INVARIANT: This function NEVER accesses filesystem metadata
    (no resolve, exists, stat, or lstat) on HISTORICAL_CORPUS_PATH
    or HISTORICAL_MANIFEST_PATH.
    """
    raw_str = str(path)
    norm_str = os.path.normpath(raw_str)

    # 1. Exact string matches against known historical paths
    if norm_str in (str(HISTORICAL_CORPUS_PATH), str(HISTORICAL_MANIFEST_PATH)):
        return True
    if raw_str in (str(HISTORICAL_CORPUS_PATH), str(HISTORICAL_MANIFEST_PATH)):
        return True

    # 2. Check prohibited substrings
    for sub in PROHIBITED_HISTORICAL_SUBSTRINGS:
        if sub in norm_str or sub in raw_str:
            return True

    # 3. If path is a symlink, read link target lexically WITHOUT following or querying historical target
    try:
        if os.path.islink(raw_str):
            target = os.readlink(raw_str)
            target_norm = os.path.normpath(target)
            if target_norm in (str(HISTORICAL_CORPUS_PATH), str(HISTORICAL_MANIFEST_PATH)):
                return True
            if target in (str(HISTORICAL_CORPUS_PATH), str(HISTORICAL_MANIFEST_PATH)):
                return True
            for sub in PROHIBITED_HISTORICAL_SUBSTRINGS:
                if sub in target_norm or sub in target:
                    return True
    except OSError:
        pass

    return False


class EvidenceError(ValueError):
    """Scoped source, schema, or integrity error."""


class LaunchError(RuntimeError):
    """Launcher or isolation environment error."""


@dataclass(frozen=True)
class SupervisorCapability:
    """Explicitly issued capability delegating fixture registration authority."""
    capability_id: str
    supervisor_id: str
    run_id: str
    root_dir: str
    auth_secret: str
    issued_at: float
    expires_at: float | None = None
    revoked: bool = False


# Retain SupervisorToken alias for compatibility if needed
SupervisorToken = SupervisorCapability


@dataclass(frozen=True)
class FixtureRegistration:
    """Explicit cryptographic and identity registration for an authorized synthetic fixture."""
    path: str
    st_dev: int
    st_ino: int
    st_size: int
    st_mtime_ns: int
    st_uid: int
    st_mode: int
    sha256: str
    supervisor_id: str
    run_id: str
    registration_token: str
    registered_at: float


_ACTIVE_SUPERVISORS: dict[str, TrustedFixtureSupervisor] = {}
_SYNTHETIC_FIXTURE_REGISTRY: dict[str, FixtureRegistration] = {}


class TrustedFixtureSupervisor:
    """Authoritative test supervisor responsible for managing trusted fixture directories and authenticating registrations.

    TRUST BOUNDARY:
    Supervisor capabilities manage cooperative in-process registration authority.
    Strong adversarial protection relies on OS/container filesystem sandboxing.
    """

    def __init__(
        self,
        base_dir: Path | str | None = None,
        run_id: str = "synthetic_run",
        ttl_seconds: float = 3600.0,
    ):
        self.supervisor_id = "sup-" + uuid.uuid4().hex[:12]
        self.run_id = run_id
        self.ttl_seconds = ttl_seconds
        self.created_at = time.time()
        self._is_active = True
        self._active_capabilities: dict[str, SupervisorCapability] = {}
        self._revoked_capabilities: set[str] = set()

        parent = Path(base_dir) if base_dir else Path(tempfile.gettempdir())
        parent.mkdir(parents=True, exist_ok=True)
        prefix = f"vixana-fixture-{uuid.uuid4().hex[:8]}-"
        raw_d = tempfile.mkdtemp(prefix=prefix, dir=str(parent))
        os.chmod(raw_d, 0o700)

        self.fixture_dir = Path(raw_d)
        self.root_dir = str(self.fixture_dir)
        _ACTIVE_SUPERVISORS[self.supervisor_id] = self

    def issue_capability(self, ttl_seconds: float | None = None) -> SupervisorCapability:
        """Explicitly issue a validated supervisor capability for fixture registration.

        Generates a unique, isolated cryptographic secret per issued capability.
        """
        if not self._is_active:
            raise LaunchError("SUPERVISOR_INACTIVE: supervisor is closed")
        now = time.time()
        ttl = ttl_seconds if ttl_seconds is not None else self.ttl_seconds
        cap_id = "cap-" + secrets.token_hex(16)
        cap_secret = secrets.token_hex(32)
        cap = SupervisorCapability(
            capability_id=cap_id,
            supervisor_id=self.supervisor_id,
            run_id=self.run_id,
            root_dir=self.root_dir,
            auth_secret=cap_secret,
            issued_at=now,
            expires_at=now + ttl if ttl is not None else None,
            revoked=False,
        )
        self._active_capabilities[cap_id] = cap
        return cap

    def revoke_capability(self, cap_id: str) -> None:
        """Revoke a previously issued capability."""
        self._active_capabilities.pop(cap_id, None)
        self._revoked_capabilities.add(cap_id)

    def register(self, path: Path | str, expected_sha256: str | None = None) -> FixtureRegistration:
        cap = self.issue_capability()
        return register_synthetic_fixture(cap, path, expected_sha256=expected_sha256)

    def close(self) -> None:
        self._is_active = False
        self._active_capabilities.clear()
        _ACTIVE_SUPERVISORS.pop(self.supervisor_id, None)


def create_trusted_fixture_supervisor(
    base_dir: Path | str | None = None,
    run_id: str = "synthetic_run",
    ttl_seconds: float = 3600.0,
) -> TrustedFixtureSupervisor:
    """Create a new trusted fixture supervisor with private directory and authenticated capability."""
    return TrustedFixtureSupervisor(base_dir=base_dir, run_id=run_id, ttl_seconds=ttl_seconds)


def create_trusted_fixture_dir(
    base_dir: Path | str | None = None,
    run_id: str = "synthetic_run",
) -> Path:
    """Create an unpredictable per-run fixture directory with restrictive 0700 permissions and user ownership."""
    supervisor = TrustedFixtureSupervisor(base_dir=base_dir, run_id=run_id)
    return supervisor.fixture_dir


def register_synthetic_fixture(
    authority: Any,
    path: Path | str | None = None,
    expected_sha256: str | None = None,
) -> FixtureRegistration:
    """Explicitly register a legitimate synthetic fixture file generated in a private supervisor directory.

    Registration Authority Requirements:
    - Ordinary Path objects are strictly rejected as registration authority.
    - Requires an explicitly issued, validated supervisor capability or active supervisor.
    - Exactly matches capability against the active issued-capability registry.
    - Rejects unissued, unknown, revoked, expired, modified, or mismatched capability records.
    - Authoritatively binds root directory, run ID, supervisor identity, and expiration to the stored record.
    - Enforces per-capability secret isolation.
    - Verifies SHA-256 directly from opened descriptor bytes.
    - Rejects any caller-supplied expected_sha256 that differs from computed digest.
    """
    if path is None:
        raise LaunchError("UNAUTHORIZED_FIXTURE_REGISTRATION_AUTHORITY: trusted supervisor authority required")

    if isinstance(authority, Path):
        raise LaunchError("UNAUTHORIZED_FIXTURE_REGISTRATION_AUTHORITY: plain Path objects cannot serve as registration authority; explicit supervisor capability required")

    if isinstance(authority, TrustedFixtureSupervisor):
        cap = authority.issue_capability()
    elif isinstance(authority, SupervisorCapability):
        cap = authority
    else:
        raise LaunchError("UNAUTHORIZED_FIXTURE_REGISTRATION_AUTHORITY: invalid authority type; explicit supervisor capability required")

    # Validate supervisor is active
    supervisor = _ACTIVE_SUPERVISORS.get(cap.supervisor_id)
    if supervisor is None or not supervisor._is_active:
        raise LaunchError(f"SUPERVISOR_INACTIVE_OR_REVOKED: supervisor {cap.supervisor_id} is inactive or revoked")

    # Reject revoked capabilities
    if cap.revoked or cap.capability_id in supervisor._revoked_capabilities:
        raise LaunchError(f"SUPERVISOR_CAPABILITY_REVOKED: capability {cap.capability_id} has been revoked")

    # 1. Exact match against the active issued-capability registry
    stored_cap = supervisor._active_capabilities.get(cap.capability_id)
    if stored_cap is None:
        raise LaunchError(f"UNISSUED_OR_UNKNOWN_CAPABILITY: capability {cap.capability_id} not found in active issued-capability registry")

    if stored_cap.revoked:
        raise LaunchError(f"SUPERVISOR_CAPABILITY_REVOKED: capability {cap.capability_id} has been revoked")

    # 2. Per-capability secret isolation check
    if not hmac.compare_digest(stored_cap.auth_secret, cap.auth_secret):
        raise LaunchError("SUPERVISOR_FORGED_SECRET: capability authentication failed")

    # 3. Expiration checks
    now = time.time()
    if stored_cap.expires_at is not None and now > stored_cap.expires_at:
        raise LaunchError(f"SUPERVISOR_CAPABILITY_EXPIRED: capability {cap.capability_id} expired at {stored_cap.expires_at}")
    if cap.expires_at is not None and now > cap.expires_at:
        raise LaunchError(f"SUPERVISOR_CAPABILITY_EXPIRED: capability {cap.capability_id} expired at {cap.expires_at}")

    # 4. Tampering & mismatch check: caller-supplied fields must exactly match authoritative stored record
    if (
        cap.root_dir != stored_cap.root_dir
        or cap.run_id != stored_cap.run_id
        or cap.supervisor_id != stored_cap.supervisor_id
        or cap.issued_at != stored_cap.issued_at
        or cap.expires_at != stored_cap.expires_at
    ):
        raise LaunchError(
            "CAPABILITY_RECORD_TAMPERED: caller-provided capability fields do not match authoritative stored capability record"
        )

    raw_str = str(path)
    norm_str = os.path.normpath(raw_str)
    if raw_str != norm_str:
        raise LaunchError(f"PATH_NOT_NORMALIZED: {raw_str}")
    p = Path(norm_str)
    if not p.is_absolute():
        raise LaunchError(f"ABSOLUTE_PATH_REQUIRED: {raw_str}")
    if is_historical_path_or_alias(p):
        raise LaunchError(f"HISTORICAL_PATH_IN_SYNTHETIC_MODE_REJECTED: {raw_str}")

    # 5. Authoritatively bind root directory confinement to stored_cap
    if not norm_str.startswith(stored_cap.root_dir + "/"):
        raise LaunchError(f"FIXTURE_OUTSIDE_SUPERVISOR_DIRECTORY: {raw_str} is outside supervisor directory {stored_cap.root_dir}")

    temp_dir = tempfile.gettempdir()
    allowed_roots = ("/tmp/", "/var/tmp/", temp_dir.rstrip("/") + "/")
    if not any(norm_str.startswith(root) for root in allowed_roots):
        raise LaunchError(f"SYNTHETIC_FIXTURE_LOCATION_NOT_APPROVED: {raw_str}")

    parent = p.parent
    if str(parent) in ("/tmp", "/var/tmp"):
        raise LaunchError(f"SHARED_TEMPORARY_DIRECTORY_REJECTED: {raw_str} cannot reside directly in shared temporary root")

    parent_st = os.lstat(parent)
    if parent_st.st_uid != os.getuid():
        raise LaunchError(f"UNTRUSTED_FIXTURE_DIRECTORY_OWNER: {parent}")
    if parent_st.st_mode & 0o077 != 0:
        raise LaunchError(f"INSECURE_FIXTURE_DIRECTORY_PERMISSIONS: {parent} mode must be 0700")

    try:
        fd = os.open(norm_str, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError as e:
        raise LaunchError(f"FIXTURE_OPEN_FAILED: {norm_str}") from e

    try:
        item = os.fstat(fd)
        if not stat.S_ISREG(item.st_mode):
            raise LaunchError(f"NONREGULAR_OR_SYMLINK_FIXTURE: {p}")
        if item.st_nlink != 1:
            raise LaunchError(f"HARDLINKED_INPUT_REJECTED: {p} has st_nlink={item.st_nlink}")
        if item.st_uid != os.getuid():
            raise LaunchError(f"UNTRUSTED_FIXTURE_OWNER: {p}")
        if item.st_mode & 0o002:
            raise LaunchError(f"WORLD_WRITABLE_FIXTURE_REJECTED: {p}")
        if item.st_mode & 0o020:
            raise LaunchError(f"GROUP_WRITABLE_FIXTURE_REJECTED: {p}")

        hasher = hashlib.sha256()
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            hasher.update(chunk)
        computed_sha256 = hasher.hexdigest()

        if expected_sha256 is not None:
            if expected_sha256.lower() != computed_sha256.lower():
                raise LaunchError(
                    f"FIXTURE_SUPPLIED_SHA256_MISMATCH: expected {expected_sha256} but computed {computed_sha256}"
                )

        item2 = os.fstat(fd)
        if item.st_mtime_ns != item2.st_mtime_ns or item.st_size != item2.st_size:
            raise LaunchError(f"FIXTURE_MODIFIED_DURING_REGISTRATION: {p}")
    finally:
        os.close(fd)

    reg = FixtureRegistration(
        path=norm_str,
        st_dev=item.st_dev,
        st_ino=item.st_ino,
        st_size=item.st_size,
        st_mtime_ns=item.st_mtime_ns,
        st_uid=item.st_uid,
        st_mode=item.st_mode,
        sha256=computed_sha256,
        supervisor_id=stored_cap.supervisor_id,
        run_id=stored_cap.run_id,
        registration_token=secrets.token_hex(16),
        registered_at=time.time(),
    )
    _SYNTHETIC_FIXTURE_REGISTRY[norm_str] = reg
    return reg


def unregister_synthetic_fixture(path: Path | str) -> None:
    norm_str = os.path.normpath(str(path))
    _SYNTHETIC_FIXTURE_REGISTRY.pop(norm_str, None)


def get_registered_fixture(path: Path | str) -> FixtureRegistration | None:
    norm_str = os.path.normpath(str(path))
    return _SYNTHETIC_FIXTURE_REGISTRY.get(norm_str)


def clear_synthetic_fixture_registry() -> None:
    _SYNTHETIC_FIXTURE_REGISTRY.clear()
    _ACTIVE_SUPERVISORS.clear()


def verify_synthetic_fixture_provenance(path: Path | str) -> FixtureRegistration:
    """Enforce strict provenance and explicit registration on synthetic fixture paths.

    Rules:
    - Path must be absolute and normalized (no '..', '.', duplicate slashes).
    - Path must reside within explicitly approved synthetic fixture roots (/tmp, /var/tmp, tempfile.gettempdir()).
    - Path must not match or contain any prohibited historical path or substring.
    - Path must have NO symlinked path components (every parent is verified via os.lstat).
    - File itself must be a regular file with st_nlink == 1 (no hardlinks).
    - File must NOT be world-writable (mode & 0o002 == 0) or group-writable (mode & 0o020 == 0).
    - File must be owned by current process user (st_uid == os.getuid()).
    - File must NOT reside directly in shared /tmp or /var/tmp without a private subdirectory.
    - Parent directory must be owned by current user (st_uid == os.getuid()) with restrictive 0700 permissions.
    - File must be explicitly registered in the trusted fixture registry by an active supervisor.
    - File on disk must match the registered identity (dev, ino, size, mtime_ns).
    - NEVER queries metadata on protected historical corpus or manifest assets.
    """
    raw_str = str(path)
    norm_str = os.path.normpath(raw_str)
    if raw_str != norm_str:
        raise LaunchError(f"PATH_NOT_NORMALIZED: {raw_str}")

    p = Path(norm_str)
    if not p.is_absolute():
        raise LaunchError(f"ABSOLUTE_PATH_REQUIRED: {raw_str}")

    # 1. Prohibited historical paths and substrings (purely lexical)
    if is_historical_path_or_alias(p):
        raise LaunchError(f"HISTORICAL_PATH_IN_SYNTHETIC_MODE_REJECTED: {raw_str}")

    # 2. Approved root check
    temp_dir = tempfile.gettempdir()
    allowed_roots = ("/tmp/", "/var/tmp/", temp_dir.rstrip("/") + "/")
    if not any(norm_str.startswith(root) for root in allowed_roots):
        raise LaunchError(f"SYNTHETIC_FIXTURE_LOCATION_NOT_APPROVED: {raw_str}")

    # 3. Symlink components along path
    cur = Path(p.anchor)
    for part in p.parts[1:]:
        cur = cur / part
        try:
            st = os.lstat(cur)
        except OSError as e:
            raise LaunchError(f"FIXTURE_PATH_STAT_FAILED: {cur}") from e
        if stat.S_ISLNK(st.st_mode):
            raise LaunchError(f"SYMLINK_PATH_COMPONENT_REJECTED: {cur}")

    # 4. Target file stat, regular file, single link
    try:
        item = os.lstat(p)
    except OSError as e:
        raise LaunchError(f"FIXTURE_FILE_NOT_FOUND: {p}") from e

    if not stat.S_ISREG(item.st_mode) or stat.S_ISLNK(item.st_mode):
        raise LaunchError(f"NONREGULAR_OR_SYMLINK_FIXTURE: {p}")

    if item.st_nlink != 1:
        raise LaunchError(f"HARDLINKED_INPUT_REJECTED: {p} has st_nlink={item.st_nlink}")

    # 5. File permissions and ownership
    if item.st_mode & 0o002:
        raise LaunchError(f"WORLD_WRITABLE_FIXTURE_REJECTED: {p}")
    if item.st_mode & 0o020:
        raise LaunchError(f"GROUP_WRITABLE_FIXTURE_REJECTED: {p}")
    if item.st_uid != os.getuid():
        raise LaunchError(f"UNTRUSTED_FIXTURE_OWNER: {p}")

    # 6. Explicit registration check
    reg = get_registered_fixture(norm_str)
    if reg is None:
        raise LaunchError(f"UNREGISTERED_SYNTHETIC_FIXTURE: {norm_str}")

    # 7. Parent directory restrictions and permissions
    parent = p.parent
    if str(parent) in ("/tmp", "/var/tmp"):
        raise LaunchError(f"SHARED_TEMPORARY_DIRECTORY_REJECTED: {norm_str} cannot reside directly in shared temporary root")
    try:
        parent_st = os.lstat(parent)
    except OSError as e:
        raise LaunchError(f"FIXTURE_DIRECTORY_STAT_FAILED: {parent}") from e
    if parent_st.st_uid != os.getuid():
        raise LaunchError(f"UNTRUSTED_FIXTURE_DIRECTORY_OWNER: {parent}")
    if parent_st.st_mode & 0o077 != 0:
        raise LaunchError(f"INSECURE_FIXTURE_DIRECTORY_PERMISSIONS: {parent} mode must be 0700")

    # 8. Authority verification: supervisor must be active and valid
    supervisor = _ACTIVE_SUPERVISORS.get(reg.supervisor_id)
    if supervisor is None or not supervisor._is_active:
        raise LaunchError(f"INACTIVE_OR_UNAUTHORIZED_SUPERVISOR: {reg.supervisor_id}")
    if not norm_str.startswith(supervisor.root_dir + "/"):
        raise LaunchError(f"FIXTURE_OUTSIDE_SUPERVISOR_DIRECTORY: {norm_str}")

    # 9. Registered identity stability check
    if (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns) != (reg.st_dev, reg.st_ino, reg.st_size, reg.st_mtime_ns):
        raise LaunchError(f"FIXTURE_REGISTRATION_DRIFT: {norm_str}")

    return reg


@dataclass(frozen=True)
class OrderedParent:
    """Minimal record fields needed for deterministic second-pass balanced ordering."""
    example_id: str
    task_type: str
    learner_id: str
    preprocessing_program_id: str
    dataset_family: str

    @property
    def group_key(self) -> tuple[str, str, str, str]:
        return (self.task_type, self.learner_id, self.preprocessing_program_id, self.dataset_family)


@dataclass(frozen=True)
class InputFile:
    path: Path
    max_bytes: int


@dataclass(frozen=True)
class OwnerAuthorizationToken:
    """Owner authorization record authenticating historical access boundary."""
    authorization_id: str
    owner_approval_decision: str
    owner_signer_identity: str
    authorized_at_iso8601: str
    manifest_anchor_sha256: str
    source_bindings_digest: str
    launcher_package_digest: str
    provisional_corpus_max_bytes: int
    provisional_manifest_max_bytes: int
    provisional_aggregate_max_bytes: int
    authorized_parent_id: str
    authorized_correction_id: str
    claim_file_path: Path
    output_destination: Path


# Current state: Science has ruled TYPE_B_HISTORICAL_CORPUS_ANCHOR = UNVERIFIED.
# No independent external commitment exists. Historical execution remains disabled.
CURRENT_AUTHENTICATED_HISTORICAL_TOKEN: OwnerAuthorizationToken | None = None


@dataclass(frozen=True)
class ExtractionPolicy:
    """Owner-approved execution policy binding literal inputs and caps."""
    mode: str  # 'synthetic', 'historical', 'probe', or legacy 'ordering'
    inputs: dict[str, InputFile]
    output_dir: Path
    run_id: str
    aggregate_max_bytes: int
    memory_max_bytes: int
    timeout_seconds: float
    output_max_bytes: int
    manifest_anchor_sha256: str | None = None
    target_parent_id: str = SELECTED_PARENT_ID
    target_correction_id: str = SELECTED_CORRECTION_ID
    probe: str | None = None
    synthetic_fixture: bool = False
    owner_authorization: OwnerAuthorizationToken | None = None
