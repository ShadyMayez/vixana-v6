#!/usr/bin/env python3
"""VIXANA Gate 6: *disposable VM only* marker-based systemd-run reproducer.

No VIXANA worker, signing, model-fitting, privileged production host actions.
Use `python3 repro.py selftest` outside a VM for harmless structural checks.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import signal
import shutil
import stat
import subprocess
import sys
import time
import uuid

PROTECTED_MACHINE_ID = '1c21f35cb3e7416e8af468e069409c65'
MARKER_PATH = Path('/etc/vixana-repro-lab/armed.json')
DEFAULT_PROFILE = Path(__file__).resolve().parent / 'profile.example.json'
CASE_NAMES = (
    'direct_plain',
    'nested_plain',
    'nested_wait',
    'nested_pipe',
    'nested_wait_pipe',
    'nested_wait_pipe_devnull',
    'nested_wait_pipe_inherit',
    'nested_wait_pipe_restricted',
    'nested_wait_pipe_delegated',
)
# Strictly constrain properties to systemd hardening/resource fields we need to compare.
ALLOWED_PROPERTIES = frozenset({
    'User', 'Group', 'NoNewPrivileges', 'CapabilityBoundingSet',
    'AmbientCapabilities', 'SupplementaryGroups', 'PrivateNetwork',
    'PrivateTmp', 'RestrictAddressFamilies', 'ProtectHome',
    'ProtectSystem', 'ProtectControlGroups', 'Delegate',
    'DelegateSubgroup', 'BindPaths', 'RuntimeDirectory', 'RuntimeDirectoryMode',
    'MemoryMax', 'MemorySwapMax', 'OOMPolicy',
    'TasksMax', 'CPUQuota', 'RuntimeMaxSec', 'TimeoutStopSec',
    'KillMode', 'UMask', 'SystemCallFilter',
})
LAB_BIND_PATH_TEMPLATE = (
    '/sys/fs/cgroup/system.slice/{UNIT}.service:'
    '/run/vixana-gate6-probe/cgroup'
)
MAX_BYTES = 32768
MAX_SECONDS = 25


def machine_id():
    return Path('/etc/machine-id').read_text(encoding='ascii').strip()


def command_result(argv, *, timeout=8, input_data=None, stdio='pipes', limit=MAX_BYTES):
    """Bound captured output *during* execution, not only after completion."""
    start = time.monotonic()
    env = dict(os.environ, LC_ALL='C')
    if stdio != 'pipes':
        stream = subprocess.DEVNULL if stdio == 'devnull' else None
        try:
            proc = subprocess.run(argv, stdin=stream, stdout=stream, stderr=stream,
                                  timeout=timeout, env=env, start_new_session=True)
            return {'status': 'completed', 'returncode': proc.returncode,
                    'duration_ms': int((time.monotonic() - start) * 1000)}
        except subprocess.TimeoutExpired:
            return {'status': 'timeout', 'timeout_s': timeout}
        except (OSError, subprocess.SubprocessError) as exc:
            return {'status': 'error', 'error_type': type(exc).__name__,
                    'error': str(exc)[:1000]}
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env=env, start_new_session=True)
    except (OSError, subprocess.SubprocessError) as exc:
        return {'status': 'error', 'error_type': type(exc).__name__,
                'error': str(exc)[:1000]}
    # Closing stdin now provides a real inherited pipe with EOF to systemd-run.
    if input_data:
        # This harness never sends nonempty input to the program under test.
        raise ValueError('Nonempty subprocess input is not supported')
    proc.stdin.close()
    out = {'stdout': bytearray(), 'stderr': bytearray()}
    lengths = {'stdout': 0, 'stderr': 0}
    hashes = {'stdout': hashlib.sha256(), 'stderr': hashlib.sha256()}
    sel = selectors.DefaultSelector()
    for name in out:
        stream = getattr(proc, name)
        os.set_blocking(stream.fileno(), False)
        sel.register(stream, selectors.EVENT_READ, name)
    timed_out = False
    try:
        while sel.get_map() or proc.poll() is None:
            if time.monotonic() - start >= timeout:
                timed_out = True
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                break
            for key, _ in sel.select(timeout=0.15):
                name = key.data
                try:
                    block = os.read(key.fileobj.fileno(), 65536)
                except BlockingIOError:
                    continue
                if not block:
                    sel.unregister(key.fileobj)
                    key.fileobj.close()
                    continue
                hashes[name].update(block)
                lengths[name] += len(block)
                if len(out[name]) < limit:
                    out[name].extend(block[:limit-len(out[name])])
        proc.wait(timeout=2)
    finally:
        sel.close()
        for name in out:
            stream = getattr(proc, name)
            if not stream.closed:
                stream.close()
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=2)
    result = {
        'status': 'timeout' if timed_out else 'completed',
        'duration_ms': int((time.monotonic() - start) * 1000),
    }
    if timed_out:
        result['timeout_s'] = timeout
    else:
        result['returncode'] = proc.returncode
    for name in out:
        result[name] = out[name].decode('utf-8', 'replace')
        result[name + '_bytes'] = lengths[name]
        result[name + '_sha256'] = hashes[name].hexdigest()
        result[name + '_truncated'] = lengths[name] > limit
    return result


def vm_detected():
    try:
        p = subprocess.run(['systemd-detect-virt', '--vm', '--quiet'],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
        return p.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def assert_fedora_44():
    try:
        release = Path('/etc/os-release').read_text()
    except OSError:
        raise RuntimeError('Cannot establish VM operating system identity.')
    vals = dict(re.findall(r'^([A-Z_]+)=["\']?([^"\'\n]+)', release, re.M))
    if vals.get('ID') != 'fedora' or vals.get('VERSION_ID') != '44':
        raise RuntimeError('Requires a disposable Fedora 44 guest.')


def assert_guest_controls():
    """Require the disposable guest's SELinux and cgroup baseline."""
    try:
        selinux = Path('/sys/fs/selinux/enforce').read_text().strip()
        controllers = set(Path('/sys/fs/cgroup/cgroup.controllers')
                          .read_text().strip().split())
    except OSError as exc:
        raise RuntimeError('SELinux or unified cgroup-v2 controls unavailable') from exc
    if selinux != '1':
        raise RuntimeError('Disposable Fedora guest must have SELinux Enforcing')
    if not {'cpu', 'memory', 'pids'}.issubset(controllers):
        raise RuntimeError('Disposable Fedora guest requires cpu/memory/pids cgroup-v2 controllers')


def assert_disposable_vm():
    if os.geteuid() != 0:
        raise RuntimeError('Root is required INSIDE the disposable VM only.')
    if not vm_detected():
        raise RuntimeError('Refusing to run: virtualization as a VM not detected.')
    assert_fedora_44()
    mid = machine_id()
    if mid == PROTECTED_MACHINE_ID:
        raise RuntimeError('Refusing to run: protected Fedora machine ID detected.')
    assert_guest_controls()
    if not MARKER_PATH.is_file():
        raise RuntimeError('Not armed: use arm command inside disposable VM only.')
    payload = json.loads(MARKER_PATH.read_text())
    if payload.get('machine_id') != mid or payload.get('purpose') != 'VIXANA_DISPOSABLE_MARKER_ONLY':
        raise RuntimeError('Lab marker does not bind this VM and purpose.')
    if MARKER_PATH.stat().st_uid != 0 or stat.S_IMODE(MARKER_PATH.stat().st_mode) != 0o600:
        raise RuntimeError('Lab marker must be root-owned mode 0600.')
    if Path('/proc/1/comm').read_text().strip() != 'systemd':
        raise RuntimeError('PID 1 is not systemd.')
    return mid


def arm(ack):
    if ack != 'I_AM_IN_A_DISPOSABLE_FEDORA_VM':
        raise RuntimeError('Explicit disposable-VM acknowledgement missing.')
    if os.geteuid() != 0 or not vm_detected():
        raise RuntimeError('Do not arm outside a disposable virtual machine as root.')
    assert_fedora_44()
    mid = machine_id()
    if mid == PROTECTED_MACHINE_ID:
        raise RuntimeError('Protected host machine ID: refusing to arm.')
    assert_guest_controls()
    if Path('/proc/1/comm').read_text().strip() != 'systemd':
        raise RuntimeError('PID 1 is not systemd.')
    MARKER_PATH.parent.mkdir(parents=True, exist_ok=True)
    if MARKER_PATH.exists():
        raise RuntimeError('Marker already exists: no overwrites.')
    fd = os.open(MARKER_PATH, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump({'purpose': 'VIXANA_DISPOSABLE_MARKER_ONLY', 'machine_id': mid}, f)
    print('Disposable VM armed for marker-only experiments. Machine ID:', mid)


def read_profile(path):
    data = json.loads(Path(path).read_text())
    if sorted(data.keys()) != ['parent_properties', 'worker_properties']:
        raise ValueError('Profile requires only parent_properties and worker_properties.')
    for group in ('parent_properties', 'worker_properties'):
        if not isinstance(data[group], dict):
            raise ValueError(f'{group} must be a dictionary')
        for key, value in data[group].items():
            if key not in ALLOWED_PROPERTIES or not isinstance(value, str):
                raise ValueError(f'Unsupported property {key!r}')
            if len(value) > 100 or any(c in value for c in '\r\n\x00'):
                raise ValueError('Invalid property value')
            if key == 'BindPaths' and (
                    group != 'parent_properties' or value != LAB_BIND_PATH_TEMPLATE):
                raise ValueError('Only the exact lab parent cgroup BindPaths template is allowed')
    return data


def case_properties(case, profile):
    if case in ('nested_wait_pipe_restricted', 'nested_wait_pipe_delegated'):
        parent = dict(profile['parent_properties'])
        worker = dict(profile['worker_properties'])
        if case == 'nested_wait_pipe_restricted':
            parent.pop('Delegate', None)
            parent.pop('DelegateSubgroup', None)
        return parent, worker
    return {}, {}


def unit_id(run_id, case, tag):
    return f'vixana-repro-{run_id}-{case}-{tag}'.replace('_', '-')


def property_args(properties, *, unit=None):
    args = []
    for key, value in sorted(properties.items()):
        if '{UNIT}' in value:
            if (unit is None or not re.fullmatch(
                    r'vixana-repro-[0-9a-f]{8}-[a-z0-9-]+-p', unit)):
                raise ValueError(f'{key} requires an exact generated lab parent unit identity')
            value = value.replace('{UNIT}', unit)
        args += ['-p', f'{key}={value}']
    return args


# Worker does NOT run VIXANA code; harmless marker reporting selected properties.
MARKER_CODE = '''import os,json,re,stat\n\
def get(key):\n\
 try:\n\
  s=open('/proc/self/status').read()\n\
  m=re.search(r'^'+re.escape(key)+r':\\s*(.*)$',s,re.M)\n\
  return m.group(1) if m else None\n\
 except OSError:return None\n\
def fdinfo(n):\n\
 try:\n\
  s=os.fstat(n); v=os.readlink('/proc/self/fd/'+str(n))\n\
  typ='pipe' if v.startswith('pipe:') else 'socket' if v.startswith('socket:') else 'other'\n\
  return {'type':typ,'mode':stat.S_IFMT(s.st_mode)}\n\
 except OSError:return {'type':'closed'}\n\
print('VIXANA_LAB_MARKER:'+json.dumps({'uid':os.getuid(),'gid':os.getgid(),'no_new_privs':get('NoNewPrivs'),'cap_eff':get('CapEff'),'cgroup':open('/proc/self/cgroup').read().strip()[:512],'stdio':[fdinfo(i) for i in range(3)]},sort_keys=True),flush=True)\n'''


def build_worker_command(case, run_id, profile, *, prefix=None):
    _, worker_props = case_properties(case, profile)
    args = ['/usr/bin/systemd-run', '--collect', f'--unit={unit_id(run_id, case, "w")}']
    args += property_args(worker_props)
    if case != 'nested_plain' and case != 'direct_plain':
        if case not in ('nested_pipe',):
            args += ['--wait']
        if case != 'nested_wait':
            args += ['--pipe']
    args += ['/usr/bin/python3', '-c', MARKER_CODE]
    return (prefix or []) + args


def fd_snapshot():
    result = {}
    for n in (0, 1, 2):
        try:
            val = os.readlink(f'/proc/self/fd/{n}')
            result[str(n)] = ('pipe' if val.startswith('pipe:') else
                              'socket' if val.startswith('socket:') else 'other')
        except OSError:
            result[str(n)] = 'closed'
    return result


def inside_parent(case, run_id, profile_path, strace=False):
    assert_disposable_vm()
    profile = read_profile(profile_path)
    stdio = 'pipes'
    if case == 'nested_wait_pipe_devnull':
        stdio = 'devnull'
    if case == 'nested_wait_pipe_inherit':
        stdio = 'inherit'
    prefix = []
    # strace is optional and may be incompatible with certain service restrictions.
    if strace and shutil.which('strace'):
        prefix = ['strace', '-f', '-ttt', '-yy', '-e',
                  'trace=sendmsg,recvmsg,connect,close', '-s', '80']
    cmd = build_worker_command(case, run_id, profile, prefix=prefix)
    details = {'parent_fd_types': fd_snapshot(), 'case': case, 'argv': cmd[:12],
               'result': command_result(cmd, timeout=MAX_SECONDS, stdio=stdio)}
    print('VIXANA_LAB_INNER_RESULT:' + json.dumps(details, sort_keys=True), flush=True)


def vm_inventory():
    files = {
        'os_release': '/etc/os-release',
        'pid1_comm': '/proc/1/comm',
        'selinux_enforce': '/sys/fs/selinux/enforce',
        'cgroup_fs': '/sys/fs/cgroup/cgroup.controllers',
    }
    out = {}
    for key, path in files.items():
        try:
            out[key] = Path(path).read_text()[:2048]
        except OSError:
            out[key] = 'UNAVAILABLE'
    for key, argv in {
        'systemd_version': ['systemctl', '--version'],
        'systemd_rpm': ['rpm', '-q', 'systemd', 'selinux-policy-targeted'],
        'selinux_mode': ['getenforce'],
        'virtualization': ['systemd-detect-virt'],
        'uname': ['uname', '-a'],
    }.items():
        out[key] = command_result(argv, timeout=4)
    return out


def bound_query(argv, timeout=8):
    return command_result(argv, timeout=timeout, limit=MAX_BYTES)


def cleanup_lab_units(run_id, case):
    """Stop only this matrix case's named units and return every command result."""
    results = []
    for tag in ('w', 'p'):
        unit = unit_id(run_id, case, tag) + '.service'
        try:
            result = bound_query(['/usr/bin/systemctl', 'stop', unit], timeout=5)
        except Exception as exc:
            result = {'status': 'error', 'error_type': type(exc).__name__,
                      'error': str(exc)[:500]}
        results.append({'unit': unit, 'result': result})
    return results


def execute_lab_case(cmd, run_id, case, case_path, started, since):
    """Capture diagnostics and always attempt exact-unit cleanup, preserving errors."""
    outcome = None
    evidence = None
    collection_error = None
    command_error = None
    cleanup = []
    finished = dt.datetime.now().astimezone()
    try:
        outcome = command_result(cmd, timeout=MAX_SECONDS + 8)
        finished = dt.datetime.now().astimezone()
        until = (finished + dt.timedelta(seconds=4)).strftime('%Y-%m-%d %H:%M:%S')
        try:
            evidence = capture_case_logs(run_id, case, since, until)
        except Exception as exc:
            collection_error = {'type': type(exc).__name__, 'message': str(exc)[:500]}
    except Exception as exc:
        command_error = {'type': type(exc).__name__, 'message': str(exc)[:500]}
    finally:
        cleanup = cleanup_lab_units(run_id, case)
        finished = dt.datetime.now().astimezone()
        write_json(case_path, {
            'case': case, 'command': cmd, 'started': started.isoformat(),
            'finished': finished.isoformat(), 'outcome': outcome,
            'command_error': command_error, 'evidence': evidence,
            'collection_error': collection_error, 'cleanup': cleanup,
            'qualification': 'NOT_APPLICABLE_LAB_ONLY',
        })
    return outcome


def capture_case_logs(run_id, case, start_time, end_time):
    units = [unit_id(run_id, case, 'w') + '.service']
    if case != 'direct_plain':
        units.insert(0, unit_id(run_id, case, 'p') + '.service')
    result = {'units': {}}
    for unit in units:
        result['units'][unit] = {
            'journal': bound_query(['journalctl', '--no-pager', '-b', '-u', unit,
                                    '--since', start_time, '--until', end_time,
                                    '-n', '120', '-o', 'short-iso-precise']),
            'unit_show': bound_query(['systemctl', 'show', unit,
                                      '-p', 'LoadState', '-p', 'Result',
                                      '-p', 'ExecMainCode', '-p', 'ExecMainStatus',
                                      '-p', 'ActiveState', '-p', 'MainPID']),
        }
    result['pid1_journal'] = bound_query([
        'journalctl', '--no-pager', '-b', '_PID=1',
        '--since', start_time, '--until', end_time,
        '-n', '140', '-o', 'short-iso-precise'])
    if shutil.which('ausearch'):
        # Under LC_ALL=C, ausearch expects month/day/year local date plus local time.
        audit_start = dt.datetime.fromisoformat(start_time.replace(' ', 'T')).strftime('%m/%d/%y %H:%M:%S')
        audit_end = dt.datetime.fromisoformat(end_time.replace(' ', 'T')).strftime('%m/%d/%y %H:%M:%S')
        result['avc_audit'] = bound_query(['ausearch', '-m', 'AVC,USER_AVC,SELINUX_ERR',
                                           '-ts', *audit_start.split(' '),
                                           '-te', *audit_end.split(' ')], timeout=8)
    else:
        result['avc_audit'] = {'status': 'unavailable', 'reason': 'ausearch not installed'}
    return result


def write_json(path, content):
    path.write_text(json.dumps(content, indent=2, sort_keys=True) + '\n')
    os.chmod(path, 0o600)


def run_matrix(output, profile_path, cases, strace=False):
    vmid = assert_disposable_vm()
    profile = read_profile(profile_path)
    output = Path(output).resolve()
    if output.exists():
        raise RuntimeError('Refusing to overwrite an existing output directory.')
    # Limit absolute output location to VM-specific root-controlled staging.
    if not (str(output).startswith('/var/tmp/vixana-repro-') or
            str(output).startswith('/root/vixana-repro-')):
        raise RuntimeError('Output must start /var/tmp/vixana-repro- or /root/vixana-repro-.')
    output.mkdir(mode=0o700, parents=True)
    run_id = uuid.uuid4().hex[:8]
    metadata = {
        'run_id': run_id, 'machine_id': vmid,
        'profile_sha256': hashlib.sha256(Path(profile_path).read_bytes()).hexdigest(),
        'profile_is_unverified_example': Path(profile_path).resolve() == DEFAULT_PROFILE,
        'host_comparability_verified': False,
        'system': vm_inventory(), 'cases': list(cases),
        'production_host_executed': False,
    }
    write_json(output / 'inventory.json', metadata)
    script_path = str(Path(__file__).resolve())
    for case in cases:
        start = dt.datetime.now().astimezone()
        since = (start - dt.timedelta(seconds=3)).strftime('%Y-%m-%d %H:%M:%S')
        if case == 'direct_plain':
            cmd = build_worker_command(case, run_id, profile)
        else:
            parent_props, _ = case_properties(case, profile)
            cmd = ['/usr/bin/systemd-run', '--wait', '--pipe', '--collect',
                   f'--unit={unit_id(run_id, case, "p")}']
            cmd += property_args(parent_props, unit=unit_id(run_id, case, 'p'))
            cmd += ['/usr/bin/python3', script_path, '_inner',
                    '--case', case, '--run-id', run_id, '--profile', str(Path(profile_path).resolve())]
            if strace:
                cmd += ['--strace']
        outcome = execute_lab_case(cmd, run_id, case, output / (case + '.json'), start, since)
        print(case, outcome['status'] if outcome else 'unavailable',
              outcome.get('returncode', 'n/a') if outcome else 'n/a', flush=True)
    print('Evidence:', output)
    print('No causal inference is automatic. Compare failures and worker-marker evidence.')


def cli():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest='command', required=True)
    sub.add_parser('selftest')
    arm_p = sub.add_parser('arm')
    arm_p.add_argument('--ack', required=True)
    run_p = sub.add_parser('run')
    run_p.add_argument('--output', required=True)
    run_p.add_argument('--profile', default=str(DEFAULT_PROFILE))
    run_p.add_argument('--cases', default=','.join(CASE_NAMES))
    run_p.add_argument('--strace', action='store_true')
    inner_p = sub.add_parser('_inner', help=argparse.SUPPRESS)
    inner_p.add_argument('--case', required=True, choices=CASE_NAMES)
    inner_p.add_argument('--run-id', required=True)
    inner_p.add_argument('--profile', required=True)
    inner_p.add_argument('--strace', action='store_true')
    args = ap.parse_args()
    if args.command == 'selftest':
        assert len(CASE_NAMES) == len(set(CASE_NAMES))
        read_profile(DEFAULT_PROFILE)
        print('PASS: matrix definitions and profile structure')
    elif args.command == 'arm':
        arm(args.ack)
    elif args.command == '_inner':
        inside_parent(args.case, args.run_id, args.profile, args.strace)
    else:
        cases = args.cases.split(',')
        if not cases or len(cases) != len(set(cases)) or not set(cases).issubset(CASE_NAMES):
            ap.error('--cases must be a unique comma-separated subset of the built-in cases')
        run_matrix(args.output, args.profile, cases, args.strace)


if __name__ == '__main__':
    try:
        cli()
    except (ValueError, RuntimeError, OSError, json.JSONDecodeError) as exc:
        print('BLOCKED:', exc, file=sys.stderr)
        sys.exit(2)
