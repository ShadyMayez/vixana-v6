"""Inert, allowlisted Gate 6 protected-resource host probe.

This file is packaged with a frozen copy of the production resource classes.
It has no dataset, learner, fit, prediction, or Gate 6 authority imports.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path("/opt/vixana-gate6-probe/current")
LOCK_DIRECTORY = Path("/run/vixana-gate6-probe")


def _verify_bootstrap() -> None:
    """Verify immutable root-owned imports before loading bundled code."""
    if Path(__file__).resolve() != ROOT / "probe.py" or os.geteuid() != 0:
        raise SystemExit("refuse noninstalled or nonroot execution")
    manifest_path = ROOT / "manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise SystemExit("probe manifest is missing or linked")
    manifest = json.loads(manifest_path.read_text())
    sources = manifest.get("source_sha256")
    if not isinstance(sources, dict):
        raise SystemExit("probe source manifest is invalid")
    paths = [ROOT, manifest_path]
    for name, digest in sources.items():
        if not isinstance(name, str) or not isinstance(digest, str):
            raise SystemExit("probe source identity is invalid")
        path = ROOT / name
        if not path.is_relative_to(ROOT) or ".." in Path(name).parts or path.is_symlink():
            raise SystemExit("probe source path is unsafe")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit("probe source hash mismatch")
        paths.append(path)
        paths.extend(path.parents[:-1])
    for path in paths:
        st = path.stat(follow_symlinks=False)
        if st.st_uid != 0 or st.st_mode & 0o022:
            raise SystemExit("probe source is not root-owned read-only")


if __name__ == "__main__":
    _verify_bootstrap()

# The verified installed bundle is the only added module path during execution.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from backend.automl.v6.gate6_os_resources import (  # noqa: E402
    CgroupV2Attempt, Gate6SlotReservation, ResourceBoundaryUnavailable,
)
from backend.automl.v6.gate6_resources import (  # noqa: E402
    MemoryEnforcementMode, MemoryMeasurementScope, ResourceExecutionPolicy,
)

PROBE_PIDS_MAX = 6  # Explicit probe-only task ceiling; no production B0 implication.
COMMITMENT_DIGEST = "0" * 64  # Inert reservation identity, never a Gate 6 authorization.

CHILD = r'''
import os,sys,time,subprocess,threading
mode=sys.argv[1]; control=sys.argv[2]
if mode=='identity':
 print(open('/proc/self/status').read(),flush=True)
 try:
  open(control+'/pids.max','w').write('max')
 except PermissionError:
  print('CONTROL_DENIED',flush=True)
 else:
  print('CONTROL_WRITABLE',flush=True)
elif mode=='cpu':
 work='import time;end=time.monotonic()+1.2\nwhile time.monotonic()<end: pass'
 ps=[subprocess.Popen([sys.executable,'-I','-S','-c',work],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) for _ in range(4)]
 for p in ps: p.wait(timeout=3)
 print('CPU_DONE',flush=True)
elif mode=='pids':
 threads=[]; blocked=False
 for i in range(12):
  try:
   t=threading.Thread(target=time.sleep,args=(1.0,)); t.start(); threads.append(t)
  except RuntimeError:
   blocked=True; break
 print('PIDS_DENIED' if blocked else 'PIDS_UNBOUNDED',flush=True)
 for t in threads: t.join(timeout=2)
elif mode=='oom':
 p=subprocess.Popen([sys.executable,'-I','-S','-c','import time;time.sleep(20)'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 x=bytearray(128*1024*1024); print(len(x),flush=True)
elif mode=='descendant':
 p=subprocess.Popen([sys.executable,'-I','-S','-c','import time;time.sleep(20)'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 print('DESCENDANT='+str(p.pid),flush=True)
elif mode=='timeout':
 time.sleep(20)
else:
 raise SystemExit('unknown mode')
'''


def _policy() -> ResourceExecutionPolicy:
    return ResourceExecutionPolicy(
        cpu_threads=1, per_attempt_wall_seconds=5.0, batch_wall_seconds=50.0,
        cancellation_grace_seconds=1.0, memory_threshold_bytes=64 * 1024 * 1024,
        memory_mode=MemoryEnforcementMode.OS_ENFORCED,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        max_artifact_bytes=1024, max_cache_bytes=1024,
        finalization_reserve_seconds=5.0, thread_environment=(),
        max_input_materialization_bytes=1024, max_control_bundle_bytes=32 * 1024 * 1024,
        pids_max=PROBE_PIDS_MAX, policy_version="3.0.0",
        schema_version="vixana.v6.resource-execution-policy/3.0",
    )


def _parent() -> Path:
    mount = Path(os.environ.get("VIXANA_CGROUP_MOUNT", ""))
    if mount != Path("/run/vixana-gate6-probe/cgroup"):
        raise ResourceBoundaryUnavailable("probe is not bound to the exact delegated cgroup subtree")
    return mount


def _drop(uid: int, gid: int) -> None:
    os.setgroups([])
    os.setgid(gid)
    os.setuid(uid)
    if ctypes.CDLL(None).prctl(38, 1, 0, 0, 0) != 0:  # PR_SET_NO_NEW_PRIVS
        os._exit(125)


def _run(mode: str, parent: Path, policy: ResourceExecutionPolicy) -> dict[str, object]:
    boundary = CgroupV2Attempt(parent, policy, protected=True, allow_mount_root=True)
    read_fd, write_fd = os.pipe()
    uid, gid = boundary.worker_identity
    gate = "import os,sys;os.read(int(sys.argv[1]),1);os.execv(sys.argv[2],sys.argv[2:])"
    process = None
    try:
        process = subprocess.Popen(
            [sys.executable, "-I", "-S", "-c", gate, str(read_fd), sys.executable,
             "-I", "-S", "-c", CHILD, mode, str(boundary.path)],
            pass_fds=(read_fd,), stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            start_new_session=True, preexec_fn=lambda: _drop(uid, gid),
            env={"PATH": "/usr/bin", "LC_ALL": "C", "PYTHONDONTWRITEBYTECODE": "1"},
        )
        os.close(read_fd)
        read_fd = -1
        boundary.attach_waiting_process(process.pid)
        os.write(write_fd, b"x")
        os.close(write_fd)
        write_fd = -1
        timeout = 1.0 if mode == "timeout" else 5.0
        try:
            stdout, stderr = process.communicate(timeout=timeout)
            timed_out = False
        except subprocess.TimeoutExpired:
            timed_out = True
            observation = boundary.close(timeout_seconds=2.0)
            stdout, stderr = process.communicate(timeout=2.0)
        if not boundary.is_closed:
            observation = boundary.close(timeout_seconds=2.0)
        return {"mode": mode, "exit_code": process.returncode, "timed_out": timed_out,
                "stdout": stdout[:8192], "stderr": stderr[:1024], "kernel": observation}
    finally:
        if read_fd >= 0:
            os.close(read_fd)
        if write_fd >= 0:
            os.close(write_fd)
        if not boundary.is_closed:
            boundary.close(timeout_seconds=2.0)
        if process is not None and process.poll() is None:
            process.kill()
            process.communicate(timeout=2.0)


def main() -> None:
    if sys.argv[1:] not in ([], ["--watchdog"]):
        raise SystemExit("unknown probe operation")
    if Path(__file__).resolve() != ROOT / "probe.py" or os.geteuid() != 0:
        raise SystemExit("refuse noninstalled or nonroot execution")
    if os.environ.get("VIXANA_CGROUP_MOUNT") != "/run/vixana-gate6-probe/cgroup":
        raise SystemExit("exact delegated cgroup bind is required")
    for path in (ROOT, LOCK_DIRECTORY):
        st = path.stat()
        if st.st_uid != 0 or st.st_mode & 0o022:
            raise SystemExit("probe paths must be root-owned and nonwritable")
    if os.environ.get("PHYSICAL_FIT_AUTHORITY") != "0":
        raise SystemExit("physical fit authority must be zero")
    if Path("/sys/fs/selinux/enforce").read_text().strip() != "1":
        raise SystemExit("SELinux must remain Enforcing")
    # The systemd namespace must expose only the exact delegated subtree as
    # writable. The host cgroup mount remains read-only through ProtectControlGroups.
    for forbidden in (Path("/sys/fs/cgroup/cgroup.freeze"), Path("/sys/fs/cgroup/system.slice")):
        try:
            if forbidden.is_dir():
                (forbidden / "cgroup.freeze").write_text("0")
            else:
                forbidden.write_text("0")
        except (OSError, PermissionError):
            continue
        raise ResourceBoundaryUnavailable("ancestor or sibling cgroup control was writable")
    if sys.argv[1:] == ["--watchdog"]:
        print("WHOLE_SLOT_WATCHDOG_SLEEP_NO_FIT", flush=True)
        time.sleep(20)
        raise SystemExit("whole-slot watchdog did not stop the probe")
    parent = _parent()
    policy = _policy()
    start = time.monotonic()
    results = []
    with Gate6SlotReservation(LOCK_DIRECTORY, commitment_digest=COMMITMENT_DIGEST, protected=True) as slot:
        # A separate process must be unable to take the same kernel flock.
        lock_code = "import fcntl,os,sys;f=os.open(sys.argv[1],os.O_RDWR);" \
                    "\ntry:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);sys.exit(1)" \
                    "\nexcept BlockingIOError:sys.exit(0)"
        lock = subprocess.run([sys.executable, "-I", "-S", "-c", lock_code, str(slot.path)],
                              timeout=3.0, check=False, env={"PATH": "/usr/bin"})
        if lock.returncode != 0:
            raise ResourceBoundaryUnavailable("cross-process slot exclusion failed")
        stale_root = LOCK_DIRECTORY / "stale-check"
        stale_root.mkdir(mode=0o700)
        stale_path = stale_root / "gate6-core-b0-slot.lock"
        try:
            stale_path.write_text(json.dumps({"commitment_digest": COMMITMENT_DIGEST,
                                               "pid": 1, "cgroup_path": str(parent)}))
            try:
                Gate6SlotReservation(stale_root, commitment_digest=COMMITMENT_DIGEST, protected=True)
            except ResourceBoundaryUnavailable:
                pass
            else:
                raise ResourceBoundaryUnavailable("live stale cgroup was accepted")
        finally:
            stale_path.unlink(missing_ok=True)
            stale_root.rmdir()
        for mode in ("identity", "cpu", "pids", "oom", "descendant", "timeout"):
            if time.monotonic() - start > 40:
                raise ResourceBoundaryUnavailable("whole-probe deadline exceeded")
            result = _run(mode, parent, policy)
            print("PROBE_STEP " + json.dumps(result, sort_keys=True), flush=True)
            k = result["kernel"]
            if k.get("tree_empty_after_kill") != 1:
                raise ResourceBoundaryUnavailable("process-tree cleanup failed")
            if (k.get("pids_max") != PROBE_PIDS_MAX
                    or k.get("memory_max_bytes") != 64 * 1024 * 1024):
                raise ResourceBoundaryUnavailable("kernel limit readback differs")
            if mode == "identity" and (result["exit_code"] != 0
                    or "CONTROL_DENIED" not in result["stdout"]
                    or "NoNewPrivs:\t1" not in result["stdout"]
                    or k.get("worker_privileges_dropped") != 1
                    or not all(f"{field}:\t0000000000000000" in result["stdout"]
                               for field in ("CapInh", "CapPrm", "CapEff", "CapAmb"))):
                raise ResourceBoundaryUnavailable("worker identity or cgroup isolation failed")
            if mode == "cpu" and (result["exit_code"] != 0
                    or "CPU_DONE" not in result["stdout"] or int(k["cpu_nr_throttled"]) < 1):
                raise ResourceBoundaryUnavailable("CPU quota not observed")
            if mode == "pids" and (result["exit_code"] != 0 or "PIDS_DENIED" not in result["stdout"]
                    or int(k["pids_events_max"]) < 1 or int(k["pids_peak"]) > PROBE_PIDS_MAX):
                raise ResourceBoundaryUnavailable("pids.max enforcement failed")
            if mode == "oom" and (result["exit_code"] == 0
                    or int(k["oom_kill_count"]) < 1
                    or int(k["oom_group_kill_count"]) < 1
                    or int(k["pids_peak"]) < 2):
                raise ResourceBoundaryUnavailable("memory OOM-group enforcement failed")
            if mode == "descendant" and (result["exit_code"] != 0
                    or "DESCENDANT=" not in result["stdout"] or int(k["pids_peak"]) < 2):
                raise ResourceBoundaryUnavailable("descendant process custody failed")
            if mode == "timeout" and not result["timed_out"]:
                raise ResourceBoundaryUnavailable("watchdog timeout failed")
            if int(k.get("swap_peak_bytes", 0)) != 0:
                raise ResourceBoundaryUnavailable("swap prohibition failed")
            results.append(result)
    print(json.dumps({"classification": "PROTECTED_HOST_NO_FIT_PROBE",
                      "physical_fit_authority": 0, "policy_digest": policy.digest,
                      "elapsed_seconds": round(time.monotonic() - start, 3),
                      "cross_process_slot_exclusion": True, "stale_live_tree_refused": True,
                      "results": results}, sort_keys=True))


if __name__ == "__main__":
    main()
