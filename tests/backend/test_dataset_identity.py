"""Dataset identity verification.

DI-1 is the check that was missing: OpenML id 540 is `mu284`, not `california_housing`.
Eleven of nineteen benchmark ids named a different dataset than the benchmark claimed, and
nothing checked, so the downloader faithfully fetched the wrong data and eleven scores were
reported under the wrong names.

DI-4 is the one that keeps the fix honest: a network failure means identity is UNKNOWN, and
that must not read as verified.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from backend.benchmark import dataset_identity as DI


def _frame(n: int = 10) -> pd.DataFrame:
    return pd.DataFrame({"a": range(n), "b": [x * 0.5 for x in range(n)],
                         "target": [x % 2 for x in range(n)]})


def test_di1_an_id_naming_a_different_dataset_is_refused(monkeypatch) -> None:
    """THE MISSING CHECK. id 540 returns mu284; the benchmark called it california_housing."""
    monkeypatch.setattr(DI, "fetch_openml_name", lambda i, timeout=30: "mu284")
    with pytest.raises(DI.DatasetIdentityError, match="is 'mu284', not 'california_housing'"):
        DI.assert_id_matches_name("california_housing", 540)


def test_di2_case_and_separators_are_formatting_nothing_else_is(monkeypatch) -> None:
    """`PhishingWebsites` vs `phishing-websites` is the same dataset. A plural is not
    assumed to be, because fuzzy matching is what would wave through the real
    substitution in DI-2b."""
    monkeypatch.setattr(DI, "fetch_openml_name", lambda i, timeout=30: "PhishingWebsites")
    assert DI.assert_id_matches_name("phishing-websites", 4534) == "PhishingWebsites"
    monkeypatch.setattr(DI, "fetch_openml_name", lambda i, timeout=30: "wall-robot-navigation")
    assert DI.assert_id_matches_name("wall_robot_navigation", 1497) == "wall-robot-navigation"


def test_di2b_a_near_miss_name_is_still_refused(monkeypatch) -> None:
    """`wine_quality` is 6,497 rows of red AND white. OpenML id 40498 is
    `wine-quality-white`, 4,898 rows. Any prefix or edit-distance rule passes this; it is
    a substitution and must fail."""
    monkeypatch.setattr(DI, "fetch_openml_name", lambda i, timeout=30: "wine-quality-white")
    with pytest.raises(DI.DatasetIdentityError, match="wine-quality-white"):
        DI.assert_id_matches_name("wine_quality", 40498)


def test_di3_a_matching_name_passes(monkeypatch) -> None:
    monkeypatch.setattr(DI, "fetch_openml_name", lambda i, timeout=30: "bank-marketing")
    assert DI.assert_id_matches_name("bank-marketing", 1461) == "bank-marketing"


def test_di4_unreachable_openml_is_unknown_not_verified(monkeypatch) -> None:
    """A network failure must not read as a pass. 'Cannot check' != 'checked and fine'."""
    def boom(dataset_id, timeout=30):
        raise DI.IdentityUnverifiable("could not reach OpenML")

    monkeypatch.setattr(DI, "fetch_openml_name", boom)
    with pytest.raises(DI.IdentityUnverifiable):
        DI.assert_id_matches_name("anything", 1)


def test_di5_identity_is_derived_from_the_frame_not_from_the_declaration() -> None:
    identity = DI.derive_identity(_frame(10), name="d", openml_id=7, target_column="target")
    assert identity.n_rows == 10 and identity.n_columns == 3
    assert identity.target_cardinality == 2
    assert len(identity.content_digest) == 64


def test_di6_a_missing_target_column_fails_closed() -> None:
    with pytest.raises(DI.DatasetIdentityError, match="is not a column"):
        DI.derive_identity(_frame(), name="d", openml_id=7, target_column="nope")


def test_di7_every_mismatch_is_reported_not_just_the_first() -> None:
    """`segment` was both the wrong row count AND the wrong column count -- two
    independent signals it was a different dataset. Reporting one would hide the other."""
    identity = DI.derive_identity(_frame(10), name="segment", openml_id=1468,
                                  target_column="target")
    with pytest.raises(DI.DatasetIdentityError) as excinfo:
        DI.verify_against_expectation(identity, {"n_rows": 2310, "n_columns": 20,
                                                 "target_cardinality": 7})
    message = str(excinfo.value)
    assert "n_rows" in message and "n_columns" in message and "target_cardinality" in message


def test_di8_a_matching_expectation_passes() -> None:
    identity = DI.derive_identity(_frame(10), name="d", openml_id=7, target_column="target")
    DI.verify_against_expectation(identity, {"n_rows": 10, "n_columns": 3,
                                             "target_cardinality": 2,
                                             "content_digest": identity.content_digest})


def test_di9_the_content_digest_moves_when_the_data_moves() -> None:
    a = DI.content_digest(_frame(10))
    changed = _frame(10)
    changed.loc[0, "a"] = 999
    assert DI.content_digest(changed) != a
    renamed = _frame(10).rename(columns={"a": "z"})
    assert DI.content_digest(renamed) != a, "a column rename must change identity"


def test_di10_the_remote_name_is_checked_before_the_cache_is_used(tmp_path, monkeypatch) -> None:
    """A cache populated from a wrong id looks identical to a correct one once on disk.

    So the id is validated first; otherwise the fix does nothing for the state the
    benchmark was actually in.
    """
    cache = tmp_path / "california_housing.csv"
    _frame(284).to_csv(cache, index=False)  # the wrong data, already cached
    monkeypatch.setattr(DI, "fetch_openml_name", lambda i, timeout=30: "mu284")
    with pytest.raises(DI.DatasetIdentityError, match="mu284"):
        DI.load_verified("california_housing", 540, "target", cache_path=cache)


def test_di11_load_verified_returns_frame_and_identity(tmp_path, monkeypatch) -> None:
    cache = tmp_path / "ok.csv"
    _frame(10).to_csv(cache, index=False)
    monkeypatch.setattr(DI, "fetch_openml_name", lambda i, timeout=30: "ok")
    frame, identity = DI.load_verified("ok", 1, "target", cache_path=cache)
    assert len(frame) == 10 and identity.n_rows == 10


def test_di12_audit_cache_flags_mismatches_offline(tmp_path) -> None:
    (tmp_path / "good.csv").write_text(_frame(10).to_csv(index=False))
    (tmp_path / "bad.csv").write_text(_frame(3).to_csv(index=False))
    report = DI.audit_cache(
        [{"name": "good", "openml_id": 1, "n_rows": 10},
         {"name": "bad", "openml_id": 2, "n_rows": 999},
         {"name": "absent", "openml_id": 3, "n_rows": 5}],
        cache_dir=tmp_path,
    )
    assert report["good"]["status"] == "OK"
    assert report["bad"]["status"] == "MISMATCH"
    assert report["absent"]["status"] == "MISSING"
    assert report["_summary"] == {"total": 3, "mismatched": 1, "missing": 1}


def test_di13_no_fixture_column_name_appears_in_the_module() -> None:
    source = Path(DI.__file__).read_text(encoding="utf-8")
    for bad in ("Drafted", "School", "Sprint_40yd", "yield_grams"):
        assert bad not in source
