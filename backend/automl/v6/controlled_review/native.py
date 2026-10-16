"""Fixed synthetic staged-file native test harness; no arbitrary input/command API."""
import errno
import fcntl
import json
import os
from pathlib import Path
import resource
import selectors
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from backend.automl.v6.stage2_governance.common import TestAuthority, GovernanceError
from backend.automl.v6.stage2_governance.generated import GeneratorSpec
from backend.automl.v6.stage2_governance.native import host_preflight, _ctl
from .staging import create_generated_stage
from .interface import make_test_evidence, arm_runtime, review_synthetic
from .linux import restrict_filesystem

MODES = ('review', 'rice', 'modified', 'kernel_failure', 'timeout', 'output')
MAX_OUTPUT = 32768


def child(mode, unit, parent_net, scratch):
    spec = GeneratorSpec() if mode == 'rice' else GeneratorSpec(500, 5, 0)
    stage = create_generated_stage(spec, _scratch_parent=scratch)
    key = Ed25519PrivateKey.generate()
    authority = TestAuthority('synthetic-test-only:controlled-review', key.public_key().public_bytes_raw())
    acquired, auth = make_test_evidence(stage, authority, key)
    del key  # No signer needed in the isolated parser.
    outside = Path(stage._temp.name) / 'outside-decoy.txt'
    outside.write_text('synthetic outside decoy')
    inside_write = stage.root / 'write-decoy.txt'
    inside_write.write_text('synthetic writable decoy')
    link = stage.root / 'escape.txt'
    link.symlink_to(outside)
    leaked_fd = os.open(outside, os.O_RDONLY)
    if mode == 'kernel_failure':
        try:
            restrict_filesystem(-1, -1)  # Real kernel EBADF; no mocked rejection.
        except GovernanceError as exc:
            print(json.dumps({'status': 'KERNEL_SETUP_REJECTED', 'code': exc.code, 'parser_executed': False}), flush=True)
            os._exit(0)
        raise RuntimeError('INVALID_KERNEL_RULE_ACCEPTED')
    if mode == 'modified':
        source = stage.root / stage.source_name
        source.chmod(0o600)
        with source.open('r+b') as file:
            file.write(b'%')
    evidence = arm_runtime(stage, unit, parent_net)
    denials = {}
    for label, path, flags in [('outside_read', outside, os.O_RDONLY),
                                ('symlink_outside_read', link, os.O_RDONLY),
                                ('staging_write', inside_write, os.O_WRONLY)]:
        try:
            fd = os.open(path, flags)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EPERM):
                raise
            denials[label] = exc.errno
        else:
            os.close(fd)
            raise RuntimeError('LANDLOCK_BYPASS:' + label)
    try:
        os.read(leaked_fd, 1)
    except OSError as exc:
        if exc.errno != errno.EBADF:
            raise
        denials['inherited_data_fd_closed'] = exc.errno
    else:
        raise RuntimeError('INHERITED_FD_BYPASS')
    # Exactly one small descendant: exercise inherited restriction, never stress.
    pid = os.fork()
    if pid == 0:
        try:
            os.open(outside, os.O_RDONLY)
        except PermissionError:
            os._exit(0)
        os._exit(7)
    _, status = os.waitpid(pid, 0)
    if status != 0:
        raise RuntimeError('DESCENDANT_LANDLOCK_BYPASS')
    denials['descendant_outside_read'] = 'EACCES'
    if mode == 'timeout':
        time.sleep(3)
    if mode == 'output':
        for _ in range(64):
            os.write(1, b'x' * 1024)
    try:
        result = review_synthetic(stage, acquired, auth, authority)
    except GovernanceError as exc:
        result = {'status': 'REVIEW_REJECTED', 'code': exc.code, 'new_training_examples_admitted': 0}
    print(json.dumps({'kernel_and_filesystem': evidence, 'actual_denials': denials, 'review': result,
                      'rss_highwater_kib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}), flush=True)
    # Parent owns the scratch tree and removes it after scope teardown. Landlock
    # correctly prohibits filesystem cleanup writes by this child.
    os._exit(0)


def run_native_review(mode='review', timeout=30.0):
    if mode not in MODES or type(timeout) not in (int, float) or not 0.25 <= timeout <= 30:
        raise ValueError('INVALID_CONTROLLED_REVIEW_REQUEST')
    host = host_preflight()
    unit = 'vixana-review-' + uuid.uuid4().hex + '.scope'
    lock_fd = os.open(f'/run/user/{os.getuid()}/vixana-stage2-qualification.lock',
                      os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with tempfile.TemporaryDirectory(prefix='vixana-review-run-', dir='/tmp') as scratch:
            result = _run(mode, timeout, unit, scratch, host)
        result['scratch_removed'] = not Path(scratch).exists()
        return result
    finally:
        os.close(lock_fd)


def _run(mode, timeout, unit, scratch, host):
    command = ['systemd-run', '--user', '--scope', '--quiet', '--unit=' + unit,
               '-p', 'MemoryMax=512M', '-p', 'MemorySwapMax=0', '-p', 'TasksMax=16',
               '-p', 'CPUQuota=100%', '-p', 'CPUQuotaPeriodSec=100ms', '-p', 'RuntimeMaxSec=30s',
               'unshare', '-U', '-n', sys.executable, '-m', 'backend.automl.v6.controlled_review.native',
               '--child', mode, unit, os.readlink('/proc/self/ns/net'), scratch]
    env = os.environ.copy()
    env.update(OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', MKL_NUM_THREADS='1', PYTHONDONTWRITEBYTECODE='1')
    output = bytearray()
    start = time.monotonic()
    reason = None
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            start_new_session=True, cwd=Path(__file__).resolve().parents[4], env=env)
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ)
            while selector.get_map() and reason is None:
                if time.monotonic() - start >= timeout:
                    reason = 'WALL_TIMEOUT'
                    break
                for key, _ in selector.select(0.05):
                    data = os.read(key.fd, 4096)
                    if not data:
                        selector.unregister(key.fileobj)
                        continue
                    room = MAX_OUTPUT - len(output)
                    output.extend(data[:room])
                    if len(data) > room:
                        reason = 'PARENT_OUTPUT_LIMIT'
                        break
        if reason is None:
            try:
                proc.wait(timeout=max(0.01, timeout - (time.monotonic() - start)))
            except subprocess.TimeoutExpired:
                reason = 'WALL_TIMEOUT'
    finally:
        try:
            _ctl('stop', unit)
        finally:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            proc.wait(timeout=3)
            proc.stdout.close()
            _ctl('reset-failed', unit)
            state = _ctl('show', unit, '-p', 'ActiveState', '-p', 'ControlGroup').stdout
    cleanup = 'ActiveState=inactive' in state and 'ControlGroup=\n' in state
    return {'mode': mode, 'unit': unit, 'command': command, 'host_preflight': host,
            'returncode': proc.returncode, 'wall_seconds': time.monotonic() - start,
            'output_bytes': len(output), 'output': output.decode(errors='replace'), 'cleanup_verified': cleanup,
            'status': 'CLEANUP_UNQUALIFIED' if not cleanup else reason or
            ('NATIVE_PATH_EXECUTED' if proc.returncode == 0 else 'NATIVE_PATH_UNQUALIFIED')}


if __name__ == '__main__':
    if len(sys.argv) == 6 and sys.argv[1] == '--child':
        if sys.argv[2] not in MODES:
            raise SystemExit('INVALID_MODE')
        child(*sys.argv[2:])
    else:
        print(json.dumps(run_native_review(sys.argv[1] if len(sys.argv)>1 else 'review'), indent=2))
