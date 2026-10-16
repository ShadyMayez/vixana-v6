"""Stage 2 no-launch engineering rehearsal.  Never mints trial tokens or fits."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import TaskType
from backend.automl.v6.data_transformation_pipeline import FeatureViewSpec
from backend.automl.v6.deterministic_coordinator import (
    DeterministicAutoMLCoordinator, DeterministicCoordinatorConfig,
)
from backend.automl.v6.modeling_search import ModelCandidate
from backend.automl.v6.preprocessing_programs import OperatorInvocation, PreprocessingProgram
from backend.automl.v6.stage2_execution_contract import (
    STAGE2_STEP_ID, Stage2PlanError, runtime_environment_digest,
)
from backend.automl.v6.stage2_no_fit_supervisor import Stage2NoFitSupervisor, verify_no_fit_sentinel
from backend.automl.v6.stage2_native_supervisor import prepare_worker_request
from backend.automl.v6.trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY


def _hash_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_no_fit_qualification(*, output_dir: Path, source_manifest_path: Path,
                             dependency_lock_path: Path) -> dict[str, object]:
    if output_dir.exists() or output_dir.is_symlink():
        raise FileExistsError("Stage 2 rehearsal output directory must be new")
    if source_manifest_path.is_symlink() or not source_manifest_path.is_file():
        raise ValueError("Source manifest must be a regular file")
    manifest = json.loads(source_manifest_path.read_text())
    if not isinstance(manifest, dict) or not manifest:
        raise ValueError("Source manifest is empty")
    for rel, expected in manifest.items():
        path = Path(rel)
        target = REPO_ROOT / path
        if path.is_absolute() or ".." in path.parts or target.is_symlink() or not target.is_file() or _hash_file(target) != expected:
            raise ValueError(f"Source identity mismatch: {rel}")
    source_manifest_sha = _hash_file(source_manifest_path)
    dependencies = {name: importlib.metadata.version(name) for name in (
        "numpy", "scipy", "scikit-learn", "pyarrow", "rfc8785",
    )}
    environment_digest = runtime_environment_digest(source_manifest_sha, dependency_lock_path)
    fixture = GLOBAL_TRUSTED_FIXTURE_REGISTRY.get("VIXANA_TRUSTED_FIXTURE_TABULAR_MIXED_V1")
    program = PreprocessingProgram(
        program_id="stage2_fixed_mixed_recipe_v1",
        numeric_branch=(OperatorInvocation("NUMERIC_IMPUTE_MEDIAN"),),
        categorical_branch=(OperatorInvocation("CATEGORICAL_ORDINAL"),),
    )
    view = FeatureViewSpec(view_id="raw_baseline", is_raw_baseline=True)
    candidate = ModelCandidate(
        candidate_id="stage2_fixed_logistic_v1", learner_id="logistic_regression",
        task_type=TaskType.BINARY, hyperparameters={"C": 1.0, "max_iter": 200, "solver": "lbfgs"},
        preprocessing_recipe_digest=program.digest, seed=42,
    )
    coordinator = DeterministicAutoMLCoordinator(
        config=DeterministicCoordinatorConfig(step_id=STAGE2_STEP_ID, max_fits=0,
                                              enable_worker_bridge=False, allow_real_fitting=False)
    )
    plans = [coordinator.prepare_stage2_execution_plan(
        fixture_id=fixture.fixture_id, fold_idx=i, candidate=candidate,
        program=program, feature_view=view,
        environment_digest=environment_digest, source_manifest_sha256=source_manifest_sha,
    ) for i in range(3)]
    output_dir.mkdir(parents=True, exist_ok=False)
    supervisor = Stage2NoFitSupervisor(output_dir / "test_only_supervisor_events.jsonl")
    all_predictions: dict[str, str] = {}
    fold_evidence: list[dict[str, object]] = []
    for plan in plans:
        decision = supervisor.decide(plan)
        prepared = prepare_worker_request(
            plan, source_root=REPO_ROOT, source_manifest_path=source_manifest_path,
            dependency_lock_path=dependency_lock_path, output_dir=output_dir,
        )
        receipt, pred_bytes = supervisor.run_sentinel(plan, decision, prepared)
        verify_no_fit_sentinel(plan, decision, receipt, pred_bytes)
        pred = json.loads(pred_bytes)
        for row_id, prediction in zip(pred["val_row_ids"], pred["y_pred"]):
            if row_id in all_predictions:
                raise Stage2PlanError("Duplicate OOF row")
            all_predictions[row_id] = prediction
        fold_evidence.append({
            "fold_idx": plan.fold_idx, "plan_digest": plan.digest,
            "worker_request_digest": prepared["worker_request_digest"],
            "decision": decision, "receipt": receipt,
            "prediction_bytes_sha256": hashlib.sha256(pred_bytes).hexdigest(),
        })
        pred_path = output_dir / f"fold_{plan.fold_idx}_sentinel_predictions.json"
        fd = os.open(pred_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(pred_bytes); stream.flush(); os.fsync(stream.fileno())
    dev_rows = fixture.outer_split_manifest["development"]
    if set(all_predictions) != set(dev_rows) or len(all_predictions) != len(dev_rows):
        raise Stage2PlanError("Incomplete OOF sentinel row coverage")
    row_index = {row_id: i for i, row_id in enumerate(fixture.row_ids)}
    targets = {row_id: str(fixture.dataset_records[fixture.target_column][row_index[row_id]]) for row_id in dev_rows}
    classes = ("0", "1")
    recalls = [sum(all_predictions[row] == cls for row in dev_rows if targets[row] == cls)
               / sum(targets[row] == cls for row in dev_rows) for cls in classes]
    report = {
        "schema_version": "vixana.v6.stage2-no-fit-integration/1",
        "execution_kind": "SIMULATED_NON_FITTING_SENTINEL",
        "source_manifest_sha256": source_manifest_sha,
        "environment_digest": environment_digest,
        "dependencies": dependencies,
        "fixture_id": fixture.fixture_id,
        "content_commitment": fixture.content_commitment,
        "split_digest": fixture.split_digest,
        "candidate_digest": candidate.candidate_digest,
        "preprocessing_recipe_digest": program.digest,
        "planned_fit_operations_per_fold": plans[0].planned_fit_operations,
        "folds": fold_evidence,
        "oof_rows": len(all_predictions),
        "sentinel_balanced_accuracy_recomputed": sum(recalls) / len(recalls),
        "genuine_tokens_issued": 0, "genuine_tokens_consumed": 0,
        "native_workers_launched": 0, "learned_fit_operations": 0,
    }
    report_path = output_dir / "NO_FIT_REPORT.json"
    fd = os.open(report_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.flush(); os.fsync(stream.fileno())
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--source-manifest", type=Path, required=True)
    parser.add_argument("--dependency-lock", type=Path, required=True)
    args = parser.parse_args()
    result = run_no_fit_qualification(output_dir=args.output_dir,
                                      source_manifest_path=args.source_manifest,
                                      dependency_lock_path=args.dependency_lock)
    print(json.dumps({k: v for k, v in result.items() if k != "folds"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
