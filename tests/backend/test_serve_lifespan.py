"""backend.serve runs the API's startup and shutdown handlers. The API is mounted under /api, and a mounted app gets
no lifespan events of its own, so before 6.3 the automation scheduler never started and notebook kernels were not
stopped on shutdown."""

from __future__ import annotations

from starlette.testclient import TestClient


def test_serve_runs_the_api_startup_and_shutdown(monkeypatch):
    monkeypatch.setenv("VIXANA_AUTOMATIONS", "1")
    import backend.main as main_module
    from backend import serve

    calls: list[str] = []
    monkeypatch.setattr(main_module.AUTOMATIONS, "start", lambda: calls.append("start"))
    monkeypatch.setattr(main_module.AUTOMATIONS, "stop", lambda: calls.append("stop"))
    with TestClient(serve.build_app()) as client:
        assert client.get("/healthz").json()["ok"] is True
        assert calls == ["start"]
    assert calls == ["start", "stop"]
