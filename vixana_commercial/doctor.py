"""Read-only host observations; never runtime admission or production approval.

Recovered from the local-product doctor. No socket connections, commands,
container operations or application execution. Missing facts remain unknown.
"""
from __future__ import annotations

import os
from pathlib import Path
import platform
import re
import shutil
import stat


def _read(path):
    try:
        with Path(path).open() as stream:
            text = stream.read(1024 * 1024 + 1)
        return text if len(text) <= 1024 * 1024 else None
    except (OSError, UnicodeError):
        return None


def _result(name, status, details, **facts):
    return dict(check=name, status=status, details=details, **facts)


def check_privilege(*, uid=None):
    uid = os.geteuid() if uid is None else uid
    return _result('user_privilege', 'FAIL' if uid == 0 else 'INFO',
                   'Observed effective UID; this does not establish isolation.', uid=uid)


def check_platform(*, system=None, arch=None, kernel=None, os_release=None):
    system = platform.system() if system is None else system
    arch = platform.machine() if arch is None else arch
    kernel = platform.release() if kernel is None else kernel
    text = _read('/etc/os-release') if os_release is None else os_release
    values = {}
    for line in (text or '').splitlines():
        key, sep, value = line.partition('=')
        if sep and key in ('ID', 'VERSION_ID'):
            values[key] = value.strip('"\'')
    target = system == 'Linux' and arch == 'x86_64' and values == {'ID': 'ubuntu', 'VERSION_ID': '24.04'}
    return _result('platform', 'INFO', 'Platform identity only; no qualification is inferred.',
                   system=system, arch=arch, kernel=kernel,
                   distro=values.get('ID', 'unknown') + ' ' + values.get('VERSION_ID', 'unknown'),
                   role='HISTORICAL_TARGET_MATCH' if target else 'UNQUALIFIED_HOST')


def check_memory(*, meminfo=None):
    text = _read('/proc/meminfo') if meminfo is None else meminfo
    values = {}
    for line in (text or '').splitlines():
        match = re.fullmatch(r'(MemTotal|MemAvailable):\s+(\d+) kB\s*', line)
        if match:
            values[match[1]] = int(match[2]) * 1024
    total, available = values.get('MemTotal'), values.get('MemAvailable')
    known = total is not None and available is not None and available <= total
    return _result('memory', 'INFO' if known else 'WARN',
                   'Observed memory only; workload capacity is not qualified.',
                   total_bytes=total, available_bytes=available, observation_valid=known)


def check_cgroups(*, controllers=None):
    text = _read('/sys/fs/cgroup/cgroup.controllers') if controllers is None else controllers
    available = set((text or '').split())
    missing = sorted({'cpu', 'memory', 'pids'} - available)
    return _result('cgroups', 'WARN' if missing else 'INFO',
                   'Controller file observation does not prove delegation or enforcement.',
                   version=2 if text is not None else 'unknown',
                   controllers=sorted(available), missing_controllers=missing)


def _socket_present(path):
    try:
        return stat.S_ISSOCK(Path(path).lstat().st_mode)
    except OSError:
        return False


def check_runtime(*, uid=None, docker_binary=None, rootless_socket=None, system_socket=None):
    uid = os.geteuid() if uid is None else uid
    binary = shutil.which('docker') if docker_binary is None else docker_binary
    rootless = _socket_present(f'/run/user/{uid}/docker.sock') if rootless_socket is None else rootless_socket
    system = _socket_present('/var/run/docker.sock') if system_socket is None else system_socket
    return _result('runtime', 'INFO', 'Socket entries and binary location only; liveness and rootless isolation unverified.',
                   docker_binary=binary, rootless_socket_present=rootless,
                   system_socket_present=system, runtime_liveness='UNVERIFIED')


def check_storage(target_dir=None, *, mounts=None):
    target = Path(target_dir or Path.cwd()).resolve()
    text = _read('/proc/mounts') if mounts is None else mounts
    matches = []
    for line in (text or '').splitlines():
        fields = line.split()
        if len(fields) < 4:
            continue
        # proc mount names use octal escapes, including spaces and backslashes.
        mount = Path(re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), fields[1]))
        if mount.is_absolute() and (target == mount or mount in target.parents):
            matches.append((len(mount.parts), str(mount), fields[2], fields[3].split(',')))
    _, mountpoint, filesystem, options = max(matches, default=(0, None, 'unknown', []), key=lambda row: row[0])
    pquota = bool({'pquota', 'prjquota'} & set(options))
    return _result('storage', 'INFO' if matches else 'WARN',
                   'Mount options only; project quota assignment and enforcement unverified.',
                   filesystem=filesystem, mountpoint=mountpoint, project_quota_option=pquota,
                   mount_options=options)


def diagnose_host(target_dir=None):
    checks = [check_privilege(), check_platform(), check_memory(), check_cgroups(),
              check_runtime(), check_storage(target_dir)]
    overall = 'FAIL' if any(c['status'] == 'FAIL' for c in checks) else (
        'WARN' if any(c['status'] == 'WARN' for c in checks) else 'INFO')
    return {'overall': overall, 'environment_role': checks[1]['role'],
            'execution_authorized': False, 'checks': {c['check']: c for c in checks}}


def format_doctor_report(report):
    lines = ['VIXANA read-only host observations', f"Overall: {report['overall']}",
             f"Environment: {report['environment_role']}"]
    lines.extend(f"[{c['status']}] {name}: {c['details']}" for name, c in report['checks'].items())
    lines.append('Runtime liveness, containment and execution authorization are not established.')
    return '\n'.join(lines)
