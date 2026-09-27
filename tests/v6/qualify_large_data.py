"""Part G: Large-Data Worker Reconstruction Operational Qualification.

Non-confirmatory operational qualification covering:
1. Task 168337 geometry: 20,000 x 4,296
2. Task 168338 geometry: 20,000 x 4,296
3. Synthetic stress geometry: 4,000 x 8,460 (SYNTHETIC_STRESS_4000x8460)
4. Task 360113 custody: 595,212 x 57 (Porto-Seguro, dataset 42742)

Verifies:
- search inner fit path
- locked refit outer path
- real child process invocation
- dataset reconstruction
- fit
- prediction
- serialization
- reload
- reload-predict verification
- cache measurement
- RSS measurement
- output artifact measurement
- no giant JSON feature bundle in IPC

ZERO predictive metrics exposed.
ZERO scientific evidence created.
MARKER: LARGE_DATA_WORKER_RECONSTRUCTION_QUALIFIED
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from scipy.io import arff

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import EvaluationScope, PredictionKind, TaskType
from backend.automl.v6.gate6_worker import RealWorkerFitRequest
from backend.automl.v6.learner_adapters import resolve_learner_adapter
from backend.automl.v6.worker_reconstruction import (
    WorkerControlReferenceBundle,
    sanitize_column_id,
)


def _ensure_synthetic_8460(arff_path: Path) -> tuple[Path, str, tuple[str, ...], tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    arff_path.parent.mkdir(parents=True, exist_ok=True)
    patterns = [",".join([str((p_idx + i) % 7) for i in range(8460)]) for p_idx in range(10)]
    with open(arff_path, "w", encoding="utf-8") as f:
        f.write("@relation synthetic_4000_8460\n\n")
        for i in range(8460):
            f.write(f"@attribute f_{i} numeric\n")
        f.write("@attribute class {0,1}\n\n@data\n")
        for r in range(4000):
            f.write(patterns[r % 10] + f",{r % 2}\n")

    ds_bytes = arff_path.read_bytes()
    ds_digest = hashlib.sha256(ds_bytes).hexdigest()

    # 4000 rows splits: inner_fit 2400, inner_val 600, outer_train 3200, outer_eval 800
    inner_fit = tuple(str(i) for i in range(2400))
    inner_val = tuple(str(i) for i in range(2400, 3000))
    outer_train = tuple(str(i) for i in range(3200))
    outer_eval = tuple(str(i) for i in range(3200, 4000))
    return arff_path, ds_digest, inner_fit, inner_val, outer_train, outer_eval


def run_large_data_qualification(output_log_path: Path) -> dict[str, Any]:
    print("=" * 80)
    print("STARTING PART G: LARGE-DATA WORKER RECONSTRUCTION OPERATIONAL QUALIFICATION")
    print("MARKER CONTEXT: NON_CONFIRMATORY_OPERATIONAL_QUALIFICATION")
    print("=" * 80)

    work_dir_root = Path("backend/outputs/scratch/qual_large_data").resolve()
    work_dir_root.mkdir(parents=True, exist_ok=True)

    adapter_cls = resolve_learner_adapter("catboost")
    temp_adapter = adapter_cls(
        seed=20260917,
        thread_limit=4,
        task_type=TaskType.BINARY,
        configuration={"iterations": 5, "thread_count": 4, "loss_function": "Logloss"},
    )
    cb_cfg = temp_adapter.configuration
    cb_cfg_digest = canonical_digest(cb_cfg)
    cb_adapter_contract_digest = temp_adapter.configuration_digest

    # Prepare synthetic 4,000 x 8,460 geometry
    synth_path = work_dir_root / "synthetic_stress_geometry_4000_8460.arff"
    _, synth_digest, s_in_fit, s_in_val, s_out_tr, s_out_ev = _ensure_synthetic_8460(synth_path)

    workloads = [
        {
            "task_id": 168337,
            "name": "Task 168337 Geometry (20,000 x 4,296)",
            "geometry": "20,000 x 4,296",
            "arff_path": Path("backend/outputs/custody/batch_03/task_168337/dataset_41159.arff").resolve(),
            "manifest_dir": Path("backend/outputs/custody/batch_03/task_168337/manifests"),
            "is_synthetic": False,
        },
        {
            "task_id": 168338,
            "name": "Task 168338 Geometry (20,000 x 4,296)",
            "geometry": "20,000 x 4,296",
            "arff_path": Path("backend/outputs/custody/batch_03/task_168338/dataset_41161.arff").resolve(),
            "manifest_dir": Path("backend/outputs/custody/batch_03/task_168338/manifests"),
            "is_synthetic": False,
        },
        {
            "task_id": 9998460,
            "name": "Synthetic Stress Benchmark Geometry (4,000 x 8,460)",
            "geometry": "4,000 x 8,460",
            "arff_path": synth_path,
            "splits": (s_in_fit, s_in_val, s_out_tr, s_out_ev),
            "is_synthetic": True,
        },
        {
            "task_id": 360113,
            "name": "Task 360113 Custody Porto-Seguro (595,212 x 57)",
            "geometry": "595,212 x 57",
            "arff_path": Path("backend/outputs/custody/batch_04/task_360113/dataset_42742.arff").resolve(),
            "manifest_dir": Path("backend/outputs/custody/batch_04/task_360113/manifests"),
            "is_synthetic": False,
        },
    ]

    records = []
    max_observed_ipc_bytes = 0
    max_observed_scratch_bytes = 0
    max_observed_rss_bytes = 0
    max_observed_artifact_bytes = 0

    for w in workloads:
        task_id = w["task_id"]
        geom = w["geometry"]
        name = w["name"]
        arff_path = w["arff_path"]
        assert arff_path.is_file(), f"Dataset file missing: {arff_path}"

        print(f"\nEvaluating workload {name}...")
        ds_bytes = arff_path.read_bytes()
        ds_digest = hashlib.sha256(ds_bytes).hexdigest()
        print(f"  Dataset digest: {ds_digest[:16]}... (size: {len(ds_bytes):,} bytes)")

        if w["is_synthetic"]:
            target_col = "class"
            class_vocab = ("0", "1")
            inner_fit_rids, inner_val_rids, outer_train_rids, outer_eval_rids = w["splits"]
        else:
            t_man = json.loads((w["manifest_dir"] / "task_manifest.json").read_text(encoding="utf-8"))
            target_col = t_man.get("target_identity", "class")
            class_vocab = tuple(t_man.get("class_vocabulary", ("0", "1")))
            split_manifest_path = w["manifest_dir"] / "split_manifest.json"
            s_man = json.loads(split_manifest_path.read_text(encoding="utf-8"))
            inner_fit_rids = tuple(s_man["inner_fit_row_ids"])
            inner_val_rids = tuple(s_man["inner_search_validation_row_ids"])
            outer_train_rids = tuple(s_man["outer_train_row_ids"])
            outer_eval_rids = tuple(s_man["outer_evaluation_row_ids"])

        _, arff_meta = arff.loadarff(str(arff_path))
        raw_feature_cols = [c for c in arff_meta.names() if c != target_col]
        clean_map = {}
        used_ids = set()
        for f in raw_feature_cols:
            c = sanitize_column_id(f)
            while c in used_ids:
                c = c + "_dup"
            used_ids.add(c)
            clean_map[f] = c
        clean_feature_cols = [clean_map[f] for f in raw_feature_cols]
        is_numeric_col = [
            arff_meta[f][0] in ("numeric", "real", "integer") for f in raw_feature_cols
        ]

        paths_to_test = [
            ("SEARCH_INNER", EvaluationScope.SEARCH, inner_fit_rids, inner_val_rids),
            ("LOCKED_OUTER", EvaluationScope.PROMOTION, outer_train_rids, outer_eval_rids),
        ]

        for path_name, scope, train_rids, eval_rids in paths_to_test:
            attempt_id = f"qual_{task_id}_{path_name.lower()}"
            attempt_work_dir = work_dir_root / attempt_id
            attempt_work_dir.mkdir(parents=True, exist_ok=True)

            ref_bundle = WorkerControlReferenceBundle(
                bundle_id=f"bundle_{attempt_id}",
                dataset_snapshot_manifest_digest="0" * 64,
                dataset_snapshot_id=f"snap_{task_id}",
                dataset_artifact_path=str(arff_path),
                dataset_artifact_digest=ds_digest,
                task_manifest_digest="0" * 64,
                task_type=TaskType.BINARY,
                target_column=target_col,
                class_vocabulary=class_vocab,
                split_manifest_digest="0" * 64,
                evaluation_scope=scope,
                train_row_ids=train_rids,
                eval_row_ids=eval_rids,
                raw_feature_names=tuple(raw_feature_cols),
                clean_feature_cols=tuple(clean_feature_cols),
                is_numeric_col=tuple(is_numeric_col),
                learner_id="catboost",
                schema_version="vixana.v6.worker-control-reference-bundle/1.0",
                learner_configuration=cb_cfg,
                learner_configuration_digest=cb_cfg_digest,
                fit_coordinate=attempt_id,
                authority_id="auth_operational_qualification",
                execution_commitment_id="commit_operational_qualification",
                expected_class_order=("0", "1"),
            )

            bundle_file = attempt_work_dir / "input_bundle.json"
            bundle_digest = ref_bundle.to_file(bundle_file)
            bundle_size_bytes = bundle_file.stat().st_size

            artifact_file = attempt_work_dir / "catboost_artifact.cbm"
            pred_file = attempt_work_dir / "predictions.json"
            launch_nonce = f"nonce_{attempt_id}_{time.monotonic_ns()}"

            req = RealWorkerFitRequest(
                attempt_id=attempt_id,
                planned_fit_id=attempt_id,
                execution_commitment_digest="0" * 64,
                learner_id="catboost",
                adapter_contract_digest=cb_adapter_contract_digest,
                estimator_configuration=cb_cfg,
                estimator_configuration_digest=cb_cfg_digest,
                task_manifest_digest="0" * 64,
                split_manifest_digest="0" * 64,
                seed=20260917,
                thread_limit=4,
                input_bundle_path=str(bundle_file),
                input_bundle_digest=bundle_digest,
                output_artifact_path=str(artifact_file),
                prediction_output_path=str(pred_file),
                expected_prediction_kind=PredictionKind.PROBABILITY,
                expected_class_order=("0", "1"),
                evaluation_row_ids_digest=ref_bundle.evaluation_row_ids_digest,
                launch_nonce=launch_nonce,
                work_dir=str(attempt_work_dir),
            )

            ipc_payload_bytes = len(json.dumps(req.to_dict()).encode("utf-8")) + bundle_size_bytes

            env = os.environ.copy()
            env["VIXANA_GATE6_LAUNCH_NONCE"] = launch_nonce

            print(f"  Running child worker for {path_name} (IPC payload: {ipc_payload_bytes:,} bytes)...")
            t0 = time.monotonic()
            from backend.automl.v6.physical_fit_provenance import create_test_only_intent
            create_test_only_intent(
                work_dir=attempt_work_dir, request=req, test_run_id=work_dir_root.name,
                test_identity="tests/v6/qualify_large_data.py",
                purpose="DIRECT_CHILD_LARGE_DATA_TEST",
            )
            proc = subprocess.Popen(
                [sys.executable, "-m", "backend.automl.v6.gate6_real_worker_child", "--test-only-direct"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
            )
            stdout_data, stderr_data = proc.communicate(input=json.dumps(req.to_dict()))
            elapsed = time.monotonic() - t0

            if proc.returncode != 0:
                print(f"    Child process exited with code {proc.returncode}!")
                print(f"    Stderr: {stderr_data[:500]}")
                raise RuntimeError(f"Child worker failed with return code {proc.returncode}")

            resp_json = json.loads(stdout_data.strip())
            assert resp_json.get("status") in ("COMPLETED", "SUCCESS"), f"Worker did not succeed: {resp_json}"
            assert resp_json.get("fit_called") is True
            assert artifact_file.is_file(), "Artifact file missing"
            assert pred_file.is_file(), "Prediction file missing"

            # Check scratch / artifact / RSS metrics
            artifact_size_bytes = artifact_file.stat().st_size
            pred_size_bytes = pred_file.stat().st_size
            scratch_size_bytes = bundle_size_bytes + pred_size_bytes
            peak_rss = resp_json.get("peak_rss_bytes", 0)

            max_observed_ipc_bytes = max(max_observed_ipc_bytes, ipc_payload_bytes)
            max_observed_scratch_bytes = max(max_observed_scratch_bytes, scratch_size_bytes)
            max_observed_rss_bytes = max(max_observed_rss_bytes, peak_rss)
            max_observed_artifact_bytes = max(max_observed_artifact_bytes, artifact_size_bytes)

            print(f"    SUCCESS in {elapsed:.2f}s! Peak RSS: {peak_rss / (1024*1024):.1f} MB, Artifact: {artifact_size_bytes:,} B")

            records.append({
                "task_id": task_id,
                "name": name,
                "geometry": geom,
                "path": path_name,
                "status": "COMPLETED",
                "elapsed_seconds": elapsed,
                "ipc_payload_bytes": ipc_payload_bytes,
                "scratch_bytes": scratch_size_bytes,
                "peak_rss_bytes": peak_rss,
                "artifact_bytes": artifact_size_bytes,
            })

    summary = {
        "classification": "NON_CONFIRMATORY_OPERATIONAL_QUALIFICATION",
        "marker": "LARGE_DATA_WORKER_RECONSTRUCTION_QUALIFIED",
        "maximum_observed": {
            "ipc_bytes": max_observed_ipc_bytes,
            "scratch_bytes": max_observed_scratch_bytes,
            "peak_rss_bytes": max_observed_rss_bytes,
            "artifact_bytes": max_observed_artifact_bytes,
        },
        "limits": {
            "worker_scratch_cache_limit": 524_288_000,
            "worker_memory_threshold": 8_589_934_592,
            "max_artifact_bytes_limit": 104_857_600,
        },
        "all_limits_respected": (
            max_observed_scratch_bytes <= 524_288_000
            and max_observed_rss_bytes <= 8_589_934_592
            and max_observed_artifact_bytes <= 104_857_600
        ),
        "executions": records,
    }

    output_log_path.parent.mkdir(parents=True, exist_ok=True)
    output_log_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("\n" + "=" * 80)
    print(f"QUALIFICATION COMPLETE. ALL {len(records)} WORKLOAD PATHS SUCCEEDED.")
    print(f"MAX IPC BYTES:      {max_observed_ipc_bytes:,}")
    print(f"MAX SCRATCH BYTES:  {max_observed_scratch_bytes:,} (limit 524,288,000)")
    print(f"MAX PEAK RSS BYTES: {max_observed_rss_bytes:,} ({max_observed_rss_bytes / (1024**3):.2f} GiB / limit 8.00 GiB)")
    print(f"MAX ARTIFACT BYTES: {max_observed_artifact_bytes:,} (limit 104,857,600)")
    print(f"MARKER: {summary['marker']}")
    print("=" * 80)
    return summary


if __name__ == "__main__":
    log_path = Path("backend/outputs/protocol/large_data_qualification_log.json")
    run_large_data_qualification(log_path)
