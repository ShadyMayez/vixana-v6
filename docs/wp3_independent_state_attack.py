#!/usr/bin/env python3
"""Independent attack on the WP3 runtime state core.

WRITTEN BEFORE THE WIRING EXISTS and committed before any Codex dispatch, so the
implementation cannot be shaped by knowing what is checked.

THE FINDING THIS ATTACKS. `backend/brain/v5/run_state.py` implements the spec
topology CORRECTLY — S_TERMINAL_EVAL is reachable only from S_TERMINAL_ELIGIBLE,
itself reachable only from S_CONFIRMATION on PASS, with IllegalStateTransition
otherwise. It has ZERO production importers. Production runs on
`backend/orchestration/run_state.py::LiveRunState.stage`, a free-form str with no
transition enforcement. **Clause 26's guarantee is implemented in code nothing
calls.** This is a new failure shape: not a weak machine and not an absence, but a
correct machine and an unenforced one coexisting, with production on the latter.

WHY SOME CHECKS REPORT NOT_IMPLEMENTED TODAY: the negative "production cannot
reach terminal evaluation without confirmation" has no production-side referent —
production has no S_TERMINAL_EVAL to reach and no confirmation state to pass
through. Reporting NOT_IMPLEMENTED makes that gap executable rather than
narrative. NOT_IMPLEMENTED is not a pass.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/wp3_independent_state_attack.py
"""
from __future__ import annotations

import pathlib
import ast
import re
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(l): ok.append(l)
def F(l, d): bad.append(f"{l}: {d}")
def NI(l, d): ni.append(f"{l}: {d}")


# ── CONTROL — the formal machine must ADMIT the legal happy path ─────────────
# A machine that refuses every transition would pass every negative below.
RunState = RunStateMachine = IllegalStateTransition = None
try:
    from backend.brain.v5.run_state import (  # type: ignore
        RunState as _RS, RunStateMachine as _SM, IllegalStateTransition as _IE,
    )
    RunState, RunStateMachine, IllegalStateTransition = _RS, _SM, _IE
except Exception as exc:  # noqa: BLE001
    NI("CONTROL", f"formal state machine not importable: {exc}")

if RunState is not None:
    import tempfile
    try:
        sm = RunStateMachine(run_dir=tempfile.mkdtemp())
        # The legal happy path now legitimately INCLUDES recording the outcome.
        # Before T-G existed, CONTROL walked S_CONFIRMATION -> S_TERMINAL_ELIGIBLE
        # with no outcome recorded -- which T-G requires to be REFUSED. The two
        # checks were flatly contradictory and no machine could satisfy both
        # without reintroducing silence-as-PASS. Recording the PASS is not a
        # workaround: it is what a legitimate run actually does.
        happy = [RunState.S_SEARCH, RunState.S_STABILITY_CHECK, RunState.S_FINALIST_SELECT,
                 RunState.S_FINALIST_FROZEN, RunState.S_CONFIRMATION]
        tail = [RunState.S_TERMINAL_ELIGIBLE, RunState.S_TERMINAL_EVAL,
                RunState.S_REPORT_FROZEN, RunState.S_END]
        for s in happy:
            sm.transition(s)
        for _rec in ("record_confirmation", "set_confirmation_outcome", "confirm"):
            if callable(getattr(sm, _rec, None)):
                getattr(sm, _rec)("PASS")
                break
        for s in tail:
            sm.transition(s)
        P("CONTROL — the formal machine admits the full legal path to S_END (PASS recorded)")
    except Exception as exc:  # noqa: BLE001
        F("CONTROL", f"the LEGAL path was refused ({type(exc).__name__}: {exc}); every negative "
                     f"below would then pass for the wrong reason")

# ── T-A: the formal machine forbids terminal without confirmation ───────────
if RunState is None:
    NI("T-A formal machine forbids terminal-without-confirmation", "machine not importable")
else:
    import tempfile
    try:
        sm = RunStateMachine(run_dir=tempfile.mkdtemp())
        sm.transition(RunState.S_SEARCH)
        sm.transition(RunState.S_STABILITY_CHECK)
        sm.transition(RunState.S_FINALIST_SELECT)
        sm.transition(RunState.S_FINALIST_FROZEN)
        reached = True
        try:
            sm.transition(RunState.S_TERMINAL_EVAL)     # skip confirmation
            F("T-A formal machine forbids terminal-without-confirmation",
              "S_FINALIST_FROZEN -> S_TERMINAL_EVAL was ACCEPTED, skipping confirmation")
        except (TypeError, AttributeError) as exc:
            NI("T-A NOT EXERCISED",
               f"the CALL was rejected, not the transition ({exc}); the control never ran")
        except IllegalStateTransition:
            # Rule 0y, tightened at package close: catching bare Exception here
            # would record ANY error as a refusal, so an unrelated KeyError in the
            # machine would read as the control working. Only the machine's own
            # typed refusal counts as evidence that the machine refused.
            P("T-A formal machine refuses S_FINALIST_FROZEN -> S_TERMINAL_EVAL "
              "(IllegalStateTransition)")
        except Exception as _unexpected:
            NI("T-A NOT EXERCISED",
               f"the transition raised {type(_unexpected).__name__}, which is NOT the machine's "
               f"typed refusal (IllegalStateTransition). A refusal for the wrong reason is not "
               f"evidence the prohibition holds: {_unexpected}")
        if not reached:
            NI("T-A NOT EXERCISED", "never reached the illegal transition")
    except Exception as exc:  # noqa: BLE001
        NI("T-A NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── T-B: THE WIRING. Production must import the formal machine ─────────────
importers: list[str] = []
for py in (REPO / "backend").rglob("*.py"):
    rel = py.relative_to(REPO / "backend")
    if ".venv312" in str(rel) or rel == pathlib.Path("brain/v5/run_state.py"):
        continue
    try:
        txt = py.read_text(encoding="utf-8", errors="ignore")
    except Exception:  # noqa: BLE001
        continue
    if "RunStateMachine" in txt or "v5.run_state" in txt:
        importers.append(str(rel))
if not importers:
    NI("T-B production imports the formal machine",
       "ZERO production importers of RunStateMachine — the correct state machine is dead code "
       "and production runs on LiveRunState.stage, a free-form str with no enforcement")
else:
    P(f"T-B production imports the formal machine ({importers})")

# ── T-C: no unvalidated free-form stage writes remain ─────────────────────
# SCOPE, STATED (rule 0af): this is a STRUCTURAL scan, and it is bounded to the
# question "does any module assign a stage from a bare string?" It is NOT
# evidence that the capability is closed -- T-I probes that behaviourally.
#
# The original version scanned ONLY backend/main.py and ONLY the keyword form
# stage="...". It went GREEN during step 4 and was FALSE: set_stage(run_id,
# "completed") is positional, and backend/brain/controller.py -- holding six of
# the eight terminal call sites -- was never scanned at all. It passed because
# the syntax it matched moved, not because the capability went away.
# The proposition is "no stage write BYPASSES validation" -- not "no string
# literal appears". My first rewrite conflated the two and swung from a false
# PASS to a false FAIL: the 29 positional set_stage(..., "hpo") calls are the
# LEGITIMATE legacy vocabulary and they DO pass through validate_run_stage at
# main.py:867. Counting them as violations would be the mirror error.
_SCANNED = ["backend/main.py", "backend/brain/controller.py"]
_unvalidated = []
_legacy_literals = set()
for _rel in _SCANNED:
    _f = REPO / _rel
    if not _f.exists():
        continue
    _src = _f.read_text(encoding="utf-8", errors="ignore")
    # validated-but-free-form: goes through the funnel, which validates
    for _lit in re.findall(r'set_stage\(\s*[^,]+,\s*"([^"]+)"', _src):
        _legacy_literals.add(_lit)
    # genuinely unvalidated: raw subscript assignment of a bare literal
    _tree_c = ast.parse(_src)
    for _n in ast.walk(_tree_c):
        if isinstance(_n, ast.Assign) and isinstance(_n.value, ast.Constant):
            for _t in _n.targets:
                if (isinstance(_t, ast.Subscript) and isinstance(_t.slice, ast.Constant)
                        and _t.slice.value == "stage"):
                    _unvalidated.append(f"{_rel.split('/')[-1]}:{_n.lineno}={_n.value.value!r}")
if _unvalidated:
    NI("T-C unvalidated stage writes remain (the ruled deferrals)",
       f"{len(_unvalidated)} raw subscript write(s) bypassing validate_run_stage: "
       f"{sorted(_unvalidated)}. T-F names the same site(s) by an INDEPENDENT route "
       f"(validation coverage vs funnel coverage); two checks converging from different "
       f"propositions is corroboration, not a new finding.")
else:
    P(f"T-C every stage write is validated across {_SCANNED} "
      f"({len(_legacy_literals)} free-form legacy literals, all through the validating funnel; "
      f"structural scan — T-I probes the capability)")

# ── T-D: THE GUARANTEE, expressed against PRODUCTION — BEHAVIOURAL ────────
# THE LOAD-BEARING CHECK OF THIS ENTIRE PACKAGE, and it was the weakest.
#
# It previously matched source strings:  "S_TERMINAL_EVAL" in main_src and
# "S_CONFIRMATION" in main_src, and on success printed "production NAMES both
# confirmation and terminal states". Naming is not reaching. The check licensed
# a claim ("cannot reach terminal without confirmation") strictly stronger than
# the proposition it encoded (rule 0r), and would have gone green on an import
# statement. It is the guarantee; it must be exercised, not read.
#
# The production referent is v5_pipeline.py:1437 _terminal_audit_and_export --
# "the sole holdout access path". So: call it directly with a non-PASS outcome
# and require refusal. CONTROL first (rule 0b): the same call with PASS must NOT
# be refused FOR THAT REASON, or a method that raises unconditionally would pass.
try:
    from backend.brain.v5.v5_pipeline import V5Pipeline as _V5

    _PROHIBITION = "Terminal audit prohibition"

    def _attempt(outcome):
        """Return the exception raised by the sole holdout access path, or None."""
        _p = _V5.__new__(_V5)                     # bypass __init__ deliberately:
        if outcome is not _SENTINEL:              # an attacker would not run it either
            _p.confirmation_outcome = outcome
        try:
            _p._terminal_audit_and_export(result={}, source="attack", loop_num=0,
                                          df_holdout=None, target_col="y")
            return None
        except Exception as _e:
            return _e

    _SENTINEL = object()
    _blocked = {}
    for _label, _outcome in (("no outcome recorded", _SENTINEL), ("FAIL", "FAIL"),
                             ("INCONCLUSIVE", "INCONCLUSIVE"), ("PASS", "PASS")):
        _exc = _attempt(_outcome)
        _blocked[_label] = (_exc is not None
                            and _PROHIBITION in str(_exc))

    # CONTROL: PASS must NOT be stopped by the prohibition. It may still fail for
    # unrelated reasons (df_holdout=None), and that is fine -- what matters is
    # that the refusal is not attributable to the gate.
    if _blocked["PASS"]:
        NI("T-D NOT EXERCISED",
           "CONTROL failed: a recorded PASS was also refused by the terminal prohibition, so the "
           "negatives below would pass for a method that refuses everything.")
    else:
        _leaks = [k for k in ("no outcome recorded", "FAIL", "INCONCLUSIVE") if not _blocked[k]]
        if _leaks:
            F("T-D PRODUCTION CAN REACH TERMINAL WITHOUT A PASS",
              f"the sole holdout access path admitted: {_leaks}. This is the guarantee.")
        else:
            P("T-D production cannot reach the terminal partition without a recorded PASS "
              "(silence, FAIL and INCONCLUSIVE each refused at the sole access path)")
except Exception as exc:  # noqa: BLE001
    NI("T-D NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── T-E: single source of truth — BEHAVIOURAL, three halves ────────────────
# The original tested `"def update(" in live_src and "setattr(" in live_src` — a
# Rule 0 violation: it passes on any refactor that renames `update` while leaving
# `stage` writable. A derived view with a live setattr path is two sources of
# truth wearing one name, and inspection cannot distinguish them.
#
# THREE halves, all required:
#   E1 refusal     — independent writes to `stage` are refused
#   E2 propagation — a transition THROUGH the machine still reaches the view
#   E3 non-freeze  — unrelated progress fields still update
# E1 alone is satisfiable by freezing the object wholesale, which would kill ~20
# progress counters and still be called "derived". E2 alone is satisfiable by the
# status quo. Only the conjunction encodes the proposition (rule 0r).
try:
    from backend.orchestration.run_state import LiveRunState as _LRS
    _live = _LRS(run_id="t-e-probe")

    _refused, _attempts = 0, 0
    for _how in ("setattr", "update"):
        _attempts += 1
        try:
            if _how == "setattr":
                _live.stage = "completed"
            else:
                _live.update(stage="completed")
        except Exception:
            _refused += 1
    _e1 = _refused == _attempts and getattr(_live, "stage", None) != "completed"

    # E3: a NON-state field must still be writable, or the "derived view" is just
    # a frozen object and every progress counter died with it.
    _e3 = False
    try:
        _live.update(best_score=0.5)
        _e3 = getattr(_live, "best_score", None) == 0.5
    except Exception:
        _e3 = False

    # E2: the machine must be the one path that CAN move the view.
    #
    # This branch was previously UNSATISFIABLE: it located a candidate method,
    # broke out of the loop, and never called it or set _e2 True -- so a correct
    # implementation would still have been reported FAILED. That is Rule 0
    # inverted: not a check that passes without the control, but one that fails
    # WITH it. Codex refused to start rather than implement against it.
    #
    # A probe cannot discover an interface that does not exist yet, so E2 names
    # the CONTRACT instead of guessing at it. Step 4 must provide a method that
    # accepts a formal RunState and derives the view's stage string. Any of the
    # names below satisfies it; the assertion is on the BEHAVIOUR, not the name.
    _e2, _e2_reason = False, "no machine-driven write path exists on LiveRunState"
    try:
        from backend.brain.v5.run_state import RunState as _RS
        _terminal = _RS.S_BLOCKED
    except Exception:
        _terminal = "s_blocked"
    # NB: S_END is NOT usable here. The frozen table reaches it BOTH via the
    # governed path after a PASS AND directly from S_CONFIRMATION on FAIL /
    # INCONCLUSIVE (run_state.py:109-112), so its UI projection depends on the
    # outcome, not on the state alone -- that is T-H's proposition, not this
    # one. E2 tests ONE thing: that a machine write reaches the view (rule 0r).
    # S_BLOCKED is used because its projection is unambiguous.
    for _name in ("apply_transition", "sync_from_machine", "derive_from", "apply_state"):
        _fn = getattr(_live, _name, None)
        if not callable(_fn):
            continue
        try:
            _fn(_terminal)
        except Exception as _e:
            _e2_reason = f"{_name}(S_BLOCKED) raised {type(_e).__name__}: {_e}"
            break
        if getattr(_live, "stage", None) == "blocked":
            _e2 = True
        else:
            _e2_reason = (f"{_name}(S_BLOCKED) returned without error but the view reads "
                          f"{getattr(_live, 'stage', None)!r}, not 'blocked'")
        break

    if not _e1:
        NI("T-E single source of truth",
           f"`stage` is still directly writable ({_attempts - _refused}/{_attempts} independent "
           "write paths succeeded), so state can be set without passing through the machine. "
           "Two writable sources of truth means this diff repeats next package.")
    elif not _e3:
        F("T-E OVER-CORRECTED",
          "`stage` is refused, but unrelated progress fields (best_score) are ALSO refused — the "
          "object was frozen wholesale rather than made derived. ~20 progress counters are dead.")
    elif not _e2:
        F("T-E derived but unreachable",
          f"writes refused and progress fields live, but {_e2_reason} — a view the machine cannot "
          "move is not derived, it is disconnected.")
    else:
        P("T-E LiveRunState.stage is derived: independent writes refused, machine writes "
          "propagate, progress fields unaffected")
except (TypeError, AttributeError) as exc:
    NI("T-E NOT EXERCISED", f"the CALL shape was rejected ({exc}); no write path was tested")
except Exception as exc:  # noqa: BLE001
    NI("T-E NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── T-F: the funnel is not the only writer ─────────────────────────────────
# set_stage() (main.py:800) validates and mirrors into LiveRunState, and 29
# callers use it. But raw `state["stage"] = ...` subscript writes bypass BOTH the
# validator and the mirror -- including "completed" (:1973, on any non-exception
# return), "paused_for_review" (:2017) and "failed" (:2026), which are precisely
# the three terminal labels the UI keys on.
#
# This is a STRUCTURAL check, stated as such: it counts bypassing writes via AST
# rather than probing behaviour, because "no other writer exists" is a claim about
# the whole module, not about one call. Per rule 0c-durability it is expressed as
# an assertion that FAILS when the exclusion stops being true, and per rule 0k it
# asserts the exact number the pre-commitment names.
_EXPECTED_BYPASSES = 2  # pre-T-024 state; 1 after  # frozen 2026-08-10; see [[wp3-step4-precommitment]] C2
# 14 subscript writes to ["stage"] exist; 3 (:530, :805, :2105) call validate_run_stage
# on the line above and are legitimate. The other 11 assign a bare literal.
try:
    import ast as _ast
    _main = pathlib.Path(REPO / "backend" / "main.py") if "REPO" in dir() else pathlib.Path(
        pathlib.Path(__file__).resolve().parent.parent / "backend" / "main.py")
    _tree = _ast.parse(_main.read_text())
    _owner = {}
    for _fn in _ast.walk(_tree):
        if isinstance(_fn, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
            for _n in _ast.walk(_fn):
                if isinstance(_n, _ast.Assign):
                    _owner.setdefault(_n.lineno, _fn.name)
    _bypass = []
    for _n in _ast.walk(_tree):
        if not isinstance(_n, _ast.Assign):
            continue
        for _t in _n.targets:
            if (isinstance(_t, _ast.Subscript)
                    and isinstance(_t.slice, _ast.Constant)
                    and _t.slice.value == "stage"):
                # a bare string literal RHS never passed through validate_run_stage;
                # a Name RHS was validated on a preceding line (:530, :805, :2105)
                if isinstance(_n.value, _ast.Constant):
                    _bypass.append((_owner.get(_n.lineno, "<module>"),
                                    _n.value.value, _n.lineno))
    _bypass = sorted(_bypass)
    # EXACT COUNT, NOT DIRECTION (ruling 2026-08-10). The target is 0, not "fewer".
    # A partial fix leaving 3 bypasses would satisfy any "<= 11" assertion while
    # leaving the guarantee broken in exactly the places hardest to find later.
    #
    # Step 4 defers exactly TWO, each with a diagnosed cause and a named successor
    # package. The deferral is legitimate only while it stays SPECIFIC: a count
    # without names is how "the raw writes ticket" would have decayed into
    # meaning nothing. So the residual is asserted BY LINE, not by size --
    # deferring a *different* two fails just as loudly as deferring three.
    # Anchored on (enclosing function, literal) rather than on LINE NUMBER.
    # Line numbers are not stable identity: inserting the step-4 implementation
    # above these sites shifted them 2214 -> 2338 and 4858 -> 4997, and a
    # line-keyed assertion reported "the wrong two were deferred" when in fact
    # exactly the ruled two remained. An assertion that breaks when unrelated
    # code is added above it is measuring position, not the exclusion.
    # T-024 (2026-08-11) closes _run_v4_pipeline's raw 'completed' by routing it to
    # S_END_UNGOVERNED. The deferred set therefore shrinks 2 -> 1. Updated BEFORE
    # dispatch, so the check demands the change rather than tolerating it.
    # RE-POINTED at WP3 step 5 (2026-08-11). The old reason -- "clause 27 read-back
    # missing -> T-020" -- named a fix that CANNOT BE WRITTEN: nothing in production
    # enters S_PAUSED_FOR_REVIEW, so there is no recorded entry state to read back.
    # This write is unreachable, not merely unvalidated. Routing it through the funnel
    # would turn this check green while changing nothing observable, which is why the
    # owner ruled it out of scope. See T-L for the condition that governs it now.
    _DEFERRED = {
        ("resume_run", "stage_1_data_reasoning"):
            "resume_run() is UNREACHABLE (no production path enters S_PAUSED_FOR_REVIEW; "
            "VixanaPauseEscalationException is never raised and _pause_and_exit has no "
            "callers), so this raw write cannot execute. Governed by T-L, not by T-020",
    }
    if len(_bypass) == 0:
        P("T-F every stage write goes through the funnel (0 raw subscript writes)")
    elif {(_f, _v) for _f, _v, _ in _bypass} == set(_DEFERRED):
        NI(f"T-F {len(_bypass)} bypass(es) deferred BY NAME, as ruled",
           "; ".join(f"{_f}() {_v!r} (main.py:{_l}) — {_DEFERRED[(_f, _v)]}"
                     for _f, _v, _l in sorted(_bypass)))
    elif len(_bypass) == len(_DEFERRED):
        F("T-F wrong two deferred",
          f"exactly 2 remain, but they are {[(f, v) for f, v, _ in _bypass]} rather than the "
          f"ruled {sorted(_DEFERRED)}. A different pair is not the ruled deferral.")
    elif len(_bypass) == _EXPECTED_BYPASSES:
        NI("T-F funnel is bypassed",
           f"{len(_bypass)} raw `state['stage'] = ...` write(s) skip set_stage() and "
           f"validate_run_stage: {[(f, v, l) for f, v, l in _bypass]}. Expected pre-T-024 state; "
           f"after T-024 only resume_run's teleport (T-020) should remain.")
    else:
        F("T-F bypass count CHANGED",
          f"expected {_EXPECTED_BYPASSES} raw stage writes, found {len(_bypass)}: "
          f"{[(f, v, l) for f, v, l in _bypass]}. "
          "Either step 4 partially closed this (update the frozen number) or new bypasses landed.")
except Exception as exc:  # noqa: BLE001
    NI("T-F NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── T-G: the confirmation outcome must be a VALUE, not control flow ────────
# F2 and F4 are one defect seen from both ends. The outcome reaches the state
# field ONLY as the presence or absence of an exception: :1973 infers PASS from
# silence, and :2026 renders a governance refusal identically to a KeyError.
# Routing the nine writes through the machine while patching the two exception
# sites separately would leave exactly this inference-from-silence with better
# plumbing -- and every structural check would go green.
#
# RULE 0 -- what else, besides the control, could make this pass?
# An earlier draft probed a FRESH machine and asserted S_TERMINAL_EVAL was
# refused. That refusal would have come from the TOPOLOGY (S_TERMINAL_EVAL is
# unreachable from S_INTAKE), not from the missing outcome -- it would have
# passed before step 4 and proved nothing.
# So the probe walks LEGITIMATELY to S_CONFIRMATION first. From there
# S_TERMINAL_ELIGIBLE is a topologically LEGAL successor (run_state.py:109-112),
# which means any refusal can only be attributable to the confirmation outcome.
_LEGAL_TO_CONFIRMATION = None
try:
    from backend.brain.v5.run_state import RunStateMachine, RunState

    _LEGAL_TO_CONFIRMATION = [RunState.S_SEARCH, RunState.S_STABILITY_CHECK,
                              RunState.S_FINALIST_SELECT, RunState.S_FINALIST_FROZEN,
                              RunState.S_CONFIRMATION]

    def _at_confirmation():
        _m = RunStateMachine()
        for _s in _LEGAL_TO_CONFIRMATION:
            _m.transition(_s)
        return _m

    _sig = None
    for _name in ("record_confirmation", "set_confirmation_outcome", "confirm"):
        if callable(getattr(RunStateMachine(), _name, None)):
            _sig = _name
            break

    if _sig is None:
        NI("T-G confirmation outcome is not a value",
           "RunStateMachine exposes no method taking a confirmation outcome, so the outcome can "
           "only reach the state field as the presence/absence of an exception. PASS is inferred "
           "from silence (:1973) and FAIL is indistinguishable from a crash (:2026).")
    else:
        # CONTROL (rule 0b): a recorded PASS must ADMIT the terminal path, or every
        # negative below is satisfied by a machine that simply refuses everything.
        _ctl_ok, _ctl_err = False, None
        try:
            _c = _at_confirmation()
            getattr(_c, _sig)("PASS")
            _c.transition(RunState.S_TERMINAL_ELIGIBLE)
            _ctl_ok = True
        except Exception as _e:
            _ctl_err = f"{type(_e).__name__}: {_e}"

        if not _ctl_ok:
            NI("T-G NOT EXERCISED",
               f"CONTROL failed -- a recorded PASS did not admit S_TERMINAL_ELIGIBLE ({_ctl_err}). "
               "Every negative below would be satisfied by a machine that refuses everything.")
        else:
            _breaches = []
            # G1: no outcome recorded at all -- silence must not be load-bearing.
            try:
                _at_confirmation().transition(RunState.S_TERMINAL_ELIGIBLE)
                _breaches.append("NO outcome recorded reached S_TERMINAL_ELIGIBLE (PASS is still "
                                 "inferred from the absence of an exception)")
            except Exception:
                pass
            # G2: INCONCLUSIVE is a THIRD value and must not be folded into PASS.
            # A resumed run returns INCONCLUSIVE for a confirmation that never ran,
            # so this is reachable WITHOUT the evaluation having happened.
            try:
                _i = _at_confirmation()
                getattr(_i, _sig)("INCONCLUSIVE")
                _i.transition(RunState.S_TERMINAL_ELIGIBLE)
                _breaches.append("INCONCLUSIVE reached S_TERMINAL_ELIGIBLE")
            except Exception:
                pass
            # G3: FAIL must be refused.
            try:
                _f = _at_confirmation()
                getattr(_f, _sig)("FAIL")
                _f.transition(RunState.S_TERMINAL_ELIGIBLE)
                _breaches.append("FAIL reached S_TERMINAL_ELIGIBLE")
            except Exception:
                pass

            if _breaches:
                F("T-G outcome is not gating the terminal path",
                  f"{_sig}() exists and PASS works, but: " + "; ".join(_breaches))
            else:
                P(f"T-G confirmation outcome is carried as a value ({_sig}); PASS admits "
                  "S_TERMINAL_ELIGIBLE, and silence / INCONCLUSIVE / FAIL are each refused")
except Exception as exc:  # noqa: BLE001
    NI("T-G NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── T-H: S_END is reached two ways and must not project to one label ───────
# THE FROZEN TABLE ROUTES BOTH:
#     ... -> S_REPORT_FROZEN -> S_END        (governed, after a PASS + terminal eval)
#     S_CONFIRMATION -> S_END                (FAIL or INCONCLUSIVE)   run_state.py:109-112
# The settled UI mapping said S_END -> "completed". That mapping is FALSIFIED by
# the table it was written against: a study CORRECTLY REFUSED at confirmation
# would display to the operator as completed, which is affirmatively wrong
# evidence rather than missing evidence.
#
# So the projection is a function of (state, outcome), not of state alone --
# which is the sharpest possible argument for carrying the outcome as a value.
# A run refused at confirmation genuinely IS at S_END; the formal state is not
# wrong. The label is.
try:
    from backend.orchestration.run_state import LiveRunState as _LRS2
    from backend.brain.v5.run_state import RunState as _RS2

    _proj = None
    for _n in ("apply_transition", "sync_from_machine", "derive_from", "apply_state"):
        if callable(getattr(_LRS2(run_id="t-h"), _n, None)):
            _proj = _n
            break
    if _proj is None:
        NI("T-H S_END projection is unguarded",
           "no derived-view method exists yet, so S_END cannot yet be projected outcome-aware. "
           "When it is: a confirmation FAIL reaches S_END legitimately, and labelling it "
           "'completed' would show a refused study as a finished one.")
    else:
        _refused_view = _LRS2(run_id="t-h-refused")
        _passed_view = _LRS2(run_id="t-h-passed")
        _err = None
        try:
            getattr(_refused_view, _proj)(_RS2.S_END, confirmation_outcome="FAIL")
            getattr(_passed_view, _proj)(_RS2.S_END, confirmation_outcome="PASS")
        except TypeError as _e:
            _err = _e
        if _err is not None:
            F("T-H S_END projection ignores the outcome",
              f"{_proj}() does not accept a confirmation_outcome ({_err}), so it cannot "
              "distinguish a governed completion from a confirmation refusal. Both reach S_END "
              "legitimately and both would render as the same operator-visible label.")
        elif _passed_view.stage == "completed" and _refused_view.stage != "completed":
            P(f"T-H S_END is projected outcome-aware (PASS -> 'completed', "
              f"FAIL -> {_refused_view.stage!r})")
        else:
            F("T-H a refused study renders as completed",
              f"PASS -> {_passed_view.stage!r} and FAIL -> {_refused_view.stage!r}. A study "
              "correctly refused at confirmation is being shown to the operator as finished.")
except Exception as exc:  # noqa: BLE001
    NI("T-H NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── T-I: can a TERMINAL LABEL be set without the machine? ──────────────────
# Added AFTER step 4's gate, because T-C went green while the capability it
# names was untouched. T-C scanned ONLY backend/main.py and ONLY the keyword
# form  stage="..." . It went green because that SYNTAX disappeared, not
# because the capability did:
#   - set_stage(run_id, "completed", active_agents=0)  is POSITIONAL, so the
#     regex never matched it;
#   - backend/brain/controller.py was never scanned at all, and holds 6 of the
#     8 terminal-label call sites.
# A structural check that matches spelling rather than capability is a false
# pass waiting for a refactor. This one probes the capability.
try:
    from backend.orchestration.run_state import LiveRunState as _LRS3

    _v = _LRS3(run_id="t-i")
    _door = getattr(_v, "_apply_validated_stage", None)
    if not callable(_door):
        P("T-I no compatibility back door onto stage")
    else:
        _reached = []
        for _label in ("completed", "failed", "blocked", "cancelled"):
            _probe = _LRS3(run_id=f"t-i-{_label}")
            try:
                _probe._apply_validated_stage(_label)
            except Exception:
                continue
            if _probe.stage == _label:
                _reached.append(_label)
        # T-I IS BINARY AND STAYS RED UNTIL `completed` IS CLOSED.
        # After the partial fix, failed/blocked/cancelled are refused and five of
        # the eight terminal call sites route through the machine. `completed`
        # remains reachable, pending WP0-AMEND-UNGOVERNED-001 / S_END_UNGOVERNED
        # (T-024). Reporting green on three of four labels, with the one the whole
        # package exists for still open, would be a check announcing
        # "mostly satisfied" for a guarantee that has no partial form.
        if _reached and set(_reached) != {"completed"}:
            F("T-I TERMINAL LABELS ARE STILL SETTABLE WITHOUT THE MACHINE",
              f"_apply_validated_stage() -- 'compatibility projection for legacy progress stages "
              f"outside the formal flow' -- writes via object.__setattr__, bypassing the derived "
              f"guard, and reaches {_reached}. It is called from set_stage(), which is called with "
              f"a terminal literal at main.py:4509 and controller.py:952,969,1570,2165,2662. "
              f"So LiveRunState.stage is derived from the machine OR from a string, and the "
              f"operator-visible 'completed' does not require a confirmation PASS. "
              f"T-E passes because it probes only `stage =` and `update(stage=)`.")
        elif _reached == ["completed"]:
            # Site list COMPUTED, not quoted (rule 0ac): the line numbers in the
            # first draft of this message were already stale by the time the fix
            # landed, because the fix itself shifted them.
            import ast as _ast2
            _sites = []
            for _rel in ("backend/main.py", "backend/brain/controller.py"):
                _t = _ast2.parse((REPO / _rel).read_text(encoding="utf-8", errors="ignore"))
                for _n in _ast2.walk(_t):
                    if isinstance(_n, _ast2.Call):
                        _fn = _n.func
                        _nm = (_fn.attr if isinstance(_fn, _ast2.Attribute)
                               else getattr(_fn, "id", None))
                        if _nm != "set_stage":
                            continue
                        for _a in _n.args:
                            if isinstance(_a, _ast2.Constant) and _a.value == "completed":
                                _sites.append(f"{_rel.split('/')[-1]}:{_n.lineno}")
            F("T-I `completed` is still settable without the machine (3 of 4 closed)",
              f"PARTIAL: 'failed', 'blocked' and 'cancelled' are refused by the compatibility "
              f"path, and set_stage() routes them through the machine at the funnel. STILL OPEN: "
              f"'completed' remains reachable via _apply_validated_stage. The sites that write it "
              f"are {sorted(_sites)} (legacy linear + Brain V2), plus V4 — pipelines with NO "
              f"confirmation path. S_END would invent a PASS; S_FAILED would misrepresent "
              f"success. RULED: S_END_UNGOVERNED, pending WP0-AMEND-UNGOVERNED-001 (T-024). "
              f"This check is binary and stays red until then.")
        else:
            P("T-I the compatibility path cannot reach a terminal label")
except Exception as exc:  # noqa: BLE001
    NI("T-I NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── T-J: a FOURTH store that OUTRANKS the governed one ─────────────────────
# controller.py itself holds no stage state -- it calls an injected
# services.set_stage (controller.py:101) resolving to main.py:866, so it is a
# caller, not a store. But it WRITES a parallel field, `brain_v2_stage`, by raw
# dict assignment at 8 sites, with NO validation anywhere in the codebase
# (grep for validate_run_stage near brain_v2_stage -> 0 hits).
#
# That alone would be a separate vocabulary. What makes it a governance defect
# is the PRECEDENCE, in both layers:
#   governance_summary.py:170  _first_value(active_stage, brain_v2_stage, stage)
#   brain-governance.ts:205    firstValue(root.brain_v2_stage, root.stage, ...)
# In BOTH, the field step 4 just subordinated to the state machine is the LAST
# fallback, and an unvalidated free-string field is preferred over it.
#
# So the governed value can be shadowed in the governance view by an ungoverned
# one. Subordinating `stage` does not make the displayed stage governed while a
# higher-priority store exists -- which is the same lesson as T-I, one layer out
# again: I closed the writers and the READERS prefer something else.
_FIRST_VALUE_ORDER = [
    ("backend/brain/governance_summary.py", 'source_dict.get("brain_v2_stage")',
     'source_dict.get("stage")'),
    ("vixana/src/app/lib/brain-governance.ts", "root.brain_v2_stage", "root.stage"),
]
try:
    _outranks = []
    for _rel, _ungoverned, _governed in _FIRST_VALUE_ORDER:
        _f = REPO / _rel
        if not _f.exists():
            continue
        # Compare WITHIN THE SAME EXPRESSION, not across the whole file. A bare
        # find() compares first occurrences anywhere, so an unrelated earlier
        # mention of `stage` silently hides the precedence -- the same
        # position-vs-identity error as T-F's line numbers, one file over.
        _txt = _f.read_text(encoding="utf-8", errors="ignore")
        for _line in _txt.splitlines():
            if _ungoverned in _line and _governed in _line:
                if _line.index(_ungoverned) < _line.index(_governed):
                    _outranks.append(_rel)
                break
    _writes = len(_re_findall) if False else None
    import re as _re2
    _ctl = (REPO / "backend/brain/controller.py").read_text(encoding="utf-8", errors="ignore")
    _raw_writes = len(_re2.findall(r'\["brain_v2_stage"\]\s*=', _ctl))
    # SPLIT by ruling: the backend half is in scope for step 4 and must go green.
    # The frontend half is the package's first UI edit and sits on top of an
    # unanswered design question -- whether brain_v2_stage should exist at all,
    # now that `stage` is subordinated. Reordering is the WRONG fix if the field
    # is a legacy parallel the subordination made redundant, so it is deferred
    # BY NAME rather than answered by accident inside a wiring order.
    _BACKEND = "backend/brain/governance_summary.py"
    _FRONTEND = "vixana/src/app/lib/brain-governance.ts"
    _be = [r for r in _outranks if r == _BACKEND]
    _fe = [r for r in _outranks if r == _FRONTEND]
    if _be:
        F("T-J(backend) AN UNGOVERNED FIELD OUTRANKS THE GOVERNED ONE",
          f"`brain_v2_stage` is written by {_raw_writes} raw unvalidated dict assignments in "
          f"controller.py and is preferred OVER `stage` at {_BACKEND}:170. Step 4's stated "
          f"deliverable is that the machine is authoritative for the stage field; a backend "
          f"governance view that prefers an unvalidated field over the governed one contradicts "
          f"the step's own claim. IN SCOPE -- must go green before step 4 closes.")
    elif _fe:
        NI("T-J(frontend) deferred BY NAME, as ruled",
           f"{_FRONTEND}:205 firstValue(root.brain_v2_stage, root.stage, ...) still prefers the "
           f"ungoverned field. Deferred with the exists-at-all question: if brain_v2_stage is a "
           f"legacy parallel that subordinating `stage` made redundant, REORDERING IS THE WRONG "
           f"FIX. -> T-022, its own package. Backend half is green.")
    elif _raw_writes:
        F("T-J brain_v2_stage is an unvalidated parallel vocabulary",
          f"{_raw_writes} raw writes in controller.py, no validation, though it no longer "
          f"outranks `stage`.")
    else:
        P("T-J no ungoverned stage field outranks the governed one")
except Exception as exc:  # noqa: BLE001
    NI("T-J NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── T-K: the DYNAMIC stage writers the literal scans cannot see ────────────
# T-C and T-F both filter on isinstance(node.value, ast.Constant) -- they see
# only LITERAL stage writes. T-024 was scoped from that same filter and MISSED A
# SITE: main.py's V4 status callback does
#     stage = validate_run_stage(event); state["stage"] = stage
# with `event` arriving as "completed" from v4_pipeline.py:1979. A variable RHS
# is invisible to a literal scan, so the enumeration that produced T-024's site
# list, and the two checks meant to police it, shared one blind spot.
#
# Caught only because a test failed. This check makes the class visible: every
# dynamic subscript write to ["stage"] must be a KNOWN FUNNEL, and a new one is
# a finding rather than a silence.
_KNOWN_DYNAMIC = {
    ("main.py", "_project_machine_transition"): "projection of a machine transition",
    ("main.py", "sync_run_fields"):             "validating funnel",
    ("main.py", "set_stage"):                   "validating funnel + terminal routing",
    ("main.py", "_run_v4_pipeline"):            "V4 status callback; terminal events routed to the machine (T-024)",
    ("controller.py", "_record_supervisor_decision"): "writes decision['stage'], NOT RUNS[...]['stage']",
}
try:
    _dyn = []
    for _rel in ("backend/main.py", "backend/brain/controller.py"):
        _f = REPO / _rel
        if not _f.exists():
            continue
        _t = ast.parse(_f.read_text(encoding="utf-8", errors="ignore"))
        _own = {}
        for _fn in ast.walk(_t):
            if isinstance(_fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for _n in ast.walk(_fn):
                    _own.setdefault(getattr(_n, "lineno", None), _fn.name)
        for _n in ast.walk(_t):
            if isinstance(_n, ast.Assign) and not isinstance(_n.value, ast.Constant):
                for _tg in _n.targets:
                    if (isinstance(_tg, ast.Subscript)
                            and isinstance(_tg.slice, ast.Constant)
                            and _tg.slice.value == "stage"):
                        _dyn.append((_rel.split("/")[-1], _own.get(_n.lineno, "<module>"), _n.lineno))
    _unknown = [d for d in _dyn if (d[0], d[1]) not in _KNOWN_DYNAMIC]
    if _unknown:
        F("T-K UNRECOGNISED DYNAMIC STAGE WRITER",
          f"{_unknown} assigns ['stage'] from a non-literal, so no literal scan (T-C, T-F) can see "
          f"it. T-024 lost a site to exactly this blind spot. Either route it through the machine "
          f"or add it to _KNOWN_DYNAMIC with a reason.")
    else:
        P(f"T-K all {len(_dyn)} dynamic stage writers are known funnels "
          f"({', '.join(sorted({d[1] for d in _dyn}))})")
except Exception as exc:  # noqa: BLE001
    NI("T-K NOT EXERCISED", f"{type(exc).__name__}: {exc}")


# ── T-L: the HITL pause path is DEAD, and must not be revived half-way ───────
# WP3 step 5. The recon behind this check (2026-08-11, verified from bytes):
#
#   VixanaPauseEscalationException is DEFINED (v5_pipeline.py:62) and NEVER
#   RAISED. So main.py's `except VixanaPauseEscalationException` is dead, and the
#   transition_run_state(S_PAUSED_FOR_REVIEW) inside it -- the ONLY transition
#   into that state anywhere -- never executes. _pre_suspension_state is
#   therefore never recorded. _pause_and_exit, the only other writer of
#   "paused_for_review" and the only writer of paused_hypothesis.json, has no
#   static callers and never touches the machine. resume_run consequently cannot
#   pass its own preconditions (400 unless status == "paused_for_review"; 400
#   unless paused_hypothesis.json exists).
#
# So BL21-CLAUSE-27's constrained resume, and can_resume_to_search which
# implements it correctly, are UNREACHABLE. This is the WP3 thesis one layer
# further out: not a correct machine that production ignores, but a correct
# machine, a correct clause, and NO PRODUCTION PATH AT ALL.
#
# WHY THIS IS NOT "assert it is dead". That assertion is satisfiable forever by
# nobody touching the feature, and it would fire against the person who finally
# wires it CORRECTLY. This is a TWO-PART condition, the same shape as the WP0
# deferral gate:
#
#   no pause trigger  => PASS, and the guard must still exist (it can rot while
#                        dead just as easily as while live)
#   a pause trigger   => the machine transition AND the resume read-back must
#                        BOTH be present, or FAIL
#
# It goes red exactly when a pause is wired without the read-back, and stays
# green when both land together.
try:
    _v5_src = (REPO / "backend/brain/v5/v5_pipeline.py").read_text(encoding="utf-8")
    _main_src = (REPO / "backend/main.py").read_text(encoding="utf-8")
    _rs_src = (REPO / "backend/brain/v5/run_state.py").read_text(encoding="utf-8")

    # Part 0 -- does a production pause TRIGGER exist? Derived, not assumed.
    _triggers: list[str] = []
    for _rel, _src in (("v5_pipeline.py", _v5_src), ("main.py", _main_src)):
        _t = ast.parse(_src)
        for _n in ast.walk(_t):
            if isinstance(_n, ast.Raise) and _n.exc is not None:
                if "VixanaPauseEscalationException" in ast.unparse(_n.exc):
                    _triggers.append(f"{_rel}:{_n.lineno} raise")
            # a call to _pause_and_exit that is not its own definition
            if isinstance(_n, ast.Call) and isinstance(_n.func, ast.Attribute):
                if _n.func.attr == "_pause_and_exit":
                    _triggers.append(f"{_rel}:{_n.lineno} _pause_and_exit()")

    # The guard itself must survive whether or not the path is live.
    #
    # T-039: THESE THREE WERE SUBSTRING TESTS AND ARE NOW AST-STRUCTURAL.
    # `"def can_resume_to_search" in src` is satisfied by a COMMENT, a docstring,
    # an `__all__` entry, or the error message this check prints -- rule 0-NAME.
    # That mattered here more than anywhere else in the file: T-L is the sole
    # executable record that clause 27's machinery survives its own
    # unreachability, and that conjunct was accepted as the LOAD-BEARING half of
    # the T-035 gated deferral. A guarantee held up by predicates a comment
    # satisfies is not a guarantee.
    _rs_tree = ast.parse(_rs_src)

    _guard_fn = next((n for n in ast.walk(_rs_tree)
                      if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                      and n.name == "can_resume_to_search"), None)
    # Defined AND executable: a function whose body is only a docstring or `pass`
    # is "defined" to a grep and returns None to a caller, which is falsy -- it
    # would refuse every resume while looking intact.
    _guard_defined = _guard_fn is not None and any(
        isinstance(n, ast.Return) and n.value is not None for n in ast.walk(_guard_fn))

    _machine_cls = next((n for n in ast.walk(_rs_tree)
                         if isinstance(n, ast.ClassDef) and n.name == "RunStateMachine"), None)
    _transition_fn = next((n for n in ast.walk(_machine_cls)
                           if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                           and n.name == "transition"), None) if _machine_cls else None
    # Enforced = actually CALLED inside transition(), not merely named there.
    _guard_enforced = _transition_fn is not None and any(
        isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        and n.func.id == "can_resume_to_search"
        for n in ast.walk(_transition_fn))

    # Provenance recorded = an assignment `self._pre_suspension_state = self._state`
    # as a real Assign node, anywhere the machine handles the transition.
    _provenance_recorded = _machine_cls is not None and any(
        isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Attribute) and t.attr == "_pre_suspension_state"
                and isinstance(t.value, ast.Name) and t.value.id == "self"
                for t in n.targets)
        and isinstance(n.value, ast.Attribute) and n.value.attr == "_state"
        and isinstance(n.value.value, ast.Name) and n.value.value.id == "self"
        for n in ast.walk(_machine_cls))

    if not (_guard_defined and _guard_enforced and _provenance_recorded):
        F("T-L THE CONSTRAINED-RESUME GUARD HAS ROTTED",
          f"can_resume_to_search defined={_guard_defined}, enforced in transition()="
          f"{_guard_enforced}, provenance recorded on suspension={_provenance_recorded}. "
          f"BL21-CLAUSE-27's guard is unreachable today, which makes it exactly the kind of code "
          f"that can be deleted without any test noticing. It must survive its own deadness.")
    elif not _triggers:
        # PART A -- no production pause exists. This is today's state.
        P("T-L HITL pause path is dead and the clause-27 guard is intact: no production trigger "
          "(VixanaPauseEscalationException never raised, _pause_and_exit never called), so "
          "S_PAUSED_FOR_REVIEW is unenterable and resume_run() unreachable; can_resume_to_search "
          "still defined, still enforced, provenance still recorded. If a trigger appears, this "
          "check switches to demanding the machine transition and the resume read-back together.")
    else:
        # PART B -- someone wired a pause. Now both obligations are due.
        # Per-trigger, because the two trigger shapes reach DIFFERENT code.
        # A `raise` revives main.py's except-block, which does transition. A call
        # to _pause_and_exit does NOT -- that function never touches the machine.
        # Asking only "does a transition exist somewhere" would answer True from
        # the dead except-block and mis-diagnose the second case (0ao: red is not
        # enough, it must be red on the sentence it prints).
        _v5_tree = ast.parse(_v5_src)
        _pae_body = ""
        for _n in ast.walk(_v5_tree):
            if isinstance(_n, (ast.FunctionDef, ast.AsyncFunctionDef)) and _n.name == "_pause_and_exit":
                _pae_body = ast.unparse(_n)
        _raise_triggers = [t for t in _triggers if t.endswith("raise")]
        _call_triggers = [t for t in _triggers if not t.endswith("raise")]

        # T-039: was `"S_PAUSED_FOR_REVIEW" in _main_src`, which a comment
        # satisfies (0-NAME). Now: is there an actual CALL that transitions into
        # that state? Derived the same way T-035's gate-resident control does it.
        def _transitions_to_paused(tree) -> bool:
            for _n in ast.walk(tree):
                if not isinstance(_n, ast.Call):
                    continue
                _fname = (_n.func.attr if isinstance(_n.func, ast.Attribute)
                          else getattr(_n.func, "id", ""))
                if _fname not in ("transition", "transition_run_state"):
                    continue
                _tgt = (_n.args[1] if _fname == "transition_run_state" and len(_n.args) >= 2
                        else (_n.args[0] if _n.args else None))
                if _tgt is None:
                    continue
                if (isinstance(_tgt, ast.Attribute) and _tgt.attr == "S_PAUSED_FOR_REVIEW"
                        and isinstance(_tgt.value, ast.Name) and _tgt.value.id == "RunState"):
                    return True
            return False

        _transitions_machine = True
        if _raise_triggers:
            _transitions_machine &= _transitions_to_paused(ast.parse(_main_src))
        if _call_triggers:
            _transitions_machine &= bool(_pae_body) and _transitions_to_paused(ast.parse(_pae_body))
        # Does resume_run consult the machine at all?
        _resume_fn = None
        for _n in ast.walk(ast.parse(_main_src)):
            if isinstance(_n, (ast.FunctionDef, ast.AsyncFunctionDef)) and _n.name == "resume_run":
                _resume_fn = _n
        _resume_src = ast.unparse(_resume_fn) if _resume_fn is not None else ""
        _reads_back = (
            "can_resume_to_search" in _resume_src
            or "pre_suspension_state" in _resume_src
            or "transition_run_state" in _resume_src
        )
        if _transitions_machine and _reads_back:
            P(f"T-L a production pause exists ({_triggers}) and BOTH obligations are met: the "
              f"machine is transitioned into S_PAUSED_FOR_REVIEW and resume_run reads the "
              f"provenance back.")
        else:
            F("T-L A PAUSE WAS WIRED WITHOUT CLAUSE 27",
              f"production can now pause ({_triggers}), but "
              f"machine_transition={_transitions_machine}, resume_reads_provenance={_reads_back}. "
              f"A reachable pause with no recorded provenance, or a resume that does not consult "
              f"it, means BL21-CLAUSE-27 is violated in production rather than merely unreachable "
              f"-- and resume_run's raw teleport to 'stage_1_data_reasoning' (main.py, T-C/T-F) "
              f"becomes a LIVE bypass instead of dead code. Both halves must land together.")
except Exception as exc:  # noqa: BLE001
    NI("T-L NOT EXERCISED", f"{type(exc).__name__}: {exc}")

total = len(ok) + len(bad) + len(ni)
print(f"wp3 state attack: {total} checks · {len(ok)} passed · {len(bad)} FAILED · "
      f"{len(ni)} NOT_IMPLEMENTED")
for x in bad:
    print(f"  [FAILED] {x}")
for x in ni:
    print(f"  [NOT_IMPLEMENTED] {x}")
for x in ok:
    print(f"  [passed] {x}")
print()
print("NOT_IMPLEMENTED is not a pass. T-D is the guarantee; it is unexpressible until T-B lands.")
sys.exit(0 if (not bad and not ni) else 1)
