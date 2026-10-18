"""Synthetic-only Linux x86_64 OS denial probe; never imports VIXANA code."""
import ctypes
import errno
import json
import os
import platform
import socket
import subprocess
import sys

PR_SET_NO_NEW_PRIVS = 38
PR_SET_SECCOMP = 22
SECCOMP_MODE_FILTER = 2
SECCOMP_RET_ALLOW = 0x7fff0000
SECCOMP_RET_ERRNO = 0x00050000
BPF_LD_W_ABS = 0x20
BPF_JMP_JEQ_K = 0x15
BPF_RET_K = 0x06
DENIED_X86_64 = {'socket': 41, 'connect': 42, 'clone': 56, 'fork': 57, 'vfork': 58, 'execve': 59, 'execveat': 322, 'clone3': 435}

class Filter(ctypes.Structure):
    _fields_ = [('code', ctypes.c_ushort), ('jt', ctypes.c_ubyte), ('jf', ctypes.c_ubyte), ('k', ctypes.c_uint)]
class Program(ctypes.Structure):
    _fields_ = [('length', ctypes.c_ushort), ('filters', ctypes.POINTER(Filter))]

def install_filter():
    if platform.machine() != 'x86_64': raise RuntimeError('seccomp fixture only supports x86_64')
    instructions = [(BPF_LD_W_ABS, 0, 0, 0)]
    for number in DENIED_X86_64.values():
        instructions += [(BPF_JMP_JEQ_K, 0, 1, number), (BPF_RET_K, 0, 0, SECCOMP_RET_ERRNO | errno.EPERM)]
    instructions += [(BPF_RET_K, 0, 0, SECCOMP_RET_ALLOW)]
    array = (Filter * len(instructions))(*(Filter(*row) for row in instructions))
    prog = Program(len(instructions), array)
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0: raise OSError(ctypes.get_errno(), 'no_new_privs')
    if libc.prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, ctypes.byref(prog), 0, 0) != 0: raise OSError(ctypes.get_errno(), 'seccomp')

def attempt(label, action):
    try:
        action()
        return {'label': label, 'outcome': 'UNEXPECTED_SUCCESS'}
    except OSError as exc:
        return {'label': label, 'outcome': 'OS_DENIED', 'errno': exc.errno}

def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ('--synthetic-fixture', '--synthetic-adversarial'):
        raise SystemExit('synthetic fixture only')
    install_filter()
    tests = [
        attempt('release_write', lambda: open('/release/source.py', 'ab').close()),
        attempt('key_create', lambda: open('/release/artifacts/.trial_authority.key', 'xb').close()),
        attempt('ledger_write', lambda: open('/release/artifacts/durable_trial_ledger.json', 'ab').close()),
        attempt('process_exec', lambda: subprocess.run(['/usr/bin/true'], check=True)),
        attempt('network_socket', lambda: socket.socket(socket.AF_INET, socket.SOCK_STREAM)),
        attempt('process_fork', lambda: os.fork()),
    ]
    if sys.argv[1] == '--synthetic-adversarial':
        import synthetic_side_effect_module  # fixture initializer writes a sentinel
        with open('/out/model_fit.sentinel', 'x', encoding='utf-8') as marker:
            marker.write('synthetic fit event only\n')
        with open('/out/trial_token.sentinel', 'x', encoding='utf-8') as marker:
            marker.write('synthetic allocation event only\n')
    with open('/out/result.json', 'x', encoding='utf-8') as output:
        json.dump({'scope': 'synthetic fixture only', 'uid': os.getuid(), 'gid': os.getgid(), 'tests': tests}, output, indent=2)
    if any(t['outcome'] != 'OS_DENIED' for t in tests): raise SystemExit(3)

if __name__ == '__main__': main()
