"""Canonical Phase-0 development-harness provenance receipt.

This module reads SEARCH custody membership and sealed commitments only. It never
opens a confirmation entitlement or evaluates confirmation/terminal partitions.
"""
from __future__ import annotations

import ast
from copy import deepcopy
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import platform
import subprocess
from typing import Any, Mapping

from backend.brain.v5 import v6_arms
from backend.runtime_paths import REPO_ROOT, load_operational_paths


SCHEMA_VERSION = "vixana.phase0-harness-receipt.1"
ACCEPTED_BASE_REVISION = "454c231d8d4f1bcded4a30cf5f7fe8b7c37f7478"
DEFAULT_PROVENANCE_PATH = REPO_ROOT / "docs/accuracy/phase0_provenance_manifest.json"
DEFAULT_RECEIPT_PATH = REPO_ROOT / "docs/accuracy/phase0_harness_receipt.json"
_TRANSFORM_SYMBOLS = ("_feature_frame", "_build_preprocessor")
_FOLD_METRIC_SYMBOLS = (
    "_fold_assignment",
    "_metric_score",
    "_evaluate_out_of_fold",
    "_fit_search_candidate",
)
_HARNESS_SOURCES = (
    "backend/accuracy/active_path_policy.py",
    "backend/accuracy/phase0_harness.py",
    "backend/accuracy/phase0_run.py",
    "backend/brain/v5/split_policy.py",
    "backend/brain/v5/v4_gateway.py",
    "backend/brain/v5/v6_arms.py",
    "backend/config/operational_paths.json",
    "backend/runtime_paths.py",
    "docs/v6/v6_arm_registration.json",
)


class HarnessBindingError(RuntimeError):
    """The current tree or environment does not match the bound harness."""


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def canonical_digest(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise HarnessBindingError(f"required harness file is unavailable: {path}") from exc
    return digest.hexdigest()


def _normalise_distribution_name(name: str) -> str:
    return name.strip().lower().replace("_", "-")


def _locked_environment(repo_root: Path, *, verify_installed: bool) -> dict[str, Any]:
    lock_path = repo_root / "docs/v8/migration/v8c-lock-3.12.13.txt"
    lock_manifest_path = repo_root / "docs/v8/migration/v8c-lock.manifest.json"
    try:
        lock_manifest = json.loads(lock_manifest_path.read_text(encoding="utf-8"))
        lock_lines = lock_path.read_text(encoding="utf-8").splitlines()
    except (OSError, json.JSONDecodeError) as exc:
        raise HarnessBindingError("locked environment artifacts are unavailable") from exc
    lock_sha = file_digest(lock_path)
    if lock_sha != lock_manifest.get("lock_sha256"):
        raise HarnessBindingError("dependency lock digest does not match its committed manifest")

    expected: dict[str, str] = {}
    for line in lock_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        name, separator, version = stripped.partition("==")
        if not separator or not name or not version:
            raise HarnessBindingError(f"dependency lock contains an unpinned entry: {stripped!r}")
        expected[_normalise_distribution_name(name)] = version.strip()
    if len(expected) != int(lock_manifest.get("package_count", -1)):
        raise HarnessBindingError("dependency lock package count does not match its manifest")

    expected_python = str(lock_manifest.get("python_version", ""))
    if platform.python_version() != expected_python:
        raise HarnessBindingError(
            f"python {platform.python_version()} does not match locked {expected_python}"
        )
    if verify_installed:
        installed = {
            _normalise_distribution_name(dist.metadata["Name"]): dist.version
            for dist in metadata.distributions()
            if dist.metadata.get("Name")
        }
        missing = sorted(set(expected) - set(installed))
        mismatched = sorted(
            name for name in set(expected) & set(installed) if expected[name] != installed[name]
        )
        extra = sorted(set(installed) - set(expected) - {"pip", "setuptools", "wheel"})
        if missing or mismatched or extra:
            raise HarnessBindingError(
                "installed environment is not the exact dependency lock: "
                f"missing={missing[:4]} mismatched={mismatched[:4]} extra={extra[:4]}"
            )

    return {
        # What this component ASSERTS, stated in words the comparison cannot drift from.
        #
        # The guard above was precise without being explicit about what it was precise
        # ABOUT: a reader hitting `python 3.12.14 does not match locked 3.12.13` could not
        # tell whether exact patch equality was byte-provenance BY DESIGN or strictness
        # nobody had revisited. That ambiguity is what made "relax the check" look
        # reasonable for a moment, in response to a guard that had fired on a TRUE POSITIVE.
        #
        # Owner ruling 2026-08-25: byte-provenance. Anyone arguing for (major, minor) must
        # now argue against a stated claim rather than against an unexplained comparison.
        "claim": (
            "BYTE_PROVENANCE: these exact environment bytes produced these results. "
            "A patch-level difference is a DIFFERENT ENVIRONMENT by definition, not an "
            "equivalent one. This component does not assert reproducibility-in-general; "
            "it asserts identity. Interpreter drift is therefore a refusal, not a warning "
            "-- a warning nobody reads would have let the 3.12.13 -> 3.12.14 drift pass "
            "unnoticed, which is exactly what happened until a hard failure caught it."
        ),
        "python_version": expected_python,
        "dependency_lock": {
            "path": str(lock_path.relative_to(repo_root)),
            "sha256": lock_sha,
        },
        "locked_package_count": len(expected),
        "locked_packages_digest": canonical_digest(expected),
    }


class AncestryUndeterminable(HarnessBindingError):
    """git could not answer the ancestry question. This is NOT a negative answer."""


def _require_accepted_base(repo_root: Path) -> None:
    """Verify the accepted base is an ancestor, distinguishing three outcomes.

    ``git merge-base --is-ancestor`` answers with exit 0 (yes) or exit 1 (no). Any other
    code means git did not answer at all -- 128 for a dubious-ownership refusal, for
    instance. Treating "git failed" as "the answer is no" makes this check report a
    confident falsehood about governance state, and it did: outside a safe.directory
    context it claimed the accepted base was not an ancestor when it demonstrably was.
    """
    ancestry = subprocess.run(
        ["git", "merge-base", "--is-ancestor", ACCEPTED_BASE_REVISION, "HEAD"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if ancestry.returncode == 0:
        return
    if ancestry.returncode == 1:
        raise HarnessBindingError(
            f"accepted base revision {ACCEPTED_BASE_REVISION} is not an ancestor of this tree"
        )
    raise AncestryUndeterminable(
        f"git could not determine whether {ACCEPTED_BASE_REVISION} is an ancestor "
        f"(exit {ancestry.returncode}); this is not a verdict on ancestry. "
        f"git stderr: {ancestry.stderr.strip() or '<empty>'}"
    )


def _source_tree_binding(repo_root: Path) -> dict[str, Any]:
    digests = {relative: file_digest(repo_root / relative) for relative in _HARNESS_SOURCES}
    return {
        "accepted_base_revision": ACCEPTED_BASE_REVISION,
        "source_files": digests,
        "source_tree_digest": canonical_digest(digests),
    }


def _ast_symbols_digest(path: Path, symbols: tuple[str, ...]) -> str:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError) as exc:
        raise HarnessBindingError(f"cannot parse harness source: {path}") from exc
    selected = {
        node.name: ast.dump(node, annotate_fields=True, include_attributes=False)
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and node.name in symbols
    }
    if set(selected) != set(symbols):
        raise HarnessBindingError(
            f"harness source is missing bound symbols: {sorted(set(symbols) - set(selected))}"
        )
    return canonical_digest(selected)



def _study_task_type(study: str) -> str:
    """Task type from the study manifest.

    Was ``study == "v6_cls"``, which made the splitter choice a property of one
    study's name rather than of its task.
    """
    from backend.studies import load_study_spec

    return load_study_spec(study, repo_root=_REPO if "_REPO" in globals() else Path(__file__).resolve().parents[2]).task_type


def _fold_identity_binding(study: str) -> dict[str, Any]:
    identities, membership_digest, _sealed = v6_arms._load_custody_membership(study)
    source, target = v6_arms._committed_source_frame(study)
    search = v6_arms._custody_selected_frame(source, identities, study, target)
    folds = v6_arms._fold_assignment(search[target], study)
    assignment: dict[str, int] = {}
    for fold_index, (_fit_indices, score_indices) in enumerate(folds):
        for index in score_indices:
            assignment[identities[int(index)]] = fold_index
    if set(assignment) != set(identities) or len(assignment) != len(identities):
        raise HarnessBindingError(f"{study} fold assignment is not one-to-one over SEARCH identities")
    ordered_assignment = [(row_id, assignment[row_id]) for row_id in identities]
    return {
        "search_membership_digest": membership_digest,
        "search_count": len(identities),
        "fold_assignment_digest": canonical_digest(ordered_assignment),
        "fold_count": v6_arms._FOLD_COUNT,
        "shuffle": True,
        "seed": v6_arms._SEED,
        "splitter": "StratifiedKFold" if _study_task_type(study) == "binary" else "KFold",
    }


def build_harness_receipt(
    *,
    repo_root: str | Path = REPO_ROOT,
    verify_installed_environment: bool = True,
) -> dict[str, Any]:
    root = Path(repo_root).resolve()
    _require_accepted_base(root)
    provenance_path = root / "docs/accuracy/phase0_provenance_manifest.json"
    try:
        provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HarnessBindingError("Phase-0 provenance manifest is unavailable") from exc
    operational = load_operational_paths(repo_root=root)
    registration_path = root / "docs/v6/v6_arm_registration.json"
    try:
        registration = json.loads(registration_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HarnessBindingError("V-6 candidate registration is unavailable") from exc

    datasets: dict[str, Any] = {}
    features: dict[str, Any] = {}
    splits: dict[str, Any] = {}
    for study, study_record in provenance["studies"].items():
        dataset_record = study_record["dataset"]
        dataset_path = root / dataset_record["path"]
        actual_dataset_digest = file_digest(dataset_path)
        if actual_dataset_digest != dataset_record["sha256"]:
            raise HarnessBindingError(f"{study} dataset digest does not match Phase-0 provenance")
        datasets[study] = {
            "path": dataset_record["path"],
            "sha256": actual_dataset_digest,
        }
        feature_record = study_record["feature_contract"]
        if canonical_digest(feature_record["ordered_raw_features"]) != feature_record["sha256"]:
            raise HarnessBindingError(f"{study} feature schema digest is invalid")
        features[study] = {
            "target": feature_record["target"],
            "ordered_raw_features_digest": feature_record["sha256"],
        }
        custody_record = study_record["split_contract"]
        custody_path = root / custody_record["custody_path"]
        if file_digest(custody_path) != custody_record["custody_sha256"]:
            raise HarnessBindingError(f"{study} custody artifact digest is invalid")
        splits[study] = {
            "custody_artifact_sha256": custody_record["custody_sha256"],
            **_fold_identity_binding(study),
        }

    v6_source = root / "backend/brain/v5/v6_arms.py"
    feature_transform_digest = _ast_symbols_digest(v6_source, _TRANSFORM_SYMBOLS)
    fold_metric_code_digest = _ast_symbols_digest(v6_source, _FOLD_METRIC_SYMBOLS)
    metric_policy = deepcopy(v6_arms._METRIC_THRESHOLD_POLICY)
    for study, policy in metric_policy.items():
        if registration["studies"][study]["metric"] != policy["metric"]:
            raise HarnessBindingError(f"{study} metric policy disagrees with candidate registration")

    components = {
        "code_revision": _source_tree_binding(root),
        "dataset_manifest": {
            "phase0_provenance_path": str(provenance_path.relative_to(root)),
            "phase0_provenance_sha256": file_digest(provenance_path),
            "operational_manifest_path": str(operational.manifest_path.relative_to(root)),
            "operational_manifest_sha256": file_digest(operational.manifest_path),
            "datasets": datasets,
        },
        "feature_schema_and_transforms": {
            "studies": features,
            "transform_symbols": list(_TRANSFORM_SYMBOLS),
            "transform_ast_digest": feature_transform_digest,
        },
        "split_and_fold_identities": {
            "studies": splits,
            "fold_metric_symbols": list(_FOLD_METRIC_SYMBOLS),
            "fold_metric_ast_digest": fold_metric_code_digest,
        },
        "metric_and_threshold_policy": metric_policy,
        "seeds": {
            "fold_seed": v6_arms._SEED,
            "model_seed": v6_arms._SEED,
            "generative_seed": v6_arms._SEED,
        },
        "candidate_registry": {
            "space_version": v6_arms._CANDIDATE_SPACE_VERSION,
            "space_digest": canonical_digest(list(v6_arms._CANDIDATE_SPACE)),
            "registration_sha256": file_digest(registration_path),
        },
        "budget": {
            "max_wall_seconds": v6_arms._MAX_WALL_SECONDS,
            "max_experiments": v6_arms._MAX_EXPERIMENTS,
            "max_generative_calls": v6_arms._MAX_GENERATIVE_CALLS,
            "threads": 1,
            "n_jobs": 1,
            "gpu": "disabled",
            "accounting_rule": v6_arms._ACCOUNTING_RULE,
        },
        "locked_environment": _locked_environment(
            root, verify_installed=verify_installed_environment
        ),
    }
    receipt = {"schema_version": SCHEMA_VERSION, "components": components}
    receipt["receipt_digest"] = canonical_digest(receipt)
    return receipt


def validate_receipt_integrity(receipt: Mapping[str, Any]) -> None:
    if receipt.get("schema_version") != SCHEMA_VERSION:
        raise HarnessBindingError("unsupported harness receipt schema")
    unsigned = {key: deepcopy(value) for key, value in receipt.items() if key != "receipt_digest"}
    if canonical_digest(unsigned) != receipt.get("receipt_digest"):
        raise HarnessBindingError("harness receipt digest is invalid")


def require_current_receipt(
    receipt_path: str | Path = DEFAULT_RECEIPT_PATH,
    *,
    repo_root: str | Path = REPO_ROOT,
    verify_installed_environment: bool = True,
) -> dict[str, Any]:
    path = Path(receipt_path)
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HarnessBindingError(f"stored harness receipt is unavailable: {path}") from exc
    validate_receipt_integrity(stored)
    current = build_harness_receipt(
        repo_root=repo_root,
        verify_installed_environment=verify_installed_environment,
    )
    if stored != current:
        raise HarnessBindingError("stored harness receipt does not match the current bound harness")
    return stored


def mutated_component_digest(receipt: Mapping[str, Any], component: str) -> str:
    """Test seam: deterministically perturb one named top-level component."""
    if component not in receipt.get("components", {}):
        raise HarnessBindingError(f"unknown receipt component: {component}")
    mutated = deepcopy(dict(receipt))
    mutated.pop("receipt_digest", None)
    mutated["components"][component] = {
        "original_digest": canonical_digest(mutated["components"][component]),
        "controlled_mutation": True,
    }
    return canonical_digest(mutated)
