from __future__ import annotations

import json

import numpy as np
import pandas as pd

from backend.accuracy import p9_pipeline_benchmark_harness as p9


def _frame(rows: int = 40) -> pd.DataFrame:
    labels = np.tile(["no", "yes"], rows // 2)
    return pd.DataFrame({
        "V1": np.tile([0.0, 1.0, 1.0, 0.0], rows // 4),
        "V2": np.tile(["a", "b"], rows // 2),
        "V12": labels,  # a leak that would perfectly classify this fixture
        "Class": labels,
    })


class _FakePipeline:
    def __init__(self, received: list[pd.DataFrame]) -> None:
        self.received = received

    def run(self, *, df_raw: pd.DataFrame, target_col: str) -> dict[str, object]:
        assert target_col == "Class"
        assert "V12" not in df_raw  # Neither arm is permitted to see the registered leak.
        self.received.append(df_raw.copy())
        return {"val_score": 0.5, "terminal_declined": True}


def _factory(received: list[pd.DataFrame]):
    def create(_brain, _run_dir):
        return _FakePipeline(received)
    return create


def test_baseline_is_deterministic_for_same_seed() -> None:
    features, labels = p9.prepare_features(_frame())
    folds = p9.make_folds(labels, k=2, seed=99)
    assert p9.run_baseline_arm(features, labels, folds, seed=99) == p9.run_baseline_arm(features, labels, folds, seed=99)


def test_v12_exclusion_prevents_the_leak_from_yielding_near_perfect_baseline_accuracy() -> None:
    features, labels = p9.prepare_features(_frame())
    scores = p9.run_baseline_arm(features, labels, p9.make_folds(labels, k=2, seed=7), seed=7)
    assert "V12" not in features
    assert float(np.mean(scores)) < 0.9


def test_agent_and_baseline_use_the_same_precomputed_fold_indices(tmp_path) -> None:
    frame = _frame()
    received: list[pd.DataFrame] = []
    artifact = p9.run_measurement(
        output=tmp_path / "p9.json", k=2, seed=17, frame=frame, brain=object(),
        custody_preflight=lambda: {"checked": True}, pipeline_factory=_factory(received),
    )

    persisted = json.loads((tmp_path / "p9.json").read_text(encoding="utf-8"))
    assert persisted == artifact
    assert artifact["safety_assertions"]["fold_indices_identical_for_baseline_and_agent"] is True
    assert len(received) == len(artifact["folds"])
    for received_train, fold in zip(received, artifact["folds"]):
        assert received_train.index.tolist() == fold["train_indices"]
    assert all(item["path"] == "pipeline_internal_val_score_fallback" for item in artifact["agent_first"]["fold_scoring_paths"])


def test_duplicate_hygiene_drops_only_post_exclusion_content_collisions() -> None:
    collision_frame = pd.DataFrame({
        "feature": [1, 1, 2], "V12": [10, 20, 30], "Class": ["no", "no", "yes"],
    })
    post_exclusion = collision_frame.drop(columns=["V12"])
    deduplicated, dropped, fraction = p9.drop_exact_duplicates(post_exclusion)
    assert len(deduplicated) == 2
    assert dropped == 1
    assert fraction == 1 / 3

    unchanged, unchanged_dropped, unchanged_fraction = p9.drop_exact_duplicates(
        pd.DataFrame({"feature": [1, 2], "Class": ["no", "yes"]})
    )
    assert len(unchanged) == 2
    assert unchanged_dropped == 0
    assert unchanged_fraction == 0.0


def test_bank_marketing_collision_shape_is_removed_and_recorded(tmp_path) -> None:
    # Small-scale analogue of the 16 V12-only distinctions documented for bank marketing.
    collisions = 3
    rows = [
        {"V1": index, "V2": f"value-{index}", "V12": index, "Class": "yes" if index % 2 else "no"}
        for index in range(8)
    ]
    rows.extend({**rows[index], "V12": 100 + index} for index in range(collisions))
    frame = pd.DataFrame(rows)
    received: list[pd.DataFrame] = []
    artifact = p9.run_measurement(
        output=tmp_path / "collision.json", k=2, seed=3, frame=frame, brain=object(),
        custody_preflight=lambda: {"checked": True}, pipeline_factory=_factory(received),
    )
    post_exclusion = frame.drop(columns=["V12"]).drop_duplicates(keep="first")
    assert post_exclusion.duplicated().sum() == 0
    assert artifact["design"]["duplicate_rows_dropped"] == collisions
    assert artifact["design"]["duplicate_row_fraction"] == collisions / len(frame)


def test_bank_dataset_spec_preserves_default_fold_and_artifact_shape(tmp_path) -> None:
    frame = _frame()
    default_artifact = p9.run_measurement(
        output=tmp_path / "default.json", k=2, seed=17, frame=frame, brain=object(),
        custody_preflight=lambda: {"checked": True}, pipeline_factory=_factory([]),
    )
    spec_artifact = p9.run_measurement(
        output=tmp_path / "spec.json", dataset_spec=p9.DEFAULT_DATASET_SPEC, k=2, seed=17,
        frame=frame, brain=object(), custody_preflight=lambda: {"checked": True}, pipeline_factory=_factory([]),
    )
    assert spec_artifact["folds"] == default_artifact["folds"]
    assert spec_artifact["design"] == default_artifact["design"]
    assert set(spec_artifact) == set(default_artifact)


def test_target_is_numeric_encoded_before_reaching_the_agent(tmp_path) -> None:
    # fetch_openml(as_frame=True) returns string-labelled targets as an unordered
    # Categorical -- V5Pipeline's problem-framing audit does `(y > 1).any()`, which
    # raises TypeError on that dtype. The harness must hand the agent an already
    # numeric target, matching what every production caller implicitly assumes.
    rows = 40
    labels = pd.Categorical(np.tile(["no", "yes"], rows // 2), ordered=False)
    frame = pd.DataFrame({
        "V1": np.tile([0.0, 1.0, 1.0, 0.0], rows // 4),
        "V2": np.tile(["a", "b"], rows // 2),
        "V12": labels,
        "Class": labels,
    })
    received: list[pd.DataFrame] = []
    artifact = p9.run_measurement(
        output=tmp_path / "encoded.json", k=2, seed=17, frame=frame, brain=object(),
        custody_preflight=lambda: {"checked": True}, pipeline_factory=_factory(received),
    )
    assert received, "the fake pipeline should have been invoked at least once"
    for df_raw in received:
        assert pd.api.types.is_numeric_dtype(df_raw["Class"])
    assert artifact["design"]["target_label_mapping"] == {"no": 0, "yes": 1}


class _NonPassOnFold:
    """Raises ConfirmationFailedError on the given fold, like a real V5Pipeline
    whose confirmation is not PASS -- it never returns a summary for that fold."""

    def __init__(self, received: list[pd.DataFrame], fail_on_fold: set[int]) -> None:
        self.received = received
        self.fail_on_fold = fail_on_fold
        self._fold_counter = 0

    def run(self, *, df_raw: pd.DataFrame, target_col: str) -> dict[str, object]:
        from backend.brain.v5.confirmation_outcomes import ConfirmationFailedError

        fold = self._fold_counter
        self._fold_counter += 1
        if fold in self.fail_on_fold:
            raise ConfirmationFailedError("INCONCLUSIVE", "CONFIRMATION_UNCOMPUTABLE")
        self.received.append(df_raw.copy())
        return {"val_score": 0.5, "terminal_declined": True}


def test_non_pass_confirmation_is_recorded_not_raised(tmp_path) -> None:
    frame = _frame()
    received: list[pd.DataFrame] = []
    fake = _NonPassOnFold(received, fail_on_fold={1})

    def factory(_brain, _run_dir):
        return fake

    artifact = p9.run_measurement(
        output=tmp_path / "nonpass.json", k=2, seed=17, frame=frame, brain=object(),
        custody_preflight=lambda: {"checked": True}, pipeline_factory=factory,
    )
    assert artifact["status"] == "COMPLETED"
    assert len(artifact["agent_first"]["non_pass_folds"]) == 1
    assert artifact["agent_first"]["non_pass_folds"][0] == {
        "fold": 1, "confirmation_outcome": "INCONCLUSIVE", "reason_code": "CONFIRMATION_UNCOMPUTABLE",
    }
    assert artifact["agent_first"]["non_pass_fold_fraction"] == 0.5
    assert artifact["agent_first"]["fold_indices_scored"] == [0]
    assert artifact["paired_comparison"]["computed_over_fold_indices"] == [0]
    assert len(artifact["paired_comparison"]["fold_agent_minus_baseline"]) == 1


def test_default_pipeline_factory_threads_criterion_and_seed(tmp_path, monkeypatch) -> None:
    captured: dict[str, object] = {}

    class _FakeV5Pipeline:
        def __init__(self, *, brain, run_dir, config):
            captured["brain"] = brain
            captured["run_dir"] = run_dir
            captured["config"] = config

    import backend.brain.v5.v5_pipeline as v5_pipeline_module
    monkeypatch.setattr(v5_pipeline_module, "V5Pipeline", _FakeV5Pipeline)

    criterion = {"criterion_id": "crit_x", "threshold_value": 0.6}
    p9._default_pipeline_factory(object(), tmp_path, confirmation_criterion=criterion, seed=99)
    assert captured["config"]["confirmation_criterion"] == criterion
    assert captured["config"]["seed"] == 99
    assert captured["config"]["decline_terminal_audit"] is True


def test_cohort_batch_threads_per_dataset_criteria(tmp_path, monkeypatch) -> None:
    specs = (p9.DatasetSpec("has-criterion", 1, "target"), p9.DatasetSpec("no-criterion", 2, "target"))
    received: dict[str, object] = {}

    def fake_run_measurement(*, output, dataset_spec, confirmation_criterion=None, **_kwargs):
        received[dataset_spec.name] = confirmation_criterion
        artifact = {"status": "COMPLETED", "paired_comparison": {"mean_agent_minus_baseline": 0.1, "floor": {"value": 0.2}}}
        p9._atomic_json_write(output, artifact)
        return artifact

    monkeypatch.setattr(p9, "run_measurement", fake_run_measurement)
    criterion = {"criterion_id": "crit_x", "threshold_value": 0.7}
    p9.run_cohort_batch(specs, tmp_path, criteria={"has-criterion": criterion})
    assert received["has-criterion"] == criterion
    assert received["no-criterion"] is None


def test_cohort_batch_records_an_error_and_continues(tmp_path, monkeypatch) -> None:
    specs = (
        p9.DatasetSpec("first", 1, "target"),
        p9.DatasetSpec("broken", 2, "target"),
        p9.DatasetSpec("last", 3, "target"),
    )

    def fake_run_measurement(*, output, dataset_spec, **_kwargs):
        if dataset_spec.name == "broken":
            raise RuntimeError("intentional test failure")
        artifact = {
            "status": "COMPLETED",
            "paired_comparison": {"mean_agent_minus_baseline": 0.1, "floor": {"value": 0.2}},
        }
        p9._atomic_json_write(output, artifact)
        return artifact

    monkeypatch.setattr(p9, "run_measurement", fake_run_measurement)
    summary = p9.run_cohort_batch(specs, tmp_path)
    assert [item["status"] for item in summary["datasets"]] == ["COMPLETED", "ERROR", "COMPLETED"]
    assert (tmp_path / "first.json").exists()
    assert (tmp_path / "broken.json").exists()
    assert (tmp_path / "last.json").exists()
    assert "intentional test failure" in json.loads((tmp_path / "broken.json").read_text())["error"]
    assert json.loads((tmp_path / "summary.json").read_text()) == summary
