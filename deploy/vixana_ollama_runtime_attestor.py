#!/usr/bin/python3 -I
"""Install as root-owned /usr/local/libexec/vixana-ollama-runtime-attest.

Run only via a human-managed root service. This standalone helper never imports
the mutable Vixana checkout, accepts no arguments, and sends no generation call.
"""

from __future__ import annotations

import hashlib
import json
import os
import pwd
import stat
import subprocess
import sys
import time
import urllib.request
from pathlib import Path


SERVICE = "ollama.service"
EXECUTABLE = Path("/usr/bin/ollama")
LIBRARY_ROOT = Path("/usr/lib/ollama")
MODEL = "qwen2.5-coder:3b-instruct-q4_K_M"
LISTENER = "127.0.0.1:11434"
OUTPUT = Path("/var/lib/vixana/ollama_runtime_readiness.json")
SCHEMA = "vixana.v6.ollama-runtime-readiness/1.0"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def process_starttime(pid: int) -> int:
    stat_text = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
    return int(stat_text[stat_text.rfind(")") + 2:].split()[19])


def service_state() -> dict[str, str]:
    result = subprocess.run(
        ["/usr/bin/systemctl", "show", SERVICE, "-p", "MainPID", "-p", "ActiveState",
         "-p", "SubState", "-p", "User", "-p", "ExecStart"],
        capture_output=True, text=True, check=True, timeout=5,
        env={"PATH": "/usr/bin:/bin", "LANG": "C"},
    )
    values = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    if (values.get("ActiveState") != "active" or values.get("SubState") != "running"
            or values.get("User") != "ollama"
            or "path=/usr/bin/ollama" not in values.get("ExecStart", "")
            or "argv[]=/usr/bin/ollama serve" not in values.get("ExecStart", "")):
        raise RuntimeError("Ollama service configuration or state mismatch")
    return values


def listener_owned_by(pid: int) -> bool:
    matching_inodes = set()
    for line in Path("/proc/net/tcp").read_text(encoding="ascii").splitlines()[1:]:
        fields = line.split()
        if fields[1] == "0100007F:2CAA" and fields[3] == "0A":
            matching_inodes.add(fields[9])
    if len(matching_inodes) != 1:
        return False
    for fd in Path(f"/proc/{pid}/fd").iterdir():
        try:
            target = os.readlink(fd)
        except FileNotFoundError:
            continue
        if any(target == f"socket:[{inode}]" for inode in matching_inodes):
            return True
    return False


def metadata(endpoint: str, body: bytes | None = None) -> dict:
    opener = urllib.request.build_opener(NoRedirect)
    request = urllib.request.Request(
        f"http://{LISTENER}{endpoint}", data=body,
        headers={"Content-Type": "application/json"} if body else {},
    )
    with opener.open(request, timeout=5) as response:
        raw = response.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise RuntimeError("Ollama metadata response too large")
    result = json.loads(raw)
    if type(result) is not dict:
        raise RuntimeError("Ollama metadata response must be an object")
    return result


def bundle_files() -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    if EXECUTABLE.is_symlink() or LIBRARY_ROOT.is_symlink() or not LIBRARY_ROOT.is_dir():
        raise RuntimeError("Ollama bundle path invalid")
    install_root = Path("/usr")
    files = [{"path": EXECUTABLE.relative_to(install_root).as_posix(), "sha256": file_sha256(EXECUTABLE)}]
    links = []
    for path in sorted(LIBRARY_ROOT.rglob("*")):
        if path.is_symlink():
            target = os.readlink(path)
            if Path(target).is_absolute() or not (path.parent / target).resolve().is_relative_to(LIBRARY_ROOT):
                raise RuntimeError("Ollama bundle symlink escapes root")
            links.append({"path": path.relative_to(install_root).as_posix(), "target": target})
        elif path.is_file():
            files.append({"path": path.relative_to(install_root).as_posix(), "sha256": file_sha256(path)})
        elif not path.is_dir():
            raise RuntimeError("unsupported Ollama bundle entry")
    return files, links


def main() -> None:
    if sys.argv != [sys.argv[0]] or os.geteuid() != 0:
        raise RuntimeError("root-owned attestor accepts no arguments")
    helper = Path(__file__)
    helper_stat = helper.lstat()
    helper_directory = helper.parent.stat()
    if (not stat.S_ISREG(helper_stat.st_mode) or helper_stat.st_uid != 0
            or helper_stat.st_mode & 0o022 or helper.is_symlink()
            or helper_directory.st_uid != 0 or helper_directory.st_mode & 0o022
            or helper.resolve() != Path("/usr/local/libexec/vixana-ollama-runtime-attest")):
        raise RuntimeError("attestor must be installed root-owned and immutable to ordinary users")
    output_dir = OUTPUT.parent
    directory_stat = output_dir.lstat()
    if (not stat.S_ISDIR(directory_stat.st_mode) or directory_stat.st_uid != 0
            or directory_stat.st_mode & 0o022 or output_dir.is_symlink()):
        raise RuntimeError("readiness directory must be root controlled")
    service = service_state()
    pid = int(service["MainPID"])
    if pid <= 1 or pwd.getpwuid(Path(f"/proc/{pid}").stat().st_uid).pw_name != "ollama":
        raise RuntimeError("unexpected Ollama service process")
    starttime = process_starttime(pid)
    if not listener_owned_by(pid):
        raise RuntimeError("Ollama listener does not belong to MainPID")
    running_exe = Path(f"/proc/{pid}/exe")
    if running_exe.resolve(strict=True) != EXECUTABLE:
        raise RuntimeError("running Ollama executable path mismatch")
    running_stat = running_exe.stat()
    installed_stat = EXECUTABLE.stat()
    stat_fields = ("st_dev", "st_ino", "st_size", "st_uid", "st_gid", "st_mode", "st_mtime_ns", "st_ctime_ns")
    if any(getattr(running_stat, name) != getattr(installed_stat, name) for name in stat_fields):
        raise RuntimeError("running Ollama executable stat mismatch")
    running_sha = file_sha256(running_exe)
    if running_sha != file_sha256(EXECUTABLE):
        raise RuntimeError("running Ollama executable bytes mismatch")
    files, links = bundle_files()
    version = metadata("/api/version").get("version")
    tags = metadata("/api/tags")
    matches = [row for row in tags.get("models", []) if row.get("name") == MODEL]
    if len(matches) != 1:
        raise RuntimeError("target model tag missing or duplicated")
    show = metadata("/api/show", json.dumps({"name": MODEL}).encode("utf-8"))
    relevant_show = {name: show[name] for name in (
        "template", "system", "details", "model_info", "modelfile", "capabilities",
    )}
    if "parameters" in show:
        relevant_show["parameters"] = show["parameters"]
    environment = {}
    for item in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0"):
        if not item or b"=" not in item:
            continue
        name, value = item.split(b"=", 1)
        key = name.decode("utf-8", "strict")
        if (key.startswith("OLLAMA_") or key in {
            "CUDA_VISIBLE_DEVICES", "HIP_VISIBLE_DEVICES", "ROCR_VISIBLE_DEVICES",
            "GGML_VK_VISIBLE_DEVICES",
        }):
            environment[key] = value.decode("utf-8", "strict")
    if (service_state()["MainPID"] != str(pid) or process_starttime(pid) != starttime
            or not listener_owned_by(pid)):
        raise RuntimeError("Ollama process changed during attestation")
    receipt = {
        "schema_version": SCHEMA,
        "attestor_sha256": file_sha256(helper),
        "observed_unix_seconds": int(time.time()),
        "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip(),
        "service": SERVICE, "pid": pid, "process_starttime_ticks": starttime,
        "listener": LISTENER, "listener_pid": pid,
        "executable": str(EXECUTABLE), "running_executable_sha256": running_sha,
        "executable_stat": {name: getattr(running_stat, name) for name in stat_fields},
        "bundle_files": files, "bundle_symlinks": links,
        "server_version": version, "model_name": MODEL,
        "model_digest": matches[0]["digest"], "model_show": relevant_show,
        "behavior_environment": environment,
    }
    temporary = output_dir / f".ollama_runtime_readiness.{os.getpid()}.tmp"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(receipt, stream, sort_keys=True, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, OUTPUT)
        directory_fd = os.open(output_dir, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
