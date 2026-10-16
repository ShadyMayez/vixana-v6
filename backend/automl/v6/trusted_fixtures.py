"""Vixana V6 Controller-Bound Trusted Synthetic Fixture Registry.

STEP_ID: VIXANA_V6_D1_CLOSURE_RESOURCE_DIAGNOSTIC1
Architectural Invariant:
    An untrusted caller cannot label arbitrary real observations as synthetic
    and obtain processing authorization. Synthetic execution is ONLY authorized
    for controller-bound trusted internal fixtures whose identities and content
    commitments are immutably registered within the system core.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .canonical import canonical_digest, to_primitive
from .contracts import MetricDirection, TaskType


@dataclass(frozen=True, slots=True)
class TrustedFixtureDescriptor:
    """Immutable, controller-bound trusted internal fixture specification."""

    fixture_id: str
    task_type: TaskType
    target_column: str
    metric_name: str
    metric_direction: MetricDirection
    row_ids: tuple[str, ...]
    dataset_records: dict[str, list[Any]]
    outer_split_manifest: dict[str, list[str]]
    content_commitment: str
    split_digest: str

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


def _build_binary_fixture() -> TrustedFixtureDescriptor:
    n_dev = 30
    n_eval = 10
    total_n = n_dev + n_eval

    dev_row_ids = [f"bin_dev_{i:03d}" for i in range(n_dev)]
    eval_row_ids = [f"bin_eval_{i:03d}" for i in range(n_eval)]
    all_row_ids = tuple(dev_row_ids + eval_row_ids)

    records: dict[str, list[Any]] = {
        "num_1": [float(i * 1.5) for i in range(total_n)],
        "num_2": [float((total_n - i) * 0.8) for i in range(total_n)],
        "cat_1": ["group_a" if i % 2 == 0 else "group_b" for i in range(total_n)],
        "target": [0 if i % 2 == 0 else 1 for i in range(total_n)],
    }

    manifest = {
        "development": dev_row_ids,
        "eval": eval_row_ids,
    }

    content_commitment = canonical_digest({
        "records": records,
        "row_ids": list(all_row_ids),
        "target_column": "target",
    })

    split_digest = canonical_digest({
        "protocol": "vixana.v6.split-custody/1.0",
        "source_hash": content_commitment,
        "partition": "development",
        "row_ids": dev_row_ids,
    })

    return TrustedFixtureDescriptor(
        fixture_id="VIXANA_TRUSTED_FIXTURE_BINARY_V1",
        task_type=TaskType.BINARY,
        target_column="target",
        metric_name="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        row_ids=all_row_ids,
        dataset_records=records,
        outer_split_manifest=manifest,
        content_commitment=content_commitment,
        split_digest=split_digest,
    )


def _build_multiclass_fixture() -> TrustedFixtureDescriptor:
    n_dev = 30
    n_eval = 10
    total_n = n_dev + n_eval

    dev_row_ids = [f"mc_dev_{i:03d}" for i in range(n_dev)]
    eval_row_ids = [f"mc_eval_{i:03d}" for i in range(n_eval)]
    all_row_ids = tuple(dev_row_ids + eval_row_ids)

    records: dict[str, list[Any]] = {
        "f1": [float(i * 2.1) for i in range(total_n)],
        "f2": [float(i * -0.7) for i in range(total_n)],
        "target": [str(i % 3) for i in range(total_n)],
    }

    manifest = {
        "development": dev_row_ids,
        "eval": eval_row_ids,
    }

    content_commitment = canonical_digest({
        "records": records,
        "row_ids": list(all_row_ids),
        "target_column": "target",
    })

    split_digest = canonical_digest({
        "protocol": "vixana.v6.split-custody/1.0",
        "source_hash": content_commitment,
        "partition": "development",
        "row_ids": dev_row_ids,
    })

    return TrustedFixtureDescriptor(
        fixture_id="VIXANA_TRUSTED_FIXTURE_MULTICLASS_V1",
        task_type=TaskType.MULTICLASS,
        target_column="target",
        metric_name="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        row_ids=all_row_ids,
        dataset_records=records,
        outer_split_manifest=manifest,
        content_commitment=content_commitment,
        split_digest=split_digest,
    )


def _build_regression_fixture() -> TrustedFixtureDescriptor:
    n_dev = 30
    n_eval = 10
    total_n = n_dev + n_eval

    dev_row_ids = [f"reg_dev_{i:03d}" for i in range(n_dev)]
    eval_row_ids = [f"reg_eval_{i:03d}" for i in range(n_eval)]
    all_row_ids = tuple(dev_row_ids + eval_row_ids)

    records: dict[str, list[Any]] = {
        "x1": [float(i * 3.14) for i in range(total_n)],
        "x2": [float(i * 0.5 - 10.0) for i in range(total_n)],
        "target": [float(i * 2.5 + 1.414) for i in range(total_n)],
    }

    manifest = {
        "development": dev_row_ids,
        "eval": eval_row_ids,
    }

    content_commitment = canonical_digest({
        "records": records,
        "row_ids": list(all_row_ids),
        "target_column": "target",
    })

    split_digest = canonical_digest({
        "protocol": "vixana.v6.split-custody/1.0",
        "source_hash": content_commitment,
        "partition": "development",
        "row_ids": dev_row_ids,
    })

    return TrustedFixtureDescriptor(
        fixture_id="VIXANA_TRUSTED_FIXTURE_REGRESSION_V1",
        task_type=TaskType.REGRESSION,
        target_column="target",
        metric_name="mae",
        metric_direction=MetricDirection.MINIMIZE,
        row_ids=all_row_ids,
        dataset_records=records,
        outer_split_manifest=manifest,
        content_commitment=content_commitment,
        split_digest=split_digest,
    )


def _build_robustness_fixture() -> TrustedFixtureDescriptor:
    n_dev = 30
    n_eval = 10
    total_n = n_dev + n_eval

    dev_row_ids = [f"rob_dev_{i:03d}" for i in range(n_dev)]
    eval_row_ids = [f"rob_eval_{i:03d}" for i in range(n_eval)]
    all_row_ids = tuple(dev_row_ids + eval_row_ids)

    records: dict[str, list[Any]] = {
        "num_1": [float(i * 1.5) for i in range(total_n)],
        "num_2": [float((total_n - i) * 0.8) for i in range(total_n)],
        "cat_1": ["group_a" if i % 2 == 0 else "group_b" for i in range(total_n)],
        "col_with_none": [None if i % 4 == 0 else float(i) for i in range(total_n)],
        "col_constant": [42.0 for _ in range(total_n)],
        "target": [0 if i % 2 == 0 else 1 for i in range(total_n)],
    }

    manifest = {
        "development": dev_row_ids,
        "eval": eval_row_ids,
    }

    content_commitment = canonical_digest({
        "records": records,
        "row_ids": list(all_row_ids),
        "target_column": "target",
    })

    split_digest = canonical_digest({
        "protocol": "vixana.v6.split-custody/1.0",
        "source_hash": content_commitment,
        "partition": "development",
        "row_ids": dev_row_ids,
    })

    return TrustedFixtureDescriptor(
        fixture_id="VIXANA_TRUSTED_FIXTURE_ROBUSTNESS_V1",
        task_type=TaskType.BINARY,
        target_column="target",
        metric_name="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        row_ids=all_row_ids,
        dataset_records=records,
        outer_split_manifest=manifest,
        content_commitment=content_commitment,
        split_digest=split_digest,
    )


def _build_leakage_fixture() -> TrustedFixtureDescriptor:
    n_dev = 30
    n_eval = 10
    total_n = n_dev + n_eval

    dev_row_ids = [f"leak_dev_{i:03d}" for i in range(n_dev)]
    eval_row_ids = [f"leak_eval_{i:03d}" for i in range(n_eval)]
    all_row_ids = tuple(dev_row_ids + eval_row_ids)

    records: dict[str, list[Any]] = {
        "num_1": [float(i * 1.5) for i in range(total_n)],
        "num_2": [float((total_n - i) * 0.8) for i in range(total_n)],
        "leaked_target_feature": [0 if i % 2 == 0 else 1 for i in range(total_n)],
        "target": [0 if i % 2 == 0 else 1 for i in range(total_n)],
    }

    manifest = {
        "development": dev_row_ids,
        "eval": eval_row_ids,
    }

    content_commitment = canonical_digest({
        "records": records,
        "row_ids": list(all_row_ids),
        "target_column": "target",
    })

    split_digest = canonical_digest({
        "protocol": "vixana.v6.split-custody/1.0",
        "source_hash": content_commitment,
        "partition": "development",
        "row_ids": dev_row_ids,
    })

    return TrustedFixtureDescriptor(
        fixture_id="VIXANA_TRUSTED_FIXTURE_LEAKAGE_V1",
        task_type=TaskType.BINARY,
        target_column="target",
        metric_name="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        row_ids=all_row_ids,
        dataset_records=records,
        outer_split_manifest=manifest,
        content_commitment=content_commitment,
        split_digest=split_digest,
    )


def _build_nonlinear_interaction_fixture() -> TrustedFixtureDescriptor:
    import numpy as np

    rng = np.random.RandomState(42)
    n_dev = 120
    n_eval = 30
    total_n = n_dev + n_eval

    dev_row_ids = [f"nli_dev_{i:03d}" for i in range(n_dev)]
    eval_row_ids = [f"nli_eval_{i:03d}" for i in range(n_eval)]
    all_row_ids = tuple(dev_row_ids + eval_row_ids)

    x1 = [float(round(v, 6)) for v in rng.uniform(-2.0, 2.0, size=total_n)]
    x2 = [float(round(v, 6)) for v in rng.uniform(-2.0, 2.0, size=total_n)]
    noise = rng.normal(0.0, 0.4, size=total_n)

    targets: list[int] = []
    for i in range(total_n):
        interaction = x1[i] * x2[i]
        latent = 2.0 * interaction + 0.1 * x1[i] - 0.1 * x2[i] + float(noise[i])
        targets.append(1 if latent > 0.0 else 0)

    cat_1 = ["group_a" if i % 2 == 0 else "group_b" for i in range(total_n)]

    records: dict[str, list[Any]] = {
        "num_1": x1,
        "num_2": x2,
        "cat_1": cat_1,
        "target": targets,
    }

    manifest = {
        "development": dev_row_ids,
        "eval": eval_row_ids,
    }

    content_commitment = canonical_digest({
        "records": records,
        "row_ids": list(all_row_ids),
        "target_column": "target",
    })

    split_digest = canonical_digest({
        "protocol": "vixana.v6.split-custody/1.0",
        "source_hash": content_commitment,
        "partition": "development",
        "row_ids": dev_row_ids,
    })

    return TrustedFixtureDescriptor(
        fixture_id="VIXANA_TRUSTED_FIXTURE_NONLINEAR_INTERACTION_V1",
        task_type=TaskType.BINARY,
        target_column="target",
        metric_name="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        row_ids=all_row_ids,
        dataset_records=records,
        outer_split_manifest=manifest,
        content_commitment=content_commitment,
        split_digest=split_digest,
    )


def _build_linear_additive_fixture() -> TrustedFixtureDescriptor:
    import numpy as np

    rng = np.random.RandomState(42)
    n_dev = 120
    n_eval = 30
    total_n = n_dev + n_eval

    dev_row_ids = [f"lin_dev_{i:03d}" for i in range(n_dev)]
    eval_row_ids = [f"lin_eval_{i:03d}" for i in range(n_eval)]
    all_row_ids = tuple(dev_row_ids + eval_row_ids)

    x1 = [float(round(v, 6)) for v in rng.uniform(-2.0, 2.0, size=total_n)]
    x2 = [float(round(v, 6)) for v in rng.uniform(-2.0, 2.0, size=total_n)]
    noise = rng.normal(0.0, 0.3, size=total_n)

    targets: list[int] = []
    for i in range(total_n):
        latent = 1.8 * x1[i] + 1.2 * x2[i] + float(noise[i])
        targets.append(1 if latent > 0.0 else 0)

    cat_1 = ["group_a" if i % 2 == 0 else "group_b" for i in range(total_n)]

    records: dict[str, list[Any]] = {
        "num_1": x1,
        "num_2": x2,
        "cat_1": cat_1,
        "target": targets,
    }

    manifest = {
        "development": dev_row_ids,
        "eval": eval_row_ids,
    }

    content_commitment = canonical_digest({
        "records": records,
        "row_ids": list(all_row_ids),
        "target_column": "target",
    })

    split_digest = canonical_digest({
        "protocol": "vixana.v6.split-custody/1.0",
        "source_hash": content_commitment,
        "partition": "development",
        "row_ids": dev_row_ids,
    })

    return TrustedFixtureDescriptor(
        fixture_id="VIXANA_TRUSTED_FIXTURE_LINEAR_ADDITIVE_V1",
        task_type=TaskType.BINARY,
        target_column="target",
        metric_name="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        row_ids=all_row_ids,
        dataset_records=records,
        outer_split_manifest=manifest,
        content_commitment=content_commitment,
        split_digest=split_digest,
    )


def _build_tabular_mixed_fixture() -> TrustedFixtureDescriptor:
    import numpy as np

    rng = np.random.RandomState(42)
    n_dev = 120
    n_eval = 30
    total_n = n_dev + n_eval

    dev_row_ids = [f"mix_dev_{i:03d}" for i in range(n_dev)]
    eval_row_ids = [f"mix_eval_{i:03d}" for i in range(n_eval)]
    all_row_ids = tuple(dev_row_ids + eval_row_ids)

    x1_full = [float(round(v, 6)) for v in rng.uniform(-2.5, 2.5, size=total_n)]
    x2_full = [float(round(v, 6)) for v in rng.uniform(-2.0, 2.0, size=total_n)]
    cat_choices = ["tier_low", "tier_med", "tier_high"]
    cat_full = [cat_choices[i % 3] for i in range(total_n)]
    noise = rng.normal(0.0, 0.25, size=total_n)

    targets: list[int] = []
    latents: list[float] = []
    for i in range(total_n):
        cat_boost = 1.0 if cat_full[i] == "tier_high" else (-1.0 if cat_full[i] == "tier_low" else 0.0)
        z = 1.5 * x1_full[i] + 1.2 * x2_full[i] + cat_boost + float(noise[i])
        latents.append(z)

    med_z = float(np.median(latents))
    targets = [1 if z >= med_z else 0 for z in latents]

    # Inject missingness: ~10% in num_1, ~10% in num_2, ~10% in cat_1
    x1: list[float | None] = [None if i % 10 == 3 else x1_full[i] for i in range(total_n)]
    x2: list[float | None] = [None if i % 10 == 7 else x2_full[i] for i in range(total_n)]
    cat_1: list[str | None] = [None if i % 10 == 5 else cat_full[i] for i in range(total_n)]

    records: dict[str, list[Any]] = {
        "num_1": x1,
        "num_2": x2,
        "cat_1": cat_1,
        "target": targets,
    }

    manifest = {
        "development": dev_row_ids,
        "eval": eval_row_ids,
    }

    content_commitment = canonical_digest({
        "records": records,
        "row_ids": list(all_row_ids),
        "target_column": "target",
    })

    split_digest = canonical_digest({
        "protocol": "vixana.v6.split-custody/1.0",
        "source_hash": content_commitment,
        "partition": "development",
        "row_ids": dev_row_ids,
    })

    return TrustedFixtureDescriptor(
        fixture_id="VIXANA_TRUSTED_FIXTURE_TABULAR_MIXED_V1",
        task_type=TaskType.BINARY,
        target_column="target",
        metric_name="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        row_ids=all_row_ids,
        dataset_records=records,
        outer_split_manifest=manifest,
        content_commitment=content_commitment,
        split_digest=split_digest,
    )


class TrustedFixtureRegistry:
    """Authoritative, sealed immutable registry of controller-bound internal synthetic fixtures."""

    def __init__(self) -> None:
        import types

        fixtures: dict[str, TrustedFixtureDescriptor] = {}
        for builder in (
            _build_binary_fixture,
            _build_multiclass_fixture,
            _build_regression_fixture,
            _build_robustness_fixture,
            _build_leakage_fixture,
            _build_nonlinear_interaction_fixture,
            _build_linear_additive_fixture,
            _build_tabular_mixed_fixture,
        ):
            desc = builder()
            fixtures[desc.fixture_id] = desc
            # Also register canonical aliases for backward-compatible test fixtures
            if "BINARY" in desc.fixture_id:
                fixtures["synthetic_binary_dataset"] = desc
            elif "MULTICLASS" in desc.fixture_id:
                fixtures["synthetic_multiclass_dataset"] = desc
            elif "REGRESSION" in desc.fixture_id:
                fixtures["synthetic_regression_dataset"] = desc
            elif "ROBUSTNESS" in desc.fixture_id:
                fixtures["synthetic_robustness_dataset"] = desc
            elif "LEAKAGE" in desc.fixture_id:
                fixtures["synthetic_leakage_dataset"] = desc

        super().__setattr__("_fixtures", types.MappingProxyType(fixtures))
        super().__setattr__("_sealed", True)

    def __setattr__(self, name: str, value: Any) -> None:
        if getattr(self, "_sealed", False):
            raise RuntimeError(
                f"TrustedFixtureRegistry is immutable; cannot modify attribute {name!r}"
            )
        super().__setattr__(name, value)

    def __delattr__(self, name: str) -> None:
        raise RuntimeError("TrustedFixtureRegistry is immutable; cannot delete attributes")

    def __getitem__(self, fixture_id: str) -> TrustedFixtureDescriptor:
        return self._fixtures[fixture_id]

    def __contains__(self, fixture_id: object) -> bool:
        return fixture_id in self._fixtures

    def register(self, *args: Any, **kwargs: Any) -> None:
        """Explicitly rejected: runtime registration of fixtures is strictly forbidden."""
        raise RuntimeError(
            "Runtime fixture registration is strictly prohibited: trusted fixtures are immutable and sealed"
        )

    def get(self, fixture_id: str) -> TrustedFixtureDescriptor | None:
        """Looks up a trusted fixture by ID or alias."""
        return self._fixtures.get(fixture_id)

    def is_registered(self, fixture_id: str) -> bool:
        """Checks if a fixture ID is registered."""
        return fixture_id in self._fixtures

    def verify_commitment(
        self,
        fixture_id: str,
        records: Mapping[str, Sequence[Any]],
        row_ids: Sequence[str],
        target_column: str,
    ) -> bool:
        """Verifies whether supplied dataset records and row IDs match the pinned fixture commitment."""
        desc = self.get(fixture_id)
        if desc is None:
            return False

        observed_commitment = canonical_digest({
            "records": dict(records),
            "row_ids": list(row_ids),
            "target_column": target_column,
        })
        return observed_commitment == desc.content_commitment

    def registered_fixture_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._fixtures.keys()))


GLOBAL_TRUSTED_FIXTURE_REGISTRY = TrustedFixtureRegistry()
