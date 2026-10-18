#!/usr/bin/env python3
"""Package and verify the one-attempt R31 owner-led Gate 1 evidence.

This is an offline packager. It does not invoke any controller or launcher.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import stat
import subprocess
import zipfile

from tools.recovery.controller_sandbox import (
    MODULES, load_approval, sha, validate_approval, verify_committed_launcher,
    verify_package, verify_qualification,
)


PACKAGE = Path("artifacts/r31/controller-qualification/owner-gate1-04416a4")
DECISION = Path("docs/engineering/recovery/R31_GATE1_OWNER_GOVERNANCE_DECISION.md")
RESULT = Path("docs/engineering/recovery/R31_GATE1_OWNER_EXECUTION_RESULT.md")
PREFLIGHT = Path("artifacts/r31/gate1-owner-evidence/preflight.json")
OLD_BYTES = Path("artifacts/r31/VIXANA_R31_GATE1_SCIENCE_REVIEW_BYTES_20261018.tar.gz")
OLD_BYTES_SHA = "10f20c47e9cc7b0f9ed245d757eff7c8138b8c102ea401ff805c618decbf142f"
EXPECTED = "c47eeb1a143d4c812becacff70a96a6f4f8e8ca43767d8aa4748b3df8bf77d69"
MANIFEST = "SHA256SUMS.json"


def git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(repo), *args])


def regular(path: Path, limit: int = 8_000_000) -> bytes:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("unsafe evidence file: " + str(path))
    return path.read_bytes()


def collect(repo: Path) -> dict[str, bytes]:
    repo = repo.resolve()
    package = repo / PACKAGE
    proposal, digest = verify_package(package)
    if digest != EXPECTED or not proposal["launcher_committed"]:
        raise ValueError("owner proposal identity differs")
    verify_committed_launcher(repo, proposal)
    qualification = verify_qualification(package, digest)
    decision_raw = regular(repo / DECISION)
    result_raw = regular(repo / RESULT)
    head = git(repo, "rev-parse", "HEAD").decode().strip()
    for path, raw in ((DECISION, decision_raw), (RESULT, result_raw)):
        if git(repo, "show", head + ":" + path.as_posix()) != raw:
            raise ValueError("uncommitted evidence document: " + str(path))
    decision = load_approval(repo, repo / DECISION)
    validate_approval(decision, digest)
    if git(repo, "diff", "--name-only", proposal["source_commit"], "HEAD", "--", "backend/automl/v6").strip():
        raise ValueError("protected V6 source changed")
    if sha(regular(repo / OLD_BYTES, 50_000_000)) != OLD_BYTES_SHA:
        raise ValueError("prior exact runtime byte bundle changed")

    attempt = package / "attempts/gate1-normal"
    if (package / "attempts/gate1-optimized").exists():
        raise ValueError("unexpected second real attempt")
    live = json.loads(regular(attempt / "receipt.json"))
    started = json.loads(regular(attempt / "started.json"))
    reservation_path = repo / "artifacts/r31/gate1-reservations" / (digest + ".json")
    reservation_raw = regular(reservation_path)
    reservation = json.loads(reservation_raw)
    if (reservation != {"proposal_sha256": digest, "approval_sha256": sha(decision_raw), "attempt_spent": True}
            or started.get("proposal_sha256") != digest or started.get("no_retry") is not True
            or live.get("proposal_sha256") != digest or live.get("mode") != "gate1"
            or live.get("optimized") is not False or live.get("passed") is not True
            or live.get("actual_controller_import") is not True or live.get("returncode") != 0
            or live.get("post_error") is not None or live.get("gate2_executed") is not False
            or live.get("gate3_executed") is not False or live.get("source_pre_post_match") is not True
            or live.get("runtime_pre_post_match") is not True):
        raise ValueError("one-attempt receipt or reservation differs")
    stdout = regular(attempt / "stdout.log")
    stderr = regular(attempt / "stderr.log")
    if sha(stdout) != live["stdout_sha256"] or sha(stderr) != live["stderr_sha256"] or stderr:
        raise ValueError("real attempt logs differ")
    lines = [json.loads(line) for line in stdout.splitlines()]
    if (len(lines) != 2 or lines[0].get("phase") != "GUARDS_INSTALLED"
            or lines[1].get("status") != "PASS" or lines[1].get("mode") != "gate1"
            or set(lines[1].get("engine_modules", ())) != MODULES
            or lines[1].get("source_before") != proposal["source_files"]
            or lines[1].get("source_after") != proposal["source_files"]
            or not set(lines[1].get("python_audit_open_paths", ())) <= set(proposal["readable_files"])):
        raise ValueError("real import observation differs")
    preflight_raw = regular(repo / PREFLIGHT)
    preflight = json.loads(preflight_raw)
    if (preflight.get("proposal_sha256") != digest or preflight.get("decision_id") != decision["decision_id"]
            or preflight.get("synthetic_attempts") != 20 or preflight.get("synthetic_all_passed") is not True
            or preflight.get("visible_writable_fds_in_package_or_runtime") != []):
        raise ValueError("preflight differs")

    data = {
        "review/owner-decision.md": decision_raw,
        "review/execution-result.md": result_raw,
        "review/prior-residual-risk-assessment.md": regular(repo / "docs/engineering/recovery/R31_GATE1_RESIDUAL_RISK_ASSESSMENT.md"),
        "controller/proposal.json": regular(package / "proposal.json"),
        "controller/qualification.json": regular(package / "qualification.json"),
        "runtime/R31_RUNTIME_MANIFEST.json": regular(Path(proposal["runtime_location"]) / "R31_RUNTIME_MANIFEST.json"),
        "custody/preflight.json": preflight_raw,
        "custody/reservation.json": reservation_raw,
    }
    for subtree, key in (("source", "source_files"), ("launcher", "launcher_files")):
        for name in proposal[key]:
            data[subtree + "/" + name] = regular(package / subtree / name)
    for item in qualification["attempts"]:
        name = item["mode"] + ("-optimized" if item["optimized"] else "-normal")
        for leaf in ("started.json", "receipt.json", "stdout.log", "stderr.log"):
            data["synthetic/" + name + "/" + leaf] = regular(package / "attempts" / name / leaf)
    for leaf in ("started.json", "receipt.json", "stdout.log", "stderr.log"):
        data["live/gate1-normal/" + leaf] = regular(attempt / leaf)

    receipt = {
        "schema": "vixana.r31.owner-gate1-evidence/1",
        "ending_head": head,
        "ending_tree": git(repo, "rev-parse", "HEAD^{tree}").decode().strip(),
        "source_commit": proposal["source_commit"],
        "source_tree": proposal["source_tree"],
        "proposal_sha256": digest,
        "previous_proposal_sha256": proposal["previous_proposal_sha256"],
        "owner_decision_id": decision["decision_id"],
        "owner_review_type": decision["review_type"],
        "independence_status": decision["independence_status"],
        "owner_decision_sha256": sha(decision_raw),
        "source_instruction_sha256": decision["source_instruction_sha256"],
        "qualification_sha256": sha(data["controller/qualification.json"]),
        "synthetic_attempts": len(qualification["attempts"]),
        "gate1_attempts": 1,
        "gate1_passed": True,
        "gate2_executed": False,
        "gate3_executed": False,
        "actual_v6_modules": lines[1]["engine_modules"],
        "python_audit_counts": lines[1]["python_audit_counts"],
        "preflight_sha256": sha(preflight_raw),
        "reservation_sha256": sha(reservation_raw),
        "live_receipt_sha256": sha(data["live/gate1-normal/receipt.json"]),
        "live_stdout_sha256": live["stdout_sha256"],
        "live_stderr_sha256": live["stderr_sha256"],
        "runtime_manifest_sha256": proposal["runtime_manifest_sha256"],
        "interpreter_sha256": proposal["interpreter_sha256"],
        "bubblewrap_sha256": proposal["bubblewrap_sha256"],
        "prior_runtime_byte_bundle_sha256": OLD_BYTES_SHA,
        "native_syscall_trace_complete": False,
        "peak_resource_use_measured": False,
        "stage2_exit": False,
    }
    data["R31_OWNER_GATE1_RECEIPT.json"] = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()
    return data


def write(repo: Path, output: Path) -> dict:
    if output.exists():
        raise FileExistsError(output)
    data = collect(repo)
    sums = {name: sha(raw) for name, raw in sorted(data.items())}
    data[MANIFEST] = (json.dumps({"schema": "vixana.r31.owner-gate1-sha256/1", "members": sums},
                                 sort_keys=True, indent=2) + "\n").encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, raw in sorted(data.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, raw)
    return {"path": str(output), "sha256": sha(output.read_bytes()), "members": len(data)}


def verify(path: Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or MANIFEST not in names:
            raise ValueError("evidence inventory invalid")
        manifest = json.loads(archive.read(MANIFEST))
        if manifest["schema"] != "vixana.r31.owner-gate1-sha256/1":
            raise ValueError("evidence manifest schema differs")
        sums = manifest["members"]
        if set(names) != set(sums) | {MANIFEST}:
            raise ValueError("evidence inventory differs")
        for member in archive.infolist():
            if member.is_dir() or stat.S_IFMT(member.external_attr >> 16) != stat.S_IFREG:
                raise ValueError("nonregular evidence member")
            if member.filename != MANIFEST and sha(archive.read(member)) != sums[member.filename]:
                raise ValueError("evidence member digest differs")
        if archive.testzip() is not None:
            raise ValueError("ZIP integrity failure")
        return {"verified": True, "members": len(names), "sha256": sha(path.read_bytes())}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--out", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.verify:
        result = verify(args.verify)
    elif args.out:
        result = write(args.repo, args.out)
    else:
        parser.error("provide --out or --verify")
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
