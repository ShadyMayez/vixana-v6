"""Competitive Accuracy Plan, Phase D — post-hoc ensembling over the full config pool.

Verification-only per docs/aip/CAP_D_POSTHOC_ENSEMBLE_VERIFICATION.md. §0 recon confirmed
_attempt_stacking is called at 3 sites in v5_pipeline.py, each a direct pass-through of
`<stage_result>.get("candidates", [])` with no intervening filter. This file makes that a
regression-protected structural fact, not just a one-time recon note -- a future change
that inserts a top-K cap or an avoid-list filter between the stage result and the call
must break this test, not pass silently.
"""
from __future__ import annotations

import ast
import inspect
from pathlib import Path

from backend.brain.v5 import v5_pipeline
from backend.brain.v5.stage2_model_council import Stage2ModelCouncil
from backend.brain.v5.v5_pipeline import V5Pipeline


def _attempt_stacking_call_sites() -> list[ast.Call]:
    source = inspect.getsource(v5_pipeline)
    tree = ast.parse(source)
    calls = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "_attempt_stacking"
        ):
            calls.append(node)
    return calls


def test_attempt_stacking_first_arg_is_unfiltered_candidates_var() -> None:
    calls = _attempt_stacking_call_sites()
    assert len(calls) == 3, f"expected 3 call sites, found {len(calls)} -- contract's §0 recon is stale"

    for call in calls:
        first_arg = call.args[0]
        assert isinstance(first_arg, ast.Name), (
            f"_attempt_stacking's first argument at line {call.lineno} is not a bare "
            f"variable reference ({ast.dump(first_arg)}) -- cannot verify it is unfiltered"
        )


def test_candidates_variable_assigned_directly_from_stage_result_get() -> None:
    """For each `candidates = X.get("candidates", ...)` assignment feeding a stacking
    call, confirm no other assignment to that same variable name intervenes between the
    `.get(...)` and the `_attempt_stacking(...)` call (i.e. no silent narrowing)."""
    source = inspect.getsource(v5_pipeline)
    tree = ast.parse(source)
    module_body_lines = source.splitlines()

    assign_lines: dict[str, list[int]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            var = node.targets[0].id
            if var in ("candidates", "s2_final"):
                is_get_candidates = (
                    isinstance(node.value, ast.Call)
                    and isinstance(node.value.func, ast.Attribute)
                    and node.value.func.attr == "get"
                    and node.value.args
                    and isinstance(node.value.args[0], ast.Constant)
                    and node.value.args[0].value == "candidates"
                )
                if var == "candidates":
                    assign_lines.setdefault(var, []).append((node.lineno, is_get_candidates))

    candidates_assigns = assign_lines.get("candidates", [])
    assert len(candidates_assigns) == 3, f"expected 3 assignments to `candidates`, found {candidates_assigns}"
    assert all(is_get for _, is_get in candidates_assigns), (
        "a `candidates = ...` assignment was not a direct `.get(\"candidates\", ...)` call "
        f"-- possible upstream filtering introduced: {candidates_assigns}"
    )

    call_lines = sorted(c.lineno for c in _attempt_stacking_call_sites())
    assign_only_lines = sorted(lineno for lineno, _ in candidates_assigns)
    for assign_line, call_line in zip(assign_only_lines, call_lines):
        between = module_body_lines[assign_line:call_line - 1]
        reassignments = [
            ln for ln in between
            if ln.strip().startswith("candidates =") or ln.strip().startswith("candidates=")
        ]
        assert not reassignments, (
            f"candidates reassigned between line {assign_line} and the stacking call at "
            f"{call_line}: {reassignments}"
        )


def test_ensemble_selector_receives_full_screened_candidate_pool(monkeypatch) -> None:
    """Boundary-inject at _attempt_stacking itself: a Stage2-shaped result carrying 3
    valid candidates (oof_predictions + pipeline set) and 1 incomplete one must all reach
    valid_candidates filtering inside _attempt_stacking -- the >= 2 threshold and the
    oof/pipeline completeness check are the only gates, not a silent upstream cap."""
    from backend.brain.v5.ensemble_selector import VixanaEnsembleSelector

    captured: dict[str, list] = {}

    def fake_select_ensemble(self, *, candidates, **kwargs):
        captured["received"] = candidates
        return candidates[:2]

    monkeypatch.setattr(VixanaEnsembleSelector, "select_ensemble", fake_select_ensemble)

    pipeline = V5Pipeline.__new__(V5Pipeline)
    pipeline.fold_mapping = {}
    pipeline.n_folds = 3
    pipeline.benchmark_manifest = {}

    stage2_candidates = [
        {"model": "XGBoost", "val_score": 0.9, "oof_predictions": {"r0": 1}, "pipeline": object(), "metric_name": "accuracy"},
        {"model": "LightGBM", "val_score": 0.85, "oof_predictions": {"r0": 1}, "pipeline": object(), "metric_name": "accuracy"},
        {"model": "CatBoost", "val_score": 0.8, "oof_predictions": {"r0": 1}, "pipeline": object(), "metric_name": "accuracy"},
        {"model": "EBM", "val_score": 0.75, "oof_predictions": None, "pipeline": None, "metric_name": "accuracy"},
    ]
    import pandas as pd
    df_raw = pd.DataFrame({"_row_id": ["r0"], "_exclude_from_oof": [True]})

    pipeline._attempt_stacking(stage2_candidates, df_raw, "target", "binary")

    assert len(captured["received"]) == 3, "the 3 complete Stage2 candidates should all reach the selector"
    assert {c["model"] for c in captured["received"]} == {"XGBoost", "LightGBM", "CatBoost"}
