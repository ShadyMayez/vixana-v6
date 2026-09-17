"""Deterministic in-process brain for orchestration tests."""

from __future__ import annotations

from typing import Any

from backend.brain.v5.context_packet import _digest


class DeterministicMockBrain:
    """Minimal substitute for the injected ``brain.reason`` seam."""

    def reason(self, **kwargs: Any) -> dict[str, Any]:
        """Return a legacy seed, or a replayable scenario seed when explicitly asked.

        The legacy path intentionally remains a literal copy of the historical
        response: several callers use it as a stable lightweight brain seam.
        Scenario progression is supplied by ``role`` and ``slot`` rather than
        inferred from mutable adapter state or invocation order.
        """
        scenario = kwargs.get("scenario")
        if scenario is not None:
            scenario_id, scenario_version = _scenario_identity(scenario)
            structured_input = {
                "scenario_id": scenario_id,
                "scenario_version": scenario_version,
                "task_id": str(kwargs.get("task_id", "")),
                "stage": str(kwargs.get("stage", "")),
                "role": str(kwargs.get("role", "")),
                "profile_id": str(kwargs.get("profile_id", "")),
                "slot": kwargs.get("slot", 0),
            }
            input_digest = _digest(structured_input)
            role = structured_input["role"] or "specialist"
            slot = structured_input["slot"]
            return {
                "hypothesis": f"{role} scenario hypothesis for slot {slot}.",
                "rationale_claims": [{"input_digest": input_digest, "role": role}],
                "proposed_action": f"{role}_deterministic_action_{slot}",
                "tool_requests": [{"request_id": f"mock-noop:{input_digest}", "tool": "mock_noop"}],
                "expected_observation": f"Deterministic observation for {role} slot {slot}.",
                "falsification_test": f"mock_noop fails for {input_digest}.",
                "estimated_cost": "none",
                "risk_flags": [],
                "stop_condition": "The deterministic observation has been received.",
                "confidence": 0.0,
                "scenario_id": scenario_id,
                "scenario_version": scenario_version,
                "input_digest": input_digest,
            }

        # Return the same typed-proposal seed for every legacy call, including max_tokens.
        return {
            "hypothesis": "The deterministic mock requests a no-op observation.",
            "rationale_claims": [],
            "proposed_action": "mock_noop",
            "tool_requests": [{"request_id": "mock-noop", "tool": "mock_noop"}],
            "expected_observation": "A deterministic no-op observation is returned.",
            "falsification_test": "The no-op tool reports a non-succeeded outcome.",
            "estimated_cost": "none",
            "risk_flags": [],
            "stop_condition": "The mock observation has been received.",
            "confidence": 0.0,
        }


def _scenario_identity(scenario: Any) -> tuple[str, str]:
    """Normalise a versioned scenario without depending on ambient state."""
    if isinstance(scenario, dict):
        return str(scenario.get("id", "scenario")), str(scenario.get("version", "1"))
    return str(scenario), "1"
