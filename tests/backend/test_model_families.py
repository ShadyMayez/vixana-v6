"""Phase 6 — typed adapters and their contracts.

MF-5 is the one the plan insists on: two identical runs must produce byte-identical OOF
predictions. Determinism here is not tidiness, it is what makes every later paired
comparison a measurement rather than a coin flip.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.accuracy import model_families as MF


def _fixture_tokens_in(source: str) -> list[str]:
    """Identifier-boundary match, not substring.

    Substring matching flags "Age" inside "Agent" and would flag a column named "ID"
    almost everywhere. The rule is about identifiers, so the match must be too.
    """
    import re

    tokens = ("Drafted", "School", "Position", "Position_Type", "Player_Type",
              "Sprint_40yd", "Vertical_Jump", "Bench_Press_Reps", "Broad_Jump",
              "Agility_3cone", "Shuttle", "yield_grams", "Age", "Year", "Id")
    return [t for t in tokens if re.search(rf"\b{re.escape(t)}\b", source)]


def _data(n: int = 240, seed: int = 6) -> tuple[pd.DataFrame, pd.Series, list[str]]:
    rng = np.random.default_rng(seed)
    signal = rng.normal(size=n)
    frame = pd.DataFrame({
        "num_a": signal,
        "num_b": rng.normal(size=n),
        "cat": rng.choice(list("xyz"), n),
    })
    labels = pd.Series((signal + rng.normal(scale=0.7, size=n) > 0).astype(int))
    return frame, labels, [f"r{i}" for i in range(n)]


def _folds(n: int, k: int = 3) -> list[tuple[list[int], list[int]]]:
    from sklearn.model_selection import StratifiedKFold

    _f, labels, _ids = _data(n)
    cv = StratifiedKFold(n_splits=k, shuffle=True, random_state=0)
    return [(list(tr), list(va)) for tr, va in cv.split(np.zeros(n), labels)]


ALL = sorted(MF.FAMILIES)
GBDT = ["lightgbm", "xgboost", "catboost"]


def test_mf1_every_family_exposes_a_typed_space_with_defaults() -> None:
    for name in ALL:
        family = MF.FAMILIES[name]
        assert family.space, f"{name} has no declared space"
        for spec in family.space:
            assert spec.kind in {"int", "float", "categorical"}


def test_mf2_out_of_range_hyperparameters_are_refused_before_any_fit() -> None:
    family = MF.FAMILIES["lightgbm"]
    with pytest.raises(MF.ModelFamilyError, match="above maximum"):
        family.validate({"learning_rate": 5.0})
    with pytest.raises(MF.ModelFamilyError, match="below minimum"):
        family.validate({"num_leaves": 1})


def test_mf3_unknown_hyperparameters_are_refused() -> None:
    with pytest.raises(MF.ModelFamilyError, match="unknown hyperparameters"):
        MF.FAMILIES["xgboost"].validate({"num_leaves": 31})


def test_mf4_a_bool_is_not_accepted_as_a_number() -> None:
    with pytest.raises(MF.ModelFamilyError, match="must be numeric"):
        MF.FAMILIES["linear"].validate({"C": True})


@pytest.mark.parametrize("name", GBDT)
def test_mf5_two_identical_runs_are_byte_identical(name: str) -> None:
    """Determinism is what makes every later paired comparison a measurement."""
    frame, labels, ids = _data()
    folds = _folds(len(frame))
    first = MF.fit_oof(MF.FAMILIES[name], frame, labels, ids, folds)
    second = MF.fit_oof(MF.FAMILIES[name], frame, labels, ids, folds)
    assert first.digest() == second.digest()
    assert first.probabilities == second.probabilities


@pytest.mark.parametrize("name", ALL)
def test_mf6_every_row_is_scored_exactly_once_out_of_fold(name: str) -> None:
    frame, labels, ids = _data()
    folds = _folds(len(frame))
    oof = MF.fit_oof(MF.FAMILIES[name], frame, labels, ids, folds)
    assert len(oof.row_ids) == len(frame)
    assert len(set(oof.row_ids)) == len(frame)
    assert set(oof.fold_of_row) == {1, 2, 3}


@pytest.mark.parametrize("name", ALL)
def test_mf7_probabilities_are_valid(name: str) -> None:
    frame, labels, ids = _data()
    oof = MF.fit_oof(MF.FAMILIES[name], frame, labels, ids, _folds(len(frame)))
    values = np.asarray(oof.probabilities)
    assert np.all((values >= 0.0) & (values <= 1.0))
    assert not np.isnan(values).any()


def test_mf8_overlapping_folds_are_refused() -> None:
    """FOLD-SAFETY PROOF, as a test rather than a comment."""
    frame, labels, ids = _data()
    bad = [([0, 1, 2, 3], [3, 4, 5])]  # position 3 on both sides
    with pytest.raises(MF.FoldSafetyViolation, match="shares 1 row positions"):
        MF.fit_oof(MF.FAMILIES["linear"], frame, labels, ids, bad)


def test_mf9_the_custody_digest_covers_exactly_the_training_rows_of_each_fold() -> None:
    from hashlib import sha256

    frame, labels, ids = _data()
    folds = _folds(len(frame))
    oof = MF.fit_oof(MF.FAMILIES["linear"], frame, labels, ids, folds)
    for index, (train_idx, _valid) in enumerate(folds, start=1):
        expected = sha256(
            "|".join(sorted(str(ids[i]) for i in train_idx)).encode()
        ).hexdigest()
        assert oof.fit_row_digest_per_fold[index] == expected


def test_mf10_an_unseen_validation_category_does_not_extend_the_encoder() -> None:
    """The training fold's vocabulary defines the encoding; validation cannot add to it."""
    train = pd.DataFrame({"cat": ["a", "b", "a", "b"]})
    valid = pd.DataFrame({"cat": ["a", "zzz"]})
    encoded_train, encoded_valid = MF._ordinal_encode_fold_local(train, valid, ["cat"])
    assert sorted(encoded_train["cat"].unique().tolist()) == [0, 1]
    assert encoded_valid["cat"].tolist() == [0, -1]


def test_mf11_catboost_keeps_the_native_categorical_path() -> None:
    """Pre-encoding would discard the ordered target statistics it is chosen for."""
    assert MF.FAMILIES["catboost"].supports_native_categoricals is True
    frame, labels, ids = _data()
    oof = MF.fit_oof(MF.FAMILIES["catboost"], frame, labels, ids, _folds(len(frame)))
    assert len(oof.row_ids) == len(frame)


def test_mf12_categoricals_are_discovered_from_dtype_not_from_a_name_list() -> None:
    frame = pd.DataFrame({"anything": ["p", "q"], "number": [1.0, 2.0]})
    assert MF._categorical_columns(frame) == ["anything"]


def test_mf13_changing_the_seed_changes_nothing_about_the_contract() -> None:
    frame, labels, ids = _data()
    folds = _folds(len(frame))
    a = MF.fit_oof(MF.FAMILIES["lightgbm"], frame, labels, ids, folds, seed=1)
    b = MF.fit_oof(MF.FAMILIES["lightgbm"], frame, labels, ids, folds, seed=2)
    assert a.row_ids == b.row_ids
    assert a.fit_row_digest_per_fold == b.fit_row_digest_per_fold
    assert a.seed == 1 and b.seed == 2


def test_mf14_no_fixture_column_name_appears_in_the_module() -> None:
    from pathlib import Path

    source = Path(MF.__file__).read_text(encoding="utf-8")
    assert _fixture_tokens_in(source) == []
