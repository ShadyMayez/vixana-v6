from backend.runtime.architecture_mode import (
    resolve_architecture_mode,
    is_brain_v2_executor,
    is_hybrid_v3,
    is_legacy_linear,
)


def test_architecture_mode_defaults_to_v5_pipeline(monkeypatch):
    monkeypatch.delenv("VIXANA_ARCHITECTURE_MODE", raising=False)
    result = resolve_architecture_mode(config={})

    assert result.architecture_mode == "v5_pipeline"
    assert result.v5_pipeline_active is True
    assert not result.hybrid_v3_active
    assert not is_hybrid_v3(result)


def test_architecture_mode_env_override(monkeypatch):
    monkeypatch.setenv("VIXANA_ARCHITECTURE_MODE", "legacy_linear")
    monkeypatch.setenv("VIXANA_ALLOW_UNGOVERNED", "1")
    result = resolve_architecture_mode(config={})

    assert result.architecture_mode == "legacy_linear"
    assert result.legacy_linear_active is True
    assert is_legacy_linear(result)


def test_architecture_mode_request_override_wins(monkeypatch):
    monkeypatch.setenv("VIXANA_ARCHITECTURE_MODE", "legacy_linear")
    monkeypatch.setenv("VIXANA_ALLOW_UNGOVERNED", "1")
    result = resolve_architecture_mode(request_values={"architecture_mode": "brain_v2_executor"}, config={})

    assert result.architecture_mode == "brain_v2_executor"
    assert result.brain_v2_executor_active is True
    assert is_brain_v2_executor(result)
