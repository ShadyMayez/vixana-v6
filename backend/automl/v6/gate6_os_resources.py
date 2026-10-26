"""Linux cgroup v2 controls for a single Gate 6 process tree.

This module grants no fit authority. A real workload must already have a
registered Gate 6 commitment and use a protected, root-owned cgroup parent.
The optional unprotected parent is only for disposable non-fitting probes.
"""

from __future__ import annotations

import json
import os
from contextvars import ContextVar, Token
from pathlib import Path
import time
import uuid

try:
    import fcntl
    import pwd
except ImportError:  # Other modes remain importable on non-POSIX hosts.
    fcntl = None  # type: ignore[assignment]
    pwd = None  # type: ignore[assignment]

from .gate6_resources import ResourceExecutionPolicy


class ResourceBoundaryUnavailable(RuntimeError):
    """A requested kernel control could not be installed or verified."""


def _cgroup_mount() -> Path:
    return Path(os.environ.get("VIXANA_CGROUP_MOUNT", "/sys/fs/cgroup"))


def _read_number(path: Path) -> int:
    return int(path.read_text(encoding="ascii").strip())


def _write_control(path: Path, value: str) -> None:
    path.write_text(value, encoding="ascii")


_REQUIRED_CGROUP_CONTROLLERS = frozenset({"cpu", "memory", "pids"})


def _ensure_delegated_controllers(parent: Path, *, enable_missing: bool) -> frozenset[str]:
    """Require the resource controllers and enable them only in a protected subtree.

    systemd's ``Delegate=`` makes the selected controllers available in the
    unit, but the delegatee must enable them through ``cgroup.subtree_control``
    before creating child cgroups. The caller must be outside ``parent`` (for
    systemd services, use ``DelegateSubgroup=``) so cgroup v2's no-internal-
    process rule permits enabling domain controllers.
    """
    try:
        available = frozenset((parent / "cgroup.controllers").read_text(encoding="ascii").split())
        control_path = parent / "cgroup.subtree_control"
        enabled = frozenset(control_path.read_text(encoding="ascii").split())
    except OSError as exc:
        raise ResourceBoundaryUnavailable("delegated cgroup controller files are unavailable") from exc
    unavailable = _REQUIRED_CGROUP_CONTROLLERS - available
    if unavailable:
        raise ResourceBoundaryUnavailable(
            "required cgroup controllers are not available in the delegated subtree: "
            + ", ".join(sorted(unavailable))
        )
    missing = _REQUIRED_CGROUP_CONTROLLERS - enabled
    if not missing:
        return enabled
    if not enable_missing:
        raise ResourceBoundaryUnavailable(
            "required cgroup controllers are available but not enabled in the delegated subtree"
        )
    request = " ".join(f"+{name}" for name in sorted(missing))
    try:
        _write_control(control_path, request)
    except OSError as exc:
        # Multiple managers may race to enable the same controllers. Accept the
        # race only if the kernel readback proves every required controller is
        # now enabled; all other failures remain closed.
        try:
            enabled = frozenset(control_path.read_text(encoding="ascii").split())
        except OSError:
            enabled = frozenset()
        if not _REQUIRED_CGROUP_CONTROLLERS.issubset(enabled):
            raise ResourceBoundaryUnavailable(
                "cannot enable required controllers in the delegated subtree; "
                "verify an empty manager parent and systemd DelegateSubgroup"
            ) from exc
    try:
        enabled = frozenset(control_path.read_text(encoding="ascii").split())
    except OSError as exc:
        raise ResourceBoundaryUnavailable("delegated controller readback is unavailable") from exc
    if not _REQUIRED_CGROUP_CONTROLLERS.issubset(enabled):
        raise ResourceBoundaryUnavailable("delegated controller enablement did not read back")
    return enabled


def _process_status(pid: int | str) -> dict[str, str]:
    return dict(line.split(":", 1) for line in Path(f"/proc/{pid}/status").read_text().splitlines())


def protected_worker_identity() -> tuple[int, int]:
    """Require a manager able to drop to the existing dedicated worker UID."""
    if pwd is None or not Path("/proc/self/status").is_file():
        raise ResourceBoundaryUnavailable("Linux protected worker credentials are unavailable")
    status = _process_status("self")
    required_caps = (1 << 6) | (1 << 7)  # CAP_SETGID and CAP_SETUID only.
    if (os.geteuid() != 0 or status.get("NoNewPrivs", "").strip() != "1"
            or int(status.get("CapEff", "0"), 16) & required_caps != required_caps):
        raise ResourceBoundaryUnavailable("protected worker credential drop is unavailable")
    try:
        account = pwd.getpwnam("vixana-stage2-worker")
    except KeyError as exc:
        raise ResourceBoundaryUnavailable("protected worker account is unavailable") from exc
    if account.pw_uid <= 0 or account.pw_gid <= 0:
        raise ResourceBoundaryUnavailable("protected worker account must be non-root")
    return account.pw_uid, account.pw_gid


class CgroupV2Attempt:
    """Owns one cgroup and fails closed if any required controller is absent."""

    def __init__(self, parent: Path, policy: ResourceExecutionPolicy, *, protected: bool,
                 allow_mount_root: bool = False) -> None:
        if protected and policy.pids_max is None:
            raise ResourceBoundaryUnavailable("protected execution requires a bound pids.max policy")
        if not (_cgroup_mount() / "cgroup.controllers").is_file():
            raise ResourceBoundaryUnavailable("Linux cgroup v2 is unavailable")
        mount = _cgroup_mount().resolve(strict=True)
        resolved = Path(parent).resolve(strict=True)
        if not resolved.is_relative_to(mount) or (resolved == mount and not allow_mount_root):
            raise ResourceBoundaryUnavailable("cgroup parent is outside cgroup v2")
        if allow_mount_root and (not protected or resolved != mount or mount == Path("/sys/fs/cgroup")):
            raise ResourceBoundaryUnavailable("mount-root delegation is restricted to a protected exact subtree")
        if protected and (resolved.stat().st_uid != 0 or resolved.stat().st_mode & 0o022):
            raise ResourceBoundaryUnavailable("real fit requires a protected root-owned cgroup parent")
        if protected and policy.pids_max is not None:
            ancestor = resolved
            while ancestor != mount:
                inherited = (ancestor / "pids.max").read_text(encoding="ascii").strip()
                if inherited != "max" and int(inherited) < policy.pids_max:
                    raise ResourceBoundaryUnavailable("ancestor pids.max conflicts with authorized policy")
                ancestor = ancestor.parent
        self.worker_identity = protected_worker_identity() if protected else None
        self._worker_privileges_verified = False
        _ensure_delegated_controllers(resolved, enable_missing=protected)
        self.parent = resolved
        self.policy = policy
        self.path = resolved / ("vixana-gate6-" + uuid.uuid4().hex)
        self.path.mkdir(mode=0o700)
        self._closed = False
        try:
            if protected and (self.path.stat().st_uid != 0 or self.path.stat().st_mode & 0o077):
                raise ResourceBoundaryUnavailable("worker cgroup controls are not private to root")
            _write_control(self.path / "memory.max", str(policy.memory_threshold_bytes))
            _write_control(self.path / "memory.swap.max", "0")
            _write_control(self.path / "memory.oom.group", "1")
            if policy.pids_max is not None:
                _write_control(self.path / "pids.max", str(policy.pids_max))
            period = 100000
            quota = policy.cpu_threads * period
            _write_control(self.path / "cpu.max", f"{quota} {period}")
            if not (self.path / "cgroup.kill").is_file():
                raise ResourceBoundaryUnavailable("cgroup.kill is required for process-tree cleanup")
            self.require_limits()
        except Exception:
            self.path.rmdir()
            raise

    def require_limits(self) -> None:
        if self._closed:
            raise ResourceBoundaryUnavailable("resource boundary is closed")
        cpu = (self.path / "cpu.max").read_text(encoding="ascii").split()
        if (cpu != [str(self.policy.cpu_threads * 100000), "100000"]
                or _read_number(self.path / "memory.max") != self.policy.memory_threshold_bytes
                or _read_number(self.path / "memory.swap.max") != 0
                or _read_number(self.path / "memory.oom.group") != 1
                or (self.policy.pids_max is not None
                    and _read_number(self.path / "pids.max") != self.policy.pids_max)):
            raise ResourceBoundaryUnavailable("kernel resource limits differ from authorized policy")

    def attach_waiting_process(self, pid: int) -> None:
        self.require_limits()
        if self.worker_identity is not None:
            uid, gid = self.worker_identity
            status = _process_status(pid)
            if (tuple(map(int, status.get("Uid", "").split())) != (uid,) * 4
                    or tuple(map(int, status.get("Gid", "").split())) != (gid,) * 4
                    or status.get("Groups", "").strip()
                    or status.get("NoNewPrivs", "").strip() != "1"
                    or any(int(status.get(name, "1"), 16) != 0
                           for name in ("CapInh", "CapPrm", "CapEff", "CapAmb"))):
                raise ResourceBoundaryUnavailable("worker retains coordinator privileges")
            self._worker_privileges_verified = True
        _write_control(self.path / "cgroup.procs", str(pid))
        relative = "/" + str(self.path.relative_to(_cgroup_mount()))
        observed = Path(f"/proc/{pid}/cgroup").read_text(encoding="ascii").strip()
        expected = "0::" + relative
        in_bound_mount = (
            observed.endswith(relative)
            if _cgroup_mount() != Path("/sys/fs/cgroup")
            else observed == expected
        )
        if not in_bound_mount:
            raise ResourceBoundaryUnavailable("worker did not enter the authorized cgroup")
        self.require_limits()

    def snapshot(self) -> dict[str, int | str]:
        self.require_limits()
        cpu_stat = dict(line.split() for line in (self.path / "cpu.stat").read_text(encoding="ascii").splitlines())
        memory_events = dict(line.split() for line in (self.path / "memory.events").read_text(encoding="ascii").splitlines())
        pids_events = dict(line.split() for line in (self.path / "pids.events").read_text(encoding="ascii").splitlines())
        observed = {
            "cpu_quota_us": self.policy.cpu_threads * 100000,
            "cpu_period_us": 100000,
            "memory_max_bytes": self.policy.memory_threshold_bytes,
            "memory_peak_bytes": _read_number(self.path / "memory.peak"),
            "swap_peak_bytes": _read_number(self.path / "memory.swap.peak"),
            "cpu_usage_usec": int(cpu_stat["usage_usec"]),
            "cpu_nr_throttled": int(cpu_stat.get("nr_throttled", "0")),
            "oom_kill_count": int(memory_events.get("oom_kill", "0")),
            "oom_group_kill_count": int(memory_events.get("oom_group_kill", "0")),
            "pids_peak": _read_number(self.path / "pids.peak"),
            "pids_current": _read_number(self.path / "pids.current"),
            "pids_max": self.policy.pids_max if self.policy.pids_max is not None else (self.path / "pids.max").read_text(encoding="ascii").strip(),
            "pids_events_max": int(pids_events["max"]),
            "cgroup_path": str(self.path),
        }
        if self.worker_identity is not None:
            observed.update(worker_uid=self.worker_identity[0], worker_gid=self.worker_identity[1],
                            worker_privileges_dropped=int(self._worker_privileges_verified))
        return observed

    def close(self, *, timeout_seconds: float = 2.0) -> dict[str, int | str]:
        if self._closed:
            raise ResourceBoundaryUnavailable("resource boundary already closed")
        before: dict[str, int | str] | None = None
        observation_error: Exception | None = None
        try:
            before = self.snapshot()
        except Exception as exc:
            observation_error = exc
        _write_control(self.path / "cgroup.kill", "1")
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            events = dict(line.split() for line in (self.path / "cgroup.events").read_text(encoding="ascii").splitlines())
            if events.get("populated") == "0":
                break
            time.sleep(0.02)
        else:
            raise ResourceBoundaryUnavailable("cgroup process tree did not terminate")
        self.path.rmdir()
        self._closed = True
        if observation_error is not None:
            raise ResourceBoundaryUnavailable("resource limits changed before cleanup") from observation_error
        if before is None:
            raise ResourceBoundaryUnavailable("resource observation was unavailable")
        return {**before, "tree_empty_after_kill": 1}

    @property
    def is_closed(self) -> bool:
        return self._closed


class Gate6SlotReservation:
    """A kernel lock bound to a commitment; it never substitutes for Gate 6."""

    def __init__(self, directory: Path, *, commitment_digest: str, protected: bool) -> None:
        if fcntl is None:
            raise ResourceBoundaryUnavailable("kernel slot locking is unavailable")
        root = Path(directory).resolve(strict=True)
        if protected and (root.stat().st_uid != 0 or root.stat().st_mode & 0o022):
            raise ResourceBoundaryUnavailable("real fit requires a protected reservation directory")
        if len(commitment_digest) != 64 or any(c not in "0123456789abcdef" for c in commitment_digest):
            raise ValueError("reservation requires the registered commitment digest")
        path = root / "gate6-core-b0-slot.lock"
        self.fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        self.path = path
        self.commitment_digest = commitment_digest
        self.protected = protected
        self._clear_on_close = True
        self._context_token: Token[Gate6SlotReservation | None] | None = None
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            prior = os.read(self.fd, 4096)
            if prior:
                record = json.loads(prior)
                if record.get("commitment_digest") != commitment_digest:
                    raise ResourceBoundaryUnavailable("stale reservation belongs to a different commitment")
                prior_path = record.get("cgroup_path")
                if prior_path:
                    candidate = Path(prior_path)
                    if not candidate.is_relative_to(_cgroup_mount()):
                        raise ResourceBoundaryUnavailable("stale reservation names an invalid cgroup")
                    if candidate.exists():
                        events = dict(line.split() for line in (candidate / "cgroup.events").read_text().splitlines())
                        if events.get("populated") != "0":
                            raise ResourceBoundaryUnavailable("stale reservation has a live process tree")
            self._write_record(cgroup_path=None)
        except Exception:
            os.close(self.fd)
            raise ResourceBoundaryUnavailable("authorized execution slot is already reserved or unavailable")

    def _write_record(self, *, cgroup_path: str | None) -> None:
        record = {"commitment_digest": self.commitment_digest, "pid": os.getpid(),
                  "cgroup_path": cgroup_path}
        os.ftruncate(self.fd, 0)
        os.lseek(self.fd, 0, os.SEEK_SET)
        os.write(self.fd, json.dumps(record, sort_keys=True).encode("ascii"))
        os.fsync(self.fd)

    def bind_cgroup(self, cgroup_path: Path) -> None:
        if self.fd < 0 or not Path(cgroup_path).is_relative_to(_cgroup_mount()):
            raise ResourceBoundaryUnavailable("reservation cgroup identity is invalid")
        self._write_record(cgroup_path=str(cgroup_path))

    def close(self) -> None:
        if self.fd < 0:
            return
        if self._clear_on_close:
            os.ftruncate(self.fd, 0)
            os.fsync(self.fd)
        fcntl.flock(self.fd, fcntl.LOCK_UN)
        os.close(self.fd)
        self.fd = -1

    def mark_unsafe(self) -> None:
        """Keep stale cgroup custody on disk if cleanup cannot be verified."""
        self._clear_on_close = False

    def __enter__(self) -> Gate6SlotReservation:
        self._context_token = _ACTIVE_SLOT_RESERVATION.set(self)
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._context_token is not None:
            _ACTIVE_SLOT_RESERVATION.reset(self._context_token)
            self._context_token = None
        self.close()


_ACTIVE_SLOT_RESERVATION: ContextVar[Gate6SlotReservation | None] = ContextVar(
    "gate6_active_slot_reservation", default=None,
)


def active_slot_reservation() -> Gate6SlotReservation | None:
    return _ACTIVE_SLOT_RESERVATION.get()
