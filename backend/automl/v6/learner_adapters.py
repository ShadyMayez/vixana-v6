"""CPU learner registry and non-fitting adapter preparation contracts."""

from __future__ import annotations

import importlib.util
import os
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Mapping

from .canonical import canonical_digest
from .contracts import LearnerAvailability, TaskType
from .feature_views import FeatureViewKind
from .physical_fit_provenance import guarded_backend_fit


ADAPTER_SCHEMA_VERSION = "vixana.v6.learner-adapter/1.0"


class AdapterPreparationStatus(str, Enum):
    READY = "READY"
    SKIPPED_UNAVAILABLE = "SKIPPED_UNAVAILABLE"
    SKIPPED_INCOMPATIBLE_TASK = "SKIPPED_INCOMPATIBLE_TASK"


@dataclass(frozen=True, slots=True)
class ResourceRequest:
    cpu_threads: int
    memory_mib: int
    expected_work_units: int

    def __post_init__(self) -> None:
        if self.cpu_threads <= 0 or self.memory_mib <= 0 or self.expected_work_units <= 0:
            raise ValueError("adapter resource requests must be positive")


@dataclass(frozen=True, slots=True)
class LearnerDescriptor:
    learner_id: str
    display_name: str
    module_root: str
    backend_classification: str
    backend_regression: str
    supported_tasks: tuple[TaskType, ...]
    feature_view: FeatureViewKind
    cpu_parameters: tuple[tuple[str, object], ...]
    resource_request: ResourceRequest
    schema_version: str = ADAPTER_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not all(
            value.strip()
            for value in (
                self.learner_id,
                self.display_name,
                self.module_root,
                self.backend_classification,
                self.backend_regression,
            )
        ):
            raise ValueError("learner descriptor identities are required")
        if not self.supported_tasks or len(set(self.supported_tasks)) != len(
            self.supported_tasks
        ):
            raise ValueError("learner supported tasks must be non-empty and unique")
        parameter_names = [name for name, _value in self.cpu_parameters]
        if len(parameter_names) != len(set(parameter_names)):
            raise ValueError("CPU parameter names must be unique")
        lowered = " ".join(str(value).lower() for pair in self.cpu_parameters for value in pair)
        if "gpu" in lowered or "cuda" in lowered:
            raise ValueError("GPU configuration is forbidden in V6 CPU adapters")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def backend_for(self, task_type: TaskType) -> str:
        if task_type not in self.supported_tasks:
            raise ValueError(f"{self.learner_id} does not support {task_type.value}")
        return (
            self.backend_regression
            if task_type is TaskType.REGRESSION
            else self.backend_classification
        )


@dataclass(frozen=True, slots=True)
class PreparedAdapter:
    requested_learner_id: str
    actual_learner_id: str | None
    backend_identity: str | None
    status: AdapterPreparationStatus
    feature_view: FeatureViewKind
    cpu_parameters: tuple[tuple[str, object], ...]
    resource_request: ResourceRequest
    descriptor_digest: str
    reason_code: str

    def __post_init__(self) -> None:
        if self.status is AdapterPreparationStatus.READY:
            if self.actual_learner_id != self.requested_learner_id:
                raise ValueError("learner substitution is forbidden")
            if not self.backend_identity:
                raise ValueError("a ready adapter requires exact backend identity")
        elif self.actual_learner_id is not None or self.backend_identity is not None:
            raise ValueError("a skipped adapter cannot masquerade as a backend")


class CpuLearnerRegistry:
    """Resolves exact learner identities without importing or fitting estimators."""

    def __init__(
        self,
        descriptors: tuple[LearnerDescriptor, ...] | None = None,
        *,
        availability_overrides: Mapping[str, bool] | None = None,
    ) -> None:
        selected = descriptors or default_descriptors()
        identities = [descriptor.learner_id for descriptor in selected]
        if len(identities) != len(set(identities)):
            raise ValueError("learner registry identities must be unique")
        self._descriptors = {descriptor.learner_id: descriptor for descriptor in selected}
        self._availability_overrides = dict(availability_overrides or {})
        unknown = set(self._availability_overrides) - set(self._descriptors)
        if unknown:
            raise ValueError(f"availability override names unknown learners: {sorted(unknown)}")

    @property
    def learner_ids(self) -> tuple[str, ...]:
        return tuple(self._descriptors)

    def descriptor(self, learner_id: str) -> LearnerDescriptor:
        try:
            return self._descriptors[learner_id]
        except KeyError as exc:
            raise KeyError(f"unknown V6 learner identity: {learner_id}") from exc

    def prepare(self, learner_id: str, task_type: TaskType) -> PreparedAdapter:
        descriptor = self.descriptor(learner_id)
        if task_type not in descriptor.supported_tasks:
            return _skipped(
                descriptor,
                AdapterPreparationStatus.SKIPPED_INCOMPATIBLE_TASK,
                "TASK_NOT_SUPPORTED",
            )
        available = self._availability_overrides.get(learner_id)
        if available is None:
            available = importlib.util.find_spec(descriptor.module_root) is not None
        if not available:
            return _skipped(
                descriptor,
                AdapterPreparationStatus.SKIPPED_UNAVAILABLE,
                "OPTIONAL_BACKEND_UNAVAILABLE",
            )
        return PreparedAdapter(
            requested_learner_id=learner_id,
            actual_learner_id=learner_id,
            backend_identity=descriptor.backend_for(task_type),
            status=AdapterPreparationStatus.READY,
            feature_view=descriptor.feature_view,
            cpu_parameters=descriptor.cpu_parameters,
            resource_request=descriptor.resource_request,
            descriptor_digest=descriptor.digest,
            reason_code="READY_WITHOUT_FIT",
        )


def _skipped(
    descriptor: LearnerDescriptor,
    status: AdapterPreparationStatus,
    reason_code: str,
) -> PreparedAdapter:
    return PreparedAdapter(
        requested_learner_id=descriptor.learner_id,
        actual_learner_id=None,
        backend_identity=None,
        status=status,
        feature_view=descriptor.feature_view,
        cpu_parameters=descriptor.cpu_parameters,
        resource_request=descriptor.resource_request,
        descriptor_digest=descriptor.digest,
        reason_code=reason_code,
    )


def default_descriptors() -> tuple[LearnerDescriptor, ...]:
    all_tasks = (TaskType.BINARY, TaskType.MULTICLASS, TaskType.REGRESSION)
    return (
        LearnerDescriptor(
            "catboost",
            "CatBoost",
            "catboost",
            "catboost.CatBoostClassifier",
            "catboost.CatBoostRegressor",
            all_tasks,
            FeatureViewKind.NATIVE_CATEGORICAL,
            (("thread_count", 4), ("task_type", "CPU"), ("verbose", False)),
            ResourceRequest(4, 2048, 8),
        ),
        LearnerDescriptor(
            "lightgbm",
            "LightGBM",
            "lightgbm",
            "lightgbm.LGBMClassifier",
            "lightgbm.LGBMRegressor",
            all_tasks,
            FeatureViewKind.ENHANCED_BOOSTING,
            (("n_jobs", 4), ("device_type", "cpu"), ("verbosity", -1)),
            ResourceRequest(4, 1536, 6),
        ),
        LearnerDescriptor(
            "xgboost",
            "XGBoost",
            "xgboost",
            "xgboost.XGBClassifier",
            "xgboost.XGBRegressor",
            all_tasks,
            FeatureViewKind.ENHANCED_BOOSTING,
            (("n_jobs", 4), ("tree_method", "hist"), ("verbosity", 0)),
            ResourceRequest(4, 2048, 7),
        ),
        LearnerDescriptor(
            "extra_trees",
            "Extra Trees",
            "sklearn",
            "sklearn.ensemble.ExtraTreesClassifier",
            "sklearn.ensemble.ExtraTreesRegressor",
            all_tasks,
            FeatureViewKind.ENHANCED_BOOSTING,
            (("n_jobs", 4),),
            ResourceRequest(4, 1536, 5),
        ),
        LearnerDescriptor(
            "random_forest",
            "Random Forest",
            "sklearn",
            "sklearn.ensemble.RandomForestClassifier",
            "sklearn.ensemble.RandomForestRegressor",
            all_tasks,
            FeatureViewKind.ENHANCED_BOOSTING,
            (("n_jobs", 4),),
            ResourceRequest(4, 1536, 5),
        ),
        LearnerDescriptor(
            "hist_gradient_boosting",
            "Histogram Gradient Boosting",
            "sklearn",
            "sklearn.ensemble.HistGradientBoostingClassifier",
            "sklearn.ensemble.HistGradientBoostingRegressor",
            all_tasks,
            FeatureViewKind.ENHANCED_BOOSTING,
            (("verbose", 0),),
            ResourceRequest(4, 1024, 4),
        ),
        LearnerDescriptor(
            "logistic_regression",
            "Logistic Regression",
            "sklearn",
            "sklearn.linear_model.LogisticRegression",
            "sklearn.linear_model.LogisticRegression",
            (TaskType.BINARY, TaskType.MULTICLASS),
            FeatureViewKind.SPARSE_LINEAR,
            (("n_jobs", 4), ("solver", "saga")),
            ResourceRequest(4, 768, 2),
        ),
        LearnerDescriptor(
            "ridge",
            "Ridge",
            "sklearn",
            "sklearn.linear_model.RidgeClassifier",
            "sklearn.linear_model.Ridge",
            all_tasks,
            FeatureViewKind.SPARSE_LINEAR,
            (("solver", "auto"),),
            ResourceRequest(4, 768, 2),
        ),
    )


DEFAULT_LOGISTIC_REGRESSION_CONFIG: dict[str, object] = {
    "solver": "lbfgs",
    "C": 1.0,
    "max_iter": 100,
}

DEFAULT_RIDGE_CONFIG: dict[str, object] = {
    "alpha": 1.0,
    "solver": "auto",
}


class LogisticRegressionLearnerAdapter:
    """Concrete adapter for sklearn linear models (LogisticRegression for classification, Ridge for regression).

    Import of sklearn estimator and estimator construction are strictly deferred
    to the fit boundary so importing or preparing this adapter constructs no estimator.
    """

    def __init__(
        self,
        *,
        learner_id: str = "logistic_regression",
        configuration: Mapping[str, object] | None = None,
        seed: int = 20260917,
        thread_limit: int = 4,
        task_type: TaskType = TaskType.BINARY,
    ) -> None:
        if learner_id not in ("logistic_regression", "ridge_regression", "linear_baseline"):
            raise ValueError(
                f"LogisticRegressionLearnerAdapter only supports learner_id in "
                f"('logistic_regression', 'ridge_regression', 'linear_baseline'), got {learner_id!r}"
            )
        if seed < 0:
            raise ValueError("seed must be non-negative")
        if thread_limit <= 0:
            raise ValueError("thread_limit must be positive")
        self._learner_id = learner_id
        if learner_id == "ridge_regression":
            self._task_type = TaskType.REGRESSION
        else:
            self._task_type = task_type
        if self._task_type is TaskType.REGRESSION:
            merged_config = dict(DEFAULT_RIDGE_CONFIG)
        else:
            merged_config = dict(DEFAULT_LOGISTIC_REGRESSION_CONFIG)
        if configuration is not None:
            merged_config.update(dict(configuration))
        self._configuration = merged_config
        self._seed = seed
        self._thread_limit = thread_limit
        self._fit_called = False

    @property
    def learner_id(self) -> str:
        return self._learner_id

    @property
    def configuration(self) -> dict[str, object]:
        return dict(self._configuration)

    @property
    def seed(self) -> int:
        return self._seed

    @property
    def thread_limit(self) -> int:
        return self._thread_limit

    @property
    def fit_called(self) -> bool:
        return self._fit_called

    @property
    def concrete_estimator_class(self) -> str:
        if self._task_type is TaskType.REGRESSION:
            return "sklearn.linear_model.Ridge"
        return "sklearn.linear_model.LogisticRegression"

    @property
    def configuration_digest(self) -> str:
        return canonical_digest(
            {
                "learner_id": self._learner_id,
                "configuration": self._configuration,
                "seed": self._seed,
                "thread_limit": self._thread_limit,
            }
        )

    def availability(self) -> LearnerAvailability:
        available = importlib.util.find_spec("sklearn") is not None
        return LearnerAvailability.AVAILABLE if available else LearnerAvailability.UNAVAILABLE

    def fit(
        self,
        *,
        X: Any = None,
        y: Any = None,
        bundle: Any = None,
    ) -> Any:
        """Execute fit operation. Estimator import and construction happen here."""
        if bundle is not None:
            X = bundle.train_features
            y = bundle.train_targets
        if X is None or y is None:
            raise ValueError("fit requires training features X and targets y (or bundle)")

        # Exact fit boundary crossing: fit_called becomes True immediately before/at fit
        self._fit_called = True

        if self._task_type is TaskType.REGRESSION:
            from sklearn.linear_model import Ridge  # deferred

            alpha = float(self._configuration.get("alpha", 1.0))
            solver = str(self._configuration.get("solver", "auto"))
            estimator = Ridge(alpha=alpha, solver=solver, random_state=self._seed)
            guarded_backend_fit(estimator, X, y)
            return estimator

        from sklearn.linear_model import LogisticRegression  # deferred

        solver = str(self._configuration.get("solver", "lbfgs"))
        c_val = float(self._configuration.get("C", 1.0))
        max_iter = int(self._configuration.get("max_iter", 100))

        estimator = LogisticRegression(
            solver=solver,
            C=c_val,
            max_iter=max_iter,
            random_state=self._seed,
            n_jobs=self._thread_limit,
        )
        guarded_backend_fit(estimator, X, y)
        return estimator

    def predict(
        self,
        fitted: Any,
        X: Any,
    ) -> tuple[tuple[tuple[float, ...], ...], tuple[str, ...]]:
        """Predict probability distributions or continuous targets on evaluation features X."""
        if self._task_type is TaskType.REGRESSION:
            preds = fitted.predict(X)
            values = tuple((float(p),) for p in preds)
            return values, ()
        probs = fitted.predict_proba(X)
        classes = tuple(str(c) for c in fitted.classes_)
        values = tuple(tuple(float(p) for p in row) for row in probs)
        return values, classes

    def save(self, fitted: Any, destination: str) -> str:
        """Serialize fitted estimator using joblib."""
        import joblib  # deferred

        joblib.dump(fitted, destination)
        return destination

    def load(self, source: str) -> Any:
        """Deserialize fitted estimator using joblib."""
        import joblib  # deferred

        return joblib.load(source)


DEFAULT_HIST_GRADIENT_BOOSTING_CONFIG: dict[str, object] = {
    "loss": "log_loss",
    "learning_rate": 0.1,
    "max_iter": 50,
    "max_leaf_nodes": 31,
    "min_samples_leaf": 20,
    "early_stopping": False,
    "verbose": 0,
}


class HistGradientBoostingLearnerAdapter:
    """Concrete adapter for sklearn.ensemble.HistGradientBoostingClassifier.

    Import of sklearn estimator and estimator construction are strictly deferred
    to the fit boundary so importing or preparing this adapter constructs no estimator.
    """

    def __init__(
        self,
        *,
        learner_id: str = "hist_gradient_boosting",
        configuration: Mapping[str, object] | None = None,
        seed: int = 20260917,
        thread_limit: int = 4,
        task_type: TaskType = TaskType.BINARY,
    ) -> None:
        if learner_id != "hist_gradient_boosting":
            raise ValueError(
                f"HistGradientBoostingLearnerAdapter only supports learner_id 'hist_gradient_boosting', got {learner_id!r}"
            )
        if seed < 0:
            raise ValueError("seed must be non-negative")
        if thread_limit <= 0:
            raise ValueError("thread_limit must be positive")
        self._learner_id = learner_id
        self._task_type = task_type
        merged_config = dict(DEFAULT_HIST_GRADIENT_BOOSTING_CONFIG)
        if task_type is TaskType.REGRESSION and "loss" not in (configuration or {}):
            merged_config["loss"] = "squared_error"
        if configuration is not None:
            merged_config.update(dict(configuration))
        self._configuration = merged_config
        self._seed = seed
        self._thread_limit = min(thread_limit, 4)
        self._fit_called = False

        # Configuration validation
        loss = str(self._configuration.get("loss", "squared_error" if task_type is TaskType.REGRESSION else "log_loss"))
        if task_type is TaskType.REGRESSION:
            if loss not in ("squared_error", "absolute_error"):
                raise ValueError(f"HistGradientBoosting regression requires loss in ('squared_error', 'absolute_error'), got {loss!r}")
        else:
            if loss != "log_loss":
                raise ValueError(f"HistGradientBoosting only supports loss='log_loss', got {loss!r}")
        max_iter = int(self._configuration.get("max_iter", 50))
        if max_iter <= 0:
            raise ValueError(f"max_iter must be positive, got {max_iter}")
        lr = float(self._configuration.get("learning_rate", 0.1))
        if lr <= 0:
            raise ValueError(f"learning_rate must be positive, got {lr}")

    @property
    def learner_id(self) -> str:
        return self._learner_id

    @property
    def configuration(self) -> dict[str, object]:
        return dict(self._configuration)

    @property
    def seed(self) -> int:
        return self._seed

    @property
    def thread_limit(self) -> int:
        return self._thread_limit

    @property
    def fit_called(self) -> bool:
        return self._fit_called

    @property
    def concrete_estimator_class(self) -> str:
        if self._task_type is TaskType.REGRESSION:
            return "sklearn.ensemble.HistGradientBoostingRegressor"
        return "sklearn.ensemble.HistGradientBoostingClassifier"

    @property
    def configuration_digest(self) -> str:
        return canonical_digest(
            {
                "learner_id": self._learner_id,
                "configuration": self._configuration,
                "seed": self._seed,
                "thread_limit": self._thread_limit,
            }
        )

    def availability(self) -> LearnerAvailability:
        available = importlib.util.find_spec("sklearn") is not None
        return LearnerAvailability.AVAILABLE if available else LearnerAvailability.UNAVAILABLE

    def fit(
        self,
        *,
        X: Any = None,
        y: Any = None,
        bundle: Any = None,
    ) -> Any:
        """Execute fit operation. Estimator import and construction happen here."""
        if bundle is not None:
            X = bundle.train_features
            y = bundle.train_targets
        if X is None or y is None:
            raise ValueError("fit requires training features X and targets y (or bundle)")

        self._fit_called = True

        learning_rate = float(self._configuration.get("learning_rate", 0.1))
        max_iter = int(self._configuration.get("max_iter", 50))
        max_leaf_nodes = int(self._configuration.get("max_leaf_nodes", 31))
        min_samples_leaf = int(self._configuration.get("min_samples_leaf", 20))
        early_stopping = bool(self._configuration.get("early_stopping", False))
        verbose = int(self._configuration.get("verbose", 0))

        if self._task_type is TaskType.REGRESSION:
            from sklearn.ensemble import HistGradientBoostingRegressor  # deferred

            loss = str(self._configuration.get("loss", "squared_error"))
            estimator = HistGradientBoostingRegressor(
                loss=loss,
                learning_rate=learning_rate,
                max_iter=max_iter,
                max_leaf_nodes=max_leaf_nodes,
                min_samples_leaf=min_samples_leaf,
                early_stopping=early_stopping,
                verbose=verbose,
                random_state=self._seed,
            )
        else:
            from sklearn.ensemble import HistGradientBoostingClassifier  # deferred

            loss = str(self._configuration.get("loss", "log_loss"))
            estimator = HistGradientBoostingClassifier(
                loss=loss,
                learning_rate=learning_rate,
                max_iter=max_iter,
                max_leaf_nodes=max_leaf_nodes,
                min_samples_leaf=min_samples_leaf,
                early_stopping=early_stopping,
                verbose=verbose,
                random_state=self._seed,
            )
        guarded_backend_fit(estimator, X, y)
        return estimator

    def predict(
        self,
        fitted: Any,
        X: Any,
    ) -> tuple[tuple[tuple[float, ...], ...], tuple[str, ...]]:
        """Predict distributions or scalar values on evaluation features X."""
        if self._task_type is TaskType.REGRESSION:
            preds = fitted.predict(X)
            values = tuple((float(p),) for p in preds)
            return values, ()
        probs = fitted.predict_proba(X)
        classes = tuple(str(c) for c in fitted.classes_)
        values = tuple(tuple(float(p) for p in row) for row in probs)
        return values, classes

    def save(self, fitted: Any, destination: str) -> str:
        """Serialize fitted estimator using joblib."""
        import joblib  # deferred

        joblib.dump(fitted, destination)
        return destination

    def load(self, source: str) -> Any:
        """Deserialize fitted estimator using joblib."""
        import joblib  # deferred

        return joblib.load(source)


DEFAULT_EXTRA_TREES_CONFIG: dict[str, object] = {
    "n_estimators": 50,
    "criterion": "gini",
    "max_depth": None,
    "min_samples_split": 2,
    "min_samples_leaf": 1,
    "max_features": "sqrt",
    "bootstrap": False,
    "verbose": 0,
}


class ExtraTreesLearnerAdapter:
    """Concrete adapter for sklearn.ensemble.ExtraTreesClassifier.

    Import of sklearn estimator and estimator construction are strictly deferred
    to the fit boundary so importing or preparing this adapter constructs no estimator.
    """

    def __init__(
        self,
        *,
        learner_id: str = "extra_trees",
        configuration: Mapping[str, object] | None = None,
        seed: int = 20260917,
        thread_limit: int = 4,
        task_type: TaskType = TaskType.BINARY,
    ) -> None:
        if learner_id != "extra_trees":
            raise ValueError(
                f"ExtraTreesLearnerAdapter only supports learner_id 'extra_trees', got {learner_id!r}"
            )
        if seed < 0:
            raise ValueError("seed must be non-negative")
        if thread_limit <= 0:
            raise ValueError("thread_limit must be positive")
        self._learner_id = learner_id
        self._task_type = task_type
        merged_config = dict(DEFAULT_EXTRA_TREES_CONFIG)
        if task_type is TaskType.REGRESSION and "criterion" not in (configuration or {}):
            merged_config["criterion"] = "squared_error"
        if configuration is not None:
            merged_config.update(dict(configuration))
        self._configuration = merged_config
        self._seed = seed
        self._thread_limit = min(thread_limit, 4)
        self._fit_called = False

        # Configuration validation
        n_estimators = int(self._configuration.get("n_estimators", 50))
        if n_estimators <= 0:
            raise ValueError(f"n_estimators must be positive, got {n_estimators}")
        criterion = str(self._configuration.get("criterion", "squared_error" if task_type is TaskType.REGRESSION else "gini"))
        valid_criteria = (
            ("squared_error", "absolute_error")
            if task_type is TaskType.REGRESSION
            else ("gini", "entropy", "log_loss")
        )
        if criterion not in valid_criteria:
            raise ValueError(f"Invalid criterion: {criterion!r}")
        if "n_jobs" in self._configuration:
            cfg_n_jobs = int(self._configuration["n_jobs"])
            if cfg_n_jobs <= 0 or cfg_n_jobs > 4:
                raise ValueError(f"n_jobs must be between 1 and 4, got {cfg_n_jobs}")

    @property
    def learner_id(self) -> str:
        return self._learner_id

    @property
    def configuration(self) -> dict[str, object]:
        return dict(self._configuration)

    @property
    def seed(self) -> int:
        return self._seed

    @property
    def thread_limit(self) -> int:
        return self._thread_limit

    @property
    def fit_called(self) -> bool:
        return self._fit_called

    @property
    def concrete_estimator_class(self) -> str:
        if self._task_type is TaskType.REGRESSION:
            return "sklearn.ensemble.ExtraTreesRegressor"
        return "sklearn.ensemble.ExtraTreesClassifier"

    @property
    def configuration_digest(self) -> str:
        return canonical_digest(
            {
                "learner_id": self._learner_id,
                "configuration": self._configuration,
                "seed": self._seed,
                "thread_limit": self._thread_limit,
            }
        )

    def availability(self) -> LearnerAvailability:
        available = importlib.util.find_spec("sklearn") is not None
        return LearnerAvailability.AVAILABLE if available else LearnerAvailability.UNAVAILABLE

    def fit(
        self,
        *,
        X: Any = None,
        y: Any = None,
        bundle: Any = None,
    ) -> Any:
        """Execute fit operation. Estimator import and construction happen here."""
        if bundle is not None:
            X = bundle.train_features
            y = bundle.train_targets
        if X is None or y is None:
            raise ValueError("fit requires training features X and targets y (or bundle)")

        self._fit_called = True

        n_estimators = int(self._configuration.get("n_estimators", 50))
        max_depth = self._configuration.get("max_depth")
        if max_depth is not None:
            max_depth = int(max_depth)
        min_samples_split = int(self._configuration.get("min_samples_split", 2))
        min_samples_leaf = int(self._configuration.get("min_samples_leaf", 1))
        max_features = self._configuration.get("max_features", "sqrt")
        bootstrap = bool(self._configuration.get("bootstrap", False))
        verbose = int(self._configuration.get("verbose", 0))

        if self._task_type is TaskType.REGRESSION:
            from sklearn.ensemble import ExtraTreesRegressor  # deferred

            criterion = str(self._configuration.get("criterion", "squared_error"))
            estimator = ExtraTreesRegressor(
                n_estimators=n_estimators,
                criterion=criterion,
                max_depth=max_depth,
                min_samples_split=min_samples_split,
                min_samples_leaf=min_samples_leaf,
                max_features=max_features,
                bootstrap=bootstrap,
                verbose=verbose,
                random_state=self._seed,
                n_jobs=self._thread_limit,
            )
        else:
            from sklearn.ensemble import ExtraTreesClassifier  # deferred

            criterion = str(self._configuration.get("criterion", "gini"))
            estimator = ExtraTreesClassifier(
                n_estimators=n_estimators,
                criterion=criterion,
                max_depth=max_depth,
                min_samples_split=min_samples_split,
                min_samples_leaf=min_samples_leaf,
                max_features=max_features,
                bootstrap=bootstrap,
                verbose=verbose,
                random_state=self._seed,
                n_jobs=self._thread_limit,
            )
        guarded_backend_fit(estimator, X, y)
        return estimator

    def predict(
        self,
        fitted: Any,
        X: Any,
    ) -> tuple[tuple[tuple[float, ...], ...], tuple[str, ...]]:
        """Predict probability distributions or scalar values on evaluation features X."""
        orig_n_jobs = getattr(fitted, "n_jobs", None)
        try:
            if hasattr(fitted, "n_jobs"):
                fitted.n_jobs = 1
            if self._task_type is TaskType.REGRESSION:
                preds = fitted.predict(X)
                values = tuple((float(p),) for p in preds)
                return values, ()
            probs = fitted.predict_proba(X)
            classes = tuple(str(c) for c in fitted.classes_)
            values = tuple(tuple(float(p) for p in row) for row in probs)
            return values, classes
        finally:
            if orig_n_jobs is not None and hasattr(fitted, "n_jobs"):
                fitted.n_jobs = orig_n_jobs

    def save(self, fitted: Any, destination: str) -> str:
        """Serialize fitted estimator using joblib."""
        import joblib  # deferred

        joblib.dump(fitted, destination)
        return destination

    def load(self, source: str) -> Any:
        """Deserialize fitted estimator using joblib."""
        import joblib  # deferred

        return joblib.load(source)


DEFAULT_CATBOOST_CONFIG: dict[str, object] = {
    "iterations": 50,
    "learning_rate": 0.1,
    "depth": 6,
    "loss_function": "Logloss",
    "task_type": "CPU",
    "verbose": 0,
    "allow_writing_files": False,
}


def _catboost_convert_features(X: Any) -> Any:
    """Convert canonical Gate 6 numeric feature matrix into a 2-D CatBoost-supported NumPy array.

    Performs container conversion and deterministic validation only:
    - Exactly 2-D
    - Numeric dtype (float64)
    - Finite values (no NaN, +inf, -inf)
    - Rectangular shape (no ragged rows)
    - Preserves row and column count, ordering, and exact values
    - Leaves source container unchanged
    - Strictly no scaling, imputation, encoding, or feature mutation
    """
    import numpy as np

    if X is None:
        raise ValueError("Feature matrix cannot be None")
    if isinstance(X, (str, bytes)):
        raise ValueError("Feature matrix cannot be string or bytes")

    if not isinstance(X, (np.ndarray, list, tuple)):
        raise TypeError(f"Unsupported feature matrix type: {type(X).__name__}")

    if isinstance(X, np.ndarray):
        if X.ndim != 2:
            raise ValueError(f"Feature matrix must be 2-D, got {X.ndim}-D array with shape {X.shape}")
        if X.shape[0] == 0 or X.shape[1] == 0:
            raise ValueError(f"Feature matrix dimensions must be non-empty, got shape {X.shape}")
        if not np.issubdtype(X.dtype, np.number):
            raise ValueError(f"Feature matrix must have numeric dtype, got {X.dtype}")
        try:
            arr = np.ascontiguousarray(X, dtype=np.float64)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"Failed to convert feature matrix to float64: {exc}") from exc
    else:
        n_rows = len(X)
        if n_rows == 0:
            raise ValueError("Feature matrix cannot be empty (0 rows)")
        first_row = X[0]
        if isinstance(first_row, (str, bytes)) or not isinstance(first_row, (list, tuple, np.ndarray)):
            raise ValueError("Feature matrix must be a 2-D container, got 1-D sequence")
        n_cols = len(first_row)
        if n_cols == 0:
            raise ValueError("Feature matrix columns cannot be empty (0 columns)")
        for i, row in enumerate(X):
            if isinstance(row, (str, bytes)) or not isinstance(row, (list, tuple, np.ndarray)):
                raise ValueError(f"Row {i} is not a valid sequence: {type(row).__name__}")
            if len(row) != n_cols:
                raise ValueError(f"Ragged feature matrix: row 0 has length {n_cols}, row {i} has length {len(row)}")
        try:
            arr = np.ascontiguousarray(X, dtype=np.float64)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"Feature matrix contains non-numeric or incompatible values: {exc}") from exc

    if arr.ndim != 2:
        raise ValueError(f"Feature matrix must be 2-D, got {arr.ndim}-D array with shape {arr.shape}")
    if not np.all(np.isfinite(arr)):
        raise ValueError("Feature matrix contains non-finite values (NaN or infinity)")
    return arr


def _catboost_convert_targets(y: Any, *, expected_rows: int | None = None) -> Any:
    """Convert canonical Gate 6 targets into a 1-D CatBoost-supported NumPy array.

    Performs container conversion and deterministic validation only:
    - Exactly 1-D
    - Matches expected row count
    - Finite values if floating point
    - Preserves order and values without remapping
    - Leaves source container unchanged
    """
    import numpy as np

    if y is None:
        raise ValueError("Target array cannot be None")
    if isinstance(y, (str, bytes)):
        raise ValueError("Target array cannot be string or bytes")
    if not isinstance(y, (np.ndarray, list, tuple)):
        raise TypeError(f"Unsupported target container type: {type(y).__name__}")

    arr = np.asarray(y)
    if arr.ndim != 1:
        raise ValueError(f"Target array must be 1-D, got {arr.ndim}-D array with shape {arr.shape}")
    if arr.shape[0] == 0:
        raise ValueError("Target array cannot be empty")
    if expected_rows is not None and arr.shape[0] != expected_rows:
        raise ValueError(
            f"Target row count mismatch: feature matrix has {expected_rows} rows, target array has {arr.shape[0]} rows"
        )
    if np.issubdtype(arr.dtype, np.floating) and not np.all(np.isfinite(arr)):
        raise ValueError("Target array contains non-finite values (NaN or infinity)")
    return arr


class CatBoostLearnerAdapter:
    """Concrete adapter for catboost.CatBoostClassifier.

    Import of CatBoost estimator and estimator construction are strictly deferred
    to the fit boundary so importing or preparing this adapter constructs no estimator.
    """

    def __init__(
        self,
        *,
        learner_id: str = "catboost",
        configuration: Mapping[str, object] | None = None,
        seed: int = 20260917,
        thread_limit: int = 4,
        task_type: TaskType = TaskType.BINARY,
    ) -> None:
        if learner_id != "catboost":
            raise ValueError(
                f"CatBoostLearnerAdapter only supports learner_id 'catboost', got {learner_id!r}"
            )
        if seed < 0:
            raise ValueError("seed must be non-negative")
        if thread_limit <= 0:
            raise ValueError("thread_limit must be positive")
        self._learner_id = learner_id
        self._task_type = task_type
        merged_config = dict(DEFAULT_CATBOOST_CONFIG)
        if task_type is TaskType.REGRESSION and "loss_function" not in (configuration or {}):
            merged_config["loss_function"] = "RMSE"
        elif task_type is TaskType.MULTICLASS and "loss_function" not in (configuration or {}):
            merged_config["loss_function"] = "MultiClass"
        if configuration is not None:
            merged_config.update(dict(configuration))
        self._configuration = merged_config
        self._seed = seed
        self._thread_limit = min(thread_limit, 4)
        self._fit_called = False

        # Validate task_type and ensure CPU only
        device_task_type = str(self._configuration.get("task_type", "CPU")).upper()
        if device_task_type != "CPU":
            raise ValueError(
                f"GPU execution is forbidden in V6 CatBoost adapter; task_type must be 'CPU', got {device_task_type!r}"
            )

        # Check for forbidden GPU/CUDA references anywhere in configuration
        for k, v in self._configuration.items():
            k_lower = str(k).lower()
            v_lower = str(v).lower()
            if "gpu" in k_lower or "cuda" in k_lower or "gpu" in v_lower or "cuda" in v_lower:
                raise ValueError("GPU configuration is strictly forbidden in V6 CatBoost adapter")

        iterations = int(self._configuration.get("iterations", 50))
        if iterations <= 0:
            raise ValueError(f"iterations must be positive, got {iterations}")

        if "thread_count" in self._configuration:
            cfg_threads = int(self._configuration["thread_count"])
            if cfg_threads <= 0 or cfg_threads > 4:
                raise ValueError(f"thread_count must be between 1 and 4, got {cfg_threads}")

        # Enforce allow_writing_files=False unless controlled train_dir is provided
        if self._configuration.get("allow_writing_files") is True:
            train_dir = self._configuration.get("train_dir")
            if not train_dir:
                raise ValueError("allow_writing_files=True without controlled train_dir is forbidden")

    @property
    def learner_id(self) -> str:
        return self._learner_id

    @property
    def configuration(self) -> dict[str, object]:
        return dict(self._configuration)

    @property
    def seed(self) -> int:
        return self._seed

    @property
    def thread_limit(self) -> int:
        return self._thread_limit

    @property
    def fit_called(self) -> bool:
        return self._fit_called

    @property
    def concrete_estimator_class(self) -> str:
        if self._task_type is TaskType.REGRESSION:
            return "catboost.CatBoostRegressor"
        return "catboost.CatBoostClassifier"

    @property
    def configuration_digest(self) -> str:
        return canonical_digest(
            {
                "learner_id": self._learner_id,
                "configuration": self._configuration,
                "seed": self._seed,
                "thread_limit": self._thread_limit,
            }
        )

    def availability(self) -> LearnerAvailability:
        available = importlib.util.find_spec("catboost") is not None
        return LearnerAvailability.AVAILABLE if available else LearnerAvailability.UNAVAILABLE

    def fit(
        self,
        *,
        X: Any = None,
        y: Any = None,
        bundle: Any = None,
    ) -> Any:
        """Execute fit operation. Estimator import and construction happen here."""
        if bundle is not None:
            X = bundle.train_features
            y = bundle.train_targets
        if X is None or y is None:
            raise ValueError("fit requires training features X and targets y (or bundle)")

        X_arr = _catboost_convert_features(X)
        y_arr = _catboost_convert_targets(y, expected_rows=X_arr.shape[0])

        self._fit_called = True

        iterations = int(self._configuration.get("iterations", 50))
        learning_rate = float(self._configuration.get("learning_rate", 0.1))
        depth = int(self._configuration.get("depth", 6))
        allow_writing_files = bool(self._configuration.get("allow_writing_files", False))
        train_dir = self._configuration.get("train_dir")

        cb_kwargs: dict[str, Any] = {
            "iterations": iterations,
            "learning_rate": learning_rate,
            "depth": depth,
            "task_type": "CPU",
            "verbose": 0,
            "allow_writing_files": allow_writing_files,
            "random_seed": self._seed,
            "thread_count": self._thread_limit,
        }
        if train_dir is not None:
            cb_kwargs["train_dir"] = str(train_dir)

        if self._task_type is TaskType.REGRESSION:
            from catboost import CatBoostRegressor  # deferred

            loss_function = str(self._configuration.get("loss_function", "RMSE"))
            cb_kwargs["loss_function"] = loss_function
            estimator = CatBoostRegressor(**cb_kwargs)
        elif self._task_type is TaskType.MULTICLASS:
            from catboost import CatBoostClassifier  # deferred

            loss_function = str(self._configuration.get("loss_function", "MultiClass"))
            cb_kwargs["loss_function"] = loss_function
            estimator = CatBoostClassifier(**cb_kwargs)
        else:
            from catboost import CatBoostClassifier  # deferred

            loss_function = str(self._configuration.get("loss_function", "Logloss"))
            cb_kwargs["loss_function"] = loss_function
            estimator = CatBoostClassifier(**cb_kwargs)

        guarded_backend_fit(estimator, X_arr, y_arr)
        return estimator

    def predict(
        self,
        fitted: Any,
        X: Any,
    ) -> tuple[tuple[tuple[float, ...], ...], tuple[str, ...]]:
        """Predict probability distributions or scalar values on evaluation features X."""
        X_arr = _catboost_convert_features(X)
        if self._task_type is TaskType.REGRESSION:
            preds = fitted.predict(X_arr)
            values = tuple((float(p),) for p in preds)
            return values, ()
        probs = fitted.predict_proba(X_arr)
        classes = tuple(str(c) for c in fitted.classes_)
        values = tuple(tuple(float(p) for p in row) for row in probs)
        return values, classes

    def save(self, fitted: Any, destination: str) -> str:
        """Serialize fitted estimator using joblib."""
        import joblib  # deferred

        joblib.dump(fitted, destination)
        return destination

    def load(self, source: str) -> Any:
        """Deserialize fitted estimator using joblib."""
        import joblib  # deferred

        return joblib.load(source)


DEFAULT_DECISION_TREE_CONFIG: dict[str, object] = {
    "max_depth": 5,
    "min_samples_split": 2,
    "min_samples_leaf": 1,
    "criterion": "gini",
}


class DecisionTreeLearnerAdapter:
    """Concrete adapter for sklearn DecisionTreeClassifier and DecisionTreeRegressor.

    Estimator import and construction are strictly deferred to fit boundary.
    """

    def __init__(
        self,
        *,
        learner_id: str = "decision_tree",
        configuration: Mapping[str, object] | None = None,
        seed: int = 20260917,
        thread_limit: int = 1,
        task_type: TaskType = TaskType.BINARY,
    ) -> None:
        if learner_id != "decision_tree":
            raise ValueError(f"DecisionTreeLearnerAdapter only supports learner_id 'decision_tree', got {learner_id!r}")
        if seed < 0:
            raise ValueError("seed must be non-negative")
        self._learner_id = learner_id
        self._task_type = task_type
        merged_config = dict(DEFAULT_DECISION_TREE_CONFIG)
        if configuration is not None:
            merged_config.update(dict(configuration))
        self._configuration = merged_config
        self._seed = seed
        self._thread_limit = thread_limit
        self._fit_called = False

    @property
    def learner_id(self) -> str:
        return self._learner_id

    @property
    def configuration(self) -> dict[str, object]:
        return dict(self._configuration)

    @property
    def seed(self) -> int:
        return self._seed

    @property
    def thread_limit(self) -> int:
        return self._thread_limit

    @property
    def fit_called(self) -> bool:
        return self._fit_called

    @property
    def concrete_estimator_class(self) -> str:
        if self._task_type is TaskType.REGRESSION:
            return "sklearn.tree.DecisionTreeRegressor"
        return "sklearn.tree.DecisionTreeClassifier"

    @property
    def configuration_digest(self) -> str:
        return canonical_digest(
            {
                "learner_id": self._learner_id,
                "configuration": self._configuration,
                "seed": self._seed,
                "thread_limit": self._thread_limit,
            }
        )

    def availability(self) -> LearnerAvailability:
        available = importlib.util.find_spec("sklearn") is not None
        return LearnerAvailability.AVAILABLE if available else LearnerAvailability.UNAVAILABLE

    def fit(
        self,
        *,
        X: Any = None,
        y: Any = None,
        bundle: Any = None,
    ) -> Any:
        if bundle is not None:
            X = bundle.train_features
            y = bundle.train_targets
        if X is None or y is None:
            raise ValueError("fit requires training features X and targets y (or bundle)")

        self._fit_called = True
        max_depth = self._configuration.get("max_depth")
        if max_depth is not None:
            max_depth = int(max_depth)
        min_samples_split = int(self._configuration.get("min_samples_split", 2))
        min_samples_leaf = int(self._configuration.get("min_samples_leaf", 1))

        if self._task_type is TaskType.REGRESSION:
            from sklearn.tree import DecisionTreeRegressor
            estimator = DecisionTreeRegressor(
                max_depth=max_depth,
                min_samples_split=min_samples_split,
                min_samples_leaf=min_samples_leaf,
                random_state=self._seed,
            )
            guarded_backend_fit(estimator, X, y)
            return estimator

        from sklearn.tree import DecisionTreeClassifier
        criterion = str(self._configuration.get("criterion", "gini"))
        estimator = DecisionTreeClassifier(
            max_depth=max_depth,
            min_samples_split=min_samples_split,
            min_samples_leaf=min_samples_leaf,
            criterion=criterion,
            random_state=self._seed,
        )
        guarded_backend_fit(estimator, X, y)
        return estimator

    def predict(
        self,
        fitted: Any,
        X: Any,
    ) -> tuple[tuple[tuple[float, ...], ...], tuple[str, ...]]:
        if self._task_type is TaskType.REGRESSION:
            preds = fitted.predict(X)
            values = tuple((float(p),) for p in preds)
            return values, ()
        probs = fitted.predict_proba(X)
        classes = tuple(str(c) for c in fitted.classes_)
        values = tuple(tuple(float(p) for p in row) for row in probs)
        return values, classes

    def save(self, fitted: Any, destination: str) -> str:
        import joblib
        joblib.dump(fitted, destination)
        return destination

    def load(self, source: str) -> Any:
        import joblib
        return joblib.load(source)


LinearBaselineLearnerAdapter = LogisticRegressionLearnerAdapter


def resolve_learner_adapter(learner_id: str) -> type[Any]:
    """Resolve concrete LearnerAdapter class for learner_id from fixed production registry."""
    if learner_id in ("logistic_regression", "ridge_regression", "linear_baseline"):
        return LogisticRegressionLearnerAdapter
    if learner_id == "decision_tree":
        return DecisionTreeLearnerAdapter
    if learner_id == "hist_gradient_boosting":
        return HistGradientBoostingLearnerAdapter
    if learner_id == "extra_trees":
        return ExtraTreesLearnerAdapter
    if learner_id == "catboost":
        return CatBoostLearnerAdapter
    raise KeyError(f"unsupported learner adapter: {learner_id}")


class LearnerAdapterRegistry:
    """Registry interface for resolving learner adapters."""

    @staticmethod
    def resolve(learner_id: str) -> type[Any]:
        return resolve_learner_adapter(learner_id)
