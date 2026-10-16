"""Fail-closed Linux openat2 and Landlock wrappers for a single-threaded child."""
import ctypes
import os
import platform
from pathlib import Path
from backend.automl.v6.stage2_governance.common import GovernanceError, require

_libc = ctypes.CDLL(None, use_errno=True)
_libc.syscall.restype = ctypes.c_long
_active_pid = None


class OpenHow(ctypes.Structure):
    _fields_ = [('flags', ctypes.c_uint64), ('mode', ctypes.c_uint64), ('resolve', ctypes.c_uint64)]


class Ruleset(ctypes.Structure):
    _fields_ = [('fs', ctypes.c_uint64), ('net', ctypes.c_uint64), ('scoped', ctypes.c_uint64)]


class PathRule(ctypes.Structure):
    _layout_ = 'ms'  # Explicit packed 12-byte u64/i32 layout, no bitfields.
    _pack_ = 1
    _fields_ = [('allowed', ctypes.c_uint64), ('fd', ctypes.c_int32)]


def _call(number, *args):
    require(platform.machine() in ('x86_64', 'aarch64'), 'UNSUPPORTED_SYSCALL_ARCH')
    result = _libc.syscall(ctypes.c_long(number), *args)
    if result < 0:
        raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
    return result


def open_beneath(root_fd, name, flags=os.O_RDONLY):
    require(type(root_fd) is int and root_fd >= 0, 'INVALID_ROOT_FD')
    require(type(name) is str and 0 < len(name) <= 160 and '\x00' not in name,
            'INVALID_RELATIVE_PATH')
    require(not name.startswith('/') and all(p not in ('', '.', '..') for p in name.split('/')),
            'PATH_ESCAPE_REJECTED')
    # NO_XDEV | NO_MAGICLINKS | NO_SYMLINKS | BENEATH. No fallback.
    open_flags = flags | os.O_CLOEXEC | os.O_NOFOLLOW
    if not flags & os.O_PATH:
        open_flags |= os.O_NONBLOCK
    how = OpenHow(open_flags, 0, 0x01 | 0x02 | 0x04 | 0x08)
    try:
        return _call(437, ctypes.c_int(root_fd), ctypes.c_char_p(os.fsencode(name)),
                     ctypes.byref(how), ctypes.c_size_t(ctypes.sizeof(how)))
    except OSError as exc:
        raise GovernanceError('OPENAT2_REJECTED', f'errno={exc.errno}') from exc


def restrict_filesystem(root_fd, runtime_file_fd):
    """Allow staging read only and one checksum-pinned verifier source file.

    No broad /usr, home, /proc or repository read allowance. Preload dependencies
    first. Existing read descriptors must be closed by the trusted launcher.
    """
    global _active_pid
    _active_pid = None
    require(len(os.listdir('/proc/self/task')) == 1, 'SINGLE_THREAD_REQUIRED')
    try:
        abi = _call(444, ctypes.c_void_p(), ctypes.c_size_t(0), ctypes.c_uint(1))
        require(abi >= 9, 'LANDLOCK_ABI_UNQUALIFIED')
        attr = Ruleset((1 << 17) - 1, 3, 3)
        fd = _call(444, ctypes.byref(attr), ctypes.c_size_t(ctypes.sizeof(attr)), ctypes.c_uint(0))
        try:
            for target, rights in ((root_fd, (1 << 2) | (1 << 3)), (runtime_file_fd, 1 << 2)):
                rule = PathRule(rights, target)
                _call(445, ctypes.c_int(fd), ctypes.c_int(1), ctypes.byref(rule), ctypes.c_uint(0))
            if _libc.prctl(38, 1, 0, 0, 0) != 0:
                raise OSError(ctypes.get_errno(), 'no_new_privs')
            # Reduce ptrace exposure; does not stop same-UID filesystem writers.
            if _libc.prctl(4, 0, 0, 0, 0) != 0:
                raise OSError(ctypes.get_errno(), 'dumpable')
            _call(446, ctypes.c_int(fd), ctypes.c_uint(0))
        finally:
            os.close(fd)
        _active_pid = os.getpid()
        return {'landlock_abi': abi, 'handled_fs': attr.fs, 'handled_net': attr.net,
                'scoped': attr.scoped, 'no_new_privs': True, 'read_allowance': 'staging + exact frozen verifier source'}
    except OSError as exc:
        raise GovernanceError('LANDLOCK_UNAVAILABLE', f'errno={exc.errno}') from exc


def isolation_active():
    return _active_pid == os.getpid() and _libc.prctl(39, 0, 0, 0, 0) == 1
