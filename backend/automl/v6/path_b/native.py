"""Non-privileged native feasibility probe; not real-data execution authority."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

from backend.automl.v6.stage1_operational.sandbox import check_host_memory_safety


def qualify_no_fit():
    started = time.monotonic()
    receipt = {'scope': 'SYNTHETIC_ONLY', 'mode': 'no_fit', 'memory_max': 67108864,
               'swap_max': 0, 'tasks_max': 16, 'cpu_percent': 100, 'deadline_seconds': 5,
               'worker_started': None, 'memory_peak_bytes': None, 'cpu_usage_nsec': None,
               'cleanup_verified': False}
    safe, reason = check_host_memory_safety()
    if not safe:
        return dict(receipt, status='BLOCKED_HOST_PRESSURE', reason=reason)
    unit = 'vixana-path-b-probe-' + uuid.uuid4().hex + '.service'
    receipt['unit'] = unit
    worker = Path(__file__).with_name('worker.py').resolve()
    command = ['systemd-run', '--user', '--wait', '--pipe', '--quiet', '--unit=' + unit,
               '-p', 'MemoryMax=64M', '-p', 'MemorySwapMax=0', '-p', 'TasksMax=16',
               '-p', 'CPUQuota=100%', '-p', 'RuntimeMaxSec=5s', '-p', 'TimeoutStopSec=0.001s', '-p', 'KillSignal=SIGKILL',
               '-p', 'KillMode=control-group', '-p', 'MemoryAccounting=yes',
               '-p', 'CPUAccounting=yes', '-p', 'RemainAfterExit=yes',
               '-p', 'NoNewPrivileges=yes', '-p', 'LimitCORE=0']
    for name in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
        command += ['--setenv=' + name + '=1']
    # Network isolation is inherited by imports and descendants, before Python starts.
    command += ['unshare', '-U', '-n', sys.executable, str(worker)]
    try:
        run = subprocess.run(command, input=json.dumps({'scope': 'SYNTHETIC_ONLY', 'mode': 'no_fit'}),
                             capture_output=True, text=True, timeout=7)
        receipt.update(exit_code=run.returncode, stdout=run.stdout[:8192], stderr=run.stderr[:8192])
        shown = subprocess.run(['systemctl', '--user', 'show', unit,
            '--property=Result,ExecMainStatus,MemoryPeak,CPUUsageNSec,TasksCurrent,ControlGroup,ActiveState'],
            capture_output=True, text=True, timeout=2)
        props = dict(line.split('=', 1) for line in shown.stdout.splitlines() if '=' in line)
        receipt['systemd'] = props
        for prop, field in [('MemoryPeak', 'memory_peak_bytes'), ('CPUUsageNSec', 'cpu_usage_nsec')]:
            if props.get(prop, '').isdigit():
                receipt[field] = int(props[prop])
        receipt['worker_started'] = True if 'NO_FIT_PASS' in run.stdout else None
        receipt['status'] = 'NO_FIT_PASS' if run.returncode == 0 and 'NO_FIT_PASS' in run.stdout else 'NO_FIT_FAILED'
    except (OSError, subprocess.TimeoutExpired) as exc:
        receipt.update(status='NATIVE_PROBE_BLOCKED', reason=str(exc))
    finally:
        subprocess.run(['systemctl', '--user', 'stop', unit], capture_output=True, timeout=3)
        after = subprocess.run(['systemctl', '--user', 'show', unit,
            '--property=ActiveState,TasksCurrent,ControlGroup'], capture_output=True, text=True, timeout=2)
        receipt['cleanup_properties'] = after.stdout.strip()
        receipt['cleanup_verified'] = ('ActiveState=inactive' in after.stdout or 'ActiveState=failed' in after.stdout) and (
            'ControlGroup=\n' in after.stdout or after.stdout.endswith('ControlGroup=\n'))
        subprocess.run(['systemctl', '--user', 'reset-failed', unit], capture_output=True, timeout=2)
        gone = subprocess.run(['systemctl', '--user', 'show', unit, '--property=LoadState'],
                              capture_output=True, text=True, timeout=2)
        receipt['unit_removed'] = 'LoadState=not-found' in gone.stdout
    receipt['controller_elapsed_seconds'] = time.monotonic() - started
    return receipt

if __name__ == '__main__':
    print(json.dumps(qualify_no_fit(), indent=2))
