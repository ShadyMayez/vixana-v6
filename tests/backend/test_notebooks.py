"""Studio notebooks: files (per user, path safety, trash) and live execution through a real IPython kernel."""

from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytest.importorskip("jupyter_client")
pytest.importorskip("ipykernel")

from backend import auth  # noqa: E402
from backend.notebooks import build_notebook_router  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("VIXANA_AUTH_MODE", "off")
    auth.reset()
    outputs = tmp_path / "outputs"
    (outputs / "run_1").mkdir(parents=True)
    (outputs / "run_1" / "setup.ipynb").write_text(json.dumps(
        {"cells": [], "metadata": {}, "nbformat": 4, "nbformat_minor": 5}))
    app = FastAPI()
    auth.install(app)
    router, pool = build_notebook_router(outputs, tmp_path / "workspaces")
    app.include_router(router, prefix="/studio")
    with TestClient(app) as c:
        yield c
    auth.reset()


def test_create_list_read_save_rename_trash(client, tmp_path):
    made = client.post("/studio/notebooks", json={"name": "Churn study"}).json()
    assert made["path"] == "notebooks/Churn study.ipynb"
    again = client.post("/studio/notebooks", json={"name": "Churn study"}).json()
    assert again["path"] == "notebooks/Churn study 2.ipynb"
    rows = client.get("/studio/notebooks").json()["notebooks"]
    assert {r["path"] for r in rows} >= {"notebooks/Churn study.ipynb", "jobs/run_1/setup.ipynb"}
    nb = client.get("/studio/notebooks/file/notebooks/Churn study.ipynb").json()
    assert "".join(nb["content"]["cells"][0]["source"]).startswith("# Churn study")  # nbformat may split lines
    content = nb["content"]
    content["cells"].append({"cell_type": "code", "id": "abc", "metadata": {}, "source": "1+1", "outputs": [],
                             "execution_count": None})
    assert client.put("/studio/notebooks/file/notebooks/Churn study.ipynb", json={"content": content}).status_code == 200
    bad = client.put("/studio/notebooks/file/notebooks/Churn study.ipynb", json={"content": {"cells": "x"}})
    assert bad.status_code == 422
    renamed = client.post("/studio/notebooks/rename/notebooks/Churn study.ipynb", json={"name": "Churn v2"}).json()
    assert renamed["path"] == "notebooks/Churn v2.ipynb"
    assert client.delete("/studio/notebooks/file/notebooks/Churn v2.ipynb").json() == {"trashed": True}
    trash = list((tmp_path / "workspaces" / "local" / "notebooks" / ".trash").iterdir())
    assert len(trash) == 1  # moved, not deleted


@pytest.mark.parametrize("rel", ["notebooks/../../escape.ipynb", "elsewhere/x.ipynb", "notebooks/x.py"])
def test_path_safety(client, rel):
    assert client.get(f"/studio/notebooks/file/{rel}").status_code in (400, 404)


def _run(ws, cell_id, code, limit=200):
    ws.send_json({"op": "execute", "cell_id": cell_id, "code": code})
    outputs, count = [], None
    for _ in range(limit):
        msg = ws.receive_json()
        if msg.get("cell_id") != cell_id:
            continue
        if msg["type"] == "execute_input":
            count = msg["execution_count"]
        elif msg["type"] == "output":
            outputs.append(msg["output"])
        elif msg["type"] == "done":
            return msg["status"], count, outputs
    raise AssertionError("no done message")


def test_kernel_runs_cells_and_keeps_state(client):
    path = client.post("/studio/notebooks", json={"name": "k"}).json()["path"]
    with client.websocket_connect(f"/studio/notebooks/ws/{path}") as ws:
        for _ in range(20):
            if ws.receive_json() == {"type": "status", "state": "idle"}:
                break
        status, count, outs = _run(ws, "c1", "x = 21\nprint('hello')")
        assert status == "ok" and count == 1
        assert outs == [{"output_type": "stream", "name": "stdout", "text": "hello\n"}]
        status, count, outs = _run(ws, "c2", "x * 2")
        assert status == "ok" and outs[0]["output_type"] == "execute_result"
        assert outs[0]["data"]["text/plain"] == "42"
        status, _, outs = _run(ws, "c3", "1/0")
        assert status == "error" and outs[0]["ename"] == "ZeroDivisionError"
        status, _, outs = _run(ws, "c4", "import pandas as pd\npd.DataFrame({'a': [1, 2]})")
        assert "text/html" in outs[0]["data"]
        ws.send_json({"op": "shutdown"})
    assert client.get("/studio/notebooks/kernels").json()["kernels"] == []


def test_restart_clears_state_and_runs_again(client):
    path = client.post("/studio/notebooks", json={"name": "r"}).json()["path"]
    with client.websocket_connect(f"/studio/notebooks/ws/{path}") as ws:
        for _ in range(20):
            if ws.receive_json() == {"type": "status", "state": "idle"}:
                break
        assert _run(ws, "a", "y = 5")[0] == "ok"
        ws.send_json({"op": "restart"})
        for _ in range(50):
            m = ws.receive_json()
            if m == {"type": "status", "state": "idle"}:
                break
        status, _, outs = _run(ws, "b", "y")
        assert status == "error" and outs[0]["ename"] == "NameError"
        status, _, outs = _run(ws, "c", "import matplotlib.pyplot as plt\nplt.plot([1, 2]); plt.show()")
        assert status == "ok" and any("image/png" in (o.get("data") or {}) for o in outs)
        ws.send_json({"op": "shutdown"})


def test_other_origins_cannot_open_a_kernel(client):
    from starlette.websockets import WebSocketDisconnect

    path = client.post("/studio/notebooks", json={"name": "o"}).json()["path"]
    with pytest.raises(WebSocketDisconnect) as info:
        with client.websocket_connect(f"/studio/notebooks/ws/{path}", headers={"origin": "https://evil.example"}) as ws:
            ws.receive_json()
    assert info.value.code == 4403
    with client.websocket_connect(f"/studio/notebooks/ws/{path}", headers={"origin": "http://testserver"}) as ws:
        assert ws.receive_json()["type"] == "status"  # the server's own page is fine
        ws.send_json({"op": "shutdown"})


def test_dead_kernel_is_reported(client, monkeypatch):
    import backend.notebooks as nbmod

    monkeypatch.setattr(nbmod, "WATCH_SECONDS", 0.3)
    path = client.post("/studio/notebooks", json={"name": "d"}).json()["path"]
    with client.websocket_connect(f"/studio/notebooks/ws/{path}") as ws:
        for _ in range(20):
            if ws.receive_json() == {"type": "status", "state": "idle"}:
                break
        ws.send_json({"op": "execute", "cell_id": "k", "code": "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"})
        seen = []
        for _ in range(100):
            m = ws.receive_json()
            seen.append(m)
            if m.get("type") == "status" and m.get("state") == "dead":
                break
        assert any(m.get("type") == "done" and m.get("status") == "aborted" for m in seen)
        assert seen[-1]["state"] == "dead"


def test_kernel_cap_stops_idle_kernels(client, monkeypatch):
    import backend.notebooks as nbmod

    monkeypatch.setattr(nbmod, "MAX_KERNELS", 1)
    a = client.post("/studio/notebooks", json={"name": "a"}).json()["path"]
    b = client.post("/studio/notebooks", json={"name": "b"}).json()["path"]
    for path in (a, b):  # the second open stops the first (idle, nobody watching)
        with client.websocket_connect(f"/studio/notebooks/ws/{path}") as ws:
            for _ in range(20):
                if ws.receive_json() == {"type": "status", "state": "idle"}:
                    break
    running = [k["path"] for k in client.get("/studio/notebooks/kernels").json()["kernels"]]
    assert running == [b]


def test_new_kernel_after_crash(client, monkeypatch):
    import backend.notebooks as nbmod

    monkeypatch.setattr(nbmod, "WATCH_SECONDS", 0.3)
    path = client.post("/studio/notebooks", json={"name": "c"}).json()["path"]
    with client.websocket_connect(f"/studio/notebooks/ws/{path}") as ws:
        for _ in range(20):
            if ws.receive_json() == {"type": "status", "state": "idle"}:
                break
        ws.send_json({"op": "execute", "cell_id": "k", "code": "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"})
        for _ in range(100):
            m = ws.receive_json()
            if m.get("type") == "status" and m.get("state") == "dead":
                break
        status, _, outs = _run(ws, "after", "print(6 * 7)")
        assert status == "ok" and outs[0]["text"] == "42\n"
        ws.send_json({"op": "shutdown"})
