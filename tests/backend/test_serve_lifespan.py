"""backend.serve runs the API's startup and shutdown handlers. The API is mounted under /api, and a mounted app gets
no lifespan events of its own, so before 6.3 the automation scheduler never started and notebook kernels were not
stopped on shutdown."""

from __future__ import annotations

import sys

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


def test_background_settings_autostart_and_shutdown_token(tmp_path, monkeypatch):
    """The desktop backend can keep running after the window closes; start-at-login writes an autostart entry; only the
    app (its token, from this computer) may stop a running backend."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend import desktop

    monkeypatch.setenv("VIXANA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("VIXANA_APP_EXE", "/opt/Vixana/AppRun")
    monkeypatch.setenv("VIXANA_PYTHON", "/opt/py")
    assert desktop.settings() == {"keep_running": True, "start_at_login": False}  # on by default
    app = FastAPI()
    app.include_router(desktop.build_router())
    client = TestClient(app, client=("127.0.0.1", 5000))
    out = client.put("/studio/desktop/background", json={"keep_running": False, "start_at_login": True}).json()
    assert out["keep_running"] is False and out["start_at_login"] is True
    entry = tmp_path / "cfg" / "autostart" / "vixana-background.desktop"
    if sys.platform.startswith("linux"):
        assert "Exec=env VIXANA_PYTHON=/opt/py /opt/Vixana/AppRun --background" in entry.read_text()
        client.put("/studio/desktop/background", json={"start_at_login": False})
        assert not entry.exists()
    stopped = []
    monkeypatch.setattr(desktop, "stop_soon", lambda: stopped.append(1))
    assert client.post("/studio/desktop/shutdown").status_code == 403
    assert client.post("/studio/desktop/shutdown", headers={"X-Vixana-Desktop-Token": desktop.TOKEN}).status_code == 200
    assert stopped == [1]
    elsewhere = TestClient(app, client=("10.0.0.9", 5000))
    assert elsewhere.post("/studio/desktop/shutdown", headers={"X-Vixana-Desktop-Token": desktop.TOKEN}).status_code == 403
