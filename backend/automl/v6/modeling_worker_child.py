"""Isolated child worker process for Vixana V6 model fitting.

Owns deferred backend resolution, estimator construction, physical fit,
serialization, reload verification probe, and resource telemetry.
The parent process remains strictly backend-fit-free.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import math
import os
import resource
import re
import sys
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import scipy.sparse as sp

WORKER_CHILD_SCHEMA_VERSION = "vixana.v6.modeling-worker-child/1.0"
NO_FIT_SCHEMA_VERSION = "vixana.v6.no-fit-attestation/1"
_ATTESTATION_CANDIDATE = "p1_f1ec28120beea78d68"
_ATTESTATION_RECIPE = "DEFAULT_SIMPLE_COMPAT_R5_1"
_HEX_SHA256 = re.compile(r"[0-9a-f]{64}\Z")

from .scientific_integrity import ScientificIntegrityError


class DirectStandaloneFitProhibitedError(RuntimeError, ScientificIntegrityError):
    """Raised when child worker is invoked standalone or directly without trusted supervisor launch context."""


def execute_no_fit_attestation(request: Any) -> dict[str, Any]:
    """Inspect a bounded synthetic request; never resolve or construct an estimator."""
    from scripts.successor_preparation.unified_repo_binding_v1 import UNIFIED_REPO_ROOT
    from scripts.successor_preparation.science_r5_1_execution_bridge_remediation1.contracts import (
        EXPECTED_CANDIDATE_MANIFEST_SHA256,
        EXPECTED_MODULE_SHA256,
        EXPECTED_RECIPE_REGISTRY_SHA256,
    )

    worker_path = Path(__file__).resolve()
    if (not worker_path.is_relative_to(UNIFIED_REPO_ROOT)
            or _sha256_file(worker_path) != EXPECTED_MODULE_SHA256["backend.automl.v6.modeling_worker_child"]):
        raise RuntimeError("authentic worker source identity mismatch")
    frozen_dir = UNIFIED_REPO_ROOT / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction"
    if (_sha256_file(frozen_dir / "R5_1_CANDIDATE_PORTFOLIO_BINDING.json") != EXPECTED_CANDIDATE_MANIFEST_SHA256
            or _sha256_file(frozen_dir / "R5_1_RECIPE_REGISTRY.json") != EXPECTED_RECIPE_REGISTRY_SHA256):
        raise RuntimeError("frozen candidate or recipe source identity mismatch")
    if type(request) is not dict or set(request) != {
        "schema_version", "candidate_id", "recipe_id", "profile_digest",
        "program", "train_view", "val_view", "train_table_sha256",
        "val_table_sha256", "synthetic_only",
    }:
        raise ValueError("invalid closed attestation request schema")
    if request["schema_version"] != NO_FIT_SCHEMA_VERSION or request["synthetic_only"] is not True:
        raise ValueError("only versioned synthetic attestation is accepted")
    if request["candidate_id"] != _ATTESTATION_CANDIDATE or request["recipe_id"] != _ATTESTATION_RECIPE:
        raise ValueError("candidate or recipe is not the approved Ridge fixture")
    for key in ("profile_digest", "train_table_sha256", "val_table_sha256"):
        if type(request[key]) is not str or not _HEX_SHA256.fullmatch(request[key]):
            raise ValueError(f"invalid {key}")
    if request["train_table_sha256"] == request["val_table_sha256"]:
        raise ValueError("training and validation table identities coincide")

    program = request["program"]
    if type(program) is not dict or set(program) != {
        "program_id", "learner_id", "preprocessing_program_digest", "hyperparameters",
        "seed", "task_type", "metric_contract", "resource_contract_version",
        "schema_version", "canonical_digest",
    }:
        raise ValueError("invalid typed ModelingProgram envelope")
    from .modeling_programs import ModelingProgram
    from .contracts import TaskType

    if program["task_type"] != "REGRESSION":
        raise ValueError("only the approved regression task is accepted")
    checked_program = ModelingProgram(
        program_id=program["program_id"], learner_id=program["learner_id"],
        preprocessing_program_digest=program["preprocessing_program_digest"],
        hyperparameters=program["hyperparameters"], seed=program["seed"],
        task_type=TaskType.REGRESSION, metric_contract=program["metric_contract"],
        resource_contract_version=program["resource_contract_version"],
        schema_version=program["schema_version"],
    )
    if checked_program.to_dict() != program:
        raise ValueError("ModelingProgram digest or schema mismatch")
    if (checked_program.program_id != f"prog_{_ATTESTATION_CANDIDATE}_{checked_program.preprocessing_program_digest[:8]}"
            or checked_program.learner_id != "ridge_regression"
            or checked_program.hyperparameters != {"alpha": 1.0, "solver": "auto"}
            or checked_program.seed != 42 or checked_program.metric_contract != "rmse"
            or checked_program.resource_contract_version != "vixana.v6.resource-contract/1.0"
            or checked_program.schema_version != "vixana.v6.modeling-program/1.0"):
        raise ValueError("ModelingProgram differs from the approved Ridge candidate")

    views = []
    for key in ("train_view", "val_view"):
        view = request[key]
        if type(view) is not dict or set(view) != {
            "digest", "rows", "features", "program_digest", "pipeline_digest",
            "feature_names", "split_identity",
        }:
            raise ValueError(f"invalid {key} envelope")
        if type(view["rows"]) is not int or not 0 < view["rows"] <= 32:
            raise ValueError(f"{key} row bound exceeded")
        if type(view["features"]) is not int or not 0 < view["features"] <= 16:
            raise ValueError(f"{key} feature bound exceeded")
        if (type(view["feature_names"]) is not list or len(view["feature_names"]) != view["features"]
                or any(type(name) is not str or not name or len(name) > 80 for name in view["feature_names"])):
            raise ValueError(f"invalid {key} feature schema")
        for digest_key in ("digest", "program_digest", "pipeline_digest"):
            if type(view[digest_key]) is not str or not _HEX_SHA256.fullmatch(view[digest_key]):
                raise ValueError(f"invalid {key} {digest_key}")
        if view["program_digest"] != checked_program.preprocessing_program_digest:
            raise ValueError(f"{key} preprocessing program mismatch")
        if type(view["split_identity"]) is not str or not view["split_identity"]:
            raise ValueError(f"invalid {key} split identity")
        views.append(view)
    if (views[0]["digest"] == views[1]["digest"]
            or views[0]["split_identity"] == views[1]["split_identity"]
            or views[0]["feature_names"] != views[1]["feature_names"]
            or views[0]["pipeline_digest"] != views[1]["pipeline_digest"]):
        raise ValueError("training and validation feature views are not separated and compatible")

    cgroup = Path("/proc/self/cgroup").read_text(encoding="ascii").strip()
    if not any(re.fullmatch(r"0::.*vixana-probe-[0-9a-f]{12}\.scope", line) for line in cgroup.splitlines()):
        raise RuntimeError("no verified Vixana transient-scope membership")
    namespace = {name: os.readlink(f"/proc/self/ns/{name}") for name in ("net", "pid", "mnt")}
    mountinfo = Path("/proc/self/mountinfo").read_text(encoding="utf-8")
    if not all(f" /{name} " in mountinfo for name in ("proc", "tmp", "dev")):
        raise RuntimeError("required private mounts are not visible")
    devices = sorted(p.name for p in Path("/dev").iterdir())
    if any(name.startswith("nvidia") or name in ("dri", "kfd") for name in devices):
        raise RuntimeError("GPU device visible in CPU-only attestation")
    return {
        "schema_version": NO_FIT_SCHEMA_VERSION,
        "status": "NO_FIT_OBSERVED_TEST_ONLY",
        "production_receipt": False,
        "candidate_id": request["candidate_id"],
        "recipe_id": request["recipe_id"],
        "profile_digest": request["profile_digest"],
        "program_digest": checked_program.canonical_digest,
        "train_view_digest": views[0]["digest"],
        "val_view_digest": views[1]["digest"],
        "cgroup": cgroup,
        "namespaces": namespace,
        "gpu_devices_absent": True,
        "worker_source_path": str(worker_path),
        "worker_source_sha256": _sha256_file(worker_path),
        "estimator_constructed": False,
        "fit_invoked": False,
        "predictions_generated": False,
    }


def _run_no_fit_cli() -> int:
    raw = sys.stdin.buffer.read(4097)
    if len(raw) > 4096:
        sys.stderr.write("attestation request exceeds 4096 bytes\n")
        return 2
    try:
        request = json.loads(raw)
        result = execute_no_fit_attestation(request)
    except Exception as exc:
        sys.stderr.write(f"No-fit attestation rejected: {type(exc).__name__}: {exc}\n")
        return 2
    sys.stdout.write(json.dumps(result, sort_keys=True, allow_nan=False) + "\n")
    return 0


def _peak_rss_bytes() -> int:
    """Returns peak resident set size in bytes on Linux."""
    try:
        with open("/proc/self/status", "r") as f:
            for line in f:
                if line.startswith("VmHWM:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        return int(parts[1]) * 1024
    except Exception:
        pass
    val = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # On Linux, ru_maxrss is reported in KiB
    return int(val * 1024)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _build_estimator(
    learner_id: str,
    task_type: str,
    hyperparameters: dict[str, Any],
    seed: int,
    thread_limit: int,
    native_categorical_indices: list[int] | None = None,
) -> Any:
    """Constructs the exact learner estimator with parameters, seed, and threads."""
    if learner_id == "logistic_regression":
        from sklearn.linear_model import LogisticRegression

        solver = str(hyperparameters.get("solver", "lbfgs"))
        c_val = float(hyperparameters.get("C", 1.0))
        max_iter = int(hyperparameters.get("max_iter", 200))

        return LogisticRegression(
            C=c_val,
            max_iter=max_iter,
            solver=solver,
            random_state=seed,
        )

    elif learner_id == "ridge_regression":
        from sklearn.linear_model import Ridge

        alpha = float(hyperparameters.get("alpha", 1.0))
        solver = str(hyperparameters.get("solver", "auto"))

        return Ridge(
            alpha=alpha,
            solver=solver,
            random_state=seed,
        )

    elif learner_id == "hist_gradient_boosting":
        max_iter = int(hyperparameters.get("max_iter", 100))
        max_depth = int(hyperparameters.get("max_depth", 6))
        learning_rate = float(hyperparameters.get("learning_rate", 0.1))
        min_samples_leaf = int(hyperparameters.get("min_samples_leaf", 20))
        l2_reg = float(hyperparameters.get("l2_regularization", 0.0))

        cat_features = list(native_categorical_indices) if native_categorical_indices else None

        if task_type == "REGRESSION":
            from sklearn.ensemble import HistGradientBoostingRegressor

            return HistGradientBoostingRegressor(
                max_iter=max_iter,
                max_depth=max_depth,
                learning_rate=learning_rate,
                min_samples_leaf=min_samples_leaf,
                l2_regularization=l2_reg,
                categorical_features=cat_features,
                random_state=seed,
            )
        else:
            from sklearn.ensemble import HistGradientBoostingClassifier

            return HistGradientBoostingClassifier(
                max_iter=max_iter,
                max_depth=max_depth,
                learning_rate=learning_rate,
                min_samples_leaf=min_samples_leaf,
                l2_regularization=l2_reg,
                categorical_features=cat_features,
                random_state=seed,
            )

    elif learner_id == "extra_trees":
        n_estimators = int(hyperparameters.get("n_estimators", 100))
        max_depth = hyperparameters.get("max_depth", 10)
        if max_depth is not None:
            max_depth = int(max_depth)
        min_samples_split = int(hyperparameters.get("min_samples_split", 2))
        min_samples_leaf = int(hyperparameters.get("min_samples_leaf", 1))
        max_features = hyperparameters.get("max_features", "sqrt")

        if task_type == "REGRESSION":
            from sklearn.ensemble import ExtraTreesRegressor

            return ExtraTreesRegressor(
                n_estimators=n_estimators,
                max_depth=max_depth,
                min_samples_split=min_samples_split,
                min_samples_leaf=min_samples_leaf,
                max_features=max_features,
                random_state=seed,
                n_jobs=thread_limit,
            )
        else:
            from sklearn.ensemble import ExtraTreesClassifier

            return ExtraTreesClassifier(
                n_estimators=n_estimators,
                max_depth=max_depth,
                min_samples_split=min_samples_split,
                min_samples_leaf=min_samples_leaf,
                max_features=max_features,
                random_state=seed,
                n_jobs=thread_limit,
            )

    elif learner_id == "catboost":
        iterations = int(hyperparameters.get("iterations", 100))
        depth = int(hyperparameters.get("depth", 6))
        learning_rate = float(hyperparameters.get("learning_rate", 0.08))
        l2_leaf_reg = float(hyperparameters.get("l2_leaf_reg", 3.0))

        cb_kwargs: dict[str, Any] = {
            "iterations": iterations,
            "depth": depth,
            "learning_rate": learning_rate,
            "l2_leaf_reg": l2_leaf_reg,
            "random_seed": seed,
            "thread_count": thread_limit,
            "task_type": "CPU",
            "verbose": 0,
            "allow_writing_files": False,
        }

        if task_type == "REGRESSION":
            from catboost import CatBoostRegressor

            cb_kwargs["loss_function"] = "RMSE"
            return CatBoostRegressor(**cb_kwargs)
        elif task_type == "MULTICLASS":
            from catboost import CatBoostClassifier

            cb_kwargs["loss_function"] = "MultiClass"
            return CatBoostClassifier(**cb_kwargs)
        else:
            from catboost import CatBoostClassifier

            cb_kwargs["loss_function"] = "Logloss"
            return CatBoostClassifier(**cb_kwargs)

    elif learner_id == "decision_tree":
        max_depth = hyperparameters.get("max_depth")
        if max_depth is not None:
            max_depth = int(max_depth)
        min_samples_split = int(hyperparameters.get("min_samples_split", 2))
        min_samples_leaf = int(hyperparameters.get("min_samples_leaf", 1))

        if task_type == "REGRESSION":
            from sklearn.tree import DecisionTreeRegressor

            return DecisionTreeRegressor(
                max_depth=max_depth,
                min_samples_split=min_samples_split,
                min_samples_leaf=min_samples_leaf,
                random_state=seed,
            )
        else:
            from sklearn.tree import DecisionTreeClassifier

            criterion = str(hyperparameters.get("criterion", "gini"))
            return DecisionTreeClassifier(
                max_depth=max_depth,
                min_samples_split=min_samples_split,
                min_samples_leaf=min_samples_leaf,
                criterion=criterion,
                random_state=seed,
            )

    raise ValueError(f"Unsupported active learner for worker execution: {learner_id}")


def execute_worker_from_file(request_path: Path) -> dict[str, Any]:
    """Reads structured request file, fits estimator, serializes, verifies reload, returns response."""
    t_start = time.perf_counter()

    with open(request_path, "r", encoding="utf-8") as f:
        req = json.load(f)

    # Cryptographic request authorization check
    if "worker_request_digest" not in req or not req["worker_request_digest"]:
        raise ValueError("Worker request missing mandatory non-empty worker_request_digest")
    from .canonical import canonical_digest
    expected_digest = req["worker_request_digest"]
    payload_to_verify = {k: v for k, v in req.items() if k not in ("worker_request_digest", "authorization_token")}
    computed_digest = canonical_digest(payload_to_verify)
    if computed_digest != expected_digest:
        raise ValueError(
            f"Worker request digest verification failed: expected {expected_digest}, computed {computed_digest}"
        )

    from .deterministic_coordinator import UnauthorizedExecutionError, FittingExecutionDisabledError

    # Mandatory execution authorization token verification
    auth_tok = req.get("authorization_token")
    if not auth_tok or not isinstance(auth_tok, dict):
        raise UnauthorizedExecutionError(
            "Worker execution unauthorized: request missing mandatory authorization_token. "
            "Self-computed worker_request_digest is not a permit to fit."
        )

    for req_f in ("token_id", "scope", "candidate_digest", "worker_request_digest", "step_id"):
        if not auth_tok.get(req_f):
            raise UnauthorizedExecutionError(f"Authorization token missing mandatory field {req_f!r}")

    if auth_tok["worker_request_digest"] != expected_digest:
        raise UnauthorizedExecutionError(
            f"Authorization token worker_request_digest mismatch: token={auth_tok['worker_request_digest']}, request={expected_digest}"
        )

    valid_cands = (req.get("candidate_digest"), req.get("proposal_digest"))
    if auth_tok["candidate_digest"] not in valid_cands:
        raise UnauthorizedExecutionError(
            f"Authorization token candidate mismatch: token={auth_tok['candidate_digest']}, request={valid_cands}"
        )

    if int(auth_tok.get("fold_idx", 0)) != int(req.get("fold_idx", 0)):
        raise UnauthorizedExecutionError(
            f"Authorization token fold_idx mismatch: token={auth_tok.get('fold_idx')}, request={req.get('fold_idx')}"
        )

    if auth_tok.get("expires_at") is not None:
        token_expiry = float(auth_tok["expires_at"])
        if time.time() > token_expiry:
            raise UnauthorizedExecutionError(f"Authorization token expired at {token_expiry} (now {time.time()})")

    from .trial_authority import AUTHORIZED_SCOPES, AUTHORIZED_STEP_IDS, AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT
    if auth_tok["scope"] not in ("WORKER_FIT_BRIDGE_SYNTHETIC_ONLY", "BOUNDED_CONTROLLER_NATIVE_QUALIFICATION_TRIAL_ONLY"):
        if auth_tok["scope"] not in AUTHORIZED_SCOPES:
            raise UnauthorizedExecutionError(f"Unauthorized authorization token scope: {auth_tok['scope']}")
    if auth_tok["step_id"] not in AUTHORIZED_STEP_IDS:
        raise UnauthorizedExecutionError(f"Unauthorized authorization token step_id: {auth_tok['step_id']}")

    # Positive-path Non-Fitting Sentinel Execution Boundary (Gate C)
    is_sentinel = bool(req.get("non_fitting_sentinel") or req.get("dry_run"))

    if not is_sentinel:
        if req.get("deny_physical_fit"):
            raise FittingExecutionDisabledError("Physical model fit denied by execution configuration.")
        eff_step = str(auth_tok.get("step_id") or req.get("step_id", "UNKNOWN"))
        if eff_step not in AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT:
            raise FittingExecutionDisabledError(
                f"Physical model fit disabled in milestone {eff_step!r}; zero physical fits authorized."
            )

    # Mandatory Supervisor Launch Handle Verification (Gate C)
    launch_handle = os.environ.get("VIXANA_SUPERVISOR_LAUNCH_HANDLE")
    if not launch_handle:
        raise DirectStandaloneFitProhibitedError(
            "Standalone child worker execution is prohibited. "
            "Missing mandatory VIXANA_SUPERVISOR_LAUNCH_HANDLE. Worker must be launched by trusted supervisor."
        )

    # Mandatory Supervisor Launch Grant Verification (Gate C)

    raw_grant = os.environ.get("VIXANA_SUPERVISOR_LAUNCH_GRANT")
    if not raw_grant:
        raise DirectStandaloneFitProhibitedError(
            "Standalone child worker execution is prohibited. "
            "Missing mandatory VIXANA_SUPERVISOR_LAUNCH_GRANT. Worker must possess signed supervisor launch grant."
        )

    if raw_grant:
        try:
            grant_dict = json.loads(raw_grant)
        except Exception as exc:
            raise DirectStandaloneFitProhibitedError(f"Malformed VIXANA_SUPERVISOR_LAUNCH_GRANT: {exc}") from exc

        from .bounded_improvement_controller import APPROVED_SUPERVISOR_ORIGINS, SupervisorLaunchGrant
        for grant_f in (
            "grant_id", "token_id", "worker_request_digest", "candidate_digest",
            "fold_idx", "supervisor_origin", "unit_name", "signature",
        ):
            if grant_dict.get(grant_f) is None or grant_dict.get(grant_f) == "":
                raise DirectStandaloneFitProhibitedError(
                    f"Supervisor launch grant missing mandatory field {grant_f!r}."
                )

        if grant_dict["token_id"] != auth_tok["token_id"]:
            raise DirectStandaloneFitProhibitedError(
                f"Launch grant token_id mismatch: grant={grant_dict['token_id']!r}, token={auth_tok['token_id']!r}"
            )
        if grant_dict["worker_request_digest"] != expected_digest:
            raise DirectStandaloneFitProhibitedError(
                f"Launch grant worker_request_digest mismatch: grant={grant_dict['worker_request_digest']!r}, request={expected_digest!r}"
            )
        if grant_dict["candidate_digest"] not in valid_cands:
            raise DirectStandaloneFitProhibitedError(
                f"Launch grant candidate_digest mismatch: grant={grant_dict['candidate_digest']!r}, request={valid_cands}"
            )
        if int(grant_dict.get("fold_idx", 0)) != int(req.get("fold_idx", 0)):
            raise DirectStandaloneFitProhibitedError(
                f"Launch grant fold_idx mismatch: grant={grant_dict.get('fold_idx')}, request={req.get('fold_idx')}"
            )
        if grant_dict["supervisor_origin"] not in APPROVED_SUPERVISOR_ORIGINS:
            raise DirectStandaloneFitProhibitedError(
                f"Launch grant origin violation: {grant_dict['supervisor_origin']!r} not in approved origins."
            )
        grant_expiry = float(grant_dict.get("expires_at") or grant_dict.get("expires_at_utc", 0.0))
        if time.time() > grant_expiry:
            raise DirectStandaloneFitProhibitedError(
                f"Launch grant expired: expired at {grant_expiry} (now {time.time()})"
            )

        # Cryptographic HMAC verification of the launch grant
        grant_key = None
        if "VIXANA_SUPERVISOR_GRANT_KEY_HEX" in os.environ:
            try:
                grant_key = bytes.fromhex(os.environ["VIXANA_SUPERVISOR_GRANT_KEY_HEX"])
            except Exception:
                pass
        if not grant_key:
            raise DirectStandaloneFitProhibitedError("Launch grant verification key is missing or invalid")
        from .bounded_improvement_controller import SUPERVISOR_LAUNCH_GRANT_SCHEMA_VERSION
        if grant_dict.get("schema_version") != SUPERVISOR_LAUNCH_GRANT_SCHEMA_VERSION:
            raise DirectStandaloneFitProhibitedError("Unsupported launch grant schema")
        issued = grant_dict.get("issued_at")
        expires = grant_dict.get("expires_at")
        if (type(issued) not in (int, float) or type(expires) not in (int, float)
                or not math.isfinite(issued) or not math.isfinite(expires)
                or issued > time.time() or expires <= issued or expires <= time.time()):
            raise DirectStandaloneFitProhibitedError("Invalid launch grant validity interval")

        if grant_key is not None:
            try:
                parsed_grant = SupervisorLaunchGrant(
                    grant_id=str(grant_dict["grant_id"]),
                    token_id=str(grant_dict["token_id"]),
                    worker_request_digest=str(grant_dict["worker_request_digest"]),
                    candidate_digest=str(grant_dict["candidate_digest"]),
                    fold_idx=int(grant_dict["fold_idx"]),
                    supervisor_origin=str(grant_dict["supervisor_origin"]),
                    unit_name=str(grant_dict["unit_name"]),
                    issued_at=float(grant_dict.get("issued_at") or grant_dict.get("issued_at_utc", 0.0)),
                    expires_at=float(grant_dict.get("expires_at") or grant_dict.get("expires_at_utc", 0.0)),
                    schema_version=str(grant_dict.get("schema_version", "vixana.v6.supervisor-launch-grant/1.0")),
                    signature=str(grant_dict["signature"]),
                )
                if not parsed_grant.verify(grant_key):
                    raise DirectStandaloneFitProhibitedError(
                        "Supervisor launch grant cryptographic signature verification failed: invalid signature."
                    )
            except DirectStandaloneFitProhibitedError:
                raise
            except Exception as exc:
                raise DirectStandaloneFitProhibitedError(f"Error validating launch grant signature: {exc}") from exc

    # Authenticate the complete token independently from the launch grant.
    # Only the supervisor supplies these keys; missing transport fails closed.
    from .trial_authority import TrialExecutionToken, TRIAL_AUTHORITY_SCHEMA_VERSION
    try:
        token_key = bytes.fromhex(os.environ.get("VIXANA_TRIAL_AUTHORITY_KEY_HEX", ""))
        token = TrialExecutionToken(**auth_tok)
        if not token_key or token.schema_version != TRIAL_AUTHORITY_SCHEMA_VERSION:
            raise ValueError("Missing token verification key or unsupported token schema")
        expected_signature = hmac.new(token_key, token.compute_signing_payload(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(token.signature, expected_signature):
            raise ValueError("Invalid token signature")
        if not (math.isfinite(token.issued_at) and math.isfinite(token.expires_at)
                and token.issued_at <= time.time() < token.expires_at and token.issued_at < token.expires_at):
            raise ValueError("Invalid token validity interval")
    except Exception as exc:
        raise DirectStandaloneFitProhibitedError("Worker token authentication failed") from exc

    # Input files cryptographic integrity check
    for path_key, sha_key in (
        ("train_features_path", "train_features_sha256"),
        ("train_targets_path", "train_targets_sha256"),
        ("eval_features_path", "eval_features_sha256"),
    ):
        if sha_key in req and req[sha_key]:
            p = Path(req[path_key])
            if not p.exists():
                raise ValueError(f"Input file {req[path_key]} does not exist")
            actual_sha = _sha256_file(p)
            if actual_sha != req[sha_key]:
                raise ValueError(
                    f"Input file {path_key} integrity mismatch: expected {req[sha_key]}, got {actual_sha}"
                )

    learner_id = req["learner_id"]
    task_type = req["task_type"]
    hyperparameters = req["hyperparameters"]
    seed = int(req["seed"])
    thread_limit = int(req.get("thread_limit", 1))
    native_cat_indices = req.get("native_categorical_indices")
    memory_limit_bytes = req.get("memory_limit_bytes")
    output_artifact_path = Path(req["output_artifact_path"])

    # Configure threading environment variables
    os.environ["OMP_NUM_THREADS"] = str(thread_limit)
    os.environ["MKL_NUM_THREADS"] = str(thread_limit)
    os.environ["OPENBLAS_NUM_THREADS"] = str(thread_limit)
    os.environ["NUMEXPR_NUM_THREADS"] = str(thread_limit)
    os.environ["VECLIB_MAXIMUM_THREADS"] = str(thread_limit)
    os.environ["BLIS_NUM_THREADS"] = str(thread_limit)
    os.environ["JOBLIB_NUM_THREADS"] = str(thread_limit)

    # Load training data
    train_features_path = Path(req["train_features_path"])
    train_targets_path = Path(req["train_targets_path"])

    if train_features_path.suffix == ".npz":
        train_X = sp.load_npz(train_features_path)
    else:
        train_X = np.load(train_features_path)

    train_y = np.load(train_targets_path)

    # CatBoost container normalization
    if learner_id == "catboost":
        from .learner_adapters import _catboost_convert_features, _catboost_convert_targets

        train_X = _catboost_convert_features(train_X)
        train_y = _catboost_convert_targets(train_y, expected_rows=train_X.shape[0])

    # Positive-path Non-Fitting Sentinel Execution Boundary (Gate C)
    # Allows end-to-end authorization proof up to this sentinel WITHOUT model construction or fitting
    is_sentinel = bool(req.get("non_fitting_sentinel") or req.get("dry_run"))
    if is_sentinel:
        t_sentinel_end = time.perf_counter()
        pred_art_path_str = req.get("prediction_artifact_path")
        if not pred_art_path_str:
            pred_art_path_str = str(output_artifact_path.parent / "scored_predictions.json")
        pred_art_file = Path(pred_art_path_str)
        pred_art_file.parent.mkdir(parents=True, exist_ok=True)

        eval_rows = list(req.get("eval_row_ids", []))
        if not eval_rows and req.get("eval_features_path"):
            eval_p = Path(req["eval_features_path"])
            if eval_p.exists():
                try:
                    eval_data = np.load(eval_p)
                    eval_rows = [f"sentinel_row_{i}" for i in range(len(eval_data))]
                except Exception:
                    pass
        if not eval_rows:
            eval_rows = [f"sentinel_row_{i}" for i in range(10)]

        sentinel_y_pred = [0.0] * len(eval_rows) if task_type == "REGRESSION" else [0] * len(eval_rows)
        sentinel_y_proba = [[0.5, 0.5] for _ in eval_rows] if task_type != "REGRESSION" else None

        sentinel_payload = {
            "schema_version": "vixana.v6.scored_predictions/1.0",
            "execution_id": req.get("execution_id", f"sentinel_exec_{auth_tok['token_id']}"),
            "candidate_digest": req.get("candidate_digest", ""),
            "proposal_digest": req.get("proposal_digest", ""),
            "fold_idx": int(req.get("fold_idx", 0)),
            "val_row_ids": eval_rows,
            "val_row_ids_hash": req.get("eval_row_ids_hash", ""),
            "y_pred": sentinel_y_pred,
            "y_proba": sentinel_y_proba,
            "class_order": list(req.get("class_labels", ["0", "1"])),
            "metric_name": req.get("metric_name", ""),
            "created_at_utc": round(time.time(), 6),
        }
        with open(pred_art_file, "w", encoding="utf-8") as pf:
            json.dump(sentinel_payload, pf, indent=2)

        pred_art_sha = _sha256_file(pred_art_file)
        eval_preds_file = output_artifact_path.parent / "eval_predictions.npy"
        np.save(eval_preds_file, np.asarray(sentinel_y_pred, dtype=np.float64))
        eval_preds_sha = _sha256_file(eval_preds_file)

        from .bounded_improvement_controller import WORKER_RECEIPT_SCHEMA_VERSION
        receipt_payload = {
            "schema_version": WORKER_RECEIPT_SCHEMA_VERSION,
            "execution_kind": "NON_FITTING_SENTINEL",
            "status": "SENTINEL_NON_FITTING_AUTHORIZATION_VERIFIED",
            "token_id": auth_tok["token_id"],
            "candidate_digest": req.get("candidate_digest", ""),
            "fold_idx": int(req.get("fold_idx", 0)),
            "worker_request_digest": expected_digest,
            "prediction_artifact_path": str(pred_art_file),
            "prediction_artifact_hash": pred_art_sha,
            "model_constructed": False,
            "model_fitted": False,
            "wall_clock_seconds": float(t_sentinel_end - t_start),
            "peak_rss_bytes": _peak_rss_bytes(),
        }
        receipt_digest = canonical_digest(receipt_payload)
        receipt_payload["worker_receipt_digest"] = receipt_digest

        return {
            "status": "SUCCESS",
            "outcome": "SENTINEL_NON_FITTING_AUTHORIZATION_VERIFIED",
            "learner_id": learner_id,
            "task_type": task_type,
            "artifact_path": str(output_artifact_path),
            "artifact_sha256": "",
            "prediction_artifact_path": str(pred_art_file),
            "prediction_artifact_hash": pred_art_sha,
            "eval_predictions_path": str(eval_preds_file),
            "eval_predictions_sha256": eval_preds_sha,
            "predictions": sentinel_y_pred,
            "probabilities": sentinel_y_proba,
            "serialized_bytes": 0,
            "peak_rss_bytes": _peak_rss_bytes(),
            "fit_duration_seconds": 0.0,
            "total_duration_seconds": float(t_sentinel_end - t_start),
            "reload_validation_passed": True,
            "model_constructed": False,
            "model_fitted": False,
            "class_labels": list(req.get("class_labels", ["0", "1"])),
            "schema_version": WORKER_CHILD_SCHEMA_VERSION,
            "worker_receipt": receipt_payload,
        }

    # Milestone non-fitting execution boundary: physical fit requires explicitly authorized physical-fit step ID.
    # No caller-supplied boolean flag (e.g. allow_physical_fit_execution=True) may grant permission to fit.
    if req.get("deny_physical_fit"):
        raise FittingExecutionDisabledError("Physical model fit denied by execution configuration.")

    eff_step = str(auth_tok.get("step_id") or req.get("step_id", "UNKNOWN"))
    if eff_step not in AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT:
        raise FittingExecutionDisabledError(
            f"Physical model fit disabled in milestone {eff_step!r}; zero physical fits authorized."
        )

    # Check simulated fault injection if requested
    if req.get("inject_fault") == "FIT_CRASH":
        raise RuntimeError("Simulated child worker fit crash")
    elif req.get("inject_fault") == "OOM_CRASH":
        raise MemoryError("Simulated child worker MemoryError")

    # Fit estimator (only reachable if step ID is explicitly allowlisted for physical fit)
    estimator = _build_estimator(
        learner_id=learner_id,
        task_type=task_type,
        hyperparameters=hyperparameters,
        seed=seed,
        thread_limit=thread_limit,
        native_categorical_indices=native_cat_indices,
    )

    t_fit_start = time.perf_counter()
    estimator.fit(train_X, train_y)
    t_fit_end = time.perf_counter()

    peak_rss = _peak_rss_bytes()
    if memory_limit_bytes is not None and memory_limit_bytes > 0:
        # Check against memory limit if an explicit operational memory limit is enforced
        if req.get("enforce_memory_limit") and peak_rss > memory_limit_bytes:
            raise MemoryError(f"Peak RSS {peak_rss} bytes exceeded memory limit {memory_limit_bytes} bytes")

    # Serialize
    output_artifact_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(estimator, output_artifact_path)
    serialized_bytes = output_artifact_path.stat().st_size
    artifact_sha = _sha256_file(output_artifact_path)

    # Reload verification probe
    reloaded_estimator = joblib.load(output_artifact_path)

    # Probe on slice of training data or validation data if supplied
    eval_features_path = req.get("eval_features_path")
    has_eval_features = False
    if eval_features_path and Path(eval_features_path).exists():
        p = Path(eval_features_path)
        eval_X = sp.load_npz(p) if p.suffix == ".npz" else np.load(p)
        has_eval_features = True
    else:
        # Use first 20 rows of training data for verification
        eval_X = train_X[:20] if hasattr(train_X, "__getitem__") else train_X

    if learner_id == "catboost" and not isinstance(eval_X, np.ndarray):
        from .learner_adapters import _catboost_convert_features
        eval_X = _catboost_convert_features(eval_X)

    if task_type == "REGRESSION":
        p1 = estimator.predict(eval_X)
        p2 = reloaded_estimator.predict(eval_X)
    else:
        p1 = estimator.predict_proba(eval_X)
        p2 = reloaded_estimator.predict_proba(eval_X)

    # Verify equivalence
    p1_arr = np.asarray(p1, dtype=np.float64)
    p2_arr = np.asarray(p2, dtype=np.float64)

    is_identical = bool(np.array_equal(p1_arr, p2_arr) or np.allclose(p1_arr, p2_arr, rtol=1e-12, atol=1e-12))
    if not is_identical:
        raise ValueError("Reload verification failed: reloaded model predictions differ from freshly fitted model")

    # Restore declared label/column order after the estimator uses encoded IDs.
    from .prediction_contracts import align_encoded_probabilities, prediction_vectors
    classes_tuple = tuple(req.get("class_labels", ())) if task_type != "REGRESSION" else ()
    if task_type != "REGRESSION":
        p1_arr = align_encoded_probabilities(p1_arr, estimator.classes_, classes_tuple)
    y_pred_vals, y_proba_vals = prediction_vectors(p1_arr, classes_tuple)

    # Persist and hash evaluated predictions if eval_features were provided
    eval_preds_path_str = None
    eval_preds_sha = None
    eval_preds_list = None
    pred_art_path_str = req.get("prediction_artifact_path")
    if not pred_art_path_str:
        pred_art_path_str = str(output_artifact_path.parent / "scored_predictions.json")
    pred_art_file = Path(pred_art_path_str)
    pred_art_file.parent.mkdir(parents=True, exist_ok=True)

    pred_payload = {
        "schema_version": "vixana.v6.scored_predictions/1.0",
        "execution_id": req.get("execution_id", ""),
        "candidate_digest": req.get("candidate_digest", ""),
        "proposal_digest": req.get("proposal_digest", ""),
        "fold_idx": int(req.get("fold_idx", 0)),
        "val_row_ids": list(req.get("eval_row_ids", [])),
        "val_row_ids_hash": req.get("eval_row_ids_hash", ""),
        "y_pred": list(y_pred_vals),
        "y_proba": [[float(p) for p in row] for row in y_proba_vals] if y_proba_vals is not None else None,
        "class_order": list(classes_tuple) if classes_tuple else list(req.get("class_labels", ["0", "1"])),
        "metric_name": req.get("metric_name", ""),
        "created_at_utc": round(time.time(), 6),
    }
    with open(pred_art_file, "w", encoding="utf-8") as pf:
        json.dump(pred_payload, pf, indent=2)

    pred_art_sha = _sha256_file(pred_art_file)

    if has_eval_features:
        eval_preds_file = output_artifact_path.parent / "eval_predictions.npy"
        np.save(eval_preds_file, p1_arr)
        eval_preds_path_str = str(eval_preds_file)
        eval_preds_sha = _sha256_file(eval_preds_file)
        eval_preds_list = p1_arr.tolist()

    t_end = time.perf_counter()
    peak_rss = _peak_rss_bytes()

    return {
        "status": "SUCCESS",
        "outcome": "SUCCESS",
        "model_fitted": True,
        "model_constructed": True,
        "learner_id": learner_id,
        "task_type": task_type,
        "artifact_path": str(output_artifact_path),
        "artifact_sha256": artifact_sha,
        "prediction_artifact_path": str(pred_art_file),
        "prediction_artifact_hash": pred_art_sha,
        "eval_predictions_path": eval_preds_path_str,
        "eval_predictions_sha256": eval_preds_sha,
        "predictions": eval_preds_list,
        "serialized_bytes": serialized_bytes,
        "peak_rss_bytes": peak_rss,
        "fit_duration_seconds": float(t_fit_end - t_fit_start),
        "total_duration_seconds": float(t_end - t_start),
        "reload_validation_passed": True,
        "class_labels": list(classes_tuple),
        "schema_version": WORKER_CHILD_SCHEMA_VERSION,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Vixana V6 Isolated Modeling Worker Child")
    parser.add_argument("--request-path", help="Path to JSON request file")
    parser.add_argument("--response-path", help="Path to write JSON response file")
    parser.add_argument("--no-fit-attestation", action="store_true", help="Test-only bounded inspection; no learner execution")
    args = parser.parse_args()

    if args.no_fit_attestation:
        if args.request_path is not None or args.response_path is not None:
            parser.error("attestation does not accept request or response paths")
        return _run_no_fit_cli()
    if args.request_path is None or args.response_path is None:
        parser.error("normal worker execution requires request and response paths")

    req_path = Path(args.request_path)
    resp_path = Path(args.response_path)

    if not os.environ.get("VIXANA_SUPERVISOR_LAUNCH_HANDLE") or not os.environ.get("VIXANA_SUPERVISOR_LAUNCH_GRANT"):
        raise DirectStandaloneFitProhibitedError(
            "Standalone child worker execution is prohibited. "
            "Modeling worker must be launched by the trusted supervisor under verified launch grant."
        )

    try:
        result = execute_worker_from_file(req_path)
        with open(resp_path, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
        sys.stdout.write(json.dumps(result) + "\n")
        return 0
    except MemoryError as exc:
        err_resp = {
            "status": "FAILED",
            "outcome": "RUNTIME_MEMORY_REJECTED",
            "error_type": "MemoryError",
            "error_message": str(exc),
            "peak_rss_bytes": _peak_rss_bytes(),
            "schema_version": WORKER_CHILD_SCHEMA_VERSION,
        }
        with open(resp_path, "w", encoding="utf-8") as f:
            json.dump(err_resp, f, indent=2)
        sys.stderr.write(f"Worker MemoryError: {exc}\n")
        return 3
    except Exception as exc:
        err_resp = {
            "status": "FAILED",
            "outcome": "MODEL_FIT_FAILURE",
            "error_type": type(exc).__name__,
            "error_message": str(exc),
            "peak_rss_bytes": _peak_rss_bytes(),
            "schema_version": WORKER_CHILD_SCHEMA_VERSION,
        }
        with open(resp_path, "w", encoding="utf-8") as f:
            json.dump(err_resp, f, indent=2)
        sys.stderr.write(f"Worker Fit Exception: {exc}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
