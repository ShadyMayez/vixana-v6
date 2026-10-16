"""Harmless fixed-mode probe worker for Science R5.1 Resource Sandbox.

STEP_ID: VIXANA_V6_CODEX_RESOURCE_SANDBOX_REMEDIATION1

Protocol:
1. Receives handshake request on stdin.
2. Performs bootstrap: requires the pinned unified checkout and imports runtime source identity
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
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict


@contextmanager
def _fixed_ridge_private_dir():
    """Fixed path in a fresh private /tmp, required for advance byte approval."""
    from scripts.successor_preparation.science_r5_1_resource_sandbox_remediation1.ridge_authorization import WORKER_PRIVATE_DIR
    WORKER_PRIVATE_DIR.mkdir(mode=0o700, exist_ok=False)
    try:
        yield str(WORKER_PRIVATE_DIR)
    finally:
        shutil.rmtree(WORKER_PRIVATE_DIR)


def _run_paused_authentic_worker(args: list[str], payload: str | None, timeout: float) -> tuple[int, str, str, str]:
    """Prove child scope membership before execing the fixed authentic worker argv."""
    fixed_prefix = [sys.executable, "-m", "backend.automl.v6.modeling_worker_child"]
    if args != ["--no-fit-attestation"] and not (
        len(args) == 4 and args[0] == "--request-path" and args[2] == "--response-path"
        and args[1].startswith("/tmp/vixana_ridge_") and args[3].startswith("/tmp/vixana_ridge_")
    ):
        raise ValueError("authentic worker argv is not allowlisted")
    proc = subprocess.Popen(
        ["/usr/bin/sh", "-c", 'kill -STOP $$; exec "$@"', "vixana-fixed-worker", *fixed_prefix, *args],
        stdin=subprocess.PIPE if payload is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        stopped_pid, status = os.waitpid(proc.pid, os.WUNTRACED)
        if stopped_pid != proc.pid or not os.WIFSTOPPED(status):
            raise RuntimeError("authentic worker did not pause before execution")
        child_cgroup = Path(f"/proc/{proc.pid}/cgroup").read_text(encoding="ascii").strip()
        own_cgroup = Path("/proc/self/cgroup").read_text(encoding="ascii").strip()
        if (child_cgroup != own_cgroup
                or not any(re.fullmatch(r"0::.*vixana-probe-[0-9a-f]{12}\.scope", line)
                           for line in child_cgroup.splitlines())):
            raise RuntimeError("authentic worker is not inside the verified transient scope")
        from scripts.successor_preparation.unified_repo_binding_v1 import UNIFIED_REPO_ROOT
        from scripts.successor_preparation.science_r5_1_execution_bridge_remediation1.contracts import EXPECTED_MODULE_SHA256
        worker_path = UNIFIED_REPO_ROOT / "backend/automl/v6/modeling_worker_child.py"
        if sha256_file(str(worker_path)) != EXPECTED_MODULE_SHA256["backend.automl.v6.modeling_worker_child"]:
            raise RuntimeError("authentic worker source changed before execution")
        os.kill(proc.pid, signal.SIGCONT)
        stdout, stderr = proc.communicate(input=payload, timeout=timeout)
        return proc.returncode, stdout, stderr, child_cgroup
    except BaseException:
        proc.kill()
        proc.communicate()
        raise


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

    elif mode == "no_fit_attestation":
        # This process is only a fixed launcher. The authentic Modeling worker
        # performs validation through its own CLI entry point inside this scope.
        from scripts.successor_preparation.science_r5_1_worker_attestation1 import validate_attestation_envelope
        envelope = params["attestation"]
        validate_attestation_envelope(envelope)
        storage = execute_probe("tmpfs_inspect", {})
        result["tmpfs_stats"] = storage["tmpfs_stats"]
        result["device_inspection"] = storage["mount_details"]
        child = subprocess.run(
            [sys.executable, "-m", "backend.automl.v6.modeling_worker_child", "--no-fit-attestation"],
            input=json.dumps(envelope, sort_keys=True, separators=(",", ":")),
            text=True, capture_output=True, timeout=20, check=False,
        )
        result["authentic_worker_exit_code"] = child.returncode
        if child.returncode != 0:
            result["status"] = "WORKER_REJECTED"
            result["worker_error"] = child.stderr[:500]
        else:
            try:
                report = json.loads(child.stdout)
            except (ValueError, UnicodeError) as exc:
                raise RuntimeError("authentic worker returned invalid JSON") from exc
            result["authentic_worker_report"] = report
            result["worker_cgroup"] = Path("/proc/self/cgroup").read_text().strip()
            if (report.get("status") != "NO_FIT_OBSERVED_TEST_ONLY"
                    or report.get("cgroup") != result["worker_cgroup"]
                    or report.get("production_receipt") is not False
                    or report.get("fit_invoked") is not False):
                result["status"] = "WORKER_REJECTED"

    elif mode in ("guarded_ridge_dry_run", "guarded_ridge_fit"):
        from scripts.successor_preparation.science_r5_1_guarded_ridge_smoke_handoff1 import (
            serialize_authentic_worker_request, validate_guarded_ridge_request,
        )
        request = params["request"]
        validate_guarded_ridge_request(request)
        own_cgroup = Path("/proc/self/cgroup").read_text(encoding="ascii").strip()
        if not any(re.fullmatch(r"0::.*vixana-probe-[0-9a-f]{12}\.scope", line)
                   for line in own_cgroup.splitlines()):
            raise RuntimeError("guarded Ridge mode requires the supervisor's transient scope")
        storage = execute_probe("tmpfs_inspect", {})
        result["tmpfs_stats"] = storage["tmpfs_stats"]
        result["device_inspection"] = storage["mount_details"]
        if (storage["mount_details"].get("gpu_present") is not False
                or storage["mount_details"].get("dbus_present") is not False):
            raise RuntimeError("CPU-only device and private bus restrictions are unverified")
        from scripts.successor_preparation.science_r5_1_resource_sandbox_remediation1.contracts import SandboxPolicy
        from scripts.successor_preparation.unified_repo_binding_v1 import UNIFIED_REPO_ROOT
        policy = SandboxPolicy()
        expected_mounts = {
            "/": policy.root_tmpfs_bytes, "/tmp": policy.tmp_tmpfs_bytes,
            "/dev": policy.dev_tmpfs_bytes, "/run": policy.run_tmpfs_bytes,
        }
        if any(not 0 < storage["tmpfs_stats"].get(path, {}).get("total_bytes", 0) <= cap + 4096
               for path, cap in expected_mounts.items()):
            raise RuntimeError("private writable storage limits are unverified")
        mount_lines = Path("/proc/self/mountinfo").read_text(encoding="utf-8").splitlines()
        source_mounts = [line.split() for line in mount_lines
                         if len(line.split()) > 5 and line.split()[4] == str(UNIFIED_REPO_ROOT)]
        if len(source_mounts) != 1 or "ro" not in source_mounts[0][5].split(","):
            raise RuntimeError("unified source mount is not read-only")
        private_context = (_fixed_ridge_private_dir() if mode == "guarded_ridge_fit" else
                           tempfile.TemporaryDirectory(prefix="vixana_ridge_", dir="/tmp"))
        with private_context as scratch:
            private = Path(scratch)
            worker_request = serialize_authentic_worker_request(request, private)
            result["worker_request_sha256"] = sha256_file(str(private / "worker_request.json"))
            if mode == "guarded_ridge_fit":
                approved_sha = params.get("_expected_worker_request_sha256")
                if (type(approved_sha) is not str or not re.fullmatch(r"[0-9a-f]{64}", approved_sha)
                        or result["worker_request_sha256"] != approved_sha):
                    raise PermissionError("serialized worker request differs from owner-approved bytes")
            result["train_features_sha256"] = sha256_file(worker_request["train_features_path"])
            result["validation_features_sha256"] = sha256_file(worker_request["eval_features_path"])
            result["worker_request_contract_validated"] = True
            if mode == "guarded_ridge_dry_run":
                code, stdout, stderr, child_cgroup = _run_paused_authentic_worker(
                    ["--no-fit-attestation"], json.dumps(request["attestation"], separators=(",", ":")), 20,
                )
                result["authentic_worker_exit_code"] = code
                result["worker_cgroup"] = child_cgroup
                if code != 0:
                    result["status"] = "WORKER_REJECTED"
                    result["worker_error"] = stderr[:500]
                else:
                    result["authentic_worker_report"] = json.loads(stdout)
                    if (result["authentic_worker_report"].get("status") != "NO_FIT_OBSERVED_TEST_ONLY"
                            or result["authentic_worker_report"].get("cgroup") != child_cgroup
                            or (private / "estimator.joblib").exists()
                            or (private / "worker_response.json").exists()):
                        result["status"] = "WORKER_REJECTED"
            else:
                # This branch is never used in handoff qualification. A future
                # supervisor permit must be consumed before it can be reached.
                code, stdout, stderr, child_cgroup = _run_paused_authentic_worker(
                    ["--request-path", str(private / "worker_request.json"),
                     "--response-path", str(private / "worker_response.json")], None, 180,
                )
                result["authentic_worker_exit_code"] = code
                result["worker_cgroup"] = child_cgroup
                if code != 0 or not (private / "worker_response.json").is_file():
                    result["status"] = "WORKER_REJECTED"
                    result["worker_error"] = stderr[:500]
                else:
                    response = json.loads((private / "worker_response.json").read_text(encoding="utf-8"))
                    if response.get("status") != "SUCCESS" or response.get("learner_id") != "ridge_regression":
                        result["status"] = "WORKER_REJECTED"
                    else:
                        import joblib
                        import numpy as np
                        estimator = joblib.load(private / "estimator.joblib")
                        validation = np.load(private / "validation_features.npy", allow_pickle=False)
                        predictions = np.asarray(estimator.predict(validation), dtype=np.float64)
                        if predictions.shape != (len(request["val_targets"]),) or not np.all(np.isfinite(predictions)):
                            raise RuntimeError("held-out Ridge prediction contract failed")
                        result["validation_predictions"] = predictions.tolist()
                        result["fit_count"] = 1
                        result["worker_response"] = {
                            "schema_version": response.get("schema_version"),
                            "artifact_sha256": response.get("artifact_sha256"),
                            "peak_rss_bytes": response.get("peak_rss_bytes"),
                            "fit_duration_seconds": response.get("fit_duration_seconds"),
                        }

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
    if mode in ("no_fit_attestation", "guarded_ridge_dry_run", "guarded_ridge_fit") and do_runtime_import is not True:
        sys.stderr.write("authentic worker attestation requires pinned runtime verification\n")
        sys.exit(3)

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
            from scripts.successor_preparation.unified_repo_binding_v1 import (
                EXPECTED_SCIENCE_SOURCE_SHA256,
                UNIFIED_REPO_ROOT,
                verify_science_source_files,
            )

            modeling_root = UNIFIED_REPO_ROOT
            expected = dict(EXPECTED_MODULE_SHA256)
            science_ok, science_reason = verify_science_source_files()
            if not science_ok:
                raise RuntimeError(science_reason)
            bridge_key = "scripts/successor_preparation/science_r5_1_execution_bridge_remediation1/bridge.py"
            expected_science_bridge = EXPECTED_SCIENCE_SOURCE_SHA256[bridge_key]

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
            if not bridge_path.is_relative_to(modeling_root) or sha256_file(str(bridge_path)) != expected_science_bridge:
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
    sys.exit(0 if mode not in ("no_fit_attestation", "guarded_ridge_dry_run", "guarded_ridge_fit")
             or out["status"] == "OK" else 6)


if __name__ == "__main__":
    main()
