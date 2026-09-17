"""P9-d — containment primitives for long-running per-dataset batch children.

Two independent layers, not one. `rlimit_as_preamble` makes a memory blowup raise
`MemoryError` inside the child's own Python interpreter, well below the point where the
kernel OOM-killer would otherwise engage. `systemd_scope_prefix` gives the child its own
cgroup scope, so that if a breach ever bypasses the rlimit (e.g. a native extension's
mmap-backed allocation), the resulting kill is confined to that scope rather than
cascading to whatever else shares the parent's scope -- confirmed via `journalctl -k` to
be the actual mechanism that killed an unrelated, 247KB-RSS orchestrator process when a
sibling was OOM-killed under `setsid` alone.
"""
from __future__ import annotations


def rlimit_as_preamble(mem_gb: float) -> str:
    """Python source that caps this process's address space before any heavy import runs.

    Must be the first thing executed in the child -- inserted ahead of numpy/pandas/sklearn
    imports, so the limit is in effect before any large allocation is attempted.
    """
    mem_bytes = int(mem_gb * 1024 * 1024 * 1024)
    return (
        "import resource as _vixana_resource\n"
        f"_vixana_mem_bytes = {mem_bytes}\n"
        "_vixana_resource.setrlimit(\n"
        "    _vixana_resource.RLIMIT_AS, (_vixana_mem_bytes, _vixana_mem_bytes)\n"
        ")\n"
    )


def systemd_scope_prefix(unit_name: str, mem_max_gb: float | None = None) -> list[str]:
    """Command prefix giving the wrapped process its own user-session cgroup scope.

    `--collect` releases the transient unit's bookkeeping as soon as it exits (success or
    failure) so repeated runs don't accumulate dead unit records. `mem_max_gb`, when given,
    sets a cgroup-level `MemoryMax` as a second, independent ceiling -- defense in depth
    against allocations the interpreter-level rlimit cannot see.
    """
    prefix = [
        "systemd-run",
        "--user",
        "--scope",
        "--collect",
        f"--unit={unit_name}",
    ]
    if mem_max_gb is not None:
        mem_max_bytes = int(mem_max_gb * 1024 * 1024 * 1024)
        prefix += ["-p", f"MemoryMax={mem_max_bytes}"]
    return prefix
