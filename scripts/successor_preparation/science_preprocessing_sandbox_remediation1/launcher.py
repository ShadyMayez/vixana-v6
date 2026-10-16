"""Kernel-scoped, fixed-case synthetic preprocessing launcher.

This test-only launcher stages reviewed code, never mounts the project checkout,
and keeps the five-case campaign under one 300-second wall-clock deadline.
The remediation task invokes only --preflight; --campaign is reserved for the
later, separately reviewed scientific execution step.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import select
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Callable

from .snapshot import REPO, build_snapshot

CASES = ('standard', 'robust', 'categorical', 'duplicate_names', 'all_missing')
MEMORY_DELTA = 512 * 1024 * 1024
BOOTSTRAP_CAP = 1536 * 1024 * 1024
EVIDENCE_PATH = REPO / 'artifacts/runtime/preprocessing_sandbox_remediation1/preflight.json'
FIT_LEDGER_PATH = EVIDENCE_PATH.with_name('fit_attempts.jsonl')


def _check_binary(name: str) -> str:
    path = shutil.which(name)
    if not path or not Path(path).is_file():
        raise RuntimeError(f'Required isolation binary missing: {name}')
    return path


def _bwrap_command(snapshot: Path, mode: str, case: str | None = None) -> list[str]:
    source = snapshot / 'source'
    runtime = snapshot / 'runtime'
    system_lib64 = snapshot / 'system_lib64'
    if source.is_symlink() or runtime.is_symlink():
        raise RuntimeError('Snapshot mount root must not be a symlink')
    command = [
        _check_binary('bwrap'),
        '--die-with-parent', '--unshare-net', '--unshare-pid', '--unshare-ipc', '--unshare-uts',
        '--size', str(1024 * 1024), '--tmpfs', '/',
        '--dir', '/usr', '--dir', '/usr/bin', '--dir', '/opt',
        '--dir', '/sys', '--dir', '/sys/fs',
        '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
        '--ro-bind', '/usr/bin/python3.12', '/usr/bin/python3.12',
        '--ro-bind', str(system_lib64), '/usr/lib64',
        '--ro-bind', '/sys/fs/cgroup', '/sys/fs/cgroup',
        '--ro-bind', str(source), '/opt/vixana-source',
        '--ro-bind', str(runtime), '/opt/vixana-runtime',
        '--proc', '/proc',
        '--size', str(8192), '--tmpfs', '/dev',
        '--dev-bind', '/dev/null', '/dev/null',
        '--dev-bind', '/dev/zero', '/dev/zero',
        '--dev-bind', '/dev/random', '/dev/random',
        '--dev-bind', '/dev/urandom', '/dev/urandom',
        '--size', str(10 * 1024 * 1024), '--tmpfs', '/run',
        '--size', str(50 * 1024 * 1024), '--tmpfs', '/tmp',
        '--clearenv',
        '--setenv', 'HOME', '/tmp',
        '--setenv', 'TMPDIR', '/tmp',
        '--setenv', 'PYTHONPATH', '/opt/vixana-source:/opt/vixana-runtime',
        '--setenv', 'LD_LIBRARY_PATH', ':'.join(
            f'/opt/vixana-runtime/{name}' for name in
            ('numpy.libs', 'scipy.libs', 'scikit_learn.libs', 'pyarrow')
        ),
        '--setenv', 'PYTHONNOUSERSITE', '1',
        '--setenv', 'PYTHONDONTWRITEBYTECODE', '1',
        '--setenv', 'OPENBLAS_NUM_THREADS', '1',
        '--setenv', 'OMP_NUM_THREADS', '1',
        '--setenv', 'MKL_NUM_THREADS', '1',
        '--chdir', '/opt/vixana-source',
        '/usr/bin/python3.12', '-S',
        '/opt/vixana-source/scripts/successor_preparation/science_preprocessing_sandbox_remediation1/child.py',
        mode,
    ]
    if mode == '--case':
        if case not in CASES:
            raise ValueError('Only five fixed synthetic cases are allowed')
        command.append(case)
    elif mode != '--preflight' or case is not None:
        raise ValueError('Invalid fixed preprocessing mode')
    return command


def _systemctl(*args: str) -> str:
    completed = subprocess.run(['systemctl', '--user', *args], text=True,
                               capture_output=True, timeout=5, check=False)
    if completed.returncode:
        raise RuntimeError(f'systemctl {args[0]} failed: {completed.stderr.strip()}')
    return completed.stdout.strip()


def _cgroup_for(unit: str) -> Path:
    relative = _systemctl('show', '-P', 'ControlGroup', unit)
    if not relative.startswith('/user.slice/') or '..' in Path(relative).parts:
        raise RuntimeError('Transient scope has no trusted cgroup path')
    path = Path('/sys/fs/cgroup') / relative.lstrip('/')
    if not path.is_dir():
        raise RuntimeError('Transient scope cgroup is unavailable')
    return path


def _read_int(path: Path, name: str) -> int:
    raw = (path / name).read_text(encoding='ascii').strip()
    if not raw.isdigit():
        raise RuntimeError(f'Kernel cgroup control unavailable: {name}')
    return int(raw)


def _next_json_line(proc: subprocess.Popen[str], deadline: float) -> dict[str, object]:
    assert proc.stdout is not None
    while time.monotonic() < deadline:
        ready, _, _ = select.select([proc.stdout], [], [],
                                    min(0.2, max(0.0, deadline - time.monotonic())))
        if ready:
            line = proc.stdout.readline()
            if not line:
                break
            if len(line) > 200_000:
                raise RuntimeError('Child output exceeded bounded line size')
            try:
                parsed = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict) and 'status' in parsed:
                return parsed
        if proc.poll() is not None:
            break
    detail = ''
    if proc.poll() is not None and proc.stderr is not None:
        detail = proc.stderr.read(4000)
    raise RuntimeError(f'Timed out or exited before child evidence was received: {detail[-1000:]}')


def _run_one(snapshot: Path, mode: str, deadline: float, case: str | None = None,
             on_fit_started: Callable[[str], None] | None = None) -> dict[str, object]:
    if deadline - time.monotonic() < 15:
        raise TimeoutError('Insufficient time remains in aggregate campaign deadline')
    unit_id = f'vixana-preproc-{uuid.uuid4().hex[:12]}'
    unit_name = f'{unit_id}.scope'
    command = [
        _check_binary('systemd-run'), '--user', '--scope', f'--unit={unit_id}',
        '-p', 'MemoryAccounting=yes', '-p', f'MemoryMax={BOOTSTRAP_CAP}',
        '-p', 'MemorySwapMax=0', '-p', 'TasksMax=128', '-p', 'OOMPolicy=continue',
        *_bwrap_command(snapshot, mode, case),
    ]
    host_net = os.readlink('/proc/self/ns/net')
    host_pid = os.readlink('/proc/self/ns/pid')
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, bufsize=1,
                            close_fds=True, pass_fds=())
    evidence: dict[str, object] | None = None
    cgroup: Path | None = None
    try:
        bootstrap = _next_json_line(proc, min(deadline, time.monotonic() + 60))
        if bootstrap.get('status') != 'BOOTSTRAP_DONE':
            raise RuntimeError(f'Child bootstrap failed: {bootstrap}')
        cgroup = _cgroup_for(unit_name)
        if (_read_int(cgroup, 'memory.max') != BOOTSTRAP_CAP
                or _read_int(cgroup, 'memory.swap.max') != 0
                or _read_int(cgroup, 'pids.max') > 128):
            raise RuntimeError('Initial kernel scope limits differ from policy')
        baseline = _read_int(cgroup, 'memory.current')
        if baseline <= 0:
            raise RuntimeError('Cgroup baseline memory unavailable')
        target = baseline + MEMORY_DELTA
        _systemctl('set-property', '--runtime', unit_name, f'MemoryMax={target}')
        if _read_int(cgroup, 'memory.max') != target or _read_int(cgroup, 'memory.swap.max') != 0:
            raise RuntimeError('Dynamic kernel memory or swap readback mismatch')
        assert proc.stdin is not None
        proc.stdin.write('PROCEED\n')
        proc.stdin.flush()
        if mode == '--case':
            ready = _next_json_line(proc, deadline)
            if ready != {'status': 'FIT_READY', 'case': case}:
                raise RuntimeError(f'Fixed case did not reach the approved fit boundary: {ready}')
            if on_fit_started is None:
                raise RuntimeError('Fixed case lacks a durable fit-attempt recorder')
            on_fit_started(case)
            proc.stdin.write('FIT_COMMIT\n')
            proc.stdin.flush()
            started = _next_json_line(proc, deadline)
            if started != {'status': 'FIT_STARTED', 'case': case}:
                raise RuntimeError(f'Fixed case did not confirm fit start: {started}')
        evidence = _next_json_line(proc, deadline)
        if evidence.get('status') != ('PASS_NO_FIT_PREFLIGHT' if mode == '--preflight' else 'CASE_RESULT'):
            raise RuntimeError(f'Child rejected isolation or fixed case: {evidence}')
        if mode == '--preflight' and (evidence.get('fit_invocations_started') != 0
                                      or evidence.get('fit_trap_installed') is not True):
            raise RuntimeError('No-fit preflight did not prove its fit exclusion')
        isolated = evidence.get('isolation')
        if not isinstance(isolated, dict):
            raise RuntimeError('Child isolation evidence missing')
        if (isolated.get('memory_max') != target or isolated.get('memory_swap_max') != 0
                or isolated.get('net_namespace') == host_net
                or isolated.get('pid_namespace') == host_pid
                or isolated.get('pids_max', 129) > 128):
            raise RuntimeError('Child did not inherit the verified kernel scope or namespaces')
        evidence['supervisor'] = {
            'unit': unit_name, 'baseline_memory_bytes': baseline,
            'enforced_memory_max_bytes': target, 'host_net_namespace': host_net,
            'host_pid_namespace': host_pid,
            'source_snapshot_sha256': hashlib.sha256(
                (snapshot / 'source/source_manifest.json').read_bytes()).hexdigest(),
        }
        proc.wait(timeout=max(0.0, deadline - time.monotonic()))
        if proc.returncode != 0:
            raise RuntimeError(f'Sandbox process exited {proc.returncode}')
        return evidence
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
        try:
            _systemctl('stop', unit_name)
        except RuntimeError:
            pass
        if evidence is not None:
            state = _systemctl('show', '-P', 'ActiveState', unit_name)
            absent = cgroup is None or not cgroup.exists()
            evidence['cleanup'] = {'scope_active_state': state, 'cgroup_absent': absent}
            if state not in ('inactive', 'failed') or not absent:
                raise RuntimeError('Preprocessing scope did not clean up fully')


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--preflight', action='store_true')
    parser.add_argument('--campaign', action='store_true')
    parser.add_argument('--approval-step')
    args = parser.parse_args()
    if args.preflight == args.campaign:
        parser.error('Choose exactly one fixed mode')
    if args.campaign and args.approval_step != 'VIXANA_V6_SCIENCE_PREPROCESSING_STATEFUL1':
        parser.error('Fixed owner-approved campaign step must be explicit')
    if args.preflight and args.approval_step is not None:
        parser.error('No-fit preflight accepts no fit authorization')
    # Reserve 30 seconds of the approved 300 for scope cleanup and evidence I/O.
    deadline = time.monotonic() + 270.0
    with tempfile.TemporaryDirectory(prefix='vixana-preproc-snapshot-') as location:
        snapshot = Path(location)
        source_manifest = build_snapshot(snapshot)
        inventory = {
            'source_file_count': len(source_manifest),
            'runtime_file_count': sum(1 for p in (snapshot / 'runtime').rglob('*') if p.is_file()),
            'system_library_names': sorted(p.name for p in (snapshot / 'system_lib64').glob('*.so*')),
            'snapshot_bytes': sum(p.stat().st_size for p in snapshot.rglob('*') if p.is_file()),
        }
        if args.preflight:
            evidence = _run_one(snapshot, '--preflight', deadline)
            evidence['source_manifest'] = source_manifest
            evidence['snapshot_inventory'] = inventory
        else:
            previous = json.loads(EVIDENCE_PATH.read_text(encoding='utf-8'))
            if (previous.get('status') != 'PASS_NO_FIT_PREFLIGHT'
                    or previous.get('cleanup', {}).get('cgroup_absent') is not True
                    or previous.get('source_manifest') != source_manifest):
                raise RuntimeError('Reviewed no-fit preflight does not match current source snapshot')
            _run_one(snapshot, '--preflight', deadline)
            results = []
            attempts = []
            FIT_LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
            with FIT_LEDGER_PATH.open('x', encoding='utf-8') as ledger:
                ledger.write(json.dumps({'step_id': args.approval_step,
                                         'source_snapshot_sha256': previous['supervisor']['source_snapshot_sha256']}) + '\n')
                ledger.flush()
                os.fsync(ledger.fileno())

                def record_started(case_id: str) -> None:
                    attempts.append(case_id)
                    ledger.write(json.dumps({'fit_started': case_id}, sort_keys=True) + '\n')
                    ledger.flush()
                    os.fsync(ledger.fileno())

                try:
                    for case in CASES:
                        results.append(_run_one(snapshot, '--case', deadline, case,
                                                on_fit_started=record_started))
                    evidence = {'status': 'CAMPAIGN_COMPLETED', 'case_results': results,
                                'fit_invocations_started': len(attempts)}
                except BaseException as exc:
                    evidence = {'status': 'CAMPAIGN_STOPPED', 'case_results': results,
                                'fit_invocations_started': len(attempts),
                                'error': f'{type(exc).__name__}: {exc}'}
                    output_path = EVIDENCE_PATH.with_name('campaign.json')
                    output_path.write_text(json.dumps(evidence, sort_keys=True, indent=2) + '\n', encoding='utf-8')
                    raise
    output_path = (EVIDENCE_PATH if args.preflight else
                   EVIDENCE_PATH.with_name('campaign.json'))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(evidence, sort_keys=True, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'status': evidence['status'], 'evidence_path': str(output_path)}))


if __name__ == '__main__':
    main()

