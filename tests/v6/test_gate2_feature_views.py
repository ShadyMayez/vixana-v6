from __future__ import annotations

import pytest

from backend.automl.v6.feature_views import (
    FeatureViewError,
    FeatureViewKind,
    FeatureViewTransformer,
    FittedFeatureView,
)
from tests.v6.gate2_fixtures import ROWS, fitted_view


@pytest.mark.parametrize("kind", list(FeatureViewKind))
def test_fitted_feature_views_are_serializable_and_replay_deterministically(
    kind: FeatureViewKind,
) -> None:
    fitted = fitted_view(kind)
    restored = FittedFeatureView.from_dict(fitted.to_dict())

    first = FeatureViewTransformer(fitted).transform(
        row_ids=("r1", "r2", "r3"), rows=ROWS
    )
    second = FeatureViewTransformer(restored).transform(
        row_ids=("r1", "r2", "r3"), rows=ROWS
    )

    assert restored.digest == fitted.digest
    assert second == first
    assert first.fitted_state_digest == fitted.digest
    assert first.sparse is (kind is FeatureViewKind.SPARSE_LINEAR)


def test_feature_view_has_no_fit_or_refit_surface() -> None:
    transformer = FeatureViewTransformer(fitted_view(FeatureViewKind.SPARSE_LINEAR))

    assert not hasattr(transformer, "fit")
    assert not hasattr(transformer, "fit_transform")


def test_missing_required_column_fails_instead_of_becoming_generic_zero_fill() -> None:
    transformer = FeatureViewTransformer(fitted_view(FeatureViewKind.NATIVE_CATEGORICAL))
    bad_rows = (dict(ROWS[0]), dict(ROWS[1]), {"age": 40.0, "city": "cairo"})

    with pytest.raises(FeatureViewError, match="lacks required columns"):
        transformer.transform(row_ids=("r1", "r2", "r3"), rows=bad_rows)


def test_views_are_model_specific_not_a_single_generic_matrix() -> None:
    native = FeatureViewTransformer(fitted_view(FeatureViewKind.NATIVE_CATEGORICAL)).transform(
        row_ids=("r1", "r2", "r3"), rows=ROWS
    )
    enhanced = FeatureViewTransformer(fitted_view(FeatureViewKind.ENHANCED_BOOSTING)).transform(
        row_ids=("r1", "r2", "r3"), rows=ROWS
    )
    linear = FeatureViewTransformer(fitted_view(FeatureViewKind.SPARSE_LINEAR)).transform(
        row_ids=("r1", "r2", "r3"), rows=ROWS
    )

    assert isinstance(native.values[0][2], str)
    assert isinstance(enhanced.values[0][2], float)
    assert len(linear.feature_names) > len(enhanced.feature_names)
