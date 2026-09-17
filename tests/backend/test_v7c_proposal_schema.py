"""V-7c proposal schema — parameterised Linear must be REFUSED, not quietly absorbed.

⛔ THE POINT IS THE DISTINCTION, NOT THE ABSENCE. Three different things all end with
"the proposal is not evaluated", and a test that only asserts absence cannot tell them
apart:

    Linear {"C": 2}   SCHEMA_REFUSED   the gate rejected it
    Linear {}         admitted here, then structurally deduplicated by the RUNNER
                      because it is byte-identical to the listed `linear`
    ExtraTrees {...}  admitted and evaluated

`_estimator` builds Linear by IGNORING params, so a parameterised Linear would be
structurally novel and behaviourally identical — the exact rename the frozen N-2
rejects. Defence in depth: the schema refuses what is known meaningless for that
family, and N-2 remains the behavioural guard for proposals that are otherwise
admissible. Neither substitutes for the other and neither may be weakened.
"""
from __future__ import annotations

import json

import pytest

from backend.brain.v5 import v6_arms, v7c_proposal


def _response(*entries: dict) -> str:
    return json.dumps({"proposals": list(entries)})


def test_parameterised_linear_is_schema_refused_not_dropped():
    """The refusal is TYPED and CARRIES A REASON — not a silent drop."""
    parsed = v7c_proposal.parse_response(
        _response({"family": "Linear", "params": {"C": 2.0}}))

    assert parsed["proposals"] == [], "a parameterised Linear must never be admitted"
    assert len(parsed["refusals"]) == 1
    refusal = parsed["refusals"][0]
    assert refusal["disposition"] == v7c_proposal.DISPOSITION_SCHEMA_REFUSED
    assert refusal["family"] == "Linear"
    assert refusal["params"] == {"C": 2.0}
    # the reason must say WHY, so the record is readable without re-deriving the rule
    assert "accepts no parameters" in refusal["reason"]


def test_schema_refusal_is_distinguishable_from_structural_duplication():
    """⛔ A REFUSAL AND A DEDUP ARE DIFFERENT FINDINGS AND MUST NOT MERGE.

    `Linear {}` is schema-ADMISSIBLE. It is excluded later, by the runner, for a
    different reason: it is byte-identical to the listed `linear`. If both collapsed
    into one disposition, "the gate rejected it" and "the model repeated the list back
    to us" would be indistinguishable — and the second is the behaviour V-7 found in
    the six-role team, which is a finding worth keeping visible.
    """
    admissible = v7c_proposal.parse_response(
        _response({"family": "Linear", "params": {}}))
    assert len(admissible["proposals"]) == 1
    assert admissible["refusals"] == []
    assert admissible["proposals"][0]["family"] == "Linear"

    # ...and it is the RUNNER's structural dedup that excludes it, against the frozen space
    listed = {(c["family"], json.dumps(c["params"], sort_keys=True))
              for c in v6_arms._CANDIDATE_SPACE}
    proposal = admissible["proposals"][0]
    assert (proposal["family"], json.dumps(proposal["params"], sort_keys=True)) in listed

    refused = v7c_proposal.parse_response(
        _response({"family": "Linear", "params": {"C": 2.0}}))
    assert refused["refusals"][0]["disposition"] == v7c_proposal.DISPOSITION_SCHEMA_REFUSED


def test_parameterised_linear_never_reaches_the_estimator():
    """The end-to-end consequence: it cannot be built, so it cannot be evaluated."""
    with pytest.raises(v7c_proposal.ProposalError, match="accepts no parameters"):
        v7c_proposal._validate("Linear", {"C": 2.0})


def test_linear_schema_is_empty_because_the_estimator_ignores_params():
    """⛔ DERIVED, NOT TRANSCRIBED. If _estimator ever starts honouring Linear params
    this assertion is the thing that notices, rather than a silently over-strict gate.
    """
    assert v7c_proposal._PARAM_SCHEMA["Linear"] == {}
    import inspect
    source = inspect.getsource(v6_arms._estimator)
    linear_branch = source.split('if family == "Linear":')[1]
    assert "params" not in linear_branch, (
        "v6_arms._estimator now references params on the Linear branch; the empty "
        "Linear schema is no longer justified and must be revisited"
    )


def test_refusal_does_not_disturb_admissible_proposals_in_the_same_response():
    """One bad entry must not take the good ones with it, nor the reverse."""
    parsed = v7c_proposal.parse_response(_response(
        {"family": "Linear", "params": {"C": 2.0}},
        {"family": "ExtraTrees", "params": {"n_estimators": 120, "min_samples_leaf": 8}},
        {"family": "XGBoost", "params": {}},
        "not an object",
    ))
    assert [p["family"] for p in parsed["proposals"]] == ["ExtraTrees"]
    dispositions = sorted(r["disposition"] for r in parsed["refusals"])
    assert dispositions == [
        v7c_proposal.DISPOSITION_MALFORMED_ENTRY,
        v7c_proposal.DISPOSITION_SCHEMA_REFUSED,
        v7c_proposal.DISPOSITION_SCHEMA_REFUSED,
    ]


def test_parse_proposals_signature_is_unchanged_for_provenance():
    """⛔ N7-X CLAUSE 5 RE-PARSES PERSISTED BYTES WITH THIS FUNCTION. Widening the
    parser to report refusals must not change what provenance verification sees.
    """
    text = _response(
        {"family": "Linear", "params": {"C": 2.0}},
        {"family": "ExtraTrees", "params": {"n_estimators": 120, "min_samples_leaf": 8}},
    )
    proposals = v7c_proposal.parse_proposals(text)
    assert isinstance(proposals, list)
    assert proposals == v7c_proposal.parse_response(text)["proposals"]
    # pure: the same bytes give the same ids every time
    assert ([p["candidate_id"] for p in proposals]
            == [p["candidate_id"] for p in v7c_proposal.parse_proposals(text)])
