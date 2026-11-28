"""Automations (backend/automations): graph checks, every node, the scheduler, the API and its desktop-only switch,
the webhook's way past the sign-in guard, and model nodes on a real fitted Core V5.7.1 model (no refit)."""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import auth
from backend.automations import nodes as N
from backend.automations.engine import WorkflowError, execute, validate
from backend.automations.expressions import ExpressionError, evaluate
from backend.automations.router import build_automation_router
from backend.automations.service import Automations, schedule_due

ROWS = [{"id": 1, "plan": "Basic", "calls": 0, "charge": 20.0}, {"id": 2, "plan": "Premium", "calls": 5, "charge": 90.0},
        {"id": 3, "plan": "Premium", "calls": 2, "charge": 70.0}, {"id": 4, "plan": "Basic", "calls": 7, "charge": 25.0}]


def node(nid, ntype, **params):
    return {"id": nid, "type": ntype, "name": nid, "x": 0, "y": 0, "params": params}


def edge(source, target, port="main", target_port=None):
    return {"id": f"{source}-{target}-{port}", "source": source, "target": target, "port": port,
            "target_port": target_port}


def flow(nodes, edges, **extra):
    return {"id": "wtest", "name": "test", "nodes": nodes, "edges": edges, **extra}


def run(workflow, tmp_path, outputs=None, **kw):
    box = N.ModelBox(outputs or tmp_path / "outputs")
    return execute(workflow, trigger=kw.pop("trigger", "manual"), files_dir=tmp_path, models=box, **kw)


def rows_node(nid="rows"):
    return node(nid, "data.rows", rows=json.dumps(ROWS))


# ------------------------------------------------------------------------------------------------ graph
@pytest.mark.parametrize("nodes,edges,message", [
    ([rows_node()], [], "exactly one trigger"),
    ([node("t", "trigger.manual"), node("t2", "trigger.manual")], [], "only one trigger"),
    ([node("t", "trigger.manual"), node("f", "transform.filter", column="a", operator=">", value="1")], [],
     "nothing connected"),
    ([node("t", "trigger.manual"), node("f", "transform.formula", column="x", expression="")], [edge("t", "f")],
     "Expression is required"),
    ([node("t", "trigger.manual"), node("a", "transform.sort"), node("b", "transform.sort")],
     [edge("t", "a"), edge("a", "b"), edge("b", "a")], "loop"),
    ([node("t", "trigger.manual"), node("a", "transform.sort")], [edge("t", "a", port="true")], "no output"),
    ([node("t", "trigger.manual"), node("a", "trigger.webhook")], [edge("t", "a")], "only one trigger"),
])
def test_validate_refuses_broken_graphs(nodes, edges, message):
    with pytest.raises(WorkflowError, match=message):
        validate(flow(nodes, edges))


def test_validate_orders_by_connection():
    order = validate(flow([node("w", "output.respond"), node("s", "transform.sort"), node("t", "trigger.manual")],
                          [edge("s", "w"), edge("t", "s")]))
    assert order == ["t", "s", "w"]


# ------------------------------------------------------------------------------------------------ nodes
def test_transforms_condition_and_merge(tmp_path):
    wf = flow(
        [node("t", "trigger.manual"), rows_node(),
         node("f", "transform.formula", column="yearly", expression="charge * 12"),
         node("c", "logic.condition", column="calls", operator=">=", value="3"),
         node("hot", "transform.columns", mode="kept", columns="id, yearly", rename="yearly: value"),
         node("cold", "transform.sort", column="charge", descending=True, limit=1),
         node("m", "transform.merge", mode="stack"), node("r", "output.respond")],
        [edge("t", "rows"), edge("rows", "f"), edge("f", "c"), edge("c", "hot", "true"), edge("c", "cold", "false"),
         edge("hot", "m", target_port="a"), edge("cold", "m", target_port="b"), edge("m", "r")])
    record, answer = run(wf, tmp_path)
    assert record["status"] == "success", record
    nodes = record["nodes"]
    assert nodes["c"]["outputs"]["true"]["count"] == 2 and nodes["c"]["outputs"]["false"]["count"] == 2
    assert nodes["hot"]["outputs"]["main"]["columns"] == ["id", "value"]
    assert nodes["cold"]["outputs"]["main"]["rows"][0]["id"] == 3
    assert sorted(answer["id"].tolist()) == [2, 3, 4]
    assert answer.loc[answer["id"] == 2, "value"].item() == 1080.0


def test_empty_branch_is_skipped_and_join_works(tmp_path):
    other = node("o", "data.rows", rows=json.dumps([{"id": 1, "segment": "a"}, {"id": 2, "segment": "b"}]))
    wf = flow([node("t", "trigger.manual"), rows_node(), other,
               node("c", "logic.condition", column="plan", operator="==", value="Enterprise"),
               node("never", "transform.sort"),
               node("j", "transform.merge", mode="join", key="id", how="left"), node("r", "output.respond")],
              [edge("t", "rows"), edge("t", "o"), edge("rows", "c"), edge("c", "never", "true"),
               edge("rows", "j", target_port="a"), edge("o", "j", target_port="b"), edge("j", "r")])
    record, answer = run(wf, tmp_path)
    assert record["nodes"]["never"]["status"] == "skipped"
    assert record["status"] == "success"
    assert answer["segment"].tolist()[:2] == ["a", "b"] and answer["segment"].isna().sum() == 2


def test_failure_blocks_only_the_nodes_after_it(tmp_path):
    wf = flow([node("t", "trigger.manual"), rows_node(),
               node("bad", "transform.filter", column="nope", operator=">", value="1"), node("after", "transform.sort"),
               node("fine", "transform.sort", column="charge")],
              [edge("t", "rows"), edge("rows", "bad"), edge("bad", "after"), edge("rows", "fine")])
    record, _ = run(wf, tmp_path)
    assert record["status"] == "error" and "nope" in record["error"]
    assert record["nodes"]["after"]["status"] == "blocked" and record["nodes"]["fine"]["status"] == "success"


def test_read_and_write_files_with_tokens_and_append(tmp_path):
    src = tmp_path / "in" / "batch7.csv"
    src.parent.mkdir()
    pd.DataFrame(ROWS).to_csv(src, index=False)
    wf = flow([node("t", "trigger.manual"), node("read", "data.read", path=str(src)),
               node("w", "output.write", path="out/{source}-scored.csv", mode="append")],
              [edge("t", "read"), edge("read", "w")])
    for _ in range(2):
        record, _ = run(wf, tmp_path, source_file=str(src))
        assert record["status"] == "success", record
    out = pd.read_csv(tmp_path / "out" / "batch7-scored.csv")
    assert len(out) == 8 and list(out.columns) == ["id", "plan", "calls", "charge"]


def test_expressions_are_safe_and_useful():
    df = pd.DataFrame({"a": [1.0, 4.0], "b c": [2.0, 3.0], "t": ["x", "Y"]})
    assert evaluate("a + `b c`", df).tolist() == [3.0, 7.0]
    assert list(evaluate("where(a > 2, 'big', 'small')", df)) == ["small", "big"]
    assert list(evaluate("'yes' if a > 2 and `b c` < 5 else 'no'", df)) == ["no", "yes"]
    assert evaluate("upper(t)", df).tolist() == ["X", "Y"]
    for bad in ("__import__('os')", "a.__class__", "a[0]", "open('x')", "lambda: 1", "nope + 1"):
        with pytest.raises(ExpressionError):
            evaluate(bad, df)


def test_http_request_and_send(tmp_path, monkeypatch):
    calls = []
    real_http = N._http

    def fake_http(method, url, headers, body, timeout):
        calls.append((method, url, body))
        return 200, json.dumps({"data": {"items": [{"k": 1}, {"k": 2}]}}).encode()

    monkeypatch.setattr(N, "_http", fake_http)
    wf = flow([node("t", "trigger.manual"), node("h", "data.http", url="https://api.example/x", path="data.items"),
               node("s", "output.http", url="https://hook.example/in")], [edge("t", "h"), edge("h", "s")])
    record, answer = run(wf, tmp_path)
    assert record["status"] == "success" and answer["k"].tolist() == [1, 2]
    assert calls[1] == ("POST", "https://hook.example/in", {"rows": [{"k": 1}, {"k": 2}]})
    with pytest.raises(N.NodeError, match="http"):
        real_http("GET", "file:///etc/passwd", "{}", None, 5)


# ------------------------------------------------------------------------------------------------ scheduler
def test_schedule_due():
    now = datetime(2026, 11, 28, 9, 30)
    ts = lambda d: d.timestamp()  # noqa: E731
    assert not schedule_due({"mode": "interval", "minutes": 10}, None, now)
    assert schedule_due({"mode": "interval", "minutes": 10}, ts(now - timedelta(minutes=11)), now)
    assert not schedule_due({"mode": "interval", "minutes": 10}, ts(now - timedelta(minutes=9)), now)
    daily = {"mode": "daily", "at": "08:00"}
    assert schedule_due(daily, ts(now - timedelta(days=1)), now)  # missed while closed: once
    assert not schedule_due(daily, ts(now.replace(hour=8, minute=0, second=5)), now)
    assert not schedule_due({"mode": "daily", "at": "10:00"}, ts(now - timedelta(hours=2)), now)
    assert not schedule_due({"mode": "daily", "at": "25:00"}, 0.0, now)


def _wait_idle(service, wid, seconds=20.0):
    deadline = time.time() + seconds
    while service.running(wid) and time.time() < deadline:
        time.sleep(0.05)


def test_tick_runs_schedules_and_folders(tmp_path):
    service = Automations(tmp_path / "studio", tmp_path / "outputs")
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    sched = service.store.save("local", {
        "id": "wsched", "name": "s", "active": True, "secret": "x",
        "nodes": [node("t", "trigger.schedule", mode="interval", minutes=5), rows_node()], "edges": [edge("t", "rows")]})
    folder = service.store.save("local", {
        "id": "wfold", "name": "f", "active": True, "secret": "y",
        "nodes": [node("t", "trigger.folder", folder=str(inbox), pattern="*.csv"),
                  node("w", "output.write", path=str(tmp_path / "done" / "{source}.csv"))],
        "edges": [edge("t", "w")]})
    t0 = datetime.now()
    assert service.tick(t0) == []  # starts the schedule's clock, notes the folder's files
    pd.DataFrame(ROWS).to_csv(inbox / "a.csv", index=False)
    import os
    os.utime(inbox / "a.csv", (time.time() - 10, time.time() - 10))
    started = service.tick(t0 + timedelta(minutes=6))
    _wait_idle(service, sched["id"])
    assert sorted(started) == ["wfold", "wsched"]
    assert len(pd.read_csv(tmp_path / "done" / "a.csv")) == 4
    assert service.store.runs("local", "wsched")[0]["status"] == "success"
    assert service.tick(t0 + timedelta(minutes=7)) == []  # not due again, the file is not new


# ------------------------------------------------------------------------------------------------ API
@pytest.fixture
def api(tmp_path, monkeypatch):
    def make(enabled=True, mode="off"):
        monkeypatch.setenv("VIXANA_AUTOMATIONS", "1" if enabled else "0")
        monkeypatch.setenv("VIXANA_AUTH_MODE", mode)
        monkeypatch.setenv("VIXANA_AUTH_DB", str(tmp_path / "auth.sqlite3"))
        monkeypatch.setenv("VIXANA_GOOGLE_CLIENT_IDS", "x.apps.googleusercontent.com")
        auth.reset()
        app = FastAPI()
        auth.install(app)
        router, service = build_automation_router(tmp_path / "studio", tmp_path / "outputs")
        app.include_router(router)
        return TestClient(app), service

    yield make
    auth.reset()


def test_api_is_off_unless_the_desktop_turns_it_on(api):
    client, _ = api(enabled=False)
    assert client.get("/studio/automations/status").json()["enabled"] is False
    assert client.get("/studio/automations").status_code == 404
    assert client.post("/studio/automations", json={}).status_code == 404


def test_api_create_run_activate_and_webhook(api):
    client, service = api()
    wf = client.post("/studio/automations", json=flow(
        [node("t", "trigger.manual"), rows_node(), node("f", "transform.filter", column="calls", operator=">", value="1"),
         node("r", "output.respond")], [edge("t", "rows"), edge("rows", "f"), edge("f", "r")])).json()
    wid = wf["id"]
    assert wid != "wtest" and len(wf["secret"]) > 30 and wf["active"] is False
    started = client.post(f"/studio/automations/{wid}/run").json()
    _wait_idle(service, wid)
    record = client.get(f"/studio/automations/{wid}/runs/{started['id']}").json()
    assert record["status"] == "success" and record["nodes"]["f"]["rows_out"] == 3
    assert client.get(f"/studio/automations/{wid}/runs").json()["runs"][0]["id"] == started["id"]
    assert client.get("/studio/automations").json()["automations"][0]["last_run"]["status"] == "success"
    # a manual trigger cannot be switched on; a webhook can
    assert client.put(f"/studio/automations/{wid}", json={**wf, "active": True}).status_code == 422
    wf["nodes"][0] = node("t", "trigger.webhook")
    wf["nodes"][1] = node("rows", "transform.sort")
    saved = client.put(f"/studio/automations/{wid}", json={**wf, "active": True, "secret": "client-chosen"})
    assert saved.status_code == 200 and saved.json()["secret"] == wf["secret"]
    hook = f"/studio/automations/hooks/{wid}/{wf['secret']}"
    answer = client.post(hook, json={"rows": ROWS})
    assert answer.status_code == 200 and [r["id"] for r in answer.json()["rows"]] == [2, 3, 4]
    assert client.post(f"/studio/automations/hooks/{wid}/wrong", json=ROWS).status_code == 404
    assert client.delete(f"/studio/automations/{wid}").json()["deleted"] is True


def test_webhook_passes_the_sign_in_guard_and_nothing_else_does(api):
    client, service = api(mode="google")
    assert client.get("/studio/automations").status_code == 401
    assert client.post("/studio/automations/hooks/wnone/abc", json=ROWS).status_code == 404  # reached the route
    assert client.get("/studio/automations/hooks/wnone/abc").status_code == 401
    assert client.post("/studio/automations/hooks/wnone/abc/extra", json=ROWS).status_code == 401
    service.store.save("local", {"id": "whook", "name": "h", "active": True, "secret": "s3cret",
                                 "nodes": [node("t", "trigger.webhook")], "edges": []})
    assert client.post("/studio/automations/hooks/whook/s3cret", json={"a": 1}).json()["rows"] == [{"a": 1}]


# ------------------------------------------------------------------------------------------------ models
@pytest.fixture(scope="module")
def fitted(tmp_path_factory):
    """Two real Core V5.7.1 models saved the way a Studio experiment saves them: a classifier and a regressor."""
    from backend.automl.vixana_core_v5_7 import VixanaCoreV57Model

    outputs = tmp_path_factory.mktemp("outputs")
    rng = np.random.default_rng(7)
    n = 260
    df = pd.DataFrame({"x1": rng.normal(size=n), "x2": rng.normal(size=n), "shop": rng.choice(["a", "b", "c"], n)})
    df["label"] = np.where(df["x1"] + (df["shop"] == "a") > 0.4, "buy", "skip")
    df["spend"] = 3 * df["x1"] - df["x2"] + rng.normal(scale=0.1, size=n)
    models = {}
    for run_id, target, drop in (("run_cls", "label", "spend"), ("run_reg", "spend", "label")):
        model = VixanaCoreV57Model().fit(df.drop(columns=[drop]), target, budget_seconds=30, seed=1, threads=2)
        run_dir = outputs / run_id
        model.save(run_dir / N.ModelBox.MODEL_FILE)
        (run_dir / "core_v5_7_summary.json").write_text(json.dumps({**model.summary(), "target_col": target,
                                                                    "dataset": "shop.csv"}, default=str))
        models[run_id] = model
    new = df.drop(columns=["label", "spend"]).sample(40, random_state=3).reset_index(drop=True)
    return outputs, models, new


def test_model_nodes_predict_like_the_saved_model_without_refitting(fitted, tmp_path, monkeypatch):
    from backend.automl.vixana_core_v5_7 import VixanaCoreV57Model

    outputs, models, new = fitted
    monkeypatch.setattr(VixanaCoreV57Model, "fit", lambda *a, **k: pytest.fail("a model node refitted"))
    src = tmp_path / "new.csv"
    new.to_csv(src, index=False)
    wf = flow(
        [node("t", "trigger.manual"), node("read", "data.read", path=str(src)),
         {**node("buyer", "model.predict", run_id="run_cls"), "name": "Buyer"},
         node("spend", "model.predict", run_id="run_reg", prefix="spend_"),
         node("again", "model.predict", run_id="run_cls", prefix="chained_", probabilities=False),
         node("both", "transform.merge", mode="side by side"),
         node("w", "output.write", path="scored.csv")],
        [edge("t", "read"), edge("read", "buyer"), edge("read", "spend"),  # two models side by side
         edge("buyer", "again"),  # and one after another
         edge("again", "both", target_port="a"), edge("spend", "both", target_port="b"), edge("both", "w")])
    record, _ = run(wf, tmp_path, outputs=outputs)
    assert record["status"] == "success", record
    out = pd.read_csv(tmp_path / "scored.csv")
    direct = models["run_cls"]
    assert out["buyer_prediction"].tolist() == list(direct.predict(new))
    proba = direct.predict_proba(new)
    for i, cls in enumerate(direct.class_order):
        np.testing.assert_allclose(out[f"buyer_p_{cls}"], proba[:, i], rtol=1e-9)
    assert out["chained_prediction"].tolist() == out["buyer_prediction"].tolist()
    assert "chained_p_buy" not in out.columns
    np.testing.assert_allclose(out["spend_prediction"], models["run_reg"].predict(new), rtol=1e-9)
    assert "spend_p_" not in " ".join(out.columns)
    assert list(out.columns[:3]) == ["x1", "x2", "shop"] and len(out) == len(new)


def test_model_node_missing_columns_and_bad_choices(fitted, tmp_path):
    outputs, _, new = fitted
    rows = node("rows", "data.rows", rows=new.drop(columns=["x2"]).head(5).to_json(orient="records"))
    base = [node("t", "trigger.manual"), rows]
    ok = flow(base + [node("m", "model.predict", run_id="run_cls", prefix="")], [edge("t", "rows"), edge("rows", "m")])
    record, answer = run(ok, tmp_path, outputs=outputs)
    assert record["status"] == "success" and "x2" in " ".join(record["nodes"]["m"]["notes"])
    assert len(answer) == 5 and "prediction" in answer
    strict = flow(base + [node("m", "model.predict", run_id="run_cls", missing="stop")],
                  [edge("t", "rows"), edge("rows", "m")])
    assert "lack" in run(strict, tmp_path, outputs=outputs)[0]["error"]
    for bad in ("run_missing", "../run_cls"):
        wf = flow(base + [node("m", "model.predict", run_id=bad)], [edge("t", "rows"), edge("rows", "m")])
        assert run(wf, tmp_path, outputs=outputs)[0]["status"] == "error"
    listed = N.experiments(outputs)
    assert {e["run_id"] for e in listed} == {"run_cls", "run_reg"}
    cls = next(e for e in listed if e["run_id"] == "run_cls")
    assert cls["target"] == "label" and cls["metric"] == "roc_auc" and cls["higher_is_better"] and cls["score"]


def test_the_studio_tests_use_the_current_catalog():
    """vixana/src/fixtures/automation-catalog.json is the catalog the editor's tests run against; rewrite it with
    python -c "import json; from backend.automations.nodes import CATALOG; print(json.dumps({'nodes': CATALOG}, indent=1))"
    whenever a node type changes."""
    fixture = Path(__file__).resolve().parents[2] / "vixana" / "src" / "fixtures" / "automation-catalog.json"
    assert json.loads(fixture.read_text()) == json.loads(json.dumps({"nodes": N.CATALOG}))


def test_webhook_calls_may_overlap_but_other_runs_may_not(tmp_path):
    service = Automations(tmp_path / "studio", tmp_path / "outputs")
    wf = service.store.save("local", {"id": "wover", "name": "o", "active": True, "secret": "s",
                                      "nodes": [node("t", "trigger.webhook")], "edges": []})
    service._busy.add("wover")  # a run is going
    record, _ = service.start_run("local", wf, trigger="webhook", rows=pd.DataFrame(ROWS), wait=True)
    assert record["status"] == "success"
    with pytest.raises(RuntimeError):
        service.start_run("local", wf, trigger="manual", wait=True)
