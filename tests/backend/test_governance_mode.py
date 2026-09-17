from backend.brain.governance_mode import governance_mode_label, resolve_governance_mode
from backend.brain.controller import BrainV2Controller, BrainV2ControllerServices


def test_governance_mode_defaults_true(monkeypatch) -> None:
    monkeypatch.delenv("VIXANA_BRAIN_V2_GOVERNANCE_MODE", raising=False)

    assert resolve_governance_mode({}, default=True) is True
    assert governance_mode_label(True) == "On"
    assert governance_mode_label(False) == "Off"


def test_governance_mode_env_false_disables(monkeypatch) -> None:
    monkeypatch.setenv("VIXANA_BRAIN_V2_GOVERNANCE_MODE", "false")

    assert resolve_governance_mode({}, default=True) is False


def test_governance_mode_request_true_overrides_env_false(monkeypatch) -> None:
    monkeypatch.setenv("VIXANA_BRAIN_V2_GOVERNANCE_MODE", "false")

    assert resolve_governance_mode({"governance_mode": True}, default=True) is True
    assert resolve_governance_mode({"governanceMode": "on"}, default=True) is True
    assert resolve_governance_mode({"brain_v2_governance_mode": "yes"}, default=True) is True
    assert resolve_governance_mode({"enable_governance": "1"}, default=True) is True


def test_governance_mode_request_false_disables(monkeypatch) -> None:
    monkeypatch.delenv("VIXANA_BRAIN_V2_GOVERNANCE_MODE", raising=False)

    assert resolve_governance_mode({"governance_mode": False}, default=True) is False
    assert resolve_governance_mode({"governanceMode": "off"}, default=True) is False
    assert resolve_governance_mode({"brain_v2_governance_mode": "no"}, default=True) is False
    assert resolve_governance_mode({"enable_governance": "0"}, default=True) is False


def test_governance_mode_bad_value_falls_back(monkeypatch) -> None:
    monkeypatch.delenv("VIXANA_BRAIN_V2_GOVERNANCE_MODE", raising=False)

    assert resolve_governance_mode({"governance_mode": "maybe"}, default=True) is True
    assert resolve_governance_mode({"governance_mode": "maybe"}, default=False) is False


def test_governance_mode_off_skips_heavy_chain(monkeypatch, tmp_path) -> None:
    def explode_if_called(*args, **kwargs):  # pragma: no cover - failure path
        raise AssertionError("governance helper should not run when governance mode is off")

    monkeypatch.setattr("backend.brain.controller.run_context_loop_governance", explode_if_called)
    traces: list[dict] = []
    services = BrainV2ControllerServices(
        get_state=lambda run_id: {},
        set_stage=lambda *args, **kwargs: None,
        push_message=lambda *args, **kwargs: None,
        sync_run_fields=lambda *args, **kwargs: None,
        append_trace_event=lambda run_id, run_dir, event, **payload: traces.append({"event": event, **payload}),
        promote_best_result=lambda *args, **kwargs: False,
        output_dir=tmp_path,
        data_dir=tmp_path,
        skills_dir=tmp_path,
        save_json=lambda *args, **kwargs: None,
        create_results_bundle=lambda *args, **kwargs: "",
        write_run_markdown=lambda *args, **kwargs: "",
    )
    state = {"governance_mode": False}

    summary = BrainV2Controller(services)._record_context_loop_governance(
        "run_test",
        tmp_path,
        state,
        checkpoint="before_stage_2_modeling",
        context={},
    )

    assert summary["decision"] == "governance_mode_off"
    assert state["context_loop_governance"]["before_stage_2_modeling"]["governance_mode"] is False
    assert traces[-1]["event"] == "context_loop_governance_skipped"
