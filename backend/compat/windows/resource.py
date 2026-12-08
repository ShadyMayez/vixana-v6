"""Windows stand-in for the Unix ``resource`` module (on the import path only on Windows; see ``backend.compat``).

What the engines use, and what it does here:

- ``getrusage(RUSAGE_SELF | RUSAGE_CHILDREN)``: ``ru_maxrss`` is the process's peak working set in KiB (the unit
  Linux uses), ``ru_utime``/``ru_stime`` are its CPU seconds; for children, the sum over child processes alive now.
- ``getrlimit``/``setrlimit``: Windows has no such limits. ``getrlimit`` reports "unlimited" and ``setrlimit``
  does nothing, so a memory cap the engine asks for is not enforced on Windows.
"""

from __future__ import annotations

from collections import namedtuple

RUSAGE_SELF = 0
RUSAGE_CHILDREN = -1
RUSAGE_BOTH = -2
RLIMIT_CPU, RLIMIT_FSIZE, RLIMIT_DATA, RLIMIT_STACK, RLIMIT_CORE, RLIMIT_RSS = 0, 1, 2, 3, 4, 5
RLIMIT_NPROC, RLIMIT_NOFILE, RLIMIT_MEMLOCK, RLIMIT_AS = 6, 7, 8, 9
RLIM_INFINITY = -1
error = OSError

struct_rusage = namedtuple("struct_rusage", [
    "ru_utime", "ru_stime", "ru_maxrss", "ru_ixrss", "ru_idrss", "ru_isrss", "ru_minflt", "ru_majflt", "ru_nswap",
    "ru_inblock", "ru_oublock", "ru_msgsnd", "ru_msgrcv", "ru_nsignals", "ru_nvcsw", "ru_nivcsw"])


def _usage(processes) -> struct_rusage:
    user = system = 0.0
    peak = 0
    for p in processes:
        try:
            t = p.cpu_times()
            user += t.user
            system += t.system
            mem = p.memory_info()
            peak = max(peak, getattr(mem, "peak_wset", 0) or mem.rss)
        except Exception:  # noqa: BLE001 - a child may exit while we look
            continue
    return struct_rusage(user, system, peak // 1024, *([0] * 13))


def getrusage(who: int) -> struct_rusage:
    try:
        import psutil
    except ModuleNotFoundError:
        return struct_rusage(0.0, 0.0, *([0] * 14))
    me = psutil.Process()
    if who == RUSAGE_SELF:
        return _usage([me])
    if who == RUSAGE_CHILDREN:
        return _usage(me.children(recursive=True))
    if who == RUSAGE_BOTH:
        return _usage([me, *me.children(recursive=True)])
    raise ValueError("invalid who parameter")


def getrlimit(resource: int) -> tuple[int, int]:
    return (RLIM_INFINITY, RLIM_INFINITY)


def setrlimit(resource: int, limits: tuple[int, int]) -> None:
    return None


def getpagesize() -> int:
    import mmap
    return mmap.PAGESIZE
