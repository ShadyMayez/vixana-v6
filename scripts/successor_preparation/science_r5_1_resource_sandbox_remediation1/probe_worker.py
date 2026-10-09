"""Harmless fixed-mode probe worker for Science R5.1 Resource Sandbox.

STEP_ID: VIXANA_V6_CODEX_RESOURCE_SANDBOX_REMEDIATION1

Protocol:
1. Receives handshake request on stdin.
2. Performs bootstrap: requires pinned Modeling checkout and imports runtime source identity
   (backend.automl.v6.modeling_executor, backend.automl.v6.contracts, and Science bridge),
   computes their exact module file paths and SHA-256 hashes, with NO learner fit.
3. Notifies supervisor: {"status": "BOOTSTRAP_DONE", "module_records": ...} on stdout.
4. Pauses waiting for supervisor to set dynamic scope MemoryMax to baseline+512MiB.
5. On receiving "PROCEED\n", executes the strictly harmless, bounded fixed probe mode.
6. Returns JSON payload with empirical kernel/namespace/mount measurements and terminates cleanly.
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict


def sha256_file(path: str) -> str:
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except Exception:
        return ""


def get_namespace_inodes() -> Dict[str, str]:
    ns = {}
    for name in ["net", "pid", "ipc", "uts", "mnt", "user"]:
        link_path = f"/proc/self/ns/{name}"
        try:
            ns[name] = os.readlink(link_path)
        except Exception as e:
            ns[name] = f"err:{e}"
    return ns


def inspect_mounts_and_devices() -> Dict[str, Any]:
    dev_path = Path("/dev")
    entries = []
    if dev_path.exists():
        try:
            entries = sorted([p.name for p in dev_path.iterdir()])
        except Exception as e:
            entries = [f"error: {e}"]

    gpu_present = False
    for dev_name in ["nvidia0", "nvidiactl", "dri", "kfd"]:
        if (dev_path / dev_name).exists():
            gpu_present = True
            break

    dbus_present = False
    for path in ["/run/user", "/var/run/dbus/system_bus_socket"]:
        if Path(path).exists():
            dbus_present = True
            break
    if "DBUS_SESSION_BUS_ADDRESS" in os.environ:
        dbus_present = True

    # Read mountinfo lines for every private writable mount, including root.
    mountinfo_entries = {}
    proc_mountinfo = Path("/proc/self/mountinfo")
    if proc_mountinfo.exists():
        try:
            for line in proc_mountinfo.read_text(encoding="utf-8").splitlines():
                parts = line.split()
                if len(parts) >= 5:
                    mount_point = parts[4]
                    if mount_point in ("/", "/dev", "/tmp", "/run"):
                        mountinfo_entries[mount_point] = line
        except Exception:
            pass

    return {
        "dev_entries": entries,
        "gpu_present": gpu_present,
        "dbus_present": dbus_present,
        "mountinfo": mountinfo_entries,
    }


def execute_probe(mode: str, params: Dict[str, Any]) -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "mode": mode,
        "status": "OK",
        "ns_inodes": get_namespace_inodes(),
    }

    if mode == "noop":
        result["message"] = "noop completed"

    elif mode == "runtime_import":
        result["device_inspection"] = inspect_mounts_and_devices()

    elif mode == "cgroup_read":
        cgroup_info = {}
        cgroup_f = Path("/proc/self/cgroup")
        if cgroup_f.exists():
            cgroup_info["content"] = cgroup_f.read_text(encoding="utf-8").strip()
        result["cgroup_info"] = cgroup_info

    elif mode == "tmpfs_inspect":
        mounts_info = {}
        for m in ["/", "/tmp", "/dev", "/run"]:
            p = Path(m)
            if p.exists():
                try:
                    st = os.statvfs(str(p))
                    mounts_info[m] = {
                        "total_bytes": st.f_blocks * st.f_frsize,
                        "free_bytes": st.f_bfree * st.f_frsize,
                        "f_frsize": st.f_frsize,
                    }
                except Exception as e:
                    mounts_info[m] = {"error": str(e)}
        result["tmpfs_stats"] = mounts_info
        result["mount_details"] = inspect_mounts_and_devices()

    elif mode == "allocate_bytes":
        target_bytes = int(params.get("bytes", 1024 * 1024))
        # Bounded allocation (clamped to at most 256 MiB)
        target_bytes = min(target_bytes, 256 * 1024 * 1024)
        buf = bytearray(target_bytes)
        # Touch all pages
        for i in range(0, target_bytes, 4096):
            buf[i] = 1
        result["allocated_bytes"] = len(buf)

    elif mode == "write_tmp_bytes":
        target_path = Path(params.get("target_path", "/tmp/test.dat"))
        target_bytes = int(params.get("bytes", 1024 * 1024))
        target_bytes = min(target_bytes, 60 * 1024 * 1024)
        chunk = b"X" * 65536
        written = 0
        try:
            with open(target_path, "wb") as f:
                while written < target_bytes:
                    to_write = min(len(chunk), target_bytes - written)
                    f.write(chunk[:to_write])
                    written += to_write
                    f.flush()
            result["written_bytes"] = written
        except OSError as e:
            result["status"] = "OS_ERROR"
            result["errno"] = e.errno
            result["error_str"] = str(e)
            result["written_bytes"] = written

    elif mode == "network_connect":
        # Loopback connection attempt only
        host = params.get("host", "127.0.0.1")
        if host not in ("127.0.0.1", "::1", "localhost"):
            result["status"] = "SECURITY_REJECTED"
            result["error"] = "External hosts prohibited"
            return result

        port = int(params.get("port", 80))
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(0.5)
        try:
            s.connect((host, port))
            result["network_connected"] = True
        except Exception as e:
            result["network_connected"] = False
            result["error"] = type(e).__name__ + ": " + str(e)
        finally:
            s.close()

    elif mode == "inspect_devices":
        result["device_inspection"] = inspect_mounts_and_devices()

    elif mode == "descendant_spawn":
        # Spawn child and grandchild processes, emit their PIDs before pausing/sleeping
        sleep_sec = float(params.get("sleep_seconds", 5.0))
        # Child script spawns a grandchild then sleeps
        child_code = (
            f"import subprocess, sys, time\n"
            f"grandchild = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep({sleep_sec})'])\n"
            f"print('GRANDCHILD_PID:' + str(grandchild.pid), flush=True)\n"
            f"time.sleep({sleep_sec})\n"
            f"grandchild.wait()\n"
        )
        child_proc = subprocess.Popen(
            [sys.executable, "-c", child_code],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        grandchild_pid = None
        # Read the first line from child to get grandchild pid
        if child_proc.stdout:
            gc_line = child_proc.stdout.readline().strip()
            if gc_line.startswith("GRANDCHILD_PID:"):
                grandchild_pid = int(gc_line.split(":")[1])

        result["child_pid"] = child_proc.pid
        result["grandchild_pid"] = grandchild_pid
        # Emit PID announcement immediately to stdout so supervisor knows them
        pid_event = json.dumps({"event": "DESCENDANTS_SPAWNED", "child_pid": child_proc.pid, "grandchild_pid": grandchild_pid})
        sys.stdout.write(pid_event + "\n")
        sys.stdout.flush()

        # Wait bounded time
        time.sleep(sleep_sec)
        child_proc.wait()
        result["child_status"] = "finished"

    elif mode == "descendant_allocate_bytes":
        # A fixed two-generation probe. Both descendants report membership
        # before the selected process touches any of its bounded allocation.
        target_bytes = min(int(params["bytes"]), 80 * 1024 * 1024)
        generation = params["generation"]
        if target_bytes <= 0 or generation not in ("child", "grandchild"):
            raise ValueError("invalid fixed descendant allocation probe")
        child_code = r'''
import json, os, select, subprocess, sys
from pathlib import Path
size, generation = int(sys.argv[1]), sys.argv[2]
grandchild_code = """import json, os, sys
from pathlib import Path
print(json.dumps({'pid': os.getpid(), 'cgroup': Path('/proc/self/cgroup').read_text().strip()}), flush=True)
if sys.stdin.readline().strip() == 'GO':
 size = int(sys.argv[1]); data = bytearray(size)
 for offset in range(0, size, 4096): data[offset] = 1
 print('ALLOCATED', flush=True)
"""
grandchild = subprocess.Popen([sys.executable, '-c', grandchild_code, str(size)],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
if not select.select([grandchild.stdout], [], [], 3.0)[0]:
 raise RuntimeError('grandchild membership announcement timed out')
record = json.loads(grandchild.stdout.readline())
print(json.dumps({'pid': os.getpid(), 'cgroup': Path('/proc/self/cgroup').read_text().strip(),
                  'grandchild_pid': record['pid'], 'grandchild_cgroup': record['cgroup']}), flush=True)
if sys.stdin.readline().strip() == 'GO':
 if generation == 'child':
  data = bytearray(size)
  for offset in range(0, size, 4096): data[offset] = 1
  grandchild.stdin.write('STOP\n'); grandchild.stdin.flush()
 else:
  grandchild.stdin.write('GO\n'); grandchild.stdin.flush()
 grandchild.wait(timeout=3)
 sys.exit(0 if grandchild.returncode == 0 else 8)
'''
        child_proc = subprocess.Popen(
            [sys.executable, "-c", child_code, str(target_bytes), generation],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True,
        )
        import select
        if not select.select([child_proc.stdout], [], [], 3.0)[0]:
            child_proc.kill()
            child_proc.wait(timeout=2)
            raise RuntimeError("child membership announcement timed out")
        membership = json.loads(child_proc.stdout.readline())
        result["worker_cgroup"] = Path("/proc/self/cgroup").read_text().strip()
        result["child_cgroup"] = membership["cgroup"]
        result["grandchild_cgroup"] = membership["grandchild_cgroup"]
        result["child_pid"] = membership["pid"]
        result["grandchild_pid"] = membership["grandchild_pid"]
        sys.stdout.write(json.dumps({"event": "DESCENDANTS_SPAWNED",
                                     "child_pid": membership["pid"],
                                     "grandchild_pid": membership["grandchild_pid"]}) + "\n")
        sys.stdout.flush()
        _, child_stderr = child_proc.communicate("GO\n", timeout=5)
        result["child_exit_code"] = child_proc.returncode
        result["child_stderr"] = child_stderr[:200]
        result["allocated_generation"] = generation
        result["requested_bytes"] = target_bytes

    else:
        result["status"] = "UNKNOWN_MODE"

    return result


def main() -> None:
    raw_req = sys.stdin.readline()
    if not raw_req:
        sys.stderr.write("Worker received empty request\n")
        sys.exit(2)

    try:
        req = json.loads(raw_req)
    except Exception as e:
        sys.stderr.write(f"Invalid JSON request: {e}\n")
        sys.exit(3)

    mode = req.get("mode", "noop")
    params = req.get("params", {})
    do_runtime_import = req.get("do_runtime_import", True)

    module_records: Dict[str, Dict[str, str]] = {}

    if do_runtime_import:
        # Pinned origin checks and strict import requirement
        try:
            import importlib
            import pyarrow
            import numpy
            import sklearn
            import catboost
            import lightgbm

            # Import required Modeling backend and Science bridge modules
            import backend.automl.v6.modeling_executor as modeling_executor
            import backend.automl.v6.contracts as modeling_contracts
            import scripts.successor_preparation.science_r5_1_execution_bridge_remediation1.bridge as science_bridge
            from scripts.successor_preparation.science_r5_1_execution_bridge_remediation1.contracts import EXPECTED_MODULE_SHA256

            modeling_root = Path("/home/shady/Vixana-V6-automl").resolve()
            science_root = Path("/home/shady/Vixana-V6-science").resolve()
            expected = dict(EXPECTED_MODULE_SHA256)
            expected["backend.automl.v6.modeling_executor"] = "bd89058a42b7f1957fa89e374a260de84dd5118ba10603950c882ed2b26a2770"
            expected_science_bridge = "f10d3a2a2d0222904837f5151d5db7eaff59950c432430be76621ad74707f987"

            for name, digest in expected.items():
                mod = importlib.import_module(name)
                path = Path(getattr(mod, "__file__", "")).resolve()
                if not path.is_file() or not path.is_relative_to(modeling_root):
                    raise RuntimeError(f"Unpinned Modeling module origin: {name}: {path}")
                actual = sha256_file(str(path))
                if actual != digest:
                    raise RuntimeError(f"Modeling module hash mismatch: {name}")
                module_records[name] = {"path": str(path), "sha256": actual}

            bridge_path = Path(science_bridge.__file__).resolve()
            if not bridge_path.is_relative_to(science_root) or sha256_file(str(bridge_path)) != expected_science_bridge:
                raise RuntimeError("Science bridge source identity mismatch")
            module_records["scripts.successor_preparation.science_r5_1_execution_bridge_remediation1.bridge"] = {
                "path": str(bridge_path), "sha256": expected_science_bridge,
            }
            for name, mod in (("pyarrow", pyarrow), ("numpy", numpy), ("sklearn", sklearn),
                              ("catboost", catboost), ("lightgbm", lightgbm)):
                path = Path(mod.__file__).resolve()
                module_records[name] = {"path": str(path), "sha256": sha256_file(str(path))}

        except Exception as e:
            sys.stderr.write(f"Bootstrap import verification failed: {e}\n")
            sys.exit(4)

    # Handshake with supervisor: BOOTSTRAP_DONE
    handshake_payload = {
        "status": "BOOTSTRAP_DONE",
        "ns_inodes": get_namespace_inodes(),
        "module_records": module_records,
    }
    sys.stdout.write(json.dumps(handshake_payload) + "\n")
    sys.stdout.flush()

    # Wait for PROCEED ack from supervisor
    ack = sys.stdin.readline().strip()
    if ack != "PROCEED":
        sys.stderr.write(f"Unexpected ack from supervisor: '{ack}'\n")
        sys.exit(5)

    # Execute harmless probe
    out = execute_probe(mode, params)
    out["module_records"] = module_records
    sys.stdout.write(json.dumps(out) + "\n")
    sys.stdout.flush()
    sys.exit(0)


if __name__ == "__main__":
    main()
