"""Regenerate no-data import observations from pinned B0 runner inputs.

The probes run only imports in unprivileged, network-isolated processes. They
never load benchmark data or invoke fit, predict, worker, or scoring APIs.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "vixana.stage3.b0-runner-import-observations/1"
AML_COMMIT = "73823c55d8674761aab25520a75cbeea065ca124"
OUTPUT_DIR = "artifacts/stage3_b0_runtime_qualification_20261026/logs"
SOURCE_DIR = f"artifacts/stage3_b0_runtime_qualification_20261026/source_recovery/automlbenchmark-{AML_COMMIT}"
RUNS_DIR = "artifacts/stage3_b0_runtime_qualification_20261026"
RUNNERS = {
    "VIXANA_CORE": {
        "directory": "core",
        "manifest_sha256": "cfc25b8566ea795c908ecf4e171dd0d9e804c3f48af47d724642cab86d73d74d",
        "runner_closure_sha256": "3029fe7f0b6a56ab92ed39e3fdfb4e38a04b4977173ddd4f3e969ea2de7f83f5",
        "runner_pylock_sha256": "d081ffe6bd59fe3c34c32c809c3847a08f52bc75f8aed760810cf2cf5ed34789",
        "adapter_source_sha256": "3db6b6911060655b20fb222ed70c4bc672eb7a904b14f81cdcc464041370455d",
        "python_path": f"{RUNS_DIR}/core_runner/bin/python",
        "inventory_requirements_sha256": "e3d9bb7a9328eedd9d8784f0181deca383ecf99b8343a0be741635d542d0e978",
    },
    "TUNED_RF": {
        "directory": "tuned_rf",
        "manifest_sha256": "d6a00b052ff284d289f94f04cafded39817747b9dc3d914b375a81cf58c39ea0",
        "runner_closure_sha256": "1986a2e290858ed135cfda29eec3f4eec0ce5cc540b990123785fdb0bcbdfb27",
        "runner_pylock_sha256": "044c5f36e923a281388cf6247103bfce610f11f7d0b8b05e8ac474b398ccebb3",
        "adapter_source_sha256": "af90e23dc3a3b3c4241fb7ff97e41fd9c4560e88af6791c13673ceb03571b3d6",
        "python_path": f"{RUNS_DIR}/tuned_rf_runner/bin/python",
        "inventory_requirements_sha256": "d99c2ebd82caea64d0c3337a90d11a71edfebd54fd94958dac36507d5e4c567f",
    },
}
LOGS = {
    "core_production": ("VIXANA_CORE", "core_production"),
    "core_direct": ("VIXANA_CORE", "core_direct"),
    "core_shim": ("VIXANA_CORE", "core_shim"),
    "tuned_direct": ("TUNED_RF", "tuned_direct"),
    "tuned_sctypes": ("TUNED_RF", "tuned_sctypes"),
    "tuned_both": ("TUNED_RF", "tuned_both"),
}
EXPECTED = {
    "core_production": ("IMPORT_FAILED", "ModuleNotFoundError", "rfc8785"),
    "core_direct": ("IMPORT_FAILED", "AttributeError", "np.sctypes"),
    "core_shim": ("IMPORTS_SUCCEEDED", None, None),
    "tuned_direct": ("IMPORT_FAILED", "AttributeError", "np.sctypes"),
    "tuned_sctypes": ("IMPORT_FAILED", "ModuleNotFoundError", "pip"),
    "tuned_both": ("IMPORT_FAILED", "ModuleNotFoundError", "pip"),
}
SOURCE_WHEELS = {
    "openml-0.13.1-py3-none-any.whl": "1fa91e59b2665130f24fe8adc0fbd074bed53d2f002eec8c3b7d5620e493eb4c",
    "liac_arff-2.5.0-py3-none-any.whl": "b728693ab72a387448d5fb2fc1a4f34e6d613cef7822bbb08d791308917b96a7",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify_runner_inputs() -> dict[str, object]:
    build = json.loads((ROOT / "docs/benchmark/stage3_b0_environments/source_build.json").read_text())
    if canonical_digest(build) != "52cc8b808a3b6c6b908e65069467ad54f73e5d32f6abe5c62866db8e30c23c30":
        raise BenchmarkContractError("source-build contract changed")
    verified_wheels = {}
    for source in build["sources"]:
        path = ROOT / RUNS_DIR / "source_recovery/sdists" / source["filename"]
        if not path.is_file() or _sha256(path) != source["sha256"]:
            raise BenchmarkContractError(f"pinned source archive unavailable or changed: {source['filename']}")
    for run in ("build_run5", "build_run6"):
        for filename, expected_hash in SOURCE_WHEELS.items():
            path = ROOT / RUNS_DIR / run / "out" / filename
            if not path.is_file() or _sha256(path) != expected_hash:
                raise BenchmarkContractError(f"verified source-built wheel unavailable or changed: {run}/{filename}")
            verified_wheels[f"{run}/{filename}"] = expected_hash
    source_root = ROOT / SOURCE_DIR
    if not source_root.is_dir():
        raise BenchmarkContractError("pinned AMLB source snapshot is missing")
    source_exec = source_root / "frameworks/TunedRandomForest/exec.py"
    if _sha256(source_exec) != RUNNERS["TUNED_RF"]["adapter_source_sha256"]:
        raise BenchmarkContractError("pinned AMLB adapter source hash differs from manifest")
    source_tar = ROOT / RUNS_DIR / "source_recovery/automlbenchmark-73823c55.tar.gz"
    if not source_tar.is_file():
        raise BenchmarkContractError("pinned AMLB source archive is missing")
    archive_sha = _sha256(source_tar)
    runner_identities = {}
    for comparator, identity in RUNNERS.items():
        directory = identity["directory"]
        base = ROOT / "docs/benchmark/stage3_b0_environments" / directory
        manifest_path = base / "manifest.json"
        closure_path = base / "runner_closure.json"
        lock_path = base / "runner_pylock.toml"
        if (_sha256(manifest_path) != identity["manifest_sha256"]
                or _sha256(closure_path) != identity["runner_closure_sha256"]
                or _sha256(lock_path) != identity["runner_pylock_sha256"]):
            raise BenchmarkContractError(f"pinned runner source identity changed: {comparator}")
        closure = json.loads(closure_path.read_text())
        lock = tomllib.loads(lock_path.read_text())
        if (len(closure["packages"]) != len(lock["packages"])
                or closure["resolution"]["pylock_sha256"] != _sha256(lock_path)):
            raise BenchmarkContractError(f"runner package closure and pylock differ: {comparator}")
        inventory = ROOT / RUNS_DIR / f"{directory}_runner_requirements.txt"
        expected_inventory = "\n".join(
            f"{row['name']}=={row['version']} --hash=sha256:{row['sha256']}"
            for row in closure["packages"] if row["name"] not in {"openml", "liac-arff"}
        ) + "\n"
        if (not inventory.is_file() or inventory.read_text(encoding="utf-8") != expected_inventory
                or _sha256(inventory) != identity["inventory_requirements_sha256"]):
            raise BenchmarkContractError(f"hash-pinned runner inventory differs from closure: {comparator}")
        runner_identities[comparator] = {
            "manifest_sha256": identity["manifest_sha256"],
            "runner_closure_sha256": identity["runner_closure_sha256"],
            "runner_pylock_sha256": identity["runner_pylock_sha256"],
            "hash_pinned_inventory_sha256": identity["inventory_requirements_sha256"],
            "environment_reconstruction": "closure_package_inventory_hash_pinned_plus_two_exact_reproducible_source_wheels",
            "package_count": len(closure["packages"]),
            "adapter_source_path": json.loads(manifest_path.read_text())["adapter_source_path"],
            "adapter_source_sha256": identity["adapter_source_sha256"],
        }
    return {
        "amlb_source_commit": AML_COMMIT,
        "amlb_source_archive_sha256": archive_sha,
        "source_build_digest": canonical_digest(build),
        "source_built_wheel_sha256": verified_wheels,
        "runner_identities": runner_identities,
    }


def _child_program(comparator: str, mode: str, identity: dict[str, object]) -> str:
    return f'''import hashlib, importlib, importlib.metadata, json, platform, re, sys, traceback, types, tomllib
from pathlib import Path
root=Path({str(ROOT)!r})
source=root/{SOURCE_DIR!r}
mode={mode!r}
comparator={comparator!r}
directory={identity["directory"]!r}
base=root/"docs/benchmark/stage3_b0_environments"/directory
manifest_bytes=(base/"manifest.json").read_bytes()
closure_bytes=(base/"runner_closure.json").read_bytes()
lock_bytes=(base/"runner_pylock.toml").read_bytes()
manifest=json.loads(manifest_bytes)
closure=json.loads(closure_bytes)
normalize=lambda value: re.sub(r"[-_.]+","-",value).lower()
expected={{normalize(row["name"]):row["version"] for row in closure["packages"]}}
installed={{name:importlib.metadata.version(name) for name in sorted(expected)}}
if installed!=expected: raise SystemExit("installed package versions differ from verified runner closure")
result={{"comparator":comparator,"mode":mode,"python_version":platform.python_version(),"python_implementation":platform.python_implementation(),"platform":platform.platform(),"installed_package_versions":installed,"manifest_sha256":hashlib.sha256(manifest_bytes).hexdigest(),"runner_closure_sha256":hashlib.sha256(closure_bytes).hexdigest(),"runner_pylock_sha256":hashlib.sha256(lock_bytes).hexdigest(),"amlb_source_commit":{AML_COMMIT!r},"amlb_adapter_source_sha256":hashlib.sha256((source/"frameworks/TunedRandomForest/exec.py").read_bytes()).hexdigest(),"network_access":"BLOCKED_BY_UNSHARED_NAMESPACE","dataset_content_access":False,"fit_called":False,"prediction_generated":False,"worker_launched":False}}
adapter_path=root/manifest["adapter_source_path"]
result["candidate_adapter_source_sha256"]=hashlib.sha256(adapter_path.read_bytes()).hexdigest() if adapter_path.is_file() else None
result["candidate_adapter_source_matches_manifest"]=result["candidate_adapter_source_sha256"]==manifest["adapter_source_sha256"]
try:
 import numpy as np
 if mode in ("core_production","core_shim","tuned_sctypes","tuned_both"):
  if mode=="core_production":
   sys.path.insert(0,str(root))
   from backend.automl.v6.v6_mainline import V6MainlineOrchestrator
   result["production_mainline_imported"]=V6MainlineOrchestrator.__name__=="V6MainlineOrchestrator"
   result["openml_imported_by_production_mainline"]=any(name=="openml" or name.startswith("openml.") for name in sys.modules)
   if not result["production_mainline_imported"] or result["openml_imported_by_production_mainline"]:
    raise RuntimeError("production Mainline import did not meet the OpenML-free startup contract")
  elif mode=="core_shim":
   stub=types.ModuleType("tools.release_engineering.stage3_benchmark_readiness")
   class BenchmarkContractError(Exception): pass
   stub.BenchmarkContractError=BenchmarkContractError
   sys.modules[stub.__name__]=stub
   sys.path.insert(0,str(root))
   from tools.release_engineering.stage3_b0_core_runtime_compat import import_openml_scoped
   openml=import_openml_scoped()
   result["numpy_sctypes_restored"]=not hasattr(np,"sctypes")
  else:
   stub=types.ModuleType("tools.release_engineering.stage3_benchmark_readiness")
   class BenchmarkContractError(Exception): pass
   stub.BenchmarkContractError=BenchmarkContractError
   sys.modules[stub.__name__]=stub
   sys.path.insert(0,str(root))
   from tools.release_engineering.stage3_b0_core_runtime_compat import numpy_sctypes_table
   np.sctypes=numpy_sctypes_table(np)
   if mode=="tuned_both": np.NaN=np.nan
   sys.path.insert(0,str(source))
   import openml
   import amlb
   result["amlb_imported"]=True
   if mode=="tuned_both":
    sys.path.insert(0,str(source/"frameworks/TunedRandomForest"))
    import custom_validate
  if mode in ("core_production","core_shim"): pass
 else:
  import openml
 result["openml_version"]=importlib.metadata.version("openml")
 result["outcome"]="IMPORTS_SUCCEEDED"
except BaseException as exc:
 result["outcome"]="IMPORT_FAILED"
 result["exception_type"]=type(exc).__name__
 result["exception_message"]=str(exc)
 result["traceback"]=traceback.format_exc()
 if mode=="core_production":
  result["production_mainline_imported"]=False
  result["openml_imported_by_production_mainline"]=any(name=="openml" or name.startswith("openml.") for name in sys.modules)
print(json.dumps(result,sort_keys=True,separators=(",",":")))
'''


def regenerate_runner_import_observations(*, repo_root: Path = ROOT) -> dict[str, object]:
    if repo_root.resolve() != ROOT.resolve():
        raise BenchmarkContractError("runner import probe requires the canonical repository")
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise BenchmarkContractError("bwrap is required for network-isolated runner imports")
    identities = _verify_runner_inputs()
    output = ROOT / OUTPUT_DIR
    output.mkdir(parents=True, exist_ok=True)
    observations = {}
    for key, (comparator, mode) in LOGS.items():
        identity = dict(RUNNERS[comparator])
        python = ROOT / identity["python_path"]
        if not python.is_file():
            raise BenchmarkContractError(f"pinned runner interpreter missing: {comparator}")
        command = [
            bwrap, "--unshare-net", "--ro-bind", "/", "/", "--proc", "/proc",
            "--dev", "/dev", "--tmpfs", "/tmp", "--chdir", str(ROOT),
            "--setenv", "HOME", "/tmp", str(python), "-I", "-c",
            _child_program(comparator, mode, identity),
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
        if result.returncode != 0:
            raise BenchmarkContractError(f"runner import probe harness failed: {key}: {result.stderr.strip()}")
        try:
            observation = json.loads(result.stdout)
        except ValueError as exc:
            raise BenchmarkContractError(f"runner import probe emitted invalid JSON: {key}") from exc
        expected_outcome, expected_type, expected_fragment = EXPECTED[key]
        if observation.get("outcome") != expected_outcome:
            raise BenchmarkContractError(f"runner import outcome changed unexpectedly: {key}")
        if expected_type and (observation.get("exception_type") != expected_type
                or expected_fragment not in observation.get("exception_message", "")):
            raise BenchmarkContractError(f"runner import failure cause changed unexpectedly: {key}")
        if key == "core_shim" and observation.get("numpy_sctypes_restored") is not True:
            raise BenchmarkContractError("Core scoped compatibility import did not restore NumPy state")
        observation["probe_process_exit_status"] = result.returncode
        if observation.get("installed_package_versions") != _installed_versions_from_record(comparator):
            raise BenchmarkContractError(f"runner package closure identity mismatch: {key}")
        log_path = output / f"{key}.log"
        log_bytes = (json.dumps(observation, sort_keys=True, separators=(",", ":")) + "\n").encode()
        log_path.write_bytes(log_bytes)
        observations[key] = {
            "comparator": comparator,
            "mode": mode,
            "status": "OBSERVED_IMPORT_PASS" if expected_outcome == "IMPORTS_SUCCEEDED" else "OBSERVED_IMPORT_BLOCKER",
            "log_path": str(log_path.relative_to(ROOT)),
            "log_sha256": hashlib.sha256(log_bytes).hexdigest(),
            "outcome": observation["outcome"],
            "probe_process_exit_status": result.returncode,
            "exception_type": observation.get("exception_type"),
            "exception_message": observation.get("exception_message"),
        }
    record: dict[str, object] = {
        "schema": SCHEMA,
        "evidence_classification": "FRESH_IMPORT_ONLY_NO_DATA_NO_FIT",
        "physical_fit_authority": 0,
        "no_fit_attestation": {"dataset_content_access": False, "fit_called": False,
                               "prediction_generated": False, "worker_launched": False},
        "source_identities": identities,
        "observations": observations,
    }
    record["digest"] = canonical_digest(record)
    return record


def _installed_versions_from_record(comparator: str) -> dict[str, str]:
    closure_path = ROOT / "docs/benchmark/stage3_b0_environments" / RUNNERS[comparator]["directory"] / "runner_closure.json"
    closure = json.loads(closure_path.read_text())
    return {row["name"].lower().replace("_", "-"): row["version"] for row in closure["packages"]}


def inspect_runner_import_observations(*, repo_root: Path = ROOT) -> dict[str, object]:
    """Verify the fresh five-log record and its exact log bytes."""
    report = repo_root / "docs/benchmark/stage3_b0_runner_import_observations.json"
    try:
        record = json.loads(report.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"status": "MISSING_EVIDENCE_RECORD", "missing": [str(report.relative_to(repo_root))], "changed": []}
    except (OSError, ValueError):
        return {"status": "INVALID_EVIDENCE_RECORD", "missing": [], "changed": [str(report.relative_to(repo_root))]}
    if (not isinstance(record, dict) or record.get("schema") != SCHEMA
            or record.get("digest") != canonical_digest({k: v for k, v in record.items() if k != "digest"})
            or record.get("physical_fit_authority") != 0
            or record.get("evidence_classification") != "FRESH_IMPORT_ONLY_NO_DATA_NO_FIT"):
        return {"status": "INVALID_EVIDENCE_RECORD", "missing": [], "changed": [str(report.relative_to(repo_root))]}
    observations = record.get("observations")
    if not isinstance(observations, dict) or set(observations) != set(LOGS):
        return {"status": "INVALID_EVIDENCE_RECORD", "missing": [], "changed": [str(report.relative_to(repo_root))]}
    missing, changed = [], []
    for key, row in observations.items():
        if not isinstance(row, dict):
            changed.append(key + ":record")
            continue
        path = repo_root / str(row.get("log_path", ""))
        if not path.is_file():
            missing.append(key)
            continue
        if _sha256(path) != row.get("log_sha256"):
            changed.append(key)
            continue
        try:
            log = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            changed.append(key)
            continue
        comparator, mode = LOGS[key]
        expected_outcome, expected_type, expected_fragment = EXPECTED[key]
        production_contract_failed = (
            key == "core_production"
            and (log.get("production_mainline_imported") is not False
                 or log.get("openml_imported_by_production_mainline") is not False
                 or log.get("exception_type") != "ModuleNotFoundError"
                 or "rfc8785" not in log.get("exception_message", ""))
        )
        if (log.get("comparator") != comparator or log.get("mode") != mode
                or log.get("outcome") != expected_outcome
                or production_contract_failed
                or (expected_type and log.get("exception_type") != expected_type)
                or (expected_fragment and expected_fragment not in log.get("exception_message", ""))
                or log.get("network_access") != "BLOCKED_BY_UNSHARED_NAMESPACE"
                or log.get("probe_process_exit_status") != 0
                or log.get("candidate_adapter_source_sha256") is None
                or log.get("dataset_content_access") is not False
                or log.get("fit_called") is not False
                or log.get("prediction_generated") is not False
                or log.get("worker_launched") is not False):
            changed.append(key + ":scope_or_result")
    if changed:
        status = "INVALID_CUSTODY_ARTIFACTS"
    elif missing:
        status = "MISSING_CUSTODY_ARTIFACTS"
    else:
        status = "VERIFIED"
    return {
        "status": status,
        "digest": record["digest"],
        "missing": sorted(missing),
        "changed": sorted(changed),
        "log_digests": {key: row["log_sha256"] for key, row in observations.items()} if status == "VERIFIED" else {},
        "outcomes": {key: {"outcome": row["outcome"], "exception_type": row["exception_type"],
                           "exception_message": row["exception_message"]} for key, row in observations.items()},
    }


def main() -> int:
    record = regenerate_runner_import_observations()
    path = ROOT / "docs/benchmark/stage3_b0_runner_import_observations.json"
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(record, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
