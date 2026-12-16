"""The Studio overhaul: real downloads, the coding agent's workspace tools, the projects list, the workflows the Data
section lists, and the editor's look settings."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import subprocess
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.main as main_module
from backend.assistant.tools import TOOLS, ToolContext, ToolError, call_tool, tools_for
from backend.n8n.runtime import N8n
from backend.studio_api import build_studio_router, safe_filename, unique_path
from backend.vscode import runtime as vs_runtime
from backend.vscode.projects import Projects


# ------------------------------------------------------------------------------------------------ downloads
def test_run_files_download_as_attachments_with_their_own_name(tmp_path, monkeypatch):
    monkeypatch.setattr(main_module, "OUTPUTS_DIR", tmp_path)
    run = tmp_path / "run_dl"
    (run / "model").mkdir(parents=True)
    (run / "model" / "m.pkl").write_bytes(b"\x80\x04model")
    (run / "metrics.json").write_text("{}")
    client = TestClient(main_module.app)
    r = client.get("/download/run_dl/model/m.pkl")
    assert r.status_code == 200 and r.content == b"\x80\x04model"
    assert "attachment" in r.headers["content-disposition"] and 'filename="m.pkl"' in r.headers["content-disposition"]
    assert client.get("/download/run_dl/metrics.json").headers["content-disposition"].startswith("attachment")
    assert client.get("/download/run_dl/model").status_code == 404  # a folder is not a file
    assert client.get("/download/run_dl/nope.csv").status_code == 404
    assert client.get("/download/run_dl/../run_dl/metrics.json").status_code in (200, 400, 404)
    assert client.get("/download/run_dl/%2e%2e/%2e%2e/etc/passwd").status_code in (400, 404)


def _studio(tmp_path):
    app = FastAPI()
    router, _ = build_studio_router(runs={}, outputs_dir=tmp_path, repo_root=tmp_path, list_files=lambda p: [], registry=None)
    app.include_router(router)
    return TestClient(app)


def test_desktop_save_keeps_the_file_in_downloads_and_never_overwrites(tmp_path, monkeypatch):
    monkeypatch.setenv("VIXANA_DOWNLOADS_DIR", str(tmp_path / "Downloads"))
    client = _studio(tmp_path)
    first = client.post("/studio/downloads/save", params={"name": "leaderboard.csv"}, content=b"a,b\n1,2\n")
    second = client.post("/studio/downloads/save", params={"name": "leaderboard.csv"}, content=b"other")
    assert first.status_code == 200 and second.status_code == 200
    assert Path(first.json()["path"]).read_bytes() == b"a,b\n1,2\n"
    assert Path(second.json()["path"]).name == "leaderboard (2).csv"
    assert Path(first.json()["path"]).read_bytes() == b"a,b\n1,2\n"  # the first stays as it was
    # a hostile name stays inside the folder
    evil = client.post("/studio/downloads/save", params={"name": "../../etc/passwd"}, content=b"x")
    assert Path(evil.json()["path"]).parent == tmp_path / "Downloads" and evil.json()["name"] == "passwd"


def test_filenames_are_made_safe():
    assert safe_filename("a/b\\c.txt") == "c.txt"
    assert safe_filename("..") == "download"
    assert safe_filename('na<me>:"x".csv') == "na_me___x_.csv"
    assert unique_path(Path("/nonexistent-folder"), "x.csv") == Path("/nonexistent-folder/x.csv")


def test_reveal_only_opens_inside_downloads(tmp_path, monkeypatch):
    monkeypatch.setenv("VIXANA_DOWNLOADS_DIR", str(tmp_path / "Downloads"))
    opened = []
    monkeypatch.setattr("backend.studio_api.reveal", lambda p: opened.append(p) or True)
    client = _studio(tmp_path)
    saved = client.post("/studio/downloads/save", params={"name": "m.json"}, content=b"{}").json()
    assert client.post("/studio/downloads/reveal", json={"path": saved["path"]}).json() == {"opened": True}
    assert client.post("/studio/downloads/reveal", json={"path": "/etc/passwd"}).status_code == 400
    assert len(opened) == 1


# ------------------------------------------------------------------------------------------------ coding agent
@pytest.fixture()
def ws(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    (tmp_path / ".env").write_text("TOKEN=secret\n")
    return ToolContext("code", "u", str(tmp_path), workspace=tmp_path)


def run(ctx, name, **args):
    return asyncio.run(call_tool(ctx, name, args))


def test_the_code_context_has_its_own_tools_and_risks():
    names = {t.name: t.risk for t in tools_for("code")}
    assert names["read_file"] == "read" and names["edit_file"] == "edit"
    assert names["run_command"] == "run" and names["delete_file"] == "run"  # these wait for Approve in Ask mode
    common = {t.name for t in tools_for("code") if t.context == "common"}  # the Vixana Agent's tools are in every chat
    assert not ({t.name for t in tools_for("notebook")} & set(names)) - common
    assert "run_command" in TOOLS


def test_edit_shows_a_diff_and_must_match_exactly_once(ws):
    out = run(ws, "edit_file", path="src/calc.py", old="a - b", new="a + b")
    assert "-    return a - b" in out and "+    return a + b" in out
    assert (Path(ws.workspace) / "src" / "calc.py").read_text().endswith("a + b\n")
    with pytest.raises(ToolError, match="not found"):
        run(ws, "edit_file", path="src/calc.py", old="a - b", new="x")
    (Path(ws.workspace) / "dup.txt").write_text("x\nx\n")
    with pytest.raises(ToolError, match="matches 2 places"):
        run(ws, "edit_file", path="dup.txt", old="x", new="y")
    assert "y\ny" in (Path(ws.workspace) / "dup.txt").read_text() or run(ws, "edit_file", path="dup.txt", old="x", new="y", replace_all=True)


def test_paths_cannot_leave_the_project_or_touch_git_and_secrets(ws, tmp_path):
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("nope")
    for bad in ("../outside.txt", str(outside), "src/../../outside.txt"):
        with pytest.raises(ToolError, match="outside the project"):
            run(ws, "read_file", path=bad)
    (Path(ws.workspace) / "link").symlink_to(outside)
    with pytest.raises(ToolError, match="outside the project"):
        run(ws, "read_file", path="link")
    (Path(ws.workspace) / ".git").mkdir()
    with pytest.raises(ToolError, match=".git"):
        run(ws, "write_file", path=".git/config", content="x")
    with pytest.raises(ToolError, match="secrets"):
        run(ws, "write_file", path=".env", content="TOKEN=1")
    with pytest.raises(ToolError, match="secrets"):
        run(ws, "edit_file", path=".env", old="secret", new="x")


def test_write_read_search_overview_and_commands(ws):
    assert "Created notes.md" in run(ws, "write_file", path="notes.md", content="# hi\nthere\n")
    assert "2 lines" in run(ws, "read_file", path="notes.md") and "    2  there" in run(ws, "read_file", path="notes.md")
    assert "notes.md:2" in run(ws, "search_files", query="there")
    assert run(ws, "search_files", query="zzzz-none") == "No matches."
    assert "src/calc.py" in run(ws, "workspace_overview") or "calc.py" in run(ws, "workspace_overview")
    out = run(ws, "run_command", command="echo hello && exit 3")
    assert out.startswith("exit code 3") and "hello" in out
    with pytest.raises(ToolError, match="past 1 seconds"):
        run(ws, "run_command", command="sleep 5", timeout_seconds=1)
    assert "Deleted notes.md" in run(ws, "delete_file", path="notes.md")
    with pytest.raises(ToolError, match="argument"):
        run(ws, "read_file")  # missing path


def test_commands_do_not_see_vixana_secrets(ws, monkeypatch):
    monkeypatch.setenv("VIXANA_SECRET_KEY", "leak")
    monkeypatch.setenv("SOME_API_TOKEN", "leak")
    monkeypatch.setenv("OPENAI_API_KEY", "leak")
    monkeypatch.setenv("GITHUB_PASSWORD", "leak")
    monkeypatch.setenv("VIXANA_PLAIN", "ok")
    out = run(ws, "run_command", command="env")
    assert "leak" not in out and "PATH=" in out


def test_a_coding_chat_needs_a_real_folder_inside_home(tmp_path, monkeypatch):
    from fastapi import HTTPException

    from backend.assistant.router import workspace_folder

    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "proj").mkdir()
    (tmp_path / ".ssh").mkdir()
    assert workspace_folder(str(tmp_path / "proj")) == (tmp_path / "proj").resolve()
    for bad in (str(tmp_path), str(tmp_path / ".ssh"), "/etc", str(tmp_path / "missing")):
        with pytest.raises(HTTPException):
            workspace_folder(bad)


# ------------------------------------------------------------------------------------------------ projects
def git_init(path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "remote", "add", "origin", "https://user:tok3n@github.com/me/app.git"], check=True)


def test_projects_are_remembered_with_git_details_and_survive_a_missing_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    app, other = tmp_path / "home" / "app", tmp_path / "home" / "other"
    app.mkdir(), other.mkdir()
    git_init(app)
    p = Projects(tmp_path / "vscode", tmp_path / "home" / "Vixana Projects")
    p.touch(other, opened=False)
    p.touch(app)
    listing = p.list()
    first = next(x for x in listing if x["name"] == "app")
    assert first["git"] and first["branch"] and first["opened"]
    assert first["remote"] == "https://github.com/me/app.git"  # no token in the address
    assert next(x for x in listing if x["name"] == "other")["git"] is False
    assert [x["name"] for x in listing][0] == "app"  # the most recently opened first
    assert Projects(tmp_path / "vscode", tmp_path).list()[0]["path"]  # kept on disk
    other.rmdir()
    assert next(x for x in p.list() if x["name"] == "other")["exists"] is False
    assert p.remove(str(other)) is True and all(x["name"] != "other" for x in p.list())
    with pytest.raises(ValueError):
        p.touch(tmp_path / "home")  # not the whole home folder
    with pytest.raises(ValueError):
        p.touch(tmp_path / "nowhere")


def test_folder_browser_lists_folders_without_hidden_ones(tmp_path):
    (tmp_path / "a").mkdir(), (tmp_path / ".hidden").mkdir(), (tmp_path / "file.txt").write_text("x")
    git_init(tmp_path / "a")
    out = Projects.browse(str(tmp_path))
    assert [f["name"] for f in out["folders"]] == ["a"] and out["folders"][0]["git"] is True
    assert out["parent"] == str(tmp_path.parent)


def test_clone_only_accepts_repository_addresses(tmp_path):
    p = Projects(tmp_path / "vscode", tmp_path / "proj")
    for bad in ("file:///etc", "--upload-pack=evil", "https://example.com/x y", "ext::sh -c id", "http://github.com/a/b"):
        with pytest.raises(ValueError):
            p.clone(bad)


# ------------------------------------------------------------------------------------------------ automations list
def test_the_workflows_n8n_holds_are_listed_even_when_n8n_is_stopped(tmp_path):
    db = tmp_path / "data" / ".n8n" / "database.sqlite"
    db.parent.mkdir(parents=True)
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE workflow_entity (id TEXT, name TEXT, active INT, createdAt TEXT, updatedAt TEXT, nodes TEXT, isArchived INT)")
    con.executemany("INSERT INTO workflow_entity VALUES (?,?,?,?,?,?,?)", [
        ("a1", "Score leads", 1, "2026-12-01 01:00:00.000", "2026-12-14 10:00:00.000", json.dumps([{}, {}, {}]), 0),
        ("b2", "Old one", 0, "2026-11-01 01:00:00.000", "2026-11-02 10:00:00.000", "[]", 0),
        ("c3", "Archived", 0, "2026-11-01 01:00:00.000", "2026-11-02 10:00:00.000", "[]", 1),
    ])
    con.commit(), con.close()
    n8n = N8n(tmp_path)
    found = n8n.stored_workflows()
    assert [w["name"] for w in found] == ["Score leads", "Old one"]  # newest first, archived left out
    assert found[0]["nodes"] == 3 and found[0]["active"] is True
    assert N8n(tmp_path / "empty").stored_workflows() == []


# ------------------------------------------------------------------------------------------------ editor look
def test_editor_look_is_written_once_per_version_and_the_theme_follows_the_app(tmp_path):
    code = vs_runtime.VsCode(tmp_path)
    settings = tmp_path / "data" / "User" / "settings.json"
    code._settings("dark")
    data = json.loads(settings.read_text())
    assert data["workbench.colorTheme"] == vs_runtime.DARK
    assert data["window.commandCenter"] is False and "[Light Modern]" in data["workbench.colorCustomizations"] and "[Default Dark Modern]" in data["workbench.colorCustomizations"]
    data["editor.fontSize"] = 17  # the user's own choice stays
    settings.write_text(json.dumps(data))
    code._settings("light")
    again = json.loads(settings.read_text())
    assert again["editor.fontSize"] == 17 and again["workbench.colorTheme"] == vs_runtime.LIGHT
    settings.write_text("{ // the user's file with comments\n}")
    code._settings("dark")  # left alone rather than broken
    assert settings.read_text().startswith("{ //")
