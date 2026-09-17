"""Gate-resident controls for ungoverned entry points and clause 27.

These controls deliberately derive the clause-27 reachability condition from
the runtime AST.  They do not execute or import an attack under ``docs/``.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

import pytest

from backend import main
from backend.runtime.architecture_mode import UngovernedModeRefused
from backend.runtime.hybrid_v3_pipeline import run_hybrid_v3_pipeline


REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "backend"
PAUSE_EXCEPTION = "VixanaPauseEscalationException"
PAUSE_STATE = "S_PAUSED_FOR_REVIEW"


@dataclass(frozen=True)
class _CallSite:
    path: Path
    node: ast.Call
    function: str | None
    ancestors: tuple[ast.AST, ...]

    @property
    def label(self) -> str:
        return f"{self.path.relative_to(REPO).as_posix()}:{self.node.lineno}"


def _runtime_trees() -> list[tuple[Path, ast.Module]]:
    trees: list[tuple[Path, ast.Module]] = []
    for path in BACKEND.rglob("*.py"):
        if any(".venv" in component for component in path.parts):
            continue
        trees.append((path, ast.parse(path.read_text(encoding="utf-8"))))
    assert trees, "runtime AST corpus is empty; reachability was not established"
    return trees


def _call_name(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def _function_name(ancestors: tuple[ast.AST, ...]) -> str | None:
    for ancestor in reversed(ancestors):
        if isinstance(ancestor, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return ancestor.name
    return None


def _transition_calls(trees: list[tuple[Path, ast.Module]]) -> list[_CallSite]:
    calls: list[_CallSite] = []

    def visit(path: Path, node: ast.AST, ancestors: tuple[ast.AST, ...]) -> None:
        if isinstance(node, ast.Call) and _call_name(node) in {"transition", "transition_run_state"}:
            calls.append(_CallSite(path, node, _function_name(ancestors), ancestors))
        for child in ast.iter_child_nodes(node):
            visit(path, child, ancestors + (node,))

    for path, tree in trees:
        visit(path, tree, ())
    assert calls, "transition-call enumeration found no sites; cannot establish production reachability"
    return calls


def _target_expr(site: _CallSite) -> ast.expr | None:
    if _call_name(site.node) == "transition":
        return site.node.args[0] if site.node.args else None
    # transition_run_state(run_id, target, ...)
    return site.node.args[1] if len(site.node.args) >= 2 else None


def _run_state_member(node: ast.expr | None) -> str | None:
    if (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "RunState"
    ):
        return node.attr
    return None


def _is_pause_entry_test(node: ast.expr) -> bool:
    return (
        isinstance(node, ast.Compare)
        and len(node.ops) == 1
        and isinstance(node.ops[0], ast.Eq)
        and isinstance(node.left, ast.Name)
        and node.left.id == "to"
        and len(node.comparators) == 1
        and _run_state_member(node.comparators[0]) == PAUSE_STATE
    )


def _map_targets(main_tree: ast.Module) -> set[str]:
    assignment = next(
        (
            node
            for node in main_tree.body
            if isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "MACHINE_TERMINAL_STAGE_TARGETS"
            and isinstance(node.value, ast.Dict)
        ),
        None,
    )
    assert assignment is not None, "MACHINE_TERMINAL_STAGE_TARGETS is not an AST-enumerable dict"

    targets: set[str] = set()
    for value in assignment.value.values:
        assert isinstance(value, ast.Tuple) and value.elts, (
            "MACHINE_TERMINAL_STAGE_TARGETS contains an unresolvable value"
        )
        member = _run_state_member(value.elts[0])
        assert member is not None, (
            "MACHINE_TERMINAL_STAGE_TARGETS contains a target that is not a RunState constant"
        )
        targets.add(member)
    assert targets, "MACHINE_TERMINAL_STAGE_TARGETS resolved to an empty target set"
    return targets


def _classify_pause_raises(trees: list[tuple[Path, ast.Module]]) -> tuple[list[str], list[str], list[str]]:
    """Return direct pause origins, bare re-raises, and ambiguous raise sites."""
    direct: list[str] = []
    bare: list[str] = []
    ambiguous: list[str] = []
    for path, tree in trees:
        for node in ast.walk(tree):
            if not isinstance(node, ast.Raise):
                continue
            label = f"{path.relative_to(REPO).as_posix()}:{node.lineno}"
            if node.exc is None:
                bare.append(label)
                continue
            if isinstance(node.exc, ast.Call):
                callee = node.exc.func
                callee_name = callee.id if isinstance(callee, ast.Name) else callee.attr if isinstance(callee, ast.Attribute) else None
                if callee_name == PAUSE_EXCEPTION:
                    direct.append(label)
                    continue
                if callee_name is not None:
                    # A named constructor cannot carry this exception unless it names it.
                    continue
            if isinstance(node.exc, ast.Name):
                # ``raise SomeNamedException`` is similarly a named direct raise.
                if node.exc.id == PAUSE_EXCEPTION:
                    direct.append(label)
                else:
                    continue
            # Variables, calls through arbitrary expressions, and compound expressions
            # could carry the pause exception; silently excluding one would hide a route.
            ambiguous.append(label)
    return direct, bare, ambiguous


def _function(tree: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    found = next(
        (
            node
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
        ),
        None,
    )
    assert found is not None, f"{name} is not defined"
    return found


def test_t032_non_v5_entry_points_refuse_ungoverned_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every deprecated entry refuses before consuming its arguments; V5 remains usable."""
    monkeypatch.delenv("VIXANA_ALLOW_UNGOVERNED", raising=False)
    path = Path("/nonexistent/t032-probe.csv")

    entries = {
        "backend.main.run_legacy_linear_pipeline": lambda: main.run_legacy_linear_pipeline(
            "t032-probe", path, "target", 0.9, 1
        ),
        "backend.main.run_brain_v2_executor": lambda: main.run_brain_v2_executor(
            "t032-probe", path, "target", 0.9, 1
        ),
        "backend.main._run_v4_pipeline": lambda: main._run_v4_pipeline(
            "t032-probe", path, "target", 0.9
        ),
        "backend.runtime.hybrid_v3_pipeline.run_hybrid_v3_pipeline": lambda: run_hybrid_v3_pipeline(
            run_id="t032-probe",
            csv_path=path,
            target_col="target",
            goal_metric=0.9,
            max_minutes=1,
            output_dir=Path("/nonexistent/t032-output"),
            state={},
            legacy_runner=None,  # type: ignore[arg-type]
        ),
    }
    for name, invoke in entries.items():
        try:
            invoke()
        except UngovernedModeRefused:
            continue
        except KeyError as error:
            raise AssertionError(
                f"{name} raised KeyError instead of UngovernedModeRefused; "
                "the entry consumed placeholder arguments before refusing"
            ) from error
        pytest.fail(f"{name} returned instead of raising UngovernedModeRefused")

    # Placeholder arguments reach V5's normal setup and currently raise KeyError; the
    # point here is the precise non-refusal type, not successful execution.
    try:
        main._run_v5_pipeline("t032-probe", path, "target", 0.9)
    except UngovernedModeRefused:
        pytest.fail("backend.main._run_v5_pipeline raised UngovernedModeRefused; the gate refused V5 too")
    except Exception:
        pass


def test_t035_clause_27_deferral_gate_is_runtime_derived() -> None:
    """Keep constrained resume intact while production has no pause origin."""
    trees = _runtime_trees()
    direct_origins, _bare_reraises, ambiguous_raises = _classify_pause_raises(trees)
    assert not ambiguous_raises, (
        "unresolvable raise site(s) could carry VixanaPauseEscalationException: "
        f"{', '.join(ambiguous_raises)}"
    )

    main_path = BACKEND / "main.py"
    main_tree = next(tree for path, tree in trees if path == main_path)

    # Part B supersedes Part A once a production trigger exists.  This ordering is
    # intentional: a new origin must fail for the owed resume obligation, not as a
    # misleading claim that the known gap still exists.
    if direct_origins:
        resume = _function(main_tree, "resume_run")
        resume_nodes = list(ast.walk(resume))
        consults_provenance = any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "can_resume_to_search"
            or isinstance(node, ast.Attribute) and node.attr == "pre_suspension_state"
            for node in resume_nodes
        )
        consults_machine_transition = any(
            isinstance(node, ast.Call) and _call_name(node) == "transition"
            for node in resume_nodes
        )
        assert consults_provenance or consults_machine_transition, (
            "PART B: production pause trigger(s) exist at "
            f"{', '.join(direct_origins)}, but resume_run does not consult pause provenance "
            "(can_resume_to_search/pre_suspension_state) or transition through the machine"
        )
        return

    # Part A1: every production transition call is classified, with dynamic targets
    # resolved rather than assumed absent.
    constant_sites: list[tuple[_CallSite, str]] = []
    dynamic_sites: list[_CallSite] = []
    for site in _transition_calls(trees):
        member = _run_state_member(_target_expr(site))
        if member is None:
            dynamic_sites.append(site)
        else:
            constant_sites.append((site, member))

    paused_constants = [site for site, member in constant_sites if member == PAUSE_STATE]
    assert len(paused_constants) == 1, (
        "expected exactly one constant transition target to S_PAUSED_FOR_REVIEW, found "
        f"{len(paused_constants)} at {[site.label for site in paused_constants]}"
    )
    paused_site = paused_constants[0]
    assert paused_site.path == main_path and any(
        isinstance(ancestor, ast.ExceptHandler)
        and isinstance(ancestor.type, ast.Name)
        and ancestor.type.id == PAUSE_EXCEPTION
        for ancestor in paused_site.ancestors
    ), f"the sole paused-state target is not main.py's {PAUSE_EXCEPTION} handler: {paused_site.label}"

    assert len(dynamic_sites) == 2, (
        "dynamic transition-target enumeration changed; each site needs an enumerable resolution: "
        f"{[site.label for site in dynamic_sites]}"
    )
    dynamic_by_function = {(site.path, site.function): site for site in dynamic_sites}
    expected_dynamic = {(main_path, "transition_run_state"), (main_path, "set_stage")}
    assert set(dynamic_by_function) == expected_dynamic, (
        "dynamic transition target(s) are not the two resolvable production sites: "
        f"{[site.label for site in dynamic_sites]}"
    )

    pass_through = dynamic_by_function[(main_path, "transition_run_state")]
    assert isinstance(_target_expr(pass_through), ast.Name) and _target_expr(pass_through).id == "target", (
        f"dynamic target at {pass_through.label} is not transition_run_state's pass-through parameter"
    )
    funnel = _function(main_tree, "transition_run_state")
    assert any(argument.arg == "target" for argument in funnel.args.args), (
        "transition_run_state no longer declares the pass-through target parameter"
    )
    terminal_target = dynamic_by_function[(main_path, "set_stage")]
    assert isinstance(_target_expr(terminal_target), ast.Name) and _target_expr(terminal_target).id == "target", (
        f"dynamic target at {terminal_target.label} is not set_stage's MACHINE_TERMINAL_STAGE_TARGETS target"
    )
    set_stage = _function(main_tree, "set_stage")
    set_stage_nodes = list(ast.walk(set_stage))
    assert any(
        isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "terminal_target" for target in node.targets)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Attribute)
        and node.value.func.attr == "get"
        and isinstance(node.value.func.value, ast.Name)
        and node.value.func.value.id == "MACHINE_TERMINAL_STAGE_TARGETS"
        for node in set_stage_nodes
    ), "set_stage no longer derives terminal_target from MACHINE_TERMINAL_STAGE_TARGETS"
    assert any(
        isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Tuple)
        and len(node.targets[0].elts) >= 1
        and isinstance(node.targets[0].elts[0], ast.Name)
        and node.targets[0].elts[0].id == "target"
        and isinstance(node.value, ast.Name)
        and node.value.id == "terminal_target"
        for node in set_stage_nodes
    ), "set_stage no longer unpacks target from MACHINE_TERMINAL_STAGE_TARGETS"
    assert PAUSE_STATE not in _map_targets(main_tree), (
        "MACHINE_TERMINAL_STAGE_TARGETS can transition into S_PAUSED_FOR_REVIEW"
    )
    assert not direct_origins, f"PART A1 found production pause origin(s): {', '.join(direct_origins)}"

    # Part A2: the otherwise unreachable constrained-resume machinery remains live.
    run_state_path = BACKEND / "brain/v5/run_state.py"
    run_state_tree = next(tree for path, tree in trees if path == run_state_path)
    guard = _function(run_state_tree, "can_resume_to_search")
    assert any(isinstance(node, ast.Return) for node in ast.walk(guard)), (
        "can_resume_to_search has no executable return"
    )
    machine = next(
        node for node in run_state_tree.body if isinstance(node, ast.ClassDef) and node.name == "RunStateMachine"
    )
    transition = next(
        node for node in machine.body if isinstance(node, ast.FunctionDef) and node.name == "transition"
    )
    assert any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "can_resume_to_search"
        for node in ast.walk(transition)
    ), (
        "PART A2: RunStateMachine.transition does not enforce can_resume_to_search"
    )
    assert any(
        isinstance(branch, ast.If)
        and _is_pause_entry_test(branch.test)
        and any(
            isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Attribute) and target.attr == "_pre_suspension_state"
                for target in node.targets
            )
            and isinstance(node.value, ast.Attribute)
            and isinstance(node.value.value, ast.Name)
            and node.value.value.id == "self"
            and node.value.attr == "_state"
            for statement in branch.body
            for node in ast.walk(statement)
        )
        for branch in ast.walk(transition)
    ), "PART A2: transition does not record pre-suspension provenance on entry to S_PAUSED_FOR_REVIEW"
