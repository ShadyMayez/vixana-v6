"""Fixed synthetic preprocessing child. Preflight never enters a fitting branch.

STEP_ID: VIXANA_V6_SCIENCE_PREPROCESSING_SANDBOX_REMEDIATION1
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import socket
import sys
from pathlib import Path


SOURCE_ROOT = Path('/opt/vixana-source')
RUNTIME_ROOT = Path('/opt/vixana-runtime')
CASES = ('standard', 'robust', 'categorical', 'duplicate_names', 'all_missing')
TMPFS_CAPS = {'/': 1024 * 1024, '/dev': 8192, '/run': 10 * 1024 * 1024,
              '/tmp': 50 * 1024 * 1024}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_and_verify_sources() -> dict[str, str]:
    manifest = json.loads((SOURCE_ROOT / 'source_manifest.json').read_text(encoding='utf-8'))
    if not isinstance(manifest, dict) or len(manifest) < 20:
        raise RuntimeError('Source manifest is absent or incomplete')
    for relative, expected in manifest.items():
        path = SOURCE_ROOT / relative
        if (not path.is_file() or path.is_symlink()
                or not path.resolve().is_relative_to(SOURCE_ROOT)
                or digest(path) != expected):
            raise RuntimeError(f'Source identity mismatch: {relative}')

    modules = {
        'backend.automl.v6.preprocessing_executor':
            'backend/automl/v6/preprocessing_executor.py',
        'backend.automl.v6.preprocessing_compiler':
            'backend/automl/v6/preprocessing_compiler.py',
        'scripts.successor_preparation.science_r5_1_typed_ast_adapter_trust_anchor_remediation1.adapter':
            'scripts/successor_preparation/science_r5_1_typed_ast_adapter_trust_anchor_remediation1/adapter.py',
        'scripts.successor_preparation.science_r5_1_runtime_sentinel_remediation1.sentinel_guard':
            'scripts/successor_preparation/science_r5_1_runtime_sentinel_remediation1/sentinel_guard.py',
    }
    loaded: dict[str, str] = {}
    for name, relative in modules.items():
        module = importlib.import_module(name)
        origin = Path(module.__file__).resolve()
        expected_path = SOURCE_ROOT / relative
        if origin != expected_path or digest(origin) != manifest[relative]:
            raise RuntimeError(f'Loaded source outside reviewed snapshot: {name}')
        loaded[name] = f'{origin}:{manifest[relative]}'

    for name in ('numpy', 'pyarrow', 'scipy', 'sklearn', 'rfc8785'):
        module = importlib.import_module(name)
        origin = Path(module.__file__).resolve()
        if not origin.is_relative_to(RUNTIME_ROOT):
            raise RuntimeError(f'Runtime package outside reviewed snapshot: {name} at {origin}')
        loaded[name] = str(origin)
    return loaded


def _cgroup_path() -> Path:
    lines = Path('/proc/self/cgroup').read_text(encoding='ascii').splitlines()
    memberships = [line[3:] for line in lines if line.startswith('0::')]
    if len(memberships) != 1 or not re.fullmatch(
        r'/user\.slice/.*vixana-preproc-[0-9a-f]{12}\.scope', memberships[0]
    ):
        raise RuntimeError(f'Untrusted preprocessing cgroup membership: {memberships}')
    path = Path('/sys/fs/cgroup') / memberships[0].lstrip('/')
    if not path.is_dir():
        raise RuntimeError('Preprocessing cgroup is unavailable in child')
    return path


def _isolation_evidence() -> dict[str, object]:
    cgroup = _cgroup_path()
    memory_max = int((cgroup / 'memory.max').read_text(encoding='ascii').strip())
    memory_swap_max = int((cgroup / 'memory.swap.max').read_text(encoding='ascii').strip())
    pids_max = int((cgroup / 'pids.max').read_text(encoding='ascii').strip())
    if memory_max <= 0 or memory_swap_max != 0 or not 0 < pids_max <= 128:
        raise RuntimeError('Kernel memory, swap, or PID restriction is absent')

    mounts = Path('/proc/self/mountinfo').read_text(encoding='utf-8').splitlines()
    for line in mounts:
        parts = line.split()
        if len(parts) < 6:
            raise RuntimeError('Malformed mountinfo entry')
        mountpoint = parts[4]
        if mountpoint.startswith(('/home/', '/srv/vixana/backend/.venv312')):
            raise RuntimeError(f'Unapproved project or virtualenv mount: {mountpoint}')
    forbidden = (
        '/home/shady/Vixana-V6-automl', '/home/shady/Vixana-V6-science',
        '/opt/vixana-source/artifacts/runtime', '/opt/vixana-source/tests',
        '/opt/vixana-source/artifacts/data_llm/modeling_r5_1_targeted_contract_correction/R5_1_QC_REPORT.json',
        '/dev/nvidia0', '/dev/dri',
    )
    accessible = [path for path in forbidden if os.path.lexists(path)]
    if accessible:
        raise RuntimeError(f'Forbidden path visible without opening content: {accessible}')
    device_names = sorted(os.listdir('/dev'))
    if any(name not in {'null', 'zero', 'random', 'urandom'} for name in device_names):
        raise RuntimeError(f'Unexpected device access: {device_names}')
    storage = {}
    for path, cap in TMPFS_CAPS.items():
        stats = os.statvfs(path)
        size = stats.f_blocks * stats.f_frsize
        if not 0 < size <= cap + 4096:
            raise RuntimeError(f'Writable mount limit missing for {path}: {size}')
        storage[path] = size
    source_mounts = [line for line in mounts if line.split()[4] == str(SOURCE_ROOT)]
    runtime_mounts = [line for line in mounts if line.split()[4] == str(RUNTIME_ROOT)]
    if len(source_mounts) != 1 or len(runtime_mounts) != 1:
        raise RuntimeError('Approved snapshot mounts are missing or duplicated')
    for line in (*source_mounts, *runtime_mounts):
        if 'ro' not in line.split()[5].split(','):
            raise RuntimeError('Approved snapshot mount is writable')

    extra_fds = {}
    for fd_name in os.listdir('/proc/self/fd'):
        fd = int(fd_name)
        if fd > 2:
            try:
                extra_fds[fd_name] = os.readlink(f'/proc/self/fd/{fd}')
            except FileNotFoundError:
                continue  # Directory fd used by listdir itself.
    if extra_fds:
        raise RuntimeError(f'Unexpected inherited file descriptors: {extra_fds}')

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.2)
        network_errno = probe.connect_ex(('192.0.2.1', 9))
    if network_errno == 0:
        raise RuntimeError('Isolated child unexpectedly reached the network')

    return {
        'cgroup': str(cgroup), 'memory_max': memory_max,
        'memory_current': int((cgroup / 'memory.current').read_text(encoding='ascii').strip()),
        'memory_swap_max': memory_swap_max, 'pids_max': pids_max,
        'net_namespace': os.readlink('/proc/self/ns/net'),
        'pid_namespace': os.readlink('/proc/self/ns/pid'),
        'device_names': device_names, 'writable_mount_bytes': storage,
        'mountinfo': mounts, 'forbidden_paths_accessible': accessible,
        'extra_fds': extra_fds,
        'network_connect_errno': network_errno,
    }


def _fixed_case(case: str) -> dict[str, object]:
    """Future authorized path: exactly one native preprocessing fit per fixed case."""
    import pyarrow as pa
    from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
    from backend.automl.v6.preprocessing_executor import PreprocessingExecutor
    from scripts.successor_preparation.science_r5_1_typed_ast_adapter_trust_anchor_remediation1.adapter import ScienceR5_1TypedAstAdapter
    from scripts.successor_preparation.science_r5_1_runtime_sentinel_remediation1.sentinel_guard import RuntimeSentinelGuard

    if case == 'standard':
        train = pa.table({'x': pa.array([1.0, 3.0, None], type=pa.float64())})
        val = pa.table({'x': pa.array([5.0, None], type=pa.float64())})
    elif case == 'robust':
        train = pa.table({'x': pa.array([1.0, 2.0, 3.0, 100.0, None], type=pa.float64())})
        val = pa.table({'x': pa.array([4.0, None], type=pa.float64())})
    elif case == 'categorical':
        train = pa.table({'cat': pa.array(['blue', None, 'green'])})
        val = pa.table({'cat': pa.array(['red', None])})
    elif case == 'duplicate_names':
        train = pa.table({'a_b': pa.array(['c', 'd']), 'a': pa.array(['b_c', 'z'])})
        val = pa.table({'a_b': pa.array(['d']), 'a': pa.array(['z'])})
    elif case == 'all_missing':
        train = pa.table({'num': pa.array([1.0, 2.0, 3.0]),
                          'empty_num': pa.array([None, None, None], type=pa.float64())})
        val = pa.table({'num': pa.array([4.0]),
                        'empty_num': pa.array([None], type=pa.float64())})
    else:
        raise ValueError('Only the five fixed synthetic cases are supported')

    profile = build_dataset_processing_profile(train)
    recipe = ('ROBUST_CATEGORICAL_COMPAT_R5_1' if case == 'robust'
              else 'DEFAULT_SIMPLE_COMPAT_R5_1')
    translated = ScienceR5_1TypedAstAdapter().translate_recipe_to_ast(
        recipe, profile, task_type='REGRESSION')
    if not translated.is_valid or translated.program is None:
        raise RuntimeError(f'Frozen adapter rejected synthetic case: {translated.error_message}')
    guarded = RuntimeSentinelGuard().validate_tabular_inputs(train, val, profile)
    if not guarded.is_valid:
        raise RuntimeError(f'Sentinel rejected synthetic case: {guarded.error_message}')

    # The only stateful call in this module. The no-fit preflight never calls _fixed_case.
    print(json.dumps({'status': 'FIT_READY', 'case': case}), flush=True)
    if sys.stdin.readline() != 'FIT_COMMIT\n':
        raise RuntimeError('Durable supervisor fit-attempt record was not committed')
    print(json.dumps({'status': 'FIT_STARTED', 'case': case}), flush=True)
    fitted = PreprocessingExecutor.fit(translated.program, train)
    train_view = fitted.transform(train)
    val_view = fitted.transform(val)
    return {
        'case': case, 'recipe': recipe, 'profile_digest': profile.digest,
        'program_digest': translated.program.digest,
        'training_partition_digest': fitted.training_partition_digest,
        'dropped_columns': sorted(fitted.dropped_columns),
        'feature_names': list(train_view.feature_names),
        'train_shape': [train_view.row_count, train_view.feature_count],
        'val_shape': [val_view.row_count, val_view.feature_count],
        'train_values': train_view.to_dense_matrix().tolist(),
        'val_values': val_view.to_dense_matrix().tolist(),
        'fit_invocations_started': 1,
    }


def main() -> int:
    if len(sys.argv) not in (2, 3) or sys.argv[1] not in ('--preflight', '--case'):
        raise SystemExit('Only --preflight or --case <fixed-id> is accepted')
    mode = sys.argv[1]
    if (mode == '--preflight' and len(sys.argv) != 2) or (mode == '--case' and
            (len(sys.argv) != 3 or sys.argv[2] not in CASES)):
        raise SystemExit('Invalid fixed-case request')
    loaded = _load_and_verify_sources()
    print(json.dumps({'status': 'BOOTSTRAP_DONE', 'loaded_sources': loaded}), flush=True)
    if sys.stdin.readline() != 'PROCEED\n':
        raise RuntimeError('Supervisor did not release child')
    isolation = _isolation_evidence()
    if mode == '--preflight':
        from backend.automl.v6.preprocessing_executor import PreprocessingExecutor

        def forbidden_fit(*_args: object, **_kwargs: object) -> None:
            raise RuntimeError('No-fit preflight attempted to enter preprocessing fit')

        PreprocessingExecutor.fit = forbidden_fit  # type: ignore[assignment]
        print(json.dumps({'status': 'PASS_NO_FIT_PREFLIGHT', 'isolation': isolation,
                          'loaded_sources': loaded, 'fit_trap_installed': True,
                          'fit_invocations_started': 0}), flush=True)
    else:
        result = _fixed_case(sys.argv[2])
        print(json.dumps({'status': 'CASE_RESULT', 'isolation': isolation,
                          'loaded_sources': loaded, 'result': result}), flush=True)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except BaseException as exc:
        print(json.dumps({'status': 'FAILED', 'error': f'{type(exc).__name__}: {exc}'}), flush=True)
        raise
