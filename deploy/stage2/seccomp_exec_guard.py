"""Install an x86_64 seccomp filter in an already running synthetic process.

This is a narrow process-exec guard, not a full sandbox.  It must be installed
before untrusted Python code runs; kernel denial is verified by the probe.
"""

from __future__ import annotations

import ctypes
import errno
import platform


class SockFilter(ctypes.Structure):
    _fields_ = [("code", ctypes.c_ushort), ("jt", ctypes.c_ubyte),
                ("jf", ctypes.c_ubyte), ("k", ctypes.c_uint)]


class SockFprog(ctypes.Structure):
    _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.POINTER(SockFilter))]


def install_exec_guard() -> None:
    if platform.machine() != "x86_64":
        raise RuntimeError("seccomp syscall table qualified only for x86_64")
    # BPF load architecture, kill a different ABI, then deny execve/execveat.
    program = (SockFilter * 10)(
        SockFilter(0x20, 0, 0, 4),
        SockFilter(0x15, 1, 0, 0xC000003E),
        SockFilter(0x06, 0, 0, 0x80000000),
        SockFilter(0x20, 0, 0, 0),
        SockFilter(0x45, 0, 1, 0x40000000),
        SockFilter(0x06, 0, 0, 0x80000000),
        SockFilter(0x15, 0, 1, 59),
        SockFilter(0x06, 0, 0, 0x00050000 | errno.EPERM),
        SockFilter(0x15, 0, 1, 322),
        SockFilter(0x06, 0, 0, 0x00050000 | errno.EPERM),
    )
    # Append an ALLOW return; keep the array alive until prctl copies it.
    full = (SockFilter * 11)(*program, SockFilter(0x06, 0, 0, 0x7FFF0000))
    desc = SockFprog(len(full), full)
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(38, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "PR_SET_NO_NEW_PRIVS")
    if libc.prctl(22, 2, ctypes.byref(desc), 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "PR_SET_SECCOMP")
