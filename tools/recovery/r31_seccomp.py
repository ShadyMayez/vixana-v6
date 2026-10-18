"""R31 x86_64 post-initialization kernel guard, extending the R22 BPF helper.

Deny process/network/namespace operations and writable opens. Root mount custody
is a separate kernel control. This is a deny list, not complete syscall tracing.
"""
import ctypes
import errno
import os
import platform
from deploy.stage2.seccomp_exec_guard import SockFilter, SockFprog

# Linux x86_64 syscall numbers; unsupported architecture/ABI refuses.
DENIED = (16,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,
          62,76,77,82,83,84,85,86,87,88,90,91,92,93,94,101,132,133,155,
          160,161,165,166,188,189,190,191,192,193,194,195,196,197,198,199,
          200,234,235,246,248,249,250,258,259,260,263,264,265,266,268,272,
          280,288,298,299,302,303,304,307,308,310,311,313,316,317,321,322,
          323,425,426,427,428,429,430,431,432,433,434,435,437,438,442)
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND | 0x400000


def filter_instructions():
    result=[(0x20,0,0,4),(0x15,1,0,0xC000003E),(0x06,0,0,0x80000000),
            (0x20,0,0,0),(0x45,0,1,0x40000000),(0x06,0,0,0x80000000)]
    for number in DENIED:
        result.extend(((0x15,0,1,number),(0x06,0,0,0x00050000|errno.EPERM)))
    for number,offset in ((2,24),(257,32)):
        # On a different syscall skip the argument load/test/refusal and reload.
        result.extend(((0x15,0,3,number),(0x20,0,0,offset),
                       (0x45,0,1,WRITE_FLAGS),(0x06,0,0,0x00050000|errno.EPERM),
                       (0x20,0,0,0)))
    result.append((0x06,0,0,0x7FFF0000))
    return tuple(result)


def install_guard():
    if platform.machine()!='x86_64':
        raise RuntimeError('R31 seccomp qualified only for x86_64')
    rows=filter_instructions();program=(SockFilter*len(rows))(*(SockFilter(*row) for row in rows))
    descriptor=SockFprog(len(program),program)
    libc=ctypes.CDLL(None,use_errno=True)
    libc.prctl.argtypes=[ctypes.c_int,ctypes.c_ulong,ctypes.c_ulong,ctypes.c_ulong,ctypes.c_ulong]
    if libc.prctl(38,1,0,0,0)!=0:
        raise OSError(ctypes.get_errno(),'PR_SET_NO_NEW_PRIVS')
    address=ctypes.cast(ctypes.pointer(descriptor),ctypes.c_void_p).value
    if libc.prctl(22,2,address,0,0)!=0:
        raise OSError(ctypes.get_errno(),'PR_SET_SECCOMP')
