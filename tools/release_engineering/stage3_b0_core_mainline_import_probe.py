"""No-data startup probe for current Mainline under the existing Core execution lock."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError

ROOT = Path(__file__).resolve().parents[2]
SCOPE = ROOT / "docs/benchmark/stage3_b0_environments/core_execution"
SCOPE_DIGEST = "280563154b7526d44c8f9750cb10e90baf634395aabfde0396cd9940323113bf"
SCOPE_MANIFEST_SHA256 = "9f0268d571e545243c67fd0bb6f33e3b69c23aa37462683a91e8d9c609168426"
SCOPE_LOCK_SHA256 = "138d597dff2f37ca4912ebd5ac22fd2af78cdde30f7ce27332b057e8f9c8b300"
SCOPE_REQUIREMENTS_SHA256 = "0e97bf0ef8a78250a67bdf0c31c8fc6a534755c54cad878ac8b387f832571b82"
RUNS = ROOT / "artifacts/stage3_b0_runtime_qualification_20261026"
PYTHON = RUNS / "core_execution_runner/bin/python"
WHEELS = RUNS / "core_execution_build/wheels"
LOG = RUNS / "logs/core_execution_mainline.log"
REPORT = ROOT / "docs/benchmark/stage3_b0_core_mainline_import_observation.json"
PINNED_CANDIDATE_SOURCE = "3db6b6911060655b20fb222ed70c4bc672eb7a904b14f81cdcc464041370455d"
SCHEMA = "vixana.stage3.b0-core-mainline-no-fit-runtime/1"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify_scope() -> dict:
    manifest_path = SCOPE / "manifest.json"
    lock_path = SCOPE / "pylock.toml"
    requirements_path = SCOPE / "requirements.in"
    if (_sha256(manifest_path) != SCOPE_MANIFEST_SHA256
            or _sha256(lock_path) != SCOPE_LOCK_SHA256
            or _sha256(requirements_path) != SCOPE_REQUIREMENTS_SHA256):
        raise BenchmarkContractError("Core execution-scope manifest or lock changed")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if canonical_digest(manifest) != SCOPE_DIGEST:
        raise BenchmarkContractError("Core execution-scope canonical digest changed")
    if not PYTHON.is_file():
        raise BenchmarkContractError("locked Core execution-scope interpreter is unavailable")
    for row in manifest["packages"]:
        wheel = WHEELS / row["filename"]
        if (not wheel.is_file() or wheel.stat().st_size != row["size"]
                or _sha256(wheel) != row["verified_sha256"]):
            raise BenchmarkContractError(f"locked Core wheel missing or changed: {row['filename']}")
    return manifest


def build_observation() -> dict:
    manifest = _verify_scope()
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise BenchmarkContractError("bwrap is required for the no-network Mainline import probe")
    program = f'''import importlib.metadata, json, pathlib, sys
root=pathlib.Path({str(ROOT)!r})
manifest=json.loads((root/"docs/benchmark/stage3_b0_environments/core_execution/manifest.json").read_text())
normal=lambda value:value.lower().replace("_","-")
expected={{normal(row["name"]):row["version"] for row in manifest["packages"]}}
installed={{name:importlib.metadata.version(name) for name in sorted(expected)}}
if installed!=expected: raise RuntimeError("installed package versions differ from the locked Core execution scope")
sys.path.insert(0,str(root))
from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskType
from backend.automl.v6.learner_adapters import resolve_learner_adapter
from backend.automl.v6.v6_mainline import (
    V6MainlineOrchestrator, get_core_v1_learner_ids,
    score_predictions_deterministic,
)
from sklearn.metrics import roc_auc_score
seed=18372401
adapter_rows=[]
for learner_id in get_core_v1_learner_ids(TaskType.BINARY):
    adapter_type=resolve_learner_adapter(learner_id)
    adapter=adapter_type(seed=seed,thread_limit=2,task_type=TaskType.BINARY)
    if adapter.fit_called or adapter.seed!=seed or adapter.thread_limit>2:
        raise RuntimeError("Core adapter construction crossed fit boundary or changed authorized inputs")
    adapter_rows.append({{"learner_id":learner_id,"adapter_class":adapter_type.__name__,
        "configuration_digest":adapter.configuration_digest,"fit_called":adapter.fit_called,
        "seed":adapter.seed,"thread_limit":adapter.thread_limit}})
metric=MetricSpec("roc_auc",MetricDirection.FAVOR_HIGHER,"NO_FIT_PROBE","ROC-AUC")
labels=["good","bad","good","bad"]
probabilities=((0.9,0.1),(0.1,0.9),(0.8,0.2),(0.2,0.8))
reversed_probabilities=tuple((row[1],row[0]) for row in probabilities)
mainline_score=score_predictions_deterministic(metric,TaskType.BINARY,labels,probabilities,("good","bad"))
reference_score=float(roc_auc_score([0,1,0,1],[row[1] for row in probabilities]))
reversed_score=score_predictions_deterministic(metric,TaskType.BINARY,labels,reversed_probabilities,("good","bad"))
if mainline_score!=reference_score or mainline_score!=1.0 or reversed_score!=0.0:
    raise RuntimeError("Mainline ROC-AUC objective or source-order positive class mismatch")
openml_imported=any(name=="openml" or name.startswith("openml.") for name in sys.modules)
if openml_imported: raise RuntimeError("production Mainline startup unexpectedly imported the OpenML loader")
print(json.dumps({{"entrypoint":V6MainlineOrchestrator.__name__,"installed_package_versions":installed,
"core_adapter_ids":[row["learner_id"] for row in adapter_rows],"core_adapters":adapter_rows,
"objective_check":{{"metric":"roc_auc","direction":"MAXIMIZE","class_order":["good","bad"],
"positive_class":"bad","mainline_synthetic_score":mainline_score,
"independent_kernel_reference_score":reference_score,"reversed_column_synthetic_score":reversed_score}},
"openml_imported":False,"dataset_content_access":False,"fit_called":False,
"prediction_generated":False,"worker_launched":False}},sort_keys=True,separators=(",",":")))
'''
    command = [bwrap, "--unshare-net", "--ro-bind", "/", "/", "--proc", "/proc",
               "--dev", "/dev", "--tmpfs", "/tmp", "--chdir", str(ROOT),
               "--setenv", "HOME", "/tmp", str(PYTHON), "-I", "-c", program]
    result = subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
    if result.returncode != 0:
        raise BenchmarkContractError(f"Mainline import-only child failed: {result.stderr.strip()}")
    try:
        observed = json.loads(result.stdout)
    except ValueError as exc:
        raise BenchmarkContractError("Mainline import-only child emitted invalid JSON") from exc
    expected_adapter_ids = ["logistic_regression", "hist_gradient_boosting", "extra_trees", "catboost"]
    objective = observed.get("objective_check", {})
    if (observed.get("entrypoint") != "V6MainlineOrchestrator"
            or observed.get("core_adapter_ids") != expected_adapter_ids
            or len(observed.get("core_adapters", [])) != len(expected_adapter_ids)
            or any(row.get("fit_called") is not False or row.get("seed") != 18372401
                   or row.get("thread_limit", 99) > 2
                   for row in observed.get("core_adapters", []))
            or objective != {"metric": "roc_auc", "direction": "MAXIMIZE",
                             "class_order": ["good", "bad"], "positive_class": "bad",
                             "mainline_synthetic_score": 1.0,
                             "independent_kernel_reference_score": 1.0,
                             "reversed_column_synthetic_score": 0.0}
            or observed.get("openml_imported") is not False
            or any(observed.get(key) is not False for key in (
                "dataset_content_access", "fit_called", "prediction_generated", "worker_launched"))
            or observed.get("installed_package_versions") != {
                row["name"].lower().replace("_", "-"): row["version"]
                for row in manifest["packages"]
            }):
        raise BenchmarkContractError("Core no-fit adapter/scorer probe violated its evidence contract")
    log_bytes = (json.dumps(observed, sort_keys=True, separators=(",", ":")) + "\n").encode()
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_bytes(log_bytes)
    source_sha = _sha256(ROOT / "backend/automl/v6/v6_mainline.py")
    payload = {
        "schema": SCHEMA,
        "scope_digest": SCOPE_DIGEST,
        "scope_manifest_sha256": SCOPE_MANIFEST_SHA256,
        "scope_lock_sha256": SCOPE_LOCK_SHA256,
        "scope_package_count": len(manifest["packages"]),
        "scope_target": manifest["target"],
        "observation_log": str(LOG.relative_to(ROOT)),
        "observation_log_sha256": hashlib.sha256(log_bytes).hexdigest(),
        "probe_source_path": "tools/release_engineering/stage3_b0_core_mainline_import_probe.py",
        "probe_source_sha256": _sha256(Path(__file__).resolve()),
        "mainline_source_path": "backend/automl/v6/v6_mainline.py",
        "mainline_source_sha256": source_sha,
        "frozen_candidate_source_sha256": PINNED_CANDIDATE_SOURCE,
        "source_pin_status": "MATCH" if source_sha == PINNED_CANDIDATE_SOURCE else "SOURCE_DRIFT_REQUIRES_REVIEW",
        "status": "CORE_ADAPTER_AND_SCORER_PASS_SYNTHETIC_NO_FIT_SOURCE_REVIEW_REQUIRED",
        "evidence_classification": "ADAPTER_CONSTRUCTION_AND_SYNTHETIC_SCORER_NO_FIT_NO_BENCHMARK_PREDICTION",
        "network_access": "BLOCKED_BY_UNSHARED_NAMESPACE",
        "dataset_content_access": False,
        "fit_called": False,
        "prediction_generated": False,
        "worker_launched": False,
        "physical_fit_authority": 0,
    }
    return {**payload, "digest": canonical_digest(payload)}


def inspect_observation() -> dict:
    try:
        record = json.loads(REPORT.read_text(encoding="utf-8"))
        log_path = ROOT / record["observation_log"]
        log = json.loads(log_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError):
        return {"status": "MISSING_OR_INVALID_EVIDENCE", "digest": None}
    expected_digest = canonical_digest({key: value for key, value in record.items() if key != "digest"})
    adapters = log.get("core_adapters", [])
    objective = log.get("objective_check", {})
    expected_objective = {"metric": "roc_auc", "direction": "MAXIMIZE",
                          "class_order": ["good", "bad"], "positive_class": "bad",
                          "mainline_synthetic_score": 1.0,
                          "independent_kernel_reference_score": 1.0,
                          "reversed_column_synthetic_score": 0.0}
    if (record.get("schema") != SCHEMA or record.get("digest") != expected_digest
            or _sha256(log_path) != record.get("observation_log_sha256")
            or record.get("scope_digest") != SCOPE_DIGEST
            or record.get("probe_source_sha256") != _sha256(ROOT / record["probe_source_path"])
            or record.get("mainline_source_sha256") != _sha256(ROOT / record["mainline_source_path"])
            or record.get("physical_fit_authority") != 0
            or any(record.get(key) is not False for key in (
                "dataset_content_access", "fit_called", "prediction_generated", "worker_launched"))
            or log.get("entrypoint") != "V6MainlineOrchestrator"
            or log.get("core_adapter_ids") != ["logistic_regression", "hist_gradient_boosting", "extra_trees", "catboost"]
            or len(adapters) != 4
            or any(row.get("fit_called") is not False or row.get("seed") != 18372401
                   or row.get("thread_limit", 99) > 2
                   or not isinstance(row.get("configuration_digest"), str)
                   or len(row["configuration_digest"]) != 64
                   for row in adapters)
            or objective != expected_objective
            or log.get("openml_imported") is not False):
        return {"status": "INVALID_EVIDENCE", "digest": record.get("digest")}
    return {"status": "VERIFIED_CORE_ADAPTER_SCORER_NO_FIT", "digest": record["digest"],
            "source_pin_status": record["source_pin_status"],
            "mainline_source_sha256": record["mainline_source_sha256"],
            "scope_digest": record["scope_digest"],
            "adapter_ids": log["core_adapter_ids"],
            "adapter_configuration_digests": [row["configuration_digest"] for row in adapters],
            "synthetic_objective_check": objective}


def main() -> int:
    record = build_observation()
    REPORT.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": record["status"], "digest": record["digest"],
                      "mainline_source_sha256": record["mainline_source_sha256"],
                      "scope_digest": record["scope_digest"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
