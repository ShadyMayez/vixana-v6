"""One-shot execution launcher and supervisor for Type B Ordering Extractor.

STEP_ID: VIXANA_V6_FOUNDATION_5_10B_TYPE_B_EXACT_CAPABILITY_BINDING_FIX1
"""

from __future__ import annotations

STEP_ID = "VIXANA_V6_FOUNDATION_5_10B_TYPE_B_EXACT_CAPABILITY_BINDING_FIX1"

import hashlib
import json
import os
from pathlib import Path
import select
import shutil
import signal
import stat
import subprocess
import tempfile
import time
from typing import Any, Mapping
import uuid

from . import contracts, extractor
from .contracts import (
    CURRENT_AUTHENTICATED_HISTORICAL_TOKEN,
    EXECUTION_MODE_HISTORICAL,
    EXECUTION_MODE_ORDERING,
    EXECUTION_MODE_PROBE,
    EXECUTION_MODE_SYNTHETIC,
    FROZEN_CORPUS_RENDER_5_10_SHA256,
    FROZEN_CORPUS_RENDER_5_10B_SHA256,
    FROZEN_MODELING_EVALUATION_EVIDENCE_SHA256,
    HISTORICAL_AGGREGATE_MAX_BYTES,
    HISTORICAL_CORPUS_MAX_BYTES,
    HISTORICAL_CORPUS_PATH,
    HISTORICAL_DURABLE_CLAIM_FILE,
    HISTORICAL_MANIFEST_MAX_BYTES,
    HISTORICAL_MANIFEST_PATH,
    SELECTED_CORRECTION_ID,
    SELECTED_PARENT_ID,
    VERDICT_BLOCKED,
    VERDICT_MUTATION_INDEX_MISMATCH,
    VERDICT_PASS_SYNTHETIC,
    VERDICT_SEMANTIC_ONLY_PROVENANCE_UNVERIFIED,
    EvidenceError,
    ExtractionPolicy,
    FixtureRegistration,
    InputFile,
    LaunchError,
    OwnerAuthorizationToken,
    create_trusted_fixture_dir,
    get_registered_fixture,
    is_historical_path_or_alias,
    register_synthetic_fixture,
    verify_synthetic_fixture_provenance,
)

HERE = Path(__file__).resolve().parent
SNAPSHOT = Path("/home/shady/VIXANA_V6_FOUNDATION_5_10B_SOURCE_RECOVERY1/frozen_source_snapshot")
FROZEN_MANIFEST = Path("/home/shady/VIXANA_V6_FOUNDATION_5_10B_STAGE_A_EVIDENCE_PACKAGE1/content/source_comparison/frozen_inputs.json")
PYTHON = Path("/usr/bin/python3.12")
RUNTIME = Path("/srv/vixana/backend/.venv312/lib/python3.12/site-packages")

# Component hashes of launcher package
EXTRACTOR_SHA256 = "d15eb2736914ee20d826d35784becfc60b43db2d3257a2190fa5e78bf917060e"
CHILD_SHA256 = "ebcf7c38032289827dae0d268300d1b8a748f2fc35aca1139b90d0ef96df07da"
KEEPER_SHA256 = "52606d849d168b5201e32934c35ce9780343312d829bc95f4d020532ab04a611"
CONTRACTS_SHA256 = "d658de31e0002efb13de2afa561247d89b274e424380ea5b126250134b4f6df4"

# Binary pins
BWRAP_SHA256 = "6da06f152b0865172d73348c34cb88487c326ce2f21cd980fc25ff10c4dbcdfb"
PYTHON_SHA256 = "0a1978e9a2b5c14c5a07d30ad6fd5df112a9673c1457ecf45a7ce02b6f2e492f"
TASKSET_SHA256 = "d21c822330373f7455b7fd96ce98ad20016c96c0b71cad4136d6ea880f8a1d93"

RFC8785_HASHES = {
    "__init__.py": "fa44927afd547caf7547247078bcf28863d1e69caf116d258c532b3f20ffd154",
    "_impl.py": "c25bc3a046528482d53bee3487b837f31dd9c05f33e8f13288c7aab320932cec",
}

RUNTIME_VERSIONS = {
    "numpy": "2.3.5", "scipy": "1.15.3", "scikit-learn": "1.8.0",
    "rfc8785": "0.1.4", "joblib": "1.5.3", "threadpoolctl": "3.6.0",
    "catboost": "1.2.10", "charset-normalizer": "3.4.7",
    "cloudpickle": "3.1.2", "python-dateutil": "2.9.0.post0",
    "pandas": "2.3.3", "psutil": "7.2.2", "pyarrow": "23.0.1",
    "pytz": "2026.2", "traitlets": "5.15.0", "six": "1.17.0"
}

RUNTIME_RECORD_HASHES = {
    "numpy-2.3.5.dist-info": "c45cc907ebb6924de13a808869914d121298956b78eb678a44ec2cb69ad13170",
    "scipy-1.15.3.dist-info": "2d4c8351ff1d9fd52cdf969298221c3ef75c30575a4467ddabc5c84ee9dc0529",
    "scikit_learn-1.8.0.dist-info": "71f20134cacbb010dca07cd1e7594910a19530c2f2128bfe2e768e27143173a5",
    "rfc8785-0.1.4.dist-info": "d29391b69592bb5495f9a27ba57f9ca81368e702af533616b3e99602fe46284d",
    "joblib-1.5.3.dist-info": "efce4d32af613f56006d66133a1c038922e6f4b2206459686c77a52343e88b4e",
    "threadpoolctl-3.6.0.dist-info": "110920dc9e6b4942c485d23e80de9a826bbfd80acbc19e6c16324152905e766d",
    "catboost-1.2.10.dist-info": "fa016c9592e8a1a1833cd5755c01c598e77668f4917e099471a15811508e743f",
    "charset_normalizer-3.4.7.dist-info": "c81eb0bdaca84b6f01ec2a04335a43feea2299143326e0de91967055efbc3079",
    "cloudpickle-3.1.2.dist-info": "42b8177f1837f5741f3c35809f4fd01404c95200dd126909bf9eb8a91b85a47a",
    "python_dateutil-2.9.0.post0.dist-info": "244ea30267733198717f5d8fa2ca6e0e5f3cfdcc66d78a552ecdf819f296a014",
    "pandas-2.3.3.dist-info": "e134c4e9924bc37f4384e84b1c1ad2de0988e06476a3c1499196c17876ffd620",
    "psutil-7.2.2.dist-info": "b28445afbcb938e8a146ed1e7357406fdb031c24c828c819a04b1ef502d683fb",
    "pyarrow-23.0.1.dist-info": "55f975be3018538b93207147f1a806d507f572935865a20f9101ad8cd7cc8737",
    "pytz-2026.2.dist-info": "34eb1dc9806560c11aa24549edd0368d491dded5defe323d3362c68efb65ef26",
    "traitlets-5.15.0.dist-info": "6e4fb274b8d3bf322ae65c940dadaef490416e9ab8e9e3711f24c7bc3ffc3854",
    "six-1.17.0.dist-info": "9f1c0d6da86acfde698b1a0a31931cba957b2896a49bce80c4b0e3cac9d03aef",
}

SOURCE_FILES = (
    "canonical.py", "authorization.py", "lineage.py", "contracts.py", "policies.py",
    "scientific_integrity.py", "modeling_programs.py", "modeling_registry.py",
    "type_inference.py", "dataset_processing_profile.py", "preprocessing_registry.py",
    "preprocessing_programs.py", "preprocessing_compiler.py", "modeling_compiler.py",
    "feature_views.py", "preprocessing_executor.py", "modeling_executor.py",
    "preprocessing_probe_models.py", "preprocessing_planner.py", "preprocessing_search.py",
    "modeling_search.py", "modeling_agent_identity.py", "modeling_agent_boundary.py",
    "modeling_agent_prompt.py", "modeling_agent_external_evidence.py",
    "modeling_evaluation_evidence.py", "corpus_render_5_10.py", "corpus_render_5_10b.py",
    "corpus_acquisition_5_10.py", "corpus_evaluation_5_10.py", "modeling_corpus_preflight.py",
)


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def _safe(path: Path) -> tuple[int, int, int, int]:
    if not path.is_absolute():
        raise LaunchError("ABSOLUTE_PATH_REQUIRED")
    cur = Path(path.anchor)
    for part in path.parts[1:]:
        cur = cur / part
        if cur.is_symlink():
            raise LaunchError("SYMLINK_PATH")
    item = path.lstat()
    if not stat.S_ISREG(item.st_mode):
        raise LaunchError("NONREGULAR_INPUT")
    return item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns


def _safe_output_path(path: Path) -> None:
    if not path.is_absolute():
        raise LaunchError("OUTPUT_DIR_INVALID")
    cur = Path(path.anchor)
    for part in path.parts[1:]:
        cur = cur / part
        if cur.is_symlink():
            raise LaunchError("OUTPUT_DIR_SYMLINK")
        if cur.exists() and not cur.is_dir():
            raise LaunchError("OUTPUT_DIR_NONDIRECTORY")


def _check_sources() -> dict[str, str]:
    if _sha(HERE / "extractor.py") != EXTRACTOR_SHA256:
        raise LaunchError("EXTRACTOR_SHA256_MISMATCH")
    if _sha(HERE / "launcher_child.py") != CHILD_SHA256:
        raise LaunchError("CHILD_SHA256_MISMATCH")
    if _sha(HERE / "scope_keeper.sh") != KEEPER_SHA256:
        raise LaunchError("KEEPER_SHA256_MISMATCH")
    if _sha(HERE / "contracts.py") != CONTRACTS_SHA256:
        raise LaunchError("CONTRACTS_SHA256_MISMATCH")

    if (_sha(Path("/usr/bin/bwrap")) != BWRAP_SHA256 or _sha(PYTHON) != PYTHON_SHA256
            or _sha(Path("/usr/bin/taskset")) != TASKSET_SHA256):
        raise LaunchError("RUNTIME_BINARY_DRIFT")

    for name, expected in RFC8785_HASHES.items():
        path = RUNTIME / "rfc8785" / name
        if _safe(path) and _sha(path) != expected:
            raise LaunchError("RFC8785_DRIFT")

    for name, expected in RUNTIME_RECORD_HASHES.items():
        path = RUNTIME / name / "RECORD"
        if _safe(path) and _sha(path) != expected:
            raise LaunchError("RUNTIME_DISTRIBUTION_DRIFT")

    # Verify frozen sources against frozen manifest
    stream, identity = _safe(FROZEN_MANIFEST), None
    manifest_doc = json.loads(FROZEN_MANIFEST.read_text())
    pins = manifest_doc["sources"]
    checked = {}
    for name in SOURCE_FILES:
        rel = "backend/automl/v6/" + name
        path = SNAPSHOT / rel
        _safe(path)
        actual = _sha(path)
        if actual != pins.get(rel):
            raise LaunchError(f"FROZEN_SOURCE_HASH_MISMATCH: {rel}")
        checked[rel] = actual

    # Explicit check on frozen ordering files
    if checked.get("backend/automl/v6/corpus_render_5_10b.py") != FROZEN_CORPUS_RENDER_5_10B_SHA256:
        raise LaunchError("CORPUS_RENDER_5_10B_PIN_MISMATCH")
    if checked.get("backend/automl/v6/corpus_render_5_10.py") != FROZEN_CORPUS_RENDER_5_10_SHA256:
        raise LaunchError("CORPUS_RENDER_5_10_PIN_MISMATCH")
    if checked.get("backend/automl/v6/modeling_evaluation_evidence.py") != FROZEN_MODELING_EVALUATION_EVIDENCE_SHA256:
        raise LaunchError("MODELING_EVALUATION_EVIDENCE_PIN_MISMATCH")

    return checked


def _validate(policy: ExtractionPolicy) -> dict[str, tuple[int, int, int, int]]:
    allowed_inputs = {
        EXECUTION_MODE_ORDERING: {"records", "manifest"},
        EXECUTION_MODE_SYNTHETIC: {"records", "manifest"},
        EXECUTION_MODE_HISTORICAL: {"records", "manifest"},
        EXECUTION_MODE_PROBE: set(),
    }
    if policy.mode not in allowed_inputs:
        raise LaunchError("MODE_INVALID")

    # Fix A: Enforce synthetic fixture provenance and non-bypassable distinction
    if policy.mode in (EXECUTION_MODE_ORDERING, EXECUTION_MODE_SYNTHETIC):
        if "records" not in policy.inputs or (set(policy.inputs) - {"records", "manifest"}):
            raise LaunchError("INPUT_ALLOWLIST")
        for key, item in policy.inputs.items():
            if is_historical_path_or_alias(item.path):
                raise LaunchError(f"HISTORICAL_PATH_IN_SYNTHETIC_MODE_REJECTED: {item.path}")
        for key, item in policy.inputs.items():
            verify_synthetic_fixture_provenance(item.path)

    # Fix B: Authenticate historical authorization boundary
    elif policy.mode == EXECUTION_MODE_HISTORICAL:
        if policy.synthetic_fixture:
            raise LaunchError("HISTORICAL_MODE_CANNOT_BE_SYNTHETIC")
        if "manifest" not in policy.inputs or "records" not in policy.inputs:
            raise LaunchError("HISTORICAL_INPUTS_MANDATORY_RECORDS_AND_MANIFEST")
        if set(policy.inputs) - {"records", "manifest"}:
            raise LaunchError("HISTORICAL_INPUTS_ALLOWLIST_VIOLATION")

        token = policy.owner_authorization
        if token is None or not isinstance(token, OwnerAuthorizationToken):
            raise LaunchError("HISTORICAL_ACCESS_BLOCKED_NO_OWNER_AUTHORIZATION_TOKEN")
        if CURRENT_AUTHENTICATED_HISTORICAL_TOKEN is None:
            raise LaunchError("HISTORICAL_ACCESS_CURRENTLY_DISABLED_NO_AUTHENTICATED_ANCHOR")
        if token != CURRENT_AUTHENTICATED_HISTORICAL_TOKEN:
            raise LaunchError("HISTORICAL_OWNER_AUTHORIZATION_TOKEN_MISMATCH")

        if policy.inputs["records"].path != HISTORICAL_CORPUS_PATH:
            raise LaunchError("HISTORICAL_CORPUS_PATH_MISMATCH")
        if policy.inputs["manifest"].path != HISTORICAL_MANIFEST_PATH:
            raise LaunchError("HISTORICAL_MANIFEST_PATH_MISMATCH")
        if policy.inputs["records"].max_bytes > HISTORICAL_CORPUS_MAX_BYTES:
            raise LaunchError("HISTORICAL_CORPUS_CAP_EXCEEDED")
        if policy.inputs["manifest"].max_bytes > HISTORICAL_MANIFEST_MAX_BYTES:
            raise LaunchError("HISTORICAL_MANIFEST_CAP_EXCEEDED")
        if policy.aggregate_max_bytes > HISTORICAL_AGGREGATE_MAX_BYTES:
            raise LaunchError("HISTORICAL_AGGREGATE_CAP_EXCEEDED")
        if policy.target_parent_id != SELECTED_PARENT_ID or policy.target_correction_id != SELECTED_CORRECTION_ID:
            raise LaunchError("HISTORICAL_TARGET_ID_MISMATCH")
        if token.claim_file_path != HISTORICAL_DURABLE_CLAIM_FILE:
            raise LaunchError("HISTORICAL_CLAIM_FILE_MISMATCH")

    elif policy.mode == EXECUTION_MODE_PROBE:
        if policy.inputs:
            raise LaunchError("PROBE_INPUTS_NOT_EMPTY")
        if policy.probe not in {"network", "memory", "timeout", "output", "interrupt", "fs"}:
            raise LaunchError("UNKNOWN_PROBE")

    if not policy.run_id.isascii() or not policy.run_id.replace("_", "").replace("-", "").isalnum():
        raise LaunchError("RUN_ID_INVALID")

    # Resource caps: Type B limits (1 GiB, 120s, 1 MiB output)
    if not (0 < policy.aggregate_max_bytes <= 1_153_707_406
            and 0 < policy.memory_max_bytes <= (1 << 30)
            and 0 < policy.timeout_seconds <= 120
            and 0 < policy.output_max_bytes <= (1 << 20)):
        raise LaunchError("RESOURCE_LIMIT_INVALID")

    _safe_output_path(policy.output_dir)

    total = 0
    identities = {}
    for key, item in policy.inputs.items():
        if type(item.max_bytes) is not int or item.max_bytes <= 0:
            raise LaunchError("FILE_BYTE_CAP_INVALID")
        identity = _safe(item.path)
        if identity[2] + 1 > item.max_bytes:
            raise LaunchError("FILE_BYTE_CAP")
        total += item.max_bytes
        identities[key] = identity

    if total > policy.aggregate_max_bytes:
        raise LaunchError("AGGREGATE_BYTE_CAP")
    return identities


def _stage_sources(destination: Path, hashes: dict[str, str]) -> Path:
    source = destination / "source"
    for relative, expected in hashes.items():
        original = SNAPSHOT / relative
        _safe(original)
        target = source / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original, target, follow_symlinks=False)
        if _sha(target) != expected:
            raise LaunchError("STAGED_SOURCE_DRIFT")

    app = destination / "app"
    app.mkdir()
    for name, expected in (
        ("extractor.py", EXTRACTOR_SHA256),
        ("launcher_child.py", CHILD_SHA256),
        ("scope_keeper.sh", KEEPER_SHA256),
        ("contracts.py", CONTRACTS_SHA256),
    ):
        target = app / name
        shutil.copyfile(HERE / name, target, follow_symlinks=False)
        if _sha(target) != expected:
            raise LaunchError("STAGED_LAUNCHER_DRIFT")
    return source


def _stage_inputs(
    stage_root: Path,
    policy: ExtractionPolicy,
    identities: dict[str, tuple[int, int, int, int]],
) -> dict[str, Path]:
    """Securely stage validated inputs from descriptor-pinned files into private sandbox directory.

    Correction B: Incremental SHA-256 verification against authenticated registration digest.
    Correction C: In historical mode, eliminate preliminary protected-file body read.
    """
    # Correction C: Preserve historical physical-read contract
    if policy.mode == EXECUTION_MODE_HISTORICAL:
        # In historical mode, eliminate host-side body read. Inputs are bound directly for ro-bind.
        staged_map: dict[str, Path] = {}
        for key, item in sorted(policy.inputs.items()):
            staged_map[key] = item.path
        return staged_map

    staged_dir = stage_root / "inputs"
    staged_dir.mkdir(mode=0o700, exist_ok=True)
    staged_map: dict[str, Path] = {}

    # Synthetic / Ordering execution modes: stage with content digest verification
    for key, item in sorted(policy.inputs.items()):
        expected_ident = identities[key]
        target_path = staged_dir / key

        reg = get_registered_fixture(str(item.path))
        if reg is None:
            raise LaunchError(f"UNREGISTERED_SYNTHETIC_FIXTURE: {item.path}")

        fd = os.open(str(item.path), os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            cur1 = os.fstat(fd)
            cur_ident = (cur1.st_dev, cur1.st_ino, cur1.st_size, cur1.st_mtime_ns)
            if cur_ident != expected_ident:
                raise LaunchError(f"FILE_REPLACEMENT_DETECTED: {key}")
            if not stat.S_ISREG(cur1.st_mode):
                raise LaunchError(f"NONREGULAR_INPUT: {key}")
            if cur1.st_nlink != 1:
                raise LaunchError(f"HARDLINKED_INPUT_REJECTED: {key}")

            hasher = hashlib.sha256()
            out_fd = os.open(str(target_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_CLOEXEC, 0o600)
            try:
                while True:
                    chunk = os.read(fd, 65536)
                    if not chunk:
                        break
                    hasher.update(chunk)
                    os.write(out_fd, chunk)
                os.fsync(out_fd)
                out_stat = os.fstat(out_fd)
            finally:
                os.close(out_fd)

            # Verify source stability across the read operation
            cur2 = os.fstat(fd)
            if (cur1.st_mtime_ns != cur2.st_mtime_ns or cur1.st_size != cur2.st_size):
                raise LaunchError(f"SOURCE_FIXTURE_MUTATED_DURING_STAGING: {key}")

            # Correction B: Compare copied content digest with authenticated registration digest
            staged_sha256 = hasher.hexdigest()
            if staged_sha256 != reg.sha256:
                raise LaunchError(
                    f"STAGED_CONTENT_DIGEST_MISMATCH: {key} (staged={staged_sha256}, authenticated={reg.sha256})"
                )

            os.chmod(str(target_path), 0o400)
            if out_stat.st_size != cur1.st_size or target_path.stat().st_size != cur1.st_size:
                raise LaunchError(f"STAGED_SIZE_MISMATCH: {key}")

            staged_map[key] = target_path
        finally:
            os.close(fd)

    return staged_map


def _bwrap(
    policy: ExtractionPolicy,
    source: Path = SNAPSHOT,
    app: Path = HERE,
    staged_inputs: dict[str, Path] | None = None,
) -> list[str]:
    cmd = [
        "/usr/bin/bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid",
        "--unshare-ipc", "--unshare-uts", "--size", str(1 << 20), "--tmpfs", "/",
        "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
        "--symlink", "usr/bin", "/bin",
        "--ro-bind", "/usr", "/usr", "--ro-bind", str(RUNTIME), "/runtime",
        "--ro-bind", str(source), "/frozen", "--dir", "/app", "--dir", "/inputs",
        "--ro-bind", str(app / "launcher_child.py"), "/app/launcher_child.py",
        "--ro-bind", str(app / "extractor.py"), "/app/extractor.py",
        "--ro-bind", str(app / "contracts.py"), "/app/contracts.py",
        "--proc", "/proc", "--size", str(8192), "--tmpfs", "/dev",
        "--dev-bind", "/dev/null", "/dev/null", "--dev-bind", "/dev/zero", "/dev/zero",
        "--dev-bind", "/dev/random", "/dev/random", "--dev-bind", "/dev/urandom", "/dev/urandom",
        "--size", str(min(64 << 20, policy.output_max_bytes)), "--tmpfs", "/tmp",
        "--clearenv", "--setenv", "HOME", "/tmp", "--setenv", "TMPDIR", "/tmp",
        "--setenv", "PYTHONPATH", "/app:/frozen:/runtime",
        "--setenv", "LD_LIBRARY_PATH", "/runtime/numpy.libs:/runtime/scipy.libs:/runtime/scikit_learn.libs",
        "--setenv", "PYTHONNOUSERSITE", "1", "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
        "--setenv", "OMP_NUM_THREADS", "1", "--setenv", "OPENBLAS_NUM_THREADS", "1",
        "--setenv", "MKL_NUM_THREADS", "1", "--setenv", "CUDA_VISIBLE_DEVICES", "",
        "--chdir", "/app",
    ]
    for key, item in sorted(policy.inputs.items()):
        mount_src = staged_inputs[key] if (staged_inputs and key in staged_inputs) else item.path
        cmd.extend(["--ro-bind", str(mount_src), f"/inputs/{key}"])
    cmd.extend([str(PYTHON), "-S", "/app/launcher_child.py"])
    return cmd


def _property(unit: str, name: str) -> str:
    result = subprocess.run(["systemctl", "--user", "show", "-P", name, unit],
                            capture_output=True, text=True, timeout=5, check=False)
    if result.returncode:
        raise LaunchError("SCOPE_PROPERTY_UNAVAILABLE")
    return result.stdout.strip()


def _scope_file(unit: str, name: str):
    relative = _property(unit, "ControlGroup")
    if not relative.startswith("/user.slice/") or ".." in Path(relative).parts:
        raise LaunchError("CGROUP_IDENTITY")
    return (Path("/sys/fs/cgroup") / relative.lstrip("/") / name).open("rb")


def _read_cgroup(stream) -> dict[str, int]:
    stream.seek(0)
    values = {}
    for line in stream.read(4096).decode("ascii").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].isdigit():
            values[parts[0]] = int(parts[1])
    return values


def _line(proc: subprocess.Popen[bytes], deadline: float, limit: int) -> bytes:
    assert proc.stdout is not None
    data = bytearray(getattr(proc, "_vixana_pending", b""))
    proc._vixana_pending = b""
    while time.monotonic() < deadline:
        if b"\n" in data:
            line, trailing = bytes(data).split(b"\n", 1)
            proc._vixana_pending = trailing
            if len(line) > limit:
                raise LaunchError("CHILD_OUTPUT_CAP")
            return line
        readable, _, _ = select.select([proc.stdout], [], [], min(0.2, max(0, deadline - time.monotonic())))
        if readable:
            part = os.read(proc.stdout.fileno(), min(4096, limit + 1 - len(data)))
            if not part:
                raise LaunchError("CHILD_EOF")
            data.extend(part)
            if len(data) > limit:
                raise LaunchError("CHILD_OUTPUT_CAP")
        if proc.poll() is not None:
            raise LaunchError("CHILD_EXITED")
    raise LaunchError("TIMEOUT")


def run_once(policy: ExtractionPolicy) -> dict[str, Any]:
    """Execute one-shot isolated run. Claimed authorization is permanently consumed."""
    source_hashes = _check_sources()
    identities = _validate(policy)

    for binary in ("systemd-run", "systemctl", "bwrap"):
        if not shutil.which(binary):
            raise LaunchError("ISOLATION_BINARY_MISSING")

    # Durable authorization claim enforcement
    if policy.mode == EXECUTION_MODE_HISTORICAL:
        if policy.owner_authorization is None or CURRENT_AUTHENTICATED_HISTORICAL_TOKEN is None:
            raise LaunchError("HISTORICAL_ACCESS_BLOCKED_NO_OWNER_AUTHORIZATION_TOKEN")
        try:
            claim_fd = os.open(HISTORICAL_DURABLE_CLAIM_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.write(claim_fd, f"CLAIMED:{policy.run_id}:{time.time()}\n".encode("utf-8"))
            os.fsync(claim_fd)
            os.close(claim_fd)
        except FileExistsError:
            raise LaunchError("HISTORICAL_AUTHORIZATION_ALREADY_CONSUMED")

    policy.output_dir.mkdir(parents=True, exist_ok=True)
    claim = policy.output_dir / f"{policy.run_id}.claimed"
    fd = os.open(claim, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.write(fd, b"ONE_SHOT_CLAIMED\n")
    os.fsync(fd)
    os.close(fd)

    unit_id = "vixana-typeb-" + uuid.uuid4().hex[:12]
    unit = unit_id + ".scope"
    cpus = sorted(os.sched_getaffinity(0))
    if not cpus:
        raise LaunchError("CPU_AFFINITY_UNAVAILABLE")

    scope_prefix = [
        "/usr/bin/systemd-run", "--user", "--scope", f"--unit={unit_id}",
        "-p", "MemoryAccounting=yes", f"-p", f"MemoryMax={policy.memory_max_bytes}",
        "-p", "MemorySwapMax=0", "-p", "CPUQuota=100%", f"-p", f"AllowedCPUs={cpus[0]}",
        "-p", "TasksMax=32", "-p", "OOMPolicy=continue",
    ]

    proc = None
    temp_path = None
    events_stream = None
    peak_stream = None
    stage_root = Path(tempfile.mkdtemp(prefix="vixana-typeb-stage-"))
    stage_root.chmod(0o700)

    try:
        staged = _stage_sources(stage_root, source_hashes)
        staged_inputs = _stage_inputs(stage_root, policy, identities)
        command = scope_prefix + [
            "/usr/bin/taskset", "-c", str(cpus[0]),
            "/usr/bin/sh", str(stage_root / "app" / "scope_keeper.sh")
        ] + _bwrap(policy, staged, stage_root / "app", staged_inputs=staged_inputs)

        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, start_new_session=True)
        deadline = time.monotonic() + policy.timeout_seconds

        # Child handshake
        if _line(proc, min(deadline, time.monotonic() + 20), 64) != b"READY":
            raise LaunchError("CHILD_HANDSHAKE")

        # Verify systemd cgroup limits
        if (_property(unit, "MemoryMax") != str(policy.memory_max_bytes)
                or _property(unit, "MemorySwapMax") != "0"
                or _property(unit, "CPUQuotaPerSecUSec") != "1s"
                or _property(unit, "AllowedCPUs") != str(cpus[0])):
            raise LaunchError("SCOPE_LIMIT_NOT_ENFORCED")

        events_stream = _scope_file(unit, "memory.events")
        peak_stream = _scope_file(unit, "memory.peak")

        for key, identity in identities.items():
            if _safe(policy.inputs[key].path) != identity:
                raise LaunchError("INPUT_IDENTITY_DRIFT")

        for relative, expected in source_hashes.items():
            if _sha(staged / relative) != expected:
                raise LaunchError("STAGED_SOURCE_DRIFT")

        contract = {
            "mode": policy.mode,
            "run_id": policy.run_id,
            "keys": sorted(policy.inputs),
            "caps": {k: v.max_bytes for k, v in policy.inputs.items()},
            "aggregate_cap": policy.aggregate_max_bytes,
            "memory_cap": policy.memory_max_bytes,
            "timeout_seconds": policy.timeout_seconds,
            "output_cap": policy.output_max_bytes,
            "manifest_anchor_sha256": (
                policy.owner_authorization.manifest_anchor_sha256
                if policy.owner_authorization
                else policy.manifest_anchor_sha256
            ),
            "target_parent_id": policy.target_parent_id,
            "target_correction_id": policy.target_correction_id,
            "probe": policy.probe,
            "synthetic_fixture": policy.synthetic_fixture,
        }

        assert proc.stdin is not None
        proc.stdin.write(json.dumps(contract, separators=(",", ":")).encode("utf-8") + b"\n")
        proc.stdin.flush()

        try:
            line = _line(proc, deadline, min(policy.output_max_bytes, 1 << 20))
        except LaunchError as exc:
            if policy.probe == "memory" and events_stream is not None:
                if _read_cgroup(events_stream).get("oom_kill", 0) > 0:
                    raise LaunchError("KERNEL_OOM_KILL_PROVEN") from exc
            raise

        result = json.loads(line)
        child_status = result.get("status") if isinstance(result, dict) else None
        if child_status not in (VERDICT_PASS_SYNTHETIC, VERDICT_MUTATION_INDEX_MISMATCH, VERDICT_SEMANTIC_ONLY_PROVENANCE_UNVERIFIED):
            if policy.probe == "memory" and events_stream is not None:
                if _read_cgroup(events_stream).get("oom_kill", 0) > 0:
                    raise LaunchError("KERNEL_OOM_KILL_PROVEN")
            raise LaunchError(f"CHILD_VERDICT_FAIL: {child_status}")

        worker_exit = json.loads(_line(proc, deadline, 256))
        if worker_exit != {"event": "WORKER_EXIT", "code": 0}:
            raise LaunchError("CHILD_EXIT_NONZERO")

        for key, identity in identities.items():
            if _safe(policy.inputs[key].path) != identity:
                raise LaunchError("INPUT_IDENTITY_DRIFT")

        report = {
            "status": child_status,
            "mode": policy.mode,
            "run_id": policy.run_id,
            "synthetic_fixture": policy.synthetic_fixture,
            "source_verified": True,
            "scope_limits_verified": True,
            "input_sha256": result.get("input_sha256", {}),
            "physical_bytes": result.get("physical_bytes", {}),
            "read_accounting": result.get("read_accounting", {}),
            "record_counts": result.get("record_counts", {}),
            "selected_parent_evidence": result.get("selected_parent_evidence"),
            "selected_correction_evidence": result.get("selected_correction_evidence"),
            "scientific_gates": result.get("scientific_gates", {}),
            "probe_result": result.get("probe_result"),
            "historical_execution_authenticated": False,
            "new_training_examples_admitted": 0,
            "memory_peak_bytes": int(peak_stream.read(64).decode("ascii").strip()) if peak_stream else None,
            "memory_events": _read_cgroup(events_stream) if events_stream else {},
        }

        if policy.mode != EXECUTION_MODE_PROBE:
            extractor.validate_report_schema(report)

        proc.stdin.write(b"RELEASE\n")
        proc.stdin.flush()
        proc.stdin.close()

        if proc.wait(timeout=max(0.1, deadline - time.monotonic())):
            raise LaunchError("KEEPER_EXIT_NONZERO")

        encoded = json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
        if len(encoded) > min(policy.output_max_bytes, 1 << 20):
            raise LaunchError("REPORT_OUTPUT_CAP")

        with tempfile.NamedTemporaryFile(dir=policy.output_dir, prefix=f"{policy.run_id}.", suffix=".tmp", delete=False) as stream:
            temp_path = Path(stream.name)
            stream.write(encoded + b"\n")
            stream.flush()
            os.fsync(stream.fileno())

        os.replace(temp_path, policy.output_dir / f"{policy.run_id}.json")
        temp_path = None
        return report

    finally:
        if proc is not None and proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        subprocess.run(["systemctl", "--user", "stop", unit], capture_output=True, timeout=5, check=False)
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        if events_stream is not None:
            events_stream.close()
        if peak_stream is not None:
            peak_stream.close()
        shutil.rmtree(stage_root, ignore_errors=True)
