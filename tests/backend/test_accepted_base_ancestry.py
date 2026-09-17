"""The accepted-base check must distinguish "git failed" from "the answer is no".

This defect bit during the Phase 2.5 work: outside a safe.directory context git exits 128
on dubious ownership, and the harness reported that the accepted base was not an ancestor
when it demonstrably was. A check that cannot tell a tool failure from a negative answer
will eventually assert a confident falsehood about governance state.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from backend.accuracy import phase0_harness as PH

REPO = Path(__file__).resolve().parents[2]


class _Result:
    def __init__(self, returncode: int, stderr: str = "") -> None:
        self.returncode = returncode
        self.stderr = stderr
        self.stdout = ""


def _with_exit(monkeypatch, code: int, stderr: str = "") -> list[list[str]]:
    """Record-and-substitute the RESULT, delegating nothing to git.

    The subprocess module object itself is left alone; replacing it aliased the stdlib in
    an earlier package here and broke unrelated callers.
    """
    calls: list[list[str]] = []
    real_run = subprocess.run

    def recording_run(cmd, *args, **kwargs):
        calls.append(list(cmd))
        if list(cmd)[:3] == ["git", "merge-base", "--is-ancestor"]:
            return _Result(code, stderr)
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(PH.subprocess, "run", recording_run)
    return calls


def test_ab1_exit_zero_means_the_base_is_an_ancestor(monkeypatch) -> None:
    calls = _with_exit(monkeypatch, 0)
    PH._require_accepted_base(REPO)
    assert calls and calls[0][:3] == ["git", "merge-base", "--is-ancestor"]


def test_ab2_exit_one_is_the_real_negative_and_keeps_its_message(monkeypatch) -> None:
    _with_exit(monkeypatch, 1)
    with pytest.raises(PH.HarnessBindingError, match="is not an ancestor of this tree"):
        PH._require_accepted_base(REPO)


def test_ab3_any_other_exit_is_not_a_verdict_on_ancestry(monkeypatch) -> None:
    """THE FIX. Exit 128 is git refusing to answer, not git answering 'no'."""
    _with_exit(monkeypatch, 128, "fatal: detected dubious ownership in repository")
    with pytest.raises(PH.AncestryUndeterminable) as excinfo:
        PH._require_accepted_base(REPO)
    message = str(excinfo.value)
    assert "not a verdict on ancestry" in message
    assert "128" in message
    assert "dubious ownership" in message


def test_ab4_the_two_failures_are_distinguishable_types(monkeypatch) -> None:
    """A caller must be able to tell a corrupt repo from a genuine wrong base."""
    _with_exit(monkeypatch, 1)
    with pytest.raises(PH.HarnessBindingError) as negative:
        PH._require_accepted_base(REPO)
    _with_exit(monkeypatch, 128, "boom")
    with pytest.raises(PH.HarnessBindingError) as undeterminable:
        PH._require_accepted_base(REPO)
    assert type(negative.value) is not type(undeterminable.value)
    assert isinstance(undeterminable.value, PH.AncestryUndeterminable)
    assert not isinstance(negative.value, PH.AncestryUndeterminable)


def test_ab5_control_the_real_repository_still_passes() -> None:
    """Unmocked. The accepted base genuinely is an ancestor here."""
    PH._require_accepted_base(REPO)
