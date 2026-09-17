"""
Regression tests for the browser-research subsystem repair.

Each test pins a defect that made the subsystem inert or unsafe:

1. Stage 1 executed web-derived strings through ``exec``.
2. The provider never emitted the ``formulas`` key its consumer read, so a
   successful browse produced zero features.
3. Four modules used incompatible operator spellings, so specifications were
   silently dropped in transit.
4. The accept/reject probe hardcoded a classifier, so the gate was dead on
   every regression dataset.
5. The venv interpreter path was symlink-resolved, so the isolated worker ran
   without the venv's dependencies.
"""

from __future__ import annotations

import inspect

import numpy as np
import pandas as pd
import pytest

from backend.brain.v5.cloud_research_agent import CloudResearchAgent
from backend.brain.v5.data_transforms import DataTransformExecutor
from backend.brain.v5.interaction_ops import (
    CANONICAL_OPS,
    apply_interaction_op,
    canonical_interaction_op,
)
from backend.brain.v5.iterative_feature_research import IterativeFeatureResearchOrchestrator
from backend.brain.v5.stage1_data_council import Stage1DataCouncil


# ---------------------------------------------------------------------------
# 1. No code execution on research-derived content
# ---------------------------------------------------------------------------


def test_no_ungated_exec_at_any_snippet_site() -> None:
    """Every snippet execution site must go through the AST gate.

    The earlier version of this test called inspect.getsource() on ONE method
    and asserted "exec(" was absent.  It passed while an identical bare exec
    sat in data_transforms.py, so it certified a property of one function as a
    property of the subsystem.  Scan both modules instead, and allow exec only
    inside the gated helper.
    """
    import backend.brain.v5.data_transforms as dt
    import backend.brain.v5.stage1_data_council as s1

    for module in (dt, s1):
        source = inspect.getsource(module)
        assert "exec(" not in source, f"ungated exec( found in {module.__name__}"


def test_gated_executor_rejects_escape_attempts() -> None:
    from backend.brain.v5.safe_snippet_exec import SnippetRejected, execute_feature_snippet

    df = pd.DataFrame({"a": [1.0, 2.0]})
    attacks = [
        "import os; df['pwned'] = 1",
        "df['pwned'] = __import__('os').getpid()",
        "df['pwned'] = ().__class__.__bases__[0].__subclasses__()[0]",
        "df['pwned'] = eval('1+1')",
        "df['pwned'] = pd.read_csv('/etc/passwd').shape[0]",
    ]
    for attack in attacks:
        with pytest.raises(SnippetRejected):
            execute_feature_snippet(df.copy(), attack)


def test_gated_executor_runs_legitimate_snippets() -> None:
    """The gate must not reject the capability it protects."""
    from backend.brain.v5.safe_snippet_exec import execute_feature_snippet

    df = pd.DataFrame({"Glucose": [148.0, 85.0], "BMI": [33.6, 26.6]})
    out, new_cols = execute_feature_snippet(
        df, "df['Glucose_BMI_Ratio'] = df['Glucose'] / (df['BMI'] + 1e-5)"
    )

    assert new_cols == ["Glucose_BMI_Ratio"]
    assert out["Glucose_BMI_Ratio"].iloc[0] > 0


def test_stage1_ignores_code_snippets_and_applies_only_structured_specs() -> None:
    council = Stage1DataCouncil.__new__(Stage1DataCouncil)
    df = pd.DataFrame({"a": [1.0, 2.0, 4.0], "b": [2.0, 4.0, 4.0], "y": [0, 1, 0]})

    research = {
        # A code-shaped payload must be ignored entirely.
        "formulas": ["import os; df['pwned'] = 1"],
        "feature_code_snippets": ["df['pwned2'] = __import__('os').getpid()"],
        # Only structured specifications are honoured.
        "named_interactions": [{"col_a": "a", "col_b": "b", "op": "ratio"}],
    }

    out, new_cols = council._extract_and_apply_web_formulas(df, research, "y")

    assert "pwned" not in out.columns
    assert "pwned2" not in out.columns
    assert new_cols == ["web_a_ratio_b"]


def test_stage1_web_features_never_touch_the_target() -> None:
    council = Stage1DataCouncil.__new__(Stage1DataCouncil)
    df = pd.DataFrame({"a": [1.0, 2.0], "y": [0.0, 1.0]})
    research = {"named_interactions": [{"col_a": "a", "col_b": "y", "op": "ratio"}]}

    _, new_cols = council._extract_and_apply_web_formulas(df, research, "y")

    assert new_cols == []


# ---------------------------------------------------------------------------
# 2. Provider -> agent contract actually connects
# ---------------------------------------------------------------------------


def test_successful_browse_yields_interactions_from_formula_prose() -> None:
    """A successful browse must be able to produce a feature specification.

    Previously the provider returned only raw page text while the agent read a
    ``formulas`` key nothing populated, so this list was always empty.
    """
    provider_result = {
        "status": "ok",
        "formulas": ["debt_rate = credit_amount / duration"],
    }
    out = CloudResearchAgent._validated_suggestions(
        provider_result, ["credit_amount", "duration", "age"]
    )

    assert out["named_interactions"] == [
        {"col_a": "credit_amount", "col_b": "duration", "op": "ratio"}
    ]


def test_formula_terms_absent_from_the_dataset_are_rejected() -> None:
    """Unrelated arithmetic on a page must not invent columns."""
    provider_result = {"status": "ok", "formulas": ["gdp = exports / imports"]}

    out = CloudResearchAgent._validated_suggestions(provider_result, ["credit_amount", "duration"])

    assert out["named_interactions"] == []


def test_failed_browse_yields_no_suggestions() -> None:
    for status in ("disabled", "provider_error", "timeout", "blocked"):
        out = CloudResearchAgent._validated_suggestions(
            {"status": status, "formulas": ["a = x / y"]}, ["x", "y"]
        )
        assert out["named_interactions"] == [], status


def test_provider_emits_formulas_key_on_success() -> None:
    """The success payload must carry the key its consumer reads."""
    from backend.brain.v5.browser_use_research_provider import BrowserUseResearchProvider

    provider = BrowserUseResearchProvider()
    formulas = provider._extract_formulas(
        "The standard measure is debt_rate = credit_amount / duration for applicants.",
        [{"url": "https://arxiv.org/abs/0000", "excerpt": "burden = amount * rate"}],
    )

    assert any("credit_amount" in f for f in formulas)


# ---------------------------------------------------------------------------
# 3. One operator vocabulary across every module
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("alias", "expected"),
    [
        ("product", "mult"), ("prod", "mult"), ("*", "mult"),
        ("sum", "add"), ("+", "add"),
        ("diff", "sub"), ("-", "sub"),
        ("div", "ratio"), ("/", "ratio"), ("RATIO", "ratio"),
    ],
)
def test_operator_aliases_normalise_to_canonical_names(alias: str, expected: str) -> None:
    assert canonical_interaction_op(alias) == expected
    assert expected in CANONICAL_OPS


def test_unknown_operator_is_rejected_rather_than_defaulted() -> None:
    """A typo must surface, not quietly become a ratio."""
    assert canonical_interaction_op("bogus") is None
    assert canonical_interaction_op(None) is None
    with pytest.raises(ValueError):
        apply_interaction_op(pd.Series([1.0]), pd.Series([2.0]), "bogus")


def test_research_spelling_survives_into_data_transforms() -> None:
    """A 'product' specification from the research path must produce a column.

    data_transforms only understood 'mult'/'prod', so a research-produced
    'product' matched no branch and vanished without warning.
    """
    df = pd.DataFrame({"a": [1.0, 2.0, 3.0], "b": [4.0, 5.0, 6.0], "y": [0, 1, 0]})
    plan = {"named_interactions": [{"col_a": "a", "col_b": "b", "op": "product", "out_col": "a_x_b"}]}

    executor = DataTransformExecutor(df=df.copy(), target_col="y", plan=plan)
    executor.fit(df.copy())
    out = executor.df

    assert "a_x_b" in out.columns
    np.testing.assert_allclose(out["a_x_b"].to_numpy(), [4.0, 10.0, 18.0])


def test_ratio_operator_is_guarded_against_zero_denominator() -> None:
    result = apply_interaction_op(pd.Series([1.0, 2.0]), pd.Series([0.0, 4.0]), "ratio")
    assert not np.isinf(result.to_numpy()).any()


# ---------------------------------------------------------------------------
# 4. The gain gate works on regression, not just classification
# ---------------------------------------------------------------------------


def _regression_frame(n: int = 200) -> tuple[pd.DataFrame, dict[str, int]]:
    rng = np.random.default_rng(0)
    df = pd.DataFrame({"x1": rng.normal(size=n), "x2": rng.normal(size=n)})
    df["y"] = 3 * df["x1"] - 2 * df["x2"] + rng.normal(scale=0.1, size=n)
    df["_row_id"] = [str(i) for i in range(n)]
    return df, {str(i): i % 5 for i in range(n)}


def _orchestrator() -> IterativeFeatureResearchOrchestrator:
    return IterativeFeatureResearchOrchestrator(
        research_agent=None, supervisor=None, ledger=None, run_dir="/tmp/ifro_test"
    )


def test_probe_scores_a_regression_target() -> None:
    """On a learnable regression target the gate must report real signal.

    The probe hardcoded RandomForestClassifier; every fold raised, the error
    was swallowed at debug level, and the gate returned 0.0 for both the
    baseline and the enriched frame — so no researched feature could ever be
    accepted on a regression dataset.
    """
    df, fold_map = _regression_frame()

    score = _orchestrator()._fast_oof_probe(df, "y", fold_map)

    assert score > 0.5


def test_probe_infers_task_type_from_the_target() -> None:
    orch = _orchestrator()
    assert orch.infer_task_type(pd.Series([0.5, 1.25, 3.75, 9.5] * 10)) == "regression"
    assert orch.infer_task_type(pd.Series([0, 1, 0, 1])) == "binary"
    assert orch.infer_task_type(pd.Series([0, 1, 2, 0, 1, 2])) == "multiclass"


def test_probe_still_scores_classification() -> None:
    rng = np.random.default_rng(1)
    n = 200
    df = pd.DataFrame({"x1": rng.normal(size=n), "x2": rng.normal(size=n)})
    df["y"] = (df["x1"] + df["x2"] > 0).astype(int)
    df["_row_id"] = [str(i) for i in range(n)]

    score = _orchestrator()._fast_oof_probe(df, "y", {str(i): i % 5 for i in range(n)})

    assert score > 0.7


# ---------------------------------------------------------------------------
# 5. The isolated worker keeps its virtualenv
# ---------------------------------------------------------------------------


def test_browser_worker_python_is_not_symlink_resolved(tmp_path) -> None:
    """A venv interpreter must be addressed through its own bin/ path.

    Resolving the symlink yields the base interpreter, whose sys.prefix points
    outside the venv, so none of the venv's packages import and the worker dies
    on its first dependency.
    """
    from backend.runtime_paths import _host_path

    real = tmp_path / "base" / "python3"
    real.parent.mkdir(parents=True)
    real.write_text("#!/bin/sh\n")

    venv_bin = tmp_path / "venv" / "bin"
    venv_bin.mkdir(parents=True)
    link = venv_bin / "python"
    link.symlink_to(real)

    assert _host_path(str(link), tmp_path, resolve_symlinks=False) == link
    assert _host_path(str(link), tmp_path) == real.resolve()


def test_configured_worker_python_points_into_the_venv() -> None:
    from backend.runtime_paths import load_operational_paths

    worker = load_operational_paths().browser_worker_python

    assert ".venv312" in str(worker), f"worker python escaped the venv: {worker}"


# ---------------------------------------------------------------------------
# 6. Target encoding never derives statistics from a protected partition
# ---------------------------------------------------------------------------


def _leakage_frame() -> tuple[pd.DataFrame, np.ndarray]:
    """Train rows: A->0, B->1.  Protected rows: all A but labelled 1.

    If protected labels reach the encoding, category A's value is pulled toward
    1; if the partition is respected it stays near the train rate for A (~0).
    """
    np.random.seed(7)
    frame = pd.DataFrame(
        {
            "cat": ["A"] * 30 + ["B"] * 30 + ["A"] * 60,
            "noise": np.random.normal(size=120),
            "y": [0] * 30 + [1] * 30 + [1] * 60,
            "_exclude_from_oof": [False] * 60 + [True] * 60,
        }
    )
    return frame, np.array([False] * 60 + [True] * 60)


def test_protected_rows_do_not_contribute_to_target_encoding() -> None:
    frame, protected = _leakage_frame()

    # fit(), because target encoding is a fit-time operation.
    executor = DataTransformExecutor(frame.copy(), "y", {})
    executor.fit(frame.copy())
    encoded = executor.df["cat_target_enc"].to_numpy()

    # Protected 'A' rows are labelled 1; their encoding must reflect the train
    # rate for 'A' (~0) instead.
    assert encoded[protected].mean() < 0.35


def test_leakage_fixture_discriminates() -> None:
    """The obvious wrong implementation must fail the check above.

    Without the partition flag every row feeds the statistics, which is exactly
    the pre-fix behaviour.
    """
    frame, protected = _leakage_frame()
    unflagged = frame.drop(columns=["_exclude_from_oof"])

    executor = DataTransformExecutor(unflagged.copy(), "y", {})
    executor.fit(unflagged.copy())
    encoded = executor.df["cat_target_enc"].to_numpy()

    assert encoded[protected].mean() >= 0.35


def test_target_encoding_refuses_an_all_protected_frame() -> None:
    """A frame with too few unprotected rows must not silently self-encode."""
    frame, _ = _leakage_frame()
    frame["_exclude_from_oof"] = True

    executor = DataTransformExecutor(frame.copy(), "y", {})
    executor.fit(frame.copy())

    assert "cat_target_enc" not in executor.df.columns


def test_plan_requested_features_survive_the_noise_pruner() -> None:
    """An importance screen must not overrule an explicit plan directive.

    The pruner classifies every newly created column as a synthetic candidate,
    so physics features requested by name were dropped whenever the screen
    ranked them low — and on a noisy target that ranking is itself noise.
    """
    np.random.seed(42)
    n = 50
    frame = pd.DataFrame(
        {
            "_row_id": [f"row_{i}" for i in range(n)],
            "Height": np.random.uniform(65, 80, size=n),
            "Weight": np.random.uniform(180, 300, size=n),
            "Sprint_40yd": np.random.uniform(4.3, 5.2, size=n),
            "School": np.random.choice(["Alabama", "Georgia", "Ohio State"], size=n),
            "Position": np.random.choice(["QB", "RB", "WR"], size=n),
            "Drafted": np.random.choice([0, 1], size=n),
        }
    )

    executor = DataTransformExecutor(frame, "Drafted", {"add_physics_features": True})
    out = executor.engineer_features_global()

    assert "phys_speed_score" in executor._plan_requested_cols
    assert "phys_speed_score" in out.columns


def test_production_stage1_path_still_emits_target_encoding() -> None:
    """Wiring check starting from the REAL caller, not the callee.

    Target encoding moved behind fit() so the stateless global transform can no
    longer apply it to a protected partition.  Stage 1 called the global
    transform directly, so without being switched to fit() it would have lost
    the encoded features silently -- a green unit test on the executor would
    not have caught that.
    """
    from backend.brain.v5.stage1_data_council import Stage1DataCouncil

    np.random.seed(3)
    n = 120
    frame = pd.DataFrame(
        {
            "cat": np.random.choice(["A", "B", "C"], n),
            "num": np.random.normal(size=n),
            "y": np.random.choice([0, 1], n),
            "_row_id": [f"r{i}" for i in range(n)],
        }
    )

    council = Stage1DataCouncil.__new__(Stage1DataCouncil)
    out = council._execute_data_plan(frame.copy(), "y", {})

    assert [c for c in out.columns if c.endswith("_target_enc")]


def test_global_transform_alone_never_encodes() -> None:
    """The stateless transform must stay label-free.

    This is the invariant test_no_pre_split_target_encoding_leakage asserts;
    pinned here too so the split cannot silently regress.
    """
    frame, _ = _leakage_frame()

    out = DataTransformExecutor(frame.copy(), "y", {}).engineer_features_global()

    assert not [c for c in out.columns if c.endswith("_target_enc")]


# ---------------------------------------------------------------------------
# 7. Runtime string-dispatch bypass (found by independent audit)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "attack",
    [
        'df["r"] = df.apply("ev" + "al", expr="a * 100")',
        'df["r"] = df.apply("eval", expr="a * 100")',
        'df["r"] = df.apply("ev" + "al", expr="a*1", level=5)',
        'df["r"] = df.agg("ev" + "al", expr="a*2")',
        'df["r"] = df.pipe("ev" + "al")',
    ],
)
def test_runtime_string_dispatch_is_blocked(attack: str) -> None:
    """A method named by a runtime string must not reach pandas.

    The AST whitelist bans eval/query BY NAME, but pandas' apply/agg/transform/
    pipe resolve a runtime string to another method -- invisible to static
    analysis. `df.apply("ev" + "al", expr=...)` passed validate_code_ast and
    executed DataFrame.eval, returning the evaluated column. Found by an
    independent audit after this loop reported the sandbox as holding.
    """
    from backend.brain.v5.safe_snippet_exec import SnippetRejected, execute_feature_snippet

    df = pd.DataFrame({"a": [1.0, 2.0, 3.0], "b": [4.0, 5.0, 6.0]})

    with pytest.raises(SnippetRejected):
        execute_feature_snippet(df.copy(), attack)


def test_dispatch_guard_does_not_break_ordinary_arithmetic() -> None:
    """Closing the bypass must not cost the capability it protects."""
    from backend.brain.v5.safe_snippet_exec import execute_feature_snippet

    df = pd.DataFrame({"a": [1.0, 2.0], "b": [4.0, 5.0]})
    out, new_cols = execute_feature_snippet(df, 'df["ratio"] = df["a"] / (df["b"] + 1e-5)')

    assert new_cols == ["ratio"]
    assert out["ratio"].iloc[0] == pytest.approx(0.25, abs=1e-4)


# ---------------------------------------------------------------------------
# 8. Defects found by independent audit after this loop reported "done"
# ---------------------------------------------------------------------------


def test_pruner_screener_ignores_protected_rows() -> None:
    """The feature screener consumes labels, so it obeys the partition rule too.

    Target encoding was fixed to exclude _exclude_from_oof rows; the ExtraTrees
    screener in _prune_noisy_synthetic_features was its twin and was missed --
    it fitted on every row, letting a protected partition's labels decide which
    features survive. Subtler than encoding leakage because it shapes the
    feature SET rather than a column's values.
    """
    import inspect

    source = inspect.getsource(DataTransformExecutor._prune_noisy_synthetic_features)

    assert "_exclude_from_oof" in source
    assert "screen_pos" in source


@pytest.mark.parametrize(
    "formula",
    [
        'df.apply("ev" + "al", expr="a*1")',
        'x.apply("ev" + "al", expr="a*1")',
    ],
)
def test_shared_validator_rejects_dispatch_in_formulas(formula: str) -> None:
    """All three execution sites must share one gate.

    iterative_feature_research and feature_experiment eval'd formula strings
    after calling validate_code_ast alone -- the same partial defence that let
    the string-dispatch bypass through in safe_snippet_exec.
    """
    from backend.brain.v5.safe_snippet_exec import validate_snippet

    assert validate_snippet(formula) is not None


def test_shared_validator_accepts_ordinary_formulas() -> None:
    from backend.brain.v5.safe_snippet_exec import validate_snippet

    assert validate_snippet("credit_amount / duration") is None


def test_every_eval_site_routes_through_the_shared_gate() -> None:
    """Name the surfaces: all three sites, not just the one under test."""
    import inspect

    import backend.brain.v5.feature_experiment as fe
    import backend.brain.v5.iterative_feature_research as ifr

    for module in (ifr, fe):
        source = inspect.getsource(module)
        assert "validate_snippet" in source, f"{module.__name__} bypasses the shared gate"
