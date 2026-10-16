"""Native, unprivileged Stage 2 generated-only qualification launcher.

No arbitrary command, path, input bytes, credentials, or real ingestion entry.
Not an isolation boundary against a hostile process sharing the user's UID.
"""
import fcntl
import json
import math
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import time
import uuid

MEMORY_BYTES = 512 * 1024 * 1024
TASKS = 16
OUTPUT_BYTES = 32768
MODES = ('probe', 'rice', 'maximum', 'csv', 'timeout_probe', 'output_probe')


def host_preflight():
    fields = dict(line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())
    available_kib = int(fields['MemAvailable'].split()[0])
    pressure = Path('/proc/pressure/memory').read_text()
    averages = {}
    for line in pressure.splitlines():
        kind, *items = line.split()
        averages[kind] = float(dict(item.split('=') for item in items)['avg10'])
    if available_kib < 1536 * 1024 or set(averages) != {'some', 'full'}:
        raise RuntimeError('HOST_HEADROOM_UNQUALIFIED')
    if any(not math.isfinite(v) or v < 0 or v > 1.0 for v in averages.values()):
        raise RuntimeError('HOST_PSI_UNQUALIFIED')
    return {'available_kib': available_kib, 'memory_psi_avg10': averages}


def kernel_evidence(unit, parent_net):
    # Verify this process is in precisely the requested fresh scope.
    lines = Path('/proc/self/cgroup').read_text().splitlines()
    unified = [line[3:] for line in lines if line.startswith('0::')]
    if len(unified) != 1 or Path(unified[0]).name != unit:
        raise RuntimeError('CGROUP_IDENTITY_UNQUALIFIED')
    cg = Path('/sys/fs/cgroup') / unified[0].lstrip('/')
    evidence = {name: (cg / name).read_text().strip() for name in
                ('memory.max', 'memory.swap.max', 'cpu.max', 'pids.max', 'cgroup.procs')}
    expected = {'memory.max': str(MEMORY_BYTES), 'memory.swap.max': '0',
                'cpu.max': '100000 100000', 'pids.max': str(TASKS)}
    if any(evidence[k] != v for k, v in expected.items()):
        raise RuntimeError('EFFECTIVE_LIMITS_UNQUALIFIED:' + json.dumps(evidence))
    if str(os.getpid()) not in evidence['cgroup.procs'].split():
        raise RuntimeError('CGROUP_MEMBERSHIP_UNQUALIFIED')
    net = os.readlink('/proc/self/ns/net')
    if net == parent_net:
        raise RuntimeError('NETWORK_NAMESPACE_UNQUALIFIED')
    interfaces = [line.split(':')[0].strip() for line in Path('/proc/net/dev').read_text().splitlines()[2:]]
    routes = Path('/proc/net/route').read_text().splitlines()
    route_entries = [line for line in routes if line.strip() and not line.startswith('Iface')]
    if interfaces != ['lo'] or route_entries:
        raise RuntimeError('NETWORK_ROUTES_UNQUALIFIED')
    return dict(evidence, cgroup_path=str(cg), pid=os.getpid(), network_namespace=net,
                parent_network_namespace=parent_net, interfaces=interfaces)


def child(mode, unit, parent_net):
    evidence = kernel_evidence(unit, parent_net)
    safety = host_preflight()
    if mode == 'timeout_probe':
        time.sleep(3)  # Sleeping only, never a CPU stress test.
    elif mode == 'output_probe':
        for _ in range(64):
            os.write(1, b'x' * 1024)  # 64 KiB finite output, no unbounded producer.
    result = None
    if mode in ('rice', 'maximum', 'csv'):
        from .generated import GeneratorSpec, qualify_generated
        from .profile import QualificationProfile
        spec = GeneratorSpec() if mode == 'rice' else (
            GeneratorSpec(10000, 50, 0) if mode == 'maximum' else GeneratorSpec(500, 5, 0, 'CSV'))
        profile = QualificationProfile(source_bytes=1280 * 1024) if mode == 'maximum' else QualificationProfile()
        result = qualify_generated(spec, profile)
    cg = Path(evidence['cgroup_path'])
    evidence['memory.peak'] = (cg / 'memory.peak').read_text().strip()
    evidence['memory.events'] = (cg / 'memory.events').read_text().strip()
    print(json.dumps({'kernel': evidence, 'host': safety, 'qualification': result}), flush=True)


def _ctl(*args):
    return subprocess.run(['systemctl', '--user', *args], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, timeout=3, text=True)


def run_native(mode='probe', timeout=30.0):
    if mode not in MODES or type(timeout) not in (float, int) or not 0.25 <= timeout <= 30:
        raise ValueError('INVALID_NATIVE_QUALIFICATION_REQUEST')
    host = host_preflight()
    unit = 'vixana-stage2-' + uuid.uuid4().hex + '.scope'
    runtime = Path('/run/user') / str(os.getuid())
    fd = os.open(runtime / 'vixana-stage2-qualification.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return _run_locked(mode, timeout, host, unit)
    finally:
        os.close(fd)


def _run_locked(mode, timeout, host, unit):
    command = ['systemd-run', '--user', '--scope', '--quiet', '--unit=' + unit,
               '-p', 'MemoryMax=512M', '-p', 'MemorySwapMax=0', '-p', 'TasksMax=16',
               '-p', 'CPUQuota=100%', '-p', 'CPUQuotaPeriodSec=100ms', '-p', 'RuntimeMaxSec=30s',
               'unshare', '-U', '-n', sys.executable, '-m', __name__,
               '--child', mode, unit, os.readlink('/proc/self/ns/net')]
    # __name__ is __main__ when invoked as a CLI; always use the real module name.
    command[command.index('-m') + 1] = 'backend.automl.v6.stage2_governance.native'
    env = os.environ.copy()
    env.update(OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', MKL_NUM_THREADS='1')
    start = time.monotonic()
    output = bytearray()
    reason = None
    proc = None
    cleanup = False
    try:
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                start_new_session=True, env=env, cwd=Path(__file__).resolve().parents[4])
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ)
            while selector.get_map():
                if time.monotonic() - start >= timeout:
                    reason = 'WALL_TIMEOUT'
                    break
                for key, _ in selector.select(0.05):
                    chunk = os.read(key.fd, 4096)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        continue
                    room = OUTPUT_BYTES - len(output)
                    output.extend(chunk[:room])
                    if len(chunk) > room:
                        reason = 'PARENT_OUTPUT_LIMIT'
                        break
                if reason:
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
            if proc is not None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait(timeout=3)
                proc.stdout.close()
            _ctl('reset-failed', unit)
            state = _ctl('show', unit, '-p', 'ActiveState', '-p', 'ControlGroup').stdout
            cleanup = 'ActiveState=inactive' in state and 'ControlGroup=\n' in state
    text = output.decode('utf-8', errors='replace')
    result = {'mode': mode, 'unit': unit, 'command': command, 'host_preflight': host,
              'returncode': proc.returncode, 'wall_seconds': time.monotonic() - start,
              'output_bytes': len(output), 'output': text, 'cleanup_verified': cleanup,
              'status': reason or ('NATIVE_EXECUTION_PASSED' if proc.returncode == 0 else 'NATIVE_EXECUTION_UNQUALIFIED')}
    if not cleanup:
        result['status'] = 'CLEANUP_UNQUALIFIED'
    return result


if __name__ == '__main__':
    if len(sys.argv) == 5 and sys.argv[1] == '--child':
        if sys.argv[2] not in MODES:
            raise SystemExit('INVALID_MODE')
        child(*sys.argv[2:])
    else:
        print(json.dumps(run_native(sys.argv[1] if len(sys.argv) > 1 else 'probe'), indent=2))
