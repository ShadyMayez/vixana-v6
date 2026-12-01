"""backend.serve runs the API's startup and shutdown handlers. The API is mounted under /api, and a mounted app gets
no lifespan events of its own, so before 6.3 the automation scheduler never started and notebook kernels were not
stopped on shutdown."""

from __future__ import annotations

from starlette.testclient import TestClient


def test_serve_runs_the_api_startup_and_shutdown(monkeypatch):
    monkeypatch.setenv("VIXANA_AUTOMATIONS", "1")
    monkeypatch.setenv("VIXANA_N8N_AUTOSTART", "0")  # never install or start a real n8n in tests
    monkeypatch.setenv("VIXANA_LEGACY_AUTOMATIONS", "1")  # the old engine's scheduler starts only when asked for
    import backend.main as main_module
    from backend import serve

    calls: list[str] = []
    monkeypatch.setattr(main_module.AUTOMATIONS, "start", lambda: calls.append("start"))
    monkeypatch.setattr(main_module.AUTOMATIONS, "stop", lambda: calls.append("stop"))
    with TestClient(serve.build_app()) as client:
        assert client.get("/healthz").json()["ok"] is True
        assert calls == ["start"]
    assert calls == ["start", "stop"]


def test_the_old_engine_stays_off_and_n8n_stops_with_the_api(monkeypatch):
    """Automations run on n8n since 6.5: the old scheduler does not start, and n8n is stopped at shutdown."""
    monkeypatch.setenv("VIXANA_AUTOMATIONS", "1")
    monkeypatch.setenv("VIXANA_N8N_AUTOSTART", "0")  # never install or start a real n8n in tests
    monkeypatch.delenv("VIXANA_LEGACY_AUTOMATIONS", raising=False)
    import backend.main as main_module
    from backend import serve

    calls: list[str] = []
    monkeypatch.setattr(main_module.AUTOMATIONS, "start", lambda: calls.append("start"))
    monkeypatch.setattr(main_module.AUTOMATIONS, "stop", lambda: calls.append("stop"))
    monkeypatch.setattr(main_module.N8N, "stop", lambda: calls.append("n8n stop"))
    with TestClient(serve.build_app()) as client:
        assert client.get("/healthz").json()["ok"] is True
        assert client.get("/n8n/").status_code in (401, 503)  # not reachable without a session, or not running
        assert calls == []
    assert calls == ["stop", "n8n stop"]
