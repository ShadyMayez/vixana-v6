#!/usr/bin/env python3
"""R22 bounded canonical import launcher; execution needs separate approval.

The default self-test imports no VIXANA or third-party application module.
The process-local exec guard is installed before the approved import branch.
"""

from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sys

from seccomp_exec_guard import install_exec_guard

ROOT = Path("/opt/vixana")
MANIFEST = ROOT / "r22-source-manifest.json"
OUTPUT = Path("/tmp/r22-output/r22-first-import.json")
EXPECTED = "673aadd95010e2ba58350596ebc809a1d10f756ac0fccd7b34e513b9f40d0e30"
EXPECTED_MODULES = {
    "backend.automl.v6", "backend.automl.v6.authorization",
    "backend.automl.v6.canonical", "backend.automl.v6.contracts",
    "backend.automl.v6.lineage", "backend.automl.v6.policies",
}


def verify_source() -> dict[str, object]:
    manifest = json.loads(MANIFEST.read_text())
    if (manifest.get("commit"), manifest.get("tree"), len(manifest.get("files", []))) != (
        "185f2add38055e91b4c76854456d249ce28a5e58",
        "7fc4cc3461e41761e0b9ed0e7762d7d58ac155ab", 203
    ):
        raise ValueError("accepted source manifest identity changed")
    seen: set[str] = set()
    for row in manifest["files"]:
        rel = Path(row["path"])
        if (rel.is_absolute() or ".." in rel.parts or
                not row["path"].startswith("backend/automl/v6/") or
                row["path"] in seen):
            raise ValueError("unsafe or duplicate source path")
        seen.add(row["path"])
        path = ROOT / rel
        if path.is_symlink() or not path.is_file():
            raise ValueError("source file missing or wrong type")
        hasher = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                hasher.update(chunk)
        if hasher.hexdigest() != row["sha256"]:
            raise ValueError("source byte identity changed")
        # R21's selected image removes all write bits after preserving Git's
        # read/execute distinction (0644 -> 0444, 0755 -> 0555).
        if path.stat().st_mode & 0o777 != int(row["mode"], 8) & 0o555:
            raise ValueError("source image mode changed")
    return {"files": len(seen), "manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest()}


def main(argv: list[str]) -> int:
    if argv not in (["--self-test"], ["--execute-approved-gate"]):
        raise SystemExit("exactly one R22 mode is required")
    before = verify_source()
    install_exec_guard()
    if argv == ["--self-test"]:
        try:
            os.execv("/bin/true", ["/bin/true"])
        except PermissionError as exc:
            if exc.errno != 1:
                raise
            record = {"status": "SYNTHETIC_EXEC_DENIED", "errno": exc.errno,
                      "source_before": before, "source_after": verify_source(),
                      "vixana_modules_imported": 0}
            print(json.dumps(record, sort_keys=True))
            return 0
        raise RuntimeError("exec guard failed to deny execv")

    # This branch is reserved for a separately authorized owner/Science run.
    events: Counter[str] = Counter()
    open_paths: list[str] = []
    def observe(event: str, args: tuple[object, ...]) -> None:
        if event.startswith(("open", "os.", "socket.", "subprocess.")):
            events[event] += 1
        if event == "open" and args and len(open_paths) < 256:
            value = args[0]
            if isinstance(value, (str, bytes)):
                open_paths.append(os.fsdecode(value))
    sys.addaudithook(observe)
    sys.path.insert(0, str(ROOT))
    from backend.automl.v6.canonical import canonical_digest

    digest = canonical_digest({"r22": "synthetic"})
    after = verify_source()
    if digest != EXPECTED or after != before:
        raise ValueError("canonical digest or accepted source changed")
    imported = sorted(name for name in sys.modules if name.startswith("backend.automl.v6"))
    if set(imported) != EXPECTED_MODULES:
        raise ValueError("actual VIXANA import closure differs from approved six modules")
    children_path = Path(f"/proc/self/task/{os.getpid()}/children")
    child_pids = children_path.read_text().split()
    if child_pids or events.get("os.fork", 0) or events.get("subprocess.Popen", 0):
        raise ValueError("unexpected child process activity")
    mountinfo_sha256 = hashlib.sha256(Path("/proc/self/mountinfo").read_bytes()).hexdigest()
    record = {"status": "FIRST_CANONICAL_DIGEST_OBSERVED", "digest": digest,
              "pid": os.getpid(), "ppid": os.getppid(),
              "uid": os.getuid(), "gid": os.getgid(),
              "source_before": before, "source_after": after,
              "vixana_modules_imported": imported,
              "python_audit_event_counts": dict(sorted(events.items())),
              "python_audit_open_paths_first_256": open_paths,
              "python_audit_open_path_limit": 256,
              "child_pids_at_completion": child_pids,
              "mountinfo_sha256": mountinfo_sha256,
              "audit_limit": "Python audit events are not a complete native syscall trace"}
    raw = (json.dumps(record, sort_keys=True) + "\n").encode()
    with OUTPUT.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    # stdout is a second evidence channel because an ephemeral output tmpfs may
    # disappear when the container exits. The external collector can recompute
    # the digest from the canonical JSON line written above.
    print(json.dumps({"record": record,
                      "receipt_sha256": hashlib.sha256(raw).hexdigest()}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
