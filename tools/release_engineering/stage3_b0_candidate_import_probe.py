"""Capture import-only observations for the pinned B0 model-library locks.

This probe is intentionally narrower than AMLB runner qualification.  It
imports only the libraries named by each candidate lock, under an unshared
network namespace, and never opens benchmark data or calls fit/predict APIs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "vixana.stage3.b0-candidate-library-import-observations/1"
OBSERVATION_DIR = "artifacts/stage3_b0_runtime_qualification_20261026/candidate_imports"
ENVIRONMENTS = {
    "VIXANA_CORE": {
        "directory": "core",
        "manifest_sha256": "cfc25b8566ea795c908ecf4e171dd0d9e804c3f48af47d724642cab86d73d74d",
        "lock_sha256": "bdaf657a4e34b62dced05ca94cd6d903fd720adef9daba85b854cf456f86a734",
        "imports": ["numpy", "sklearn", "catboost"],
    },
    "TUNED_RF": {
        "directory": "tuned_rf",
        "manifest_sha256": "d6a00b052ff284d289f94f04cafded39817747b9dc3d914b375a81cf58c39ea0",
        "lock_sha256": "38c379f36fc777b3990bad11d0073373516f29af1d8815aae5cec35c60dba43b",
        "imports": ["numpy", "sklearn", "pandas", "psutil", "pyarrow"],
    },
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _child_program(comparator: str) -> str:
    imports = json.dumps(ENVIRONMENTS[comparator]["imports"])
    return f'''import hashlib, importlib, importlib.metadata, json, platform, re, sys, tomllib
from pathlib import Path
root = Path({str(ROOT)!r})
directory = {ENVIRONMENTS[comparator]["directory"]!r}
manifest_path = root / "docs/benchmark/stage3_b0_environments" / directory / "manifest.json"
lock_path = root / "docs/benchmark/stage3_b0_environments" / directory / "pylock.toml"
manifest_bytes, lock_bytes = manifest_path.read_bytes(), lock_path.read_bytes()
manifest, lock = json.loads(manifest_bytes), tomllib.loads(lock_bytes.decode())
normalize = lambda value: re.sub(r"[-_.]+", "-", value).lower()
expected = {{normalize(row["name"]): row["version"] for row in lock["packages"]}}
installed = {{name: importlib.metadata.version(name) for name in sorted(expected)}}
if installed != expected:
    raise SystemExit("installed distributions differ from the pinned pylock")
modules = {imports}
for module in modules:
    importlib.import_module(module)
record = {{
    "comparator": {comparator!r},
    "dataset_content_access": False,
    "exit_status": 0,
    "fit_called": False,
    "imports": modules,
    "installed_package_versions": installed,
    "lock_sha256": hashlib.sha256(lock_bytes).hexdigest(),
    "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
    "network_access": "BLOCKED_BY_UNSHARED_NAMESPACE",
    "platform": platform.platform(),
    "python_implementation": platform.python_implementation(),
    "python_version": platform.python_version(),
    "prediction_generated": False,
    "worker_launched": False,
}}
print(json.dumps(record, sort_keys=True, separators=(",", ":")))
'''


def capture_candidate_import_observations(
    python_by_comparator: dict[str, Path], *, repo_root: Path = ROOT,
) -> dict[str, object]:
    """Run both locked package import probes and persist logs plus digest record."""
    if repo_root.resolve() != ROOT.resolve():
        raise BenchmarkContractError("candidate import probe requires the canonical repository")
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise BenchmarkContractError("bwrap is required for network-isolated candidate imports")
    evidence: dict[str, object] = {
        "schema": SCHEMA,
        "purpose": "CANDIDATE_MODEL_LIBRARY_IMPORTS_ONLY_NOT_AMLB_RUNNER_QUALIFICATION",
        "physical_fit_authority": 0,
        "observations": {},
    }
    output_root = ROOT / OBSERVATION_DIR
    output_root.mkdir(parents=True, exist_ok=True)
    observations: dict[str, object] = {}
    for comparator, identity in ENVIRONMENTS.items():
        # Keep the venv launcher path: resolving it follows the symlink to the
        # base interpreter and drops the virtual-environment package context.
        python = Path(os.path.abspath(python_by_comparator[comparator]))
        if not python.is_file():
            raise BenchmarkContractError(f"candidate interpreter is absent: {comparator}")
        directory = identity["directory"]
        base = ROOT / "docs/benchmark/stage3_b0_environments" / directory
        manifest_path, lock_path = base / "manifest.json", base / "pylock.toml"
        if _sha256(manifest_path) != identity["manifest_sha256"] or _sha256(lock_path) != identity["lock_sha256"]:
            raise BenchmarkContractError(f"candidate source identity changed: {comparator}")
        lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
        args = [
            bwrap, "--unshare-net", "--ro-bind", "/", "/", "--proc", "/proc",
            "--dev", "/dev", "--tmpfs", "/tmp", "--chdir", str(ROOT),
            "--setenv", "HOME", "/tmp", str(python), "-I", "-c", _child_program(comparator),
        ]
        result = subprocess.run(args, check=False, capture_output=True, text=True, timeout=120)
        log_path = output_root / f"{directory}.jsonl"
        log_bytes = result.stdout.encode("utf-8")
        log_path.write_bytes(log_bytes)
        if result.returncode != 0:
            raise BenchmarkContractError(
                f"candidate imports failed for {comparator} (exit {result.returncode}): "
                + result.stderr.strip()
            )
        try:
            observed = json.loads(result.stdout)
        except ValueError as exc:
            raise BenchmarkContractError(f"candidate probe emitted invalid JSON: {comparator}") from exc
        expected_versions = {row["name"].lower().replace("_", "-"): row["version"] for row in lock["packages"]}
        if observed.get("installed_package_versions") != expected_versions:
            raise BenchmarkContractError(f"candidate lock versions differ from installed runtime: {comparator}")
        observations[comparator] = {
            "status": "PASS_IMPORT_ONLY",
            "log_path": str(log_path.relative_to(ROOT)),
            "log_sha256": hashlib.sha256(log_bytes).hexdigest(),
            "manifest_sha256": identity["manifest_sha256"],
            "lock_sha256": identity["lock_sha256"],
            "observed": observed,
        }
    evidence["observations"] = observations
    evidence["digest"] = canonical_digest(evidence)
    return evidence


def verify_candidate_import_observations(
    evidence: object, *, repo_root: Path = ROOT,
) -> dict[str, object]:
    if type(evidence) is not dict:
        raise BenchmarkContractError("candidate import evidence must be an object")
    if repo_root.resolve() != ROOT.resolve():
        raise BenchmarkContractError("candidate import evidence requires the canonical repository")
    digest = evidence.get("digest")
    without = {key: value for key, value in evidence.items() if key != "digest"}
    if (evidence.get("schema") != SCHEMA or evidence.get("physical_fit_authority") != 0
            or evidence.get("purpose") != "CANDIDATE_MODEL_LIBRARY_IMPORTS_ONLY_NOT_AMLB_RUNNER_QUALIFICATION"
            or digest != canonical_digest(without)):
        raise BenchmarkContractError("candidate import evidence identity or digest mismatch")
    observations = evidence.get("observations")
    if not isinstance(observations, dict) or set(observations) != set(ENVIRONMENTS):
        raise BenchmarkContractError("candidate import evidence comparator set mismatch")
    for comparator, identity in ENVIRONMENTS.items():
        row = observations[comparator]
        if not isinstance(row, dict) or row.get("status") != "PASS_IMPORT_ONLY":
            raise BenchmarkContractError(f"candidate import status invalid: {comparator}")
        base = ROOT / "docs/benchmark/stage3_b0_environments" / identity["directory"]
        if (_sha256(base / "manifest.json") != identity["manifest_sha256"]
                or _sha256(base / "pylock.toml") != identity["lock_sha256"]
                or row.get("manifest_sha256") != identity["manifest_sha256"]
                or row.get("lock_sha256") != identity["lock_sha256"]):
            raise BenchmarkContractError(f"candidate lock or manifest identity mismatch: {comparator}")
        log_path = ROOT / str(row.get("log_path", ""))
        if (not log_path.is_file() or _sha256(log_path) != row.get("log_sha256")
                or log_path.parent != (ROOT / OBSERVATION_DIR)):
            raise BenchmarkContractError(f"candidate import log custody invalid: {comparator}")
        try:
            observed = json.loads(log_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise BenchmarkContractError(f"candidate import log unreadable: {comparator}") from exc
        if observed != row.get("observed") or observed.get("comparator") != comparator:
            raise BenchmarkContractError(f"candidate import observation mismatch: {comparator}")
        if (observed.get("lock_sha256") != identity["lock_sha256"]
                or observed.get("manifest_sha256") != identity["manifest_sha256"]
                or observed.get("network_access") != "BLOCKED_BY_UNSHARED_NAMESPACE"
                or observed.get("dataset_content_access") is not False
                or observed.get("fit_called") is not False
                or observed.get("prediction_generated") is not False
                or observed.get("worker_launched") is not False
                or observed.get("imports") != identity["imports"]):
            raise BenchmarkContractError(f"candidate import scope or source identity mismatch: {comparator}")
    return json.loads(json.dumps(evidence, sort_keys=True))


def load_candidate_import_observations(*, repo_root: Path = ROOT) -> dict[str, object]:
    path = repo_root / "docs/benchmark/stage3_b0_candidate_library_import_observations.json"
    try:
        evidence = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BenchmarkContractError("candidate import evidence record is unavailable") from exc
    return verify_candidate_import_observations(evidence, repo_root=repo_root)


def inspect_candidate_import_observations(*, repo_root: Path = ROOT) -> dict[str, object]:
    """Report supplemental import evidence without converting missing logs to passes."""
    record_path = repo_root / "docs/benchmark/stage3_b0_candidate_library_import_observations.json"
    try:
        evidence = json.loads(record_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"status": "MISSING_EVIDENCE_RECORD", "missing": [str(record_path.relative_to(repo_root))], "changed": []}
    except (OSError, ValueError):
        return {"status": "INVALID_EVIDENCE_RECORD", "missing": [], "changed": [str(record_path.relative_to(repo_root))]}
    digest = evidence.get("digest") if isinstance(evidence, dict) else None
    if not isinstance(evidence, dict) or digest != canonical_digest({k: v for k, v in evidence.items() if k != "digest"}):
        return {"status": "INVALID_EVIDENCE_RECORD", "missing": [], "changed": [str(record_path.relative_to(repo_root))]}
    missing, changed = [], []
    observations = evidence.get("observations")
    if not isinstance(observations, dict) or set(observations) != set(ENVIRONMENTS):
        return {"status": "INVALID_EVIDENCE_RECORD", "missing": [], "changed": [str(record_path.relative_to(repo_root))]}
    for comparator, identity in ENVIRONMENTS.items():
        row = observations[comparator]
        base = repo_root / "docs/benchmark/stage3_b0_environments" / identity["directory"]
        if (_sha256(base / "manifest.json") != identity["manifest_sha256"]
                or _sha256(base / "pylock.toml") != identity["lock_sha256"]
                or row.get("manifest_sha256") != identity["manifest_sha256"]
                or row.get("lock_sha256") != identity["lock_sha256"]):
            changed.append(comparator + ":source_identity")
            continue
        path = repo_root / str(row.get("log_path", ""))
        if not path.is_file():
            missing.append(comparator)
        elif _sha256(path) != row.get("log_sha256"):
            changed.append(comparator)
    if changed:
        status = "INVALID_CUSTODY_ARTIFACTS"
    elif missing:
        status = "MISSING_CUSTODY_ARTIFACTS"
    else:
        try:
            verify_candidate_import_observations(evidence, repo_root=repo_root)
        except BenchmarkContractError:
            status = "INVALID_CUSTODY_ARTIFACTS"
            changed.append("record_validation")
        else:
            status = "VERIFIED"
    return {
        "status": status,
        "digest": digest,
        "missing": sorted(missing),
        "changed": sorted(changed),
        "log_digests": {
            key: row["log_sha256"] for key, row in observations.items()
        } if status == "VERIFIED" else {},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core-python", type=Path, required=True)
    parser.add_argument("--tuned-rf-python", type=Path, required=True)
    parser.add_argument("--write-record", action="store_true")
    args = parser.parse_args()
    record = capture_candidate_import_observations({
        "VIXANA_CORE": args.core_python,
        "TUNED_RF": args.tuned_rf_python,
    })
    encoded = json.dumps(record, indent=2, sort_keys=True) + "\n"
    if args.write_record:
        (ROOT / "docs/benchmark/stage3_b0_candidate_library_import_observations.json").write_text(encoded, encoding="utf-8")
    sys.stdout.write(encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
