"""Core nodes (backend/automations/core_nodes.py, ai_nodes.py), expressions, node settings, partial runs and AI
sub-nodes."""

from __future__ import annotations

import json

import pytest

from backend.automations import ai_nodes as AI
from backend.automations import core_nodes as C
from backend.automations import nodes as N
from backend.automations.engine import WorkflowError, execute, validate
from backend.automations.templating import ExpressionError, Scope, evaluate, render

ITEMS = [{"id": 1, "name": "Ann", "plan": "pro", "amount": 30, "tags": ["a", "b"]},
         {"id": 2, "name": "Bob", "plan": "free", "amount": 5, "tags": ["c"]},
         {"id": 3, "name": "Cid", "plan": "pro", "amount": 12, "tags": []}]


def node(nid, ntype, settings=None, disabled=False, **params):
    return {"id": nid, "type": ntype, "name": nid, "x": 0, "y": 0, "params": params, "settings": settings or {},
            "disabled": disabled}


def edge(s, t, port="main", tp=None):
    return {"id": f"{s}-{t}-{port}-{tp}", "source": s, "target": t, "port": port, "target_port": tp}


def flow(nodes, edges):
    return {"id": "wcore", "name": "core", "nodes": nodes, "edges": edges}


def run(wf, tmp_path, **kw):
    return execute(wf, trigger="manual", files_dir=tmp_path, models=N.ModelBox(tmp_path / "out"), **kw)


def start(*more, rows=ITEMS):
    return [node("t", "trigger.manual"), node("rows", "data.manual", rows=json.dumps(rows)), *more]


# ------------------------------------------------------------------------------------------------ expressions
def test_expressions():
    s = Scope({"name": "Ann", "n": 4, "obj": {"a b": [1, 2]}}, 2, {"id": "w", "name": "Flow"}, "r1",
              {"Prev": [{"x": 1}, {"x": 2}, {"x": 3}]})
    assert render("Hi {{ $json.name }}!", s) == "Hi Ann!"
    assert render("{{ $json.n * 2 }}", s) == 8
    assert render("{{ $json.obj['a b'][1] }}", s) == 2
    assert render("{{ $json.name.toUpperCase() }} {{ $json.n > 3 ? 'big' : 'small' }}", s) == "ANN big"
    assert render("{{ $json.n === 4 && !false }}", s) is True
    assert render("{{ $('Prev').item.json.x }}", s) == 3 and render("{{ $workflow.name }}", s) == "Flow"
    assert render("{{ $itemIndex }}", s) == 2 and render("{{ len($json.obj['a b']) }}", s) == 2
    for bad in ("__import__('os')", "$json.__class__.__mro__", "open('/etc/passwd')", "$('Nope').item"):
        with pytest.raises(ExpressionError):
            evaluate(bad, s)


# ------------------------------------------------------------------------------------------------ flow nodes
def test_if_switch_filter(tmp_path):
    cond = [{"left": "{{ $json.plan }}", "operator": "is equal to", "right": "pro"}]
    rules = [{"left": "{{ $json.amount }}", "operator": "is greater than", "right": "20", "output": "big"},
             {"left": "{{ $json.amount }}", "operator": "is greater than", "right": "10", "output": "medium"}]
    wf = flow(start(node("if", "flow.if", conditions=cond),
                    node("sw", "flow.switch", rules=rules, fallback="extra output"),
                    node("f", "flow.filter", conditions=[{"left": "{{ $json.tags }}", "operator": "is not empty",
                                                          "right": ""}])),
              [edge("t", "rows"), edge("rows", "if"), edge("rows", "sw"), edge("rows", "f")])
    record, _ = run(wf, tmp_path)
    nodes = record["nodes"]
    assert record["status"] == "success", record
    assert nodes["if"]["outputs"]["true"]["count"] == 2 and nodes["if"]["outputs"]["false"]["count"] == 1
    assert {k: v["count"] for k, v in nodes["sw"]["outputs"].items()} == {"big": 1, "medium": 1, "fallback": 1}
    assert nodes["f"]["outputs"]["main"]["count"] == 2
    assert N.node_outputs(wf["nodes"][3]) == ["big", "medium", "fallback"]


def test_merge_modes(tmp_path):
    other = node("o", "data.manual", rows=json.dumps([{"id": 1, "city": "Cairo"}, {"id": 9, "city": "Giza"}]))

    def merged(**p):
        wf = flow(start(other, node("m", "flow.merge", **p)),
                  [edge("t", "rows"), edge("t", "o"), edge("rows", "m", tp="a"), edge("o", "m", tp="b")])
        record, answer = run(wf, tmp_path)
        assert record["status"] == "success", record
        return answer

    assert len(merged(mode="append")) == 5
    assert merged(mode="combine by matching fields", field_a="id")["city"].tolist() == ["Cairo"]
    assert len(merged(mode="combine by matching fields", field_a="id", keep="everything")) == 4
    assert merged(mode="combine by position")["city"].tolist() == ["Cairo", "Giza"]
    assert merged(mode="choose branch", branch="b")["city"].tolist() == ["Cairo", "Giza"]


# ------------------------------------------------------------------------------------------------ data nodes
def test_data_transformation_chain(tmp_path):
    wf = flow(start(
        node("set", "data.set", fields=[{"name": "label", "value": "{{ $json.name }}-{{ $json.plan }}"},
                                        {"name": "meta.double", "value": "{{ $json.amount * 2 }}", "type": "number"}]),
        node("ren", "data.rename", pairs=[{"key": "label", "value": "tag"}]),
        node("split", "data.split_out", field="tags", include="all other fields"),
        node("agg", "data.aggregate", fields="tags"),
        node("sum", "data.summarize", group_by="plan", aggregations=[{"aggregation": "sum", "field": "amount"},
                                                                     {"aggregation": "count", "field": "id"}]),
        node("sort", "data.sort", fields=[{"field": "amount", "order": "descending"}]),
        node("lim", "data.limit", max_items=2),
        node("dup", "data.dedupe", compare="selected fields", fields="plan")),
        [edge("t", "rows"), edge("rows", "set"), edge("set", "ren"), edge("ren", "split"), edge("split", "agg"),
         edge("rows", "sum"), edge("rows", "sort"), edge("sort", "lim"), edge("rows", "dup")])
    record, _ = run(wf, tmp_path)
    n = record["nodes"]
    assert record["status"] == "success", record
    first = n["ren"]["outputs"]["main"]["rows"][0]
    assert first["tag"] == "Ann-pro" and first["meta"] == {"double": 60.0} and "label" not in first
    assert n["split"]["outputs"]["main"]["count"] == 3
    assert n["agg"]["outputs"]["main"]["rows"] == [{"tags": ["a", "b", "c"]}]
    sums = {r["plan"]: r["sum_amount"] for r in n["sum"]["outputs"]["main"]["rows"]}
    assert sums == {"pro": 42.0, "free": 5.0}
    assert [r["amount"] for r in n["lim"]["outputs"]["main"]["rows"]] == [30, 12]
    assert n["dup"]["outputs"]["main"]["count"] == 2


def test_compare_datetime_crypto_xml(tmp_path):
    b = node("b", "data.manual", rows=json.dumps([{"id": 1, "name": "Ann", "plan": "pro", "amount": 30, "tags": ["a", "b"]},
                                                  {"id": 2, "name": "Bob", "plan": "pro", "amount": 5, "tags": ["c"]},
                                                  {"id": 4, "name": "Dee"}]))
    wf = flow(start(b, node("cmp", "data.compare", field_a="id"),
                    node("dt", "data.datetime", operation="add", date="2026-01-31", amount=1, unit="days",
                         format="%Y-%m-%d"),
                    node("hash", "data.crypto", action="hash", algorithm="sha256", value="{{ $json.name }}"),
                    node("xml", "data.xml", mode="json to xml", field="name", root="person")),
              [edge("t", "rows"), edge("t", "b"), edge("rows", "cmp", tp="a"), edge("b", "cmp", tp="b"),
               edge("rows", "dt"), edge("rows", "hash"), edge("rows", "xml")])
    record, _ = run(wf, tmp_path)
    n = record["nodes"]
    assert {k: v["count"] for k, v in n["cmp"]["outputs"].items()} == {"in a only": 1, "same": 1, "different": 1,
                                                                        "in b only": 1}
    assert n["dt"]["outputs"]["main"]["rows"][0]["date"] == "2026-02-01"
    import hashlib
    assert n["hash"]["outputs"]["main"]["rows"][0]["data"] == hashlib.sha256(b"Ann").hexdigest()
    assert n["xml"]["outputs"]["main"]["rows"][0]["name"] == "<person>Ann</person>"


def test_code_node_runs_python(tmp_path):
    code = "out = []\nfor item in items:\n    j = item['json']\n    out.append({'id': j['id'], 'big': j['amount'] > 10})\nreturn out"
    each = "return {'twice': json_['amount'] * 2}"
    wf = flow(start(node("code", "data.code", code=code), node("each", "data.code", code=each,
                                                               mode="once for each item"),
                    node("bad", "data.code", code="raise ValueError('nope')")),
              [edge("t", "rows"), edge("rows", "code"), edge("rows", "each"), edge("rows", "bad")])
    record, _ = run(wf, tmp_path)
    n = record["nodes"]
    assert [r["big"] for r in n["code"]["outputs"]["main"]["rows"]] == [True, False, True]
    assert [r["twice"] for r in n["each"]["outputs"]["main"]["rows"]] == [60, 10, 24]
    assert n["bad"]["status"] == "error" and "nope" in n["bad"]["error"]


def test_files_http_command_rss(tmp_path, monkeypatch):
    monkeypatch.setattr(N, "_http", lambda *a: (200, b"<rss><channel><item><title>T</title><link>L</link></item></channel></rss>")
                        if "feed" in a[1] else (200, json.dumps([{"k": 1}, {"k": 2}]).encode()))
    monkeypatch.setattr(C, "_http", N._http)
    wf = flow(start(node("tofile", "file.to", format="csv", path="out/items.csv"),
                    node("fromfile", "file.from", path="{{ $json.file }}"),
                    node("http", "core.http", url="https://api.test/{{ $json.id }}", once=True),
                    node("cmd", "core.command", command="echo hi {{ $json.name }}"),
                    node("rss", "core.rss", url="https://x/feed")),
              [edge("t", "rows"), edge("rows", "tofile"), edge("tofile", "fromfile"), edge("rows", "http"),
               edge("rows", "cmd"), edge("t", "rss")])
    record, _ = run(wf, tmp_path)
    n = record["nodes"]
    assert record["status"] == "success", record
    assert n["tofile"]["outputs"]["main"]["rows"][0]["rows"] == 3 and n["fromfile"]["rows_out"] == 3
    assert n["http"]["outputs"]["main"]["rows"] == [{"k": 1}, {"k": 2}]
    assert n["cmd"]["outputs"]["main"]["rows"][0]["stdout"].strip() == "hi Ann"
    assert n["rss"]["outputs"]["main"]["rows"][0]["title"] == "T"


# ------------------------------------------------------------------------------------------------ settings and partial runs
def test_node_settings(tmp_path):
    fail = [{"left": "{{ $json.nope.deeper }}", "operator": "is equal to", "right": "x"}]
    wf = flow(start(node("stop_cont", "flow.stop", settings={"on_error": "continue"}, message="boom"),
                    node("stop_err", "flow.stop", settings={"on_error": "error_output"}, message="bad {{ $json.name }}"),
                    node("after", "flow.noop"),
                    node("empty", "flow.filter", settings={"always_output": True},
                         conditions=[{"left": "{{ $json.amount }}", "operator": "is greater than", "right": "999"}]),
                    node("once", "data.set", settings={"execute_once": True}, fields=[{"name": "x", "value": "1"}]),
                    node("off", "data.set", disabled=True, fields=[{"name": "y", "value": "1"}])),
              [edge("t", "rows"), edge("rows", "stop_cont"), edge("rows", "stop_err"), edge("stop_err", "after", "error"),
               edge("rows", "empty"), edge("rows", "once"), edge("rows", "off")])
    del fail
    record, _ = run(wf, tmp_path)
    n = record["nodes"]
    assert record["status"] == "success", record
    assert n["stop_cont"]["outputs"]["main"]["rows"][0]["error"] == "boom"
    assert n["after"]["rows_in"] == 3 and n["stop_err"]["outputs"]["error"]["rows"][0]["error"] == "bad Ann"
    assert n["empty"]["outputs"]["main"]["count"] == 1
    assert n["once"]["rows_out"] == 1 and "y" not in n["off"]["outputs"]["main"]["columns"]


def test_execute_step_runs_only_what_is_needed(tmp_path):
    wf = flow(start(node("a", "flow.noop"), node("b", "flow.noop")),
              [edge("t", "rows"), edge("rows", "a"), edge("rows", "b")])
    record, _ = run(wf, tmp_path, until="a")
    assert set(record["nodes"]) == {"t", "rows", "a"} and record["status"] == "success"


# ------------------------------------------------------------------------------------------------ AI
def test_ai_agent_with_attached_model_memory_and_tools(tmp_path, monkeypatch):
    seen = []

    def fake_chat(provider, model, system, messages, tools, call_tool):
        seen.append((provider, model, system, [m["content"] for m in messages], [t["name"] for t in tools]))
        return f"{call_tool('calculator', {'expression': '6 * 7'})} for {messages[-1]['content']}"

    monkeypatch.setattr(AI, "chat", fake_chat)
    rows = [{"chatInput": "hi", "sessionId": "s1"}, {"chatInput": "again", "sessionId": "s1"}]
    nodes = start(node("agent", "ai.agent", system="Be brief"), node("llm", "model.chat", provider="openrouter",
                                                                     model="m1"),
                  node("mem", "memory.window"), node("calculator", "tool.calculator"), rows=rows)
    edges = [edge("t", "rows"), edge("rows", "agent"), edge("llm", "agent", "ai", "model"),
             edge("mem", "agent", "ai", "memory"), edge("calculator", "agent", "ai", "tool")]
    record, answer = run(flow(nodes, edges), tmp_path)
    assert record["status"] == "success", record
    assert answer["output"].tolist() == ["42 for hi", "42 for again"]
    assert seen[0][:3] == ("openrouter", "m1", "Be brief") and seen[0][4] == ["calculator"]
    assert seen[1][3] == ["hi", "42 for hi", "again"]  # the memory carried the first exchange


def test_ai_graph_rules():
    base = start(node("agent", "ai.agent"), node("llm", "model.chat"))
    with pytest.raises(WorkflowError, match="needs a model"):
        validate(flow(base, [edge("t", "rows"), edge("rows", "agent")]))
    with pytest.raises(WorkflowError, match="sub-nodes attach only"):
        validate(flow(base, [edge("t", "rows"), edge("rows", "agent"), edge("llm", "agent")]))
    with pytest.raises(WorkflowError, match="cannot attach"):
        validate(flow(base + [node("calc", "tool.calculator")],
                      [edge("t", "rows"), edge("rows", "agent"), edge("llm", "agent", "ai", "model"),
                       edge("calc", "agent", "ai", "model")]))
    order = validate(flow(base, [edge("t", "rows"), edge("rows", "agent"), edge("llm", "agent", "ai", "model")]))
    assert "llm" not in order


# ------------------------------------------------------------------------------------------------ service features
def _service(tmp_path):
    from backend.automations.service import Automations

    return Automations(tmp_path / "studio", tmp_path / "outputs")


def test_execute_workflow_credentials_and_error_trigger(tmp_path, monkeypatch):
    import os
    import stat
    import time

    svc = _service(tmp_path)
    svc.store.save("local", {"id": "wchild", "name": "child", "active": False, "secret": "s", "edges": [edge("t", "s")],
                             "nodes": [node("t", "trigger.called"),
                                       node("s", "data.set", fields=[{"name": "seen", "value": "{{ $json.name }}!"}])]})
    parent = svc.store.save("local", {"id": "wparent", "name": "parent", "active": False, "secret": "s",
                                      "nodes": start(node("call", "flow.execute", workflow_id="wchild")),
                                      "edges": [edge("t", "rows"), edge("rows", "call")]})
    record, answer = svc.start_run("local", parent, trigger="manual", wait=True)
    assert record["status"] == "success", record
    assert answer["seen"].tolist() == ["Ann!", "Bob!", "Cid!"]
    # credentials: private file, secrets merged, header made for the HTTP node
    svc.store.save_credential("local", "api", "bearer", {"token": "t0k"})
    svc.store.save_credential("local", "api", "bearer", {"token": ""})  # empty keeps the old value
    path = svc.store._cred_path("local")
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600 and svc.store.credential("local", "api")["data"]["token"] == "t0k"
    seen = {}
    monkeypatch.setattr(C, "_http", lambda method, url, headers, body, timeout: (seen.update(headers) or 200, b"{}"))
    caller = svc.store.save("local", {"id": "whttp", "name": "http", "active": False, "secret": "s",
                                      "nodes": start(node("h", "core.http", url="https://x", credential="api", once=True)),
                                      "edges": [edge("t", "rows"), edge("rows", "h")]})
    assert svc.start_run("local", caller, trigger="manual", wait=True)[0]["status"] == "success"
    assert seen["Authorization"] == "Bearer t0k"
    # an error trigger automation runs when another one fails
    svc.store.save("local", {"id": "werr", "name": "on error", "active": True, "secret": "s", "edges": [edge("t", "s")],
                             "nodes": [node("t", "trigger.error"), node("s", "flow.noop")]})
    broken = svc.store.save("local", {"id": "wbroken", "name": "broken", "active": False, "secret": "s",
                                      "nodes": start(node("x", "flow.stop", message="nope")),
                                      "edges": [edge("t", "rows"), edge("rows", "x")]})
    assert svc.start_run("local", broken, trigger="manual", wait=True)[0]["status"] == "error"
    for _ in range(100):
        runs = svc.store.runs("local", "werr")
        if runs and runs[0]["status"] != "running":
            break
        time.sleep(0.05)
    err = svc.store.run("local", "werr", runs[0]["id"])
    assert err["status"] == "success" and err["nodes"]["s"]["outputs"]["main"]["rows"][0]["workflow"]["name"] == "broken"


def test_form_chat_and_execute_step_api(tmp_path, monkeypatch):
    import time

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend import auth
    from backend.automations.router import build_automation_router

    monkeypatch.setenv("VIXANA_AUTOMATIONS", "1")
    monkeypatch.setenv("VIXANA_LEGACY_AUTOMATIONS", "1")  # the old engine's API (off in the app since 6.5)
    monkeypatch.setenv("VIXANA_AUTH_MODE", "google")
    monkeypatch.setenv("VIXANA_AUTH_DB", str(tmp_path / "auth.sqlite3"))
    monkeypatch.setenv("VIXANA_GOOGLE_CLIENT_IDS", "x.apps.googleusercontent.com")
    auth.reset()
    app = FastAPI()
    auth.install(app)
    router, svc = build_automation_router(tmp_path / "studio", tmp_path / "outputs")
    app.include_router(router)
    client = TestClient(app)
    form = svc.store.save("local", {"id": "wform", "name": "form", "active": True, "secret": "fs3cret",
                                    "nodes": [node("t", "trigger.form", title="Join",
                                                   fields=[{"label": "Email", "name": "email", "type": "email",
                                                            "required": True}]), node("n", "flow.noop")],
                                    "edges": [edge("t", "n")]})
    page = client.get("/studio/automations/forms/wform/fs3cret")
    assert page.status_code == 200 and "Join" in page.text and "<script" not in page.text
    assert client.get("/studio/automations/forms/wform/wrong").status_code == 404
    assert client.post("/studio/automations/forms/wform/fs3cret", data={"email": ""}).status_code == 422
    done = client.post("/studio/automations/forms/wform/fs3cret", data={"email": "a@b.c"})
    assert done.status_code == 200 and "Sent" in done.text
    run = svc.store.run("local", "wform", svc.store.runs("local", "wform")[0]["id"])
    assert run["nodes"]["n"]["outputs"]["main"]["rows"][0]["email"] == "a@b.c"
    assert client.get("/studio/automations").status_code == 401  # everything else still needs a session
    auth.reset()
    monkeypatch.setenv("VIXANA_AUTH_MODE", "off")
    auth.reset()
    svc.store.save("local", {"id": "wchat", "name": "chat", "active": False, "secret": "s",
                             "nodes": [node("t", "trigger.chat"),
                                       node("s", "data.set", fields=[{"name": "output", "value": "echo {{ $json.chatInput }}"}])],
                             "edges": [edge("t", "s")]})
    assert client.post("/studio/automations/wchat/chat", json={"message": "hi"}).json()["reply"] == "echo hi"
    started = client.post("/studio/automations/wform/run", json={"until": "t"}).json()
    for _ in range(100):
        rec = client.get(f"/studio/automations/wform/runs/{started['id']}").json()
        if rec["status"] != "running":
            break
        time.sleep(0.05)
    assert set(rec["nodes"]) == {"t"} and rec["until"] == "t"
    auth.reset()
