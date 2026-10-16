"""One-shot, exact-input sandbox for synthetic qualification of the fixed pilot.

There is deliberately no CLI that accepts empirical paths. A future owner-approved
wrapper must instantiate an exact RunPolicy and bind its hash in the authorization.
"""

from __future__ import annotations

from dataclasses import dataclass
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
import uuid

from . import verifier

HERE = Path(__file__).resolve().parent
SNAPSHOT = Path('/home/shady/VIXANA_V6_FOUNDATION_5_10B_SOURCE_RECOVERY1/frozen_source_snapshot')
FROZEN_MANIFEST = Path('/home/shady/VIXANA_V6_FOUNDATION_5_10B_STAGE_A_EVIDENCE_PACKAGE1/content/source_comparison/frozen_inputs.json')
PYTHON = Path('/usr/bin/python3.12')
RUNTIME = Path('/srv/vixana/backend/.venv312/lib/python3.12/site-packages')
VERIFIER_SHA256 = 'a187aa6f0dd6b605534da7c859b61e422e779379a0c157f0ae9af61a19784acc'
CHILD_SHA256 = '206b73f6cdc082ad5fb8325729dd795e003715822f380b8f6d1146bb1f465843'
KEEPER_SHA256 = '52606d849d168b5201e32934c35ce9780343312d829bc95f4d020532ab04a611'
BWRAP_SHA256 = '6da06f152b0865172d73348c34cb88487c326ce2f21cd980fc25ff10c4dbcdfb'
PYTHON_SHA256 = '0a1978e9a2b5c14c5a07d30ad6fd5df112a9673c1457ecf45a7ce02b6f2e492f'
TASKSET_SHA256 = 'd21c822330373f7455b7fd96ce98ad20016c96c0b71cad4136d6ea880f8a1d93'
RFC8785_HASHES = {
    '__init__.py': 'fa44927afd547caf7547247078bcf28863d1e69caf116d258c532b3f20ffd154',
    '_impl.py': 'c25bc3a046528482d53bee3487b837f31dd9c05f33e8f13288c7aab320932cec',
}
RUNTIME_VERSIONS = {'numpy': '2.3.5', 'scipy': '1.15.3', 'scikit-learn': '1.8.0',
                    'rfc8785': '0.1.4', 'joblib': '1.5.3', 'threadpoolctl': '3.6.0',
                    'catboost': '1.2.10', 'charset-normalizer': '3.4.7',
                    'cloudpickle': '3.1.2', 'python-dateutil': '2.9.0.post0',
                    'pandas': '2.3.3', 'psutil': '7.2.2', 'pyarrow': '23.0.1',
                    'pytz': '2026.2', 'traitlets': '5.15.0', 'six': '1.17.0'}
RUNTIME_RECORD_HASHES = {
    'numpy-2.3.5.dist-info': 'c45cc907ebb6924de13a808869914d121298956b78eb678a44ec2cb69ad13170',
    'scipy-1.15.3.dist-info': '2d4c8351ff1d9fd52cdf969298221c3ef75c30575a4467ddabc5c84ee9dc0529',
    'scikit_learn-1.8.0.dist-info': '71f20134cacbb010dca07cd1e7594910a19530c2f2128bfe2e768e27143173a5',
    'rfc8785-0.1.4.dist-info': 'd29391b69592bb5495f9a27ba57f9ca81368e702af533616b3e99602fe46284d',
    'joblib-1.5.3.dist-info': 'efce4d32af613f56006d66133a1c038922e6f4b2206459686c77a52343e88b4e',
    'threadpoolctl-3.6.0.dist-info': '110920dc9e6b4942c485d23e80de9a826bbfd80acbc19e6c16324152905e766d',
    'catboost-1.2.10.dist-info': 'fa016c9592e8a1a1833cd5755c01c598e77668f4917e099471a15811508e743f',
    'charset_normalizer-3.4.7.dist-info': 'c81eb0bdaca84b6f01ec2a04335a43feea2299143326e0de91967055efbc3079',
    'cloudpickle-3.1.2.dist-info': '42b8177f1837f5741f3c35809f4fd01404c95200dd126909bf9eb8a91b85a47a',
    'python_dateutil-2.9.0.post0.dist-info': '244ea30267733198717f5d8fa2ca6e0e5f3cfdcc66d78a552ecdf819f296a014',
    'pandas-2.3.3.dist-info': 'e134c4e9924bc37f4384e84b1c1ad2de0988e06476a3c1499196c17876ffd620',
    'psutil-7.2.2.dist-info': 'b28445afbcb938e8a146ed1e7357406fdb031c24c828c819a04b1ef502d683fb',
    'pyarrow-23.0.1.dist-info': '55f975be3018538b93207147f1a806d507f572935865a20f9101ad8cd7cc8737',
    'pytz-2026.2.dist-info': '34eb1dc9806560c11aa24549edd0368d491dded5defe323d3362c68efb65ef26',
    'traitlets-5.15.0.dist-info': '6e4fb274b8d3bf322ae65c940dadaef490416e9ab8e9e3711f24c7bc3ffc3854',
    'six-1.17.0.dist-info': '9f1c0d6da86acfde698b1a0a31931cba957b2896a49bce80c4b0e3cac9d03aef',
}
SOURCE_FILES = (
    'canonical.py', 'authorization.py', 'lineage.py', 'contracts.py', 'policies.py',
    'scientific_integrity.py', 'modeling_programs.py', 'modeling_registry.py',
    'type_inference.py', 'dataset_processing_profile.py', 'preprocessing_registry.py',
    'preprocessing_programs.py', 'preprocessing_compiler.py', 'modeling_compiler.py',
    'feature_views.py', 'preprocessing_executor.py', 'modeling_executor.py',
    'preprocessing_probe_models.py', 'preprocessing_planner.py', 'preprocessing_search.py',
    'modeling_search.py', 'modeling_agent_identity.py', 'modeling_agent_boundary.py',
    'modeling_agent_prompt.py', 'modeling_agent_external_evidence.py',
    'modeling_evaluation_evidence.py',
)


class LaunchError(RuntimeError):
    pass


@dataclass(frozen=True)
class Input:
    path: Path
    max_bytes: int


@dataclass(frozen=True)
class RunPolicy:
    mode: str
    inputs: dict[str, Input]
    output_dir: Path
    run_id: str
    aggregate_max_bytes: int
    memory_max_bytes: int
    timeout_seconds: float
    output_max_bytes: int
    expected_oof: tuple[str, str] | None = None
    probe: str | None = None
    synthetic_fixture: bool = False


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(65536), b''):
            h.update(block)
    return h.hexdigest()


def _safe(path: Path) -> tuple[int, int, int, int]:
    if not path.is_absolute():
        raise LaunchError('ABSOLUTE_PATH_REQUIRED')
    cur = Path(path.anchor)
    for part in path.parts[1:]:
        cur = cur / part
        if cur.is_symlink():
            raise LaunchError('SYMLINK_PATH')
    item = path.lstat()
    if not stat.S_ISREG(item.st_mode):
        raise LaunchError('NONREGULAR_INPUT')
    return item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns


def _safe_output_path(path: Path) -> None:
    if not path.is_absolute():
        raise LaunchError('OUTPUT_DIR_INVALID')
    cur = Path(path.anchor)
    for part in path.parts[1:]:
        cur = cur / part
        if cur.is_symlink():
            raise LaunchError('OUTPUT_DIR_SYMLINK')
        if cur.exists() and not cur.is_dir():
            raise LaunchError('OUTPUT_DIR_NONDIRECTORY')


def _check_sources() -> dict[str, str]:
    if _sha(HERE / 'verifier.py') != VERIFIER_SHA256:
        raise LaunchError('VERIFIER_SHA256_MISMATCH')
    if (_sha(HERE / 'launcher_child.py') != CHILD_SHA256
            or _sha(HERE / 'scope_keeper.sh') != KEEPER_SHA256):
        raise LaunchError('LAUNCHER_COMPONENT_DRIFT')
    if (_sha(Path('/usr/bin/bwrap')) != BWRAP_SHA256 or _sha(PYTHON) != PYTHON_SHA256
            or _sha(Path('/usr/bin/taskset')) != TASKSET_SHA256):
        raise LaunchError('RUNTIME_BINARY_DRIFT')
    for name, expected in RFC8785_HASHES.items():
        path = RUNTIME / 'rfc8785' / name
        if _safe(path) and _sha(path) != expected:
            raise LaunchError('RFC8785_DRIFT')
    for name, expected in RUNTIME_RECORD_HASHES.items():
        path = RUNTIME / name / 'RECORD'
        if _safe(path) and _sha(path) != expected:
            raise LaunchError('RUNTIME_DISTRIBUTION_DRIFT')
    required = tuple('backend/automl/v6/' + name for name in SOURCE_FILES)
    return verifier.verify_frozen_sources(FROZEN_MANIFEST, SNAPSHOT, required)


def _validate(policy: RunPolicy) -> dict[str, tuple[int, int, int, int]]:
    keys = {'pilot': {'receipt', 'records'}, 'type_b': {'bundle'}, 'probe': set()}
    if policy.mode not in keys or set(policy.inputs) != keys[policy.mode]:
        raise LaunchError('INPUT_ALLOWLIST')
    if policy.mode != 'probe' and policy.probe is not None:
        raise LaunchError('PROBE_NOT_ALLOWED')
    if policy.mode == 'probe' and policy.probe not in {'network', 'memory', 'timeout', 'output', 'interrupt', 'fs'}:
        raise LaunchError('UNKNOWN_PROBE')
    if not policy.run_id.isascii() or not policy.run_id.replace('_', '').replace('-', '').isalnum():
        raise LaunchError('RUN_ID_INVALID')
    if not (0 < policy.aggregate_max_bytes <= 1_153_707_406
            and 0 < policy.memory_max_bytes <= (2 << 30)
            and 0 < policy.timeout_seconds <= 600
            and 0 < policy.output_max_bytes <= (64 << 20)):
        raise LaunchError('RESOURCE_LIMIT_INVALID')
    if policy.mode == 'type_b' and (policy.memory_max_bytes > (1 << 30)
                                    or policy.timeout_seconds > 120 or policy.output_max_bytes > (64 << 20)):
        raise LaunchError('TYPE_B_RESOURCE_LIMIT')
    if policy.mode == 'pilot':
        if policy.synthetic_fixture:
            if policy.expected_oof is None or len(policy.expected_oof) != 2:
                raise LaunchError('SYNTHETIC_OOF_IDENTITY')
        elif policy.expected_oof is not None:
            raise LaunchError('HISTORICAL_OOF_OVERRIDE_FORBIDDEN')
    elif policy.expected_oof is not None or policy.synthetic_fixture:
        raise LaunchError('OOF_IDENTITY_NOT_APPLICABLE')
    _safe_output_path(policy.output_dir)
    total = 0
    identities = {}
    for key, item in policy.inputs.items():
        if type(item.max_bytes) is not int or item.max_bytes <= 0:
            raise LaunchError('FILE_BYTE_CAP_INVALID')
        identity = _safe(item.path)
        if identity[2] + 1 > item.max_bytes:
            raise LaunchError('FILE_BYTE_CAP')
        total += item.max_bytes
        identities[key] = identity
    if total > policy.aggregate_max_bytes:
        raise LaunchError('AGGREGATE_BYTE_CAP')
    return identities


def _stage_sources(destination: Path, hashes: dict[str, str]) -> Path:
    source = destination / 'source'
    for relative, expected in hashes.items():
        original = SNAPSHOT / relative
        _safe(original)
        target = source / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original, target, follow_symlinks=False)
        if _sha(target) != expected:
            raise LaunchError('STAGED_SOURCE_DRIFT')
    app = destination / 'app'
    app.mkdir()
    for name, expected in (('verifier.py', VERIFIER_SHA256), ('launcher_child.py', CHILD_SHA256),
                           ('scope_keeper.sh', KEEPER_SHA256)):
        shutil.copyfile(HERE / name, app / name, follow_symlinks=False)
        if _sha(app / name) != expected:
            raise LaunchError('STAGED_LAUNCHER_DRIFT')
    return source


def _bwrap(policy: RunPolicy, source: Path = SNAPSHOT, app: Path = HERE) -> list[str]:
    cmd = [
        '/usr/bin/bwrap', '--die-with-parent', '--unshare-net', '--unshare-pid',
        '--unshare-ipc', '--unshare-uts', '--size', str(1 << 20), '--tmpfs', '/',
        '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
        '--symlink', 'usr/bin', '/bin',
        '--ro-bind', '/usr', '/usr', '--ro-bind', str(RUNTIME), '/runtime',
        '--ro-bind', str(source), '/frozen', '--dir', '/app', '--dir', '/inputs',
        '--ro-bind', str(app / 'launcher_child.py'), '/app/launcher_child.py',
        '--ro-bind', str(app / 'verifier.py'), '/app/verifier.py',
        '--proc', '/proc', '--size', str(8192), '--tmpfs', '/dev',
        '--dev-bind', '/dev/null', '/dev/null', '--dev-bind', '/dev/zero', '/dev/zero',
        '--dev-bind', '/dev/random', '/dev/random', '--dev-bind', '/dev/urandom', '/dev/urandom',
        '--size', str(min(64 << 20, policy.output_max_bytes)), '--tmpfs', '/tmp',
        '--clearenv', '--setenv', 'HOME', '/tmp', '--setenv', 'TMPDIR', '/tmp',
        '--setenv', 'PYTHONPATH', '/app:/frozen:/runtime',
        '--setenv', 'LD_LIBRARY_PATH', '/runtime/numpy.libs:/runtime/scipy.libs:/runtime/scikit_learn.libs',
        '--setenv', 'PYTHONNOUSERSITE', '1', '--setenv', 'PYTHONDONTWRITEBYTECODE', '1',
        '--setenv', 'OMP_NUM_THREADS', '1', '--setenv', 'OPENBLAS_NUM_THREADS', '1',
        '--setenv', 'MKL_NUM_THREADS', '1', '--setenv', 'CUDA_VISIBLE_DEVICES', '',
        '--chdir', '/app',
    ]
    for key, item in sorted(policy.inputs.items()):
        cmd.extend(['--ro-bind', str(item.path), '/inputs/' + key])
    cmd.extend([str(PYTHON), '-S', '/app/launcher_child.py'])
    return cmd


def _property(unit: str, name: str) -> str:
    result = subprocess.run(['systemctl', '--user', 'show', '-P', name, unit],
                            capture_output=True, text=True, timeout=5, check=False)
    if result.returncode:
        raise LaunchError('SCOPE_PROPERTY_UNAVAILABLE')
    return result.stdout.strip()


def _scope_file(unit: str, name: str):
    relative = _property(unit, 'ControlGroup')
    if not relative.startswith('/user.slice/') or '..' in Path(relative).parts:
        raise LaunchError('CGROUP_IDENTITY')
    return (Path('/sys/fs/cgroup') / relative.lstrip('/') / name).open('rb')


def _read_cgroup(stream) -> dict[str, int]:
    stream.seek(0)
    values = {}
    for line in stream.read(4096).decode('ascii').splitlines():
        key, value = line.split()
        if not value.isdigit():
            raise LaunchError('CGROUP_COUNTER_INVALID')
        values[key] = int(value)
    return values


def _line(proc: subprocess.Popen[bytes], deadline: float, limit: int) -> bytes:
    assert proc.stdout is not None
    data = bytearray(getattr(proc, '_vixana_pending', b''))
    proc._vixana_pending = b''
    while time.monotonic() < deadline:
        if b'\n' in data:
            line, trailing = bytes(data).split(b'\n', 1)
            proc._vixana_pending = trailing
            if len(line) > limit:
                raise LaunchError('CHILD_OUTPUT_CAP')
            return line
        readable, _, _ = select.select([proc.stdout], [], [], min(0.2, max(0, deadline-time.monotonic())))
        if readable:
            part = os.read(proc.stdout.fileno(), min(4096, limit + 1 - len(data)))
            if not part:
                raise LaunchError('CHILD_EOF')
            data.extend(part)
            if len(data) > limit:
                raise LaunchError('CHILD_OUTPUT_CAP')
        if proc.poll() is not None:
            raise LaunchError('CHILD_EXITED')
    raise LaunchError('TIMEOUT')


def run_once(policy: RunPolicy) -> dict:
    """Run one exact policy. A claimed run ID is never released after a failure."""
    source_hashes = _check_sources()
    identities = _validate(policy)
    for binary in ('systemd-run', 'systemctl', 'bwrap'):
        if not shutil.which(binary):
            raise LaunchError('ISOLATION_BINARY_MISSING')
    policy.output_dir.mkdir(parents=True, exist_ok=True)
    claim = policy.output_dir / (policy.run_id + '.claimed')
    fd = os.open(claim, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.write(fd, b'ONE_SHOT_CLAIMED\n')
    os.fsync(fd)
    os.close(fd)
    unit_id = 'vixana-label-' + uuid.uuid4().hex[:12]
    unit = unit_id + '.scope'
    cpus = sorted(os.sched_getaffinity(0))
    if not cpus:
        raise LaunchError('CPU_AFFINITY_UNAVAILABLE')
    scope_prefix = [
        '/usr/bin/systemd-run', '--user', '--scope', '--unit=' + unit_id,
        '-p', 'MemoryAccounting=yes', '-p', 'MemoryMax=' + str(policy.memory_max_bytes),
        '-p', 'MemorySwapMax=0', '-p', 'CPUQuota=100%', '-p', 'AllowedCPUs=' + str(cpus[0]),
        '-p', 'TasksMax=32', '-p', 'OOMPolicy=continue',
    ]
    proc = None
    temp_path = None
    events_stream = None
    peak_stream = None
    stage_root = Path(tempfile.mkdtemp(prefix='vixana-label-stage-'))
    try:
        staged = _stage_sources(stage_root, source_hashes)
        command = scope_prefix + ['/usr/bin/taskset', '-c', str(cpus[0]),
                                  '/usr/bin/sh', str(stage_root / 'app' / 'scope_keeper.sh')] + _bwrap(policy, staged, stage_root / 'app')
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, start_new_session=True)
        deadline = time.monotonic() + policy.timeout_seconds
        if _line(proc, min(deadline, time.monotonic()+20), 64) != b'READY':
            raise LaunchError('CHILD_HANDSHAKE')
        if (_property(unit, 'MemoryMax') != str(policy.memory_max_bytes)
                or _property(unit, 'MemorySwapMax') != '0'
                or _property(unit, 'CPUQuotaPerSecUSec') != '1s'
                or _property(unit, 'AllowedCPUs') != str(cpus[0])):
            raise LaunchError('SCOPE_LIMIT_NOT_ENFORCED')
        events_stream = _scope_file(unit, 'memory.events')
        peak_stream = _scope_file(unit, 'memory.peak')
        for key, identity in identities.items():
            if _safe(policy.inputs[key].path) != identity:
                raise LaunchError('INPUT_IDENTITY_DRIFT')
        for relative, expected in source_hashes.items():
            if _sha(staged / relative) != expected:
                raise LaunchError('STAGED_SOURCE_DRIFT')
        contract = {
            'mode': policy.mode, 'keys': sorted(policy.inputs), 'caps': {k: v.max_bytes for k, v in policy.inputs.items()},
            'aggregate_cap': policy.aggregate_max_bytes, 'expected_oof': policy.expected_oof,
            'probe': policy.probe, 'synthetic_fixture': policy.synthetic_fixture,
        }
        assert proc.stdin is not None
        proc.stdin.write(json.dumps(contract, separators=(',', ':')).encode() + b'\n')
        proc.stdin.flush()
        try:
            line = _line(proc, deadline, min(policy.output_max_bytes, 1 << 20))
        except LaunchError as exc:
            if (policy.probe == 'memory' and events_stream is not None
                    and _read_cgroup(events_stream).get('oom_kill', 0) > 0):
                raise LaunchError('KERNEL_OOM_KILL_PROVEN') from exc
            raise
        result = json.loads(line)
        if not isinstance(result, dict) or result.get('status') != 'PASS_SYNTHETIC':
            if (policy.probe == 'memory' and events_stream is not None
                    and _read_cgroup(events_stream).get('oom_kill', 0) > 0):
                raise LaunchError('KERNEL_OOM_KILL_PROVEN')
            raise LaunchError('CHILD_VERDICT_FAIL')
        worker_exit = json.loads(_line(proc, deadline, 256))
        if worker_exit != {'event': 'WORKER_EXIT', 'code': 0}:
            raise LaunchError('CHILD_EXIT_NONZERO')
        for key, identity in identities.items():
            if _safe(policy.inputs[key].path) != identity:
                raise LaunchError('INPUT_IDENTITY_DRIFT')
        report = {
            'status': 'PASS_SYNTHETIC', 'mode': policy.mode, 'run_id': policy.run_id,
            'synthetic_fixture': policy.synthetic_fixture,
            'source_verified': True, 'scope_limits_verified': True,
            'input_sha256': result.get('input_sha256', {}), 'physical_bytes': result.get('physical_bytes', {}),
            'scientific_gates': result.get('scientific_gates', {}), 'probe_result': result.get('probe_result'),
            'historical_execution_authenticated': False, 'new_training_examples_admitted': 0,
            'memory_peak_bytes': int(peak_stream.read(64).decode('ascii').strip()) if peak_stream else None,
            'memory_events': _read_cgroup(events_stream) if events_stream else {},
        }
        proc.stdin.write(b'RELEASE\n')
        proc.stdin.flush()
        proc.stdin.close()
        if proc.wait(timeout=max(0.1, deadline-time.monotonic())):
            raise LaunchError('KEEPER_EXIT_NONZERO')
        encoded = json.dumps(report, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
        if len(encoded) > min(policy.output_max_bytes, 1 << 20):
            raise LaunchError('REPORT_OUTPUT_CAP')
        with tempfile.NamedTemporaryFile(dir=policy.output_dir, prefix=policy.run_id+'.', suffix='.tmp', delete=False) as stream:
            temp_path = Path(stream.name)
            stream.write(encoded + b'\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_path, policy.output_dir / (policy.run_id + '.json'))
        temp_path = None
        return report
    finally:
        if proc is not None and proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        subprocess.run(['systemctl', '--user', 'stop', unit], capture_output=True, timeout=5, check=False)
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        if events_stream is not None:
            events_stream.close()
        if peak_stream is not None:
            peak_stream.close()
        shutil.rmtree(stage_root, ignore_errors=True)
