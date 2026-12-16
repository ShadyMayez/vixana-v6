"""Phase 2 of the Vixana Agent: finding data, starting experiments, role agents, skill packs."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.assistant import roles, scout_ops, skill_packs
from backend.assistant.tools import TOOLS, ToolContext, ToolError, call_tool, tools_for


def run(ctx, tool, **args):
    return asyncio.run(call_tool(ctx, tool, args))


# ------------------------------------------------------------------------------------------------ safe downloads
def test_only_public_https_addresses_can_be_fetched(monkeypatch):
    monkeypatch.setattr(scout_ops, "public_host", lambda h: h == "huggingface.co")
    assert scout_ops.check_url("https://huggingface.co/datasets/x/resolve/main/a.csv")
    for bad in ("http://huggingface.co/a.csv", "https://127.0.0.1/a.csv", "https://evil.example/a.csv", "file:///etc/passwd",
                "https://user:pw@huggingface.co/a.csv", "ftp://huggingface.co/a.csv"):
        with pytest.raises(ToolError):
            scout_ops.check_url(bad)


def test_private_and_loopback_hosts_are_not_public():
    assert not scout_ops.public_host("localhost")
    assert not scout_ops.public_host("127.0.0.1")
    assert not scout_ops.public_host("169.254.169.254")
    assert not scout_ops.public_host("this-host-does-not-exist.invalid")


def test_search_returns_table_files_with_license_and_skips_the_rest(monkeypatch):
    rows = [{"id": "me/heart", "downloads": 90, "tags": ["license:cc-by-4.0", "task:tabular"],
             "siblings": [{"rfilename": "README.md"}, {"rfilename": "train.csv"}, {"rfilename": "weights.bin"}]},
            {"id": "me/images", "downloads": 5, "siblings": [{"rfilename": "a.png"}]}]
    monkeypatch.setattr(scout_ops, "get_json", lambda url: rows)
    out = run(ToolContext("studio", "u", "t"), "search_public_datasets", query="heart disease")
    assert "me/heart" in out and "cc-by-4.0" in out and "train.csv" in out and "me/images" not in out
    monkeypatch.setattr(scout_ops, "get_json", lambda url: [])
    assert "No datasets" in run(ToolContext("studio", "u", "t"), "search_public_datasets", query="zzz")


class Library:
    def __init__(self):
        self.added = []

    def add_file(self, user, name, data, source="uploaded", origin=None, note=""):
        self.added.append((user, name, data, source, origin, note))
        return {"id": "heart-1", "name": name, "rows": 3, "columns": ["a", "b"]}

    def find_dataset(self, user, ref):
        return "heart-1"


def test_adding_a_dataset_downloads_it_into_the_library(monkeypatch):
    lib = Library()
    monkeypatch.setattr(scout_ops, "fetch", lambda url, **kw: (b"a,b\n1,2\n", url))
    ctx = ToolContext("studio", "u", "t", library=lib)
    out = run(ctx, "add_dataset_from_url", url="https://huggingface.co/datasets/me/heart/resolve/main/train.csv", name="heart", why="heart disease request")
    assert '"heart-1"' in out and lib.added[0][1] == "heart.csv" and lib.added[0][4].endswith("train.csv")
    assert "Found by the agent" in lib.added[0][5]
    with pytest.raises(ToolError, match="reads"):
        run(ctx, "add_dataset_from_url", url="https://huggingface.co/x/weights.bin")
    with pytest.raises(ToolError, match="not available"):
        run(ToolContext("studio", "u", "t"), "add_dataset_from_url", url="https://huggingface.co/a.csv")


def test_download_and_start_need_the_users_approval():
    assert TOOLS["add_dataset_from_url"].risk == "run" and TOOLS["start_experiment"].risk == "run"
    assert TOOLS["search_public_datasets"].risk == "read" and TOOLS["delegate"].risk == "read"
    for name in ("search_public_datasets", "add_dataset_from_url", "start_experiment", "delegate"):
        assert name in {t.name for t in tools_for("studio")} and name not in {t.name for t in tools_for("notebook")}


def test_start_experiment_posts_to_the_backend_with_the_callers_session(monkeypatch, tmp_path):
    csv = tmp_path / "heart.csv"
    csv.write_text("a,b\n1,0\n2,1\n")
    lib = Library()
    lib.dataset_path = lambda user, ds: csv
    seen = {}

    def fake_post(url, data=None, files=None, headers=None, timeout=None):
        seen.update(url=url, data=data, headers=headers, file=files["file"][0])
        return SimpleNamespace(status_code=200, json=lambda: {"run_id": "run_abc"}, text="")

    import httpx

    monkeypatch.setattr(httpx, "post", fake_post)
    ctx = ToolContext("studio", "u", "t", library=lib, api_base="http://127.0.0.1:1/api", api_headers={"authorization": "Bearer t"})
    out = run(ctx, "start_experiment", dataset="heart", target="b", minutes=3)
    assert "run_abc" in out and "/automl/run_abc" in out
    assert seen["url"] == "http://127.0.0.1:1/api/run" and seen["data"]["target_col"] == "b" and seen["data"]["max_minutes"] == "3"
    assert seen["data"]["architecture_mode"] == "core_v5_7" and seen["headers"] == {"authorization": "Bearer t"}
    with pytest.raises(ToolError, match="between 1 and 240"):
        run(ctx, "start_experiment", dataset="heart", target="b", minutes=999)
    with pytest.raises(ToolError, match="not available"):
        run(ToolContext("studio", "u", "t", library=lib), "start_experiment", dataset="heart", target="b")


# ------------------------------------------------------------------------------------------------ role agents
class Parent:
    def __init__(self, agent="api:ollama"):
        self.ctx = ToolContext("studio", "u", "t")
        self.ctx.run = self
        self.model, self.agent, self.events, self.calls = "m", agent, [], []
        self.thread = SimpleNamespace(state={})

    def emit(self, e):
        self.events.append(e)

    async def use_tool(self, name, args, call_id=None, role=""):
        self.calls.append((name, role))
        return True, "ok"


def test_every_role_only_has_tools_that_exist_and_none_can_delegate():
    assert set(roles.ROLES) == {"data", "trainer", "builder", "wiring", "reviewer"}
    for role in roles.ROLES.values():
        assert set(role.tools) <= set(TOOLS), (role.name, set(role.tools) - set(TOOLS))
        assert "delegate" not in role.tools
    assert "run_command" not in roles.ROLES["data"].tools and "edit_file" not in roles.ROLES["reviewer"].tools


def test_a_role_agent_runs_the_loop_with_its_own_tools_and_reports_back(monkeypatch):
    parent = Parent()
    seen = {}

    async def fake_loop(sub, provider, task):
        seen.update(provider=provider, task=task, prompt=sub.system_prompt, allowed=sub.allowed)
        ok, _ = await sub.use_tool("search_public_datasets", {"query": "x"})
        denied, why = await sub.use_tool("run_command", {"command": "rm -rf /"})
        seen.update(ok=ok, denied=denied, why=why)
        sub.emit({"type": "text", "delta": "Found me/heart (cc-by-4.0)."})

    monkeypatch.setattr("backend.assistant.loop.run_api", fake_loop)
    out = run(parent.ctx, "delegate", role="data", task="Find heart disease data")
    assert out.startswith("[data report]") and "me/heart" in out
    assert seen["provider"] == "ollama" and seen["task"] == "Find heart disease data" and "data scout" in seen["prompt"]
    assert seen["ok"] and not seen["denied"] and "does not have" in seen["why"]
    assert parent.calls == [("search_public_datasets", "data")]  # approvals and cards go through the chat, labelled by role
    assert any(e.get("text") == "data agent started" for e in parent.events)
    with pytest.raises(ToolError, match="must be one of"):
        run(parent.ctx, "delegate", role="wizard", task="x")


def test_for_an_agent_program_delegate_returns_the_brief():
    parent = Parent(agent="claude-code")
    out = run(parent.ctx, "delegate", role="builder", task="Build the screen")
    assert "Act as the builder" in out and "Task: Build the screen" in out


def test_a_role_run_is_labelled_in_the_chat():
    import asyncio as aio

    from backend.assistant.runs import ChatRun

    class T:
        data = {}
        state = {}

    ctx = ToolContext("studio", "u", "t", library=Library())
    run_ = ChatRun(ctx, T(), "api:x", "m", "auto")
    ok, _ = aio.run(run_.use_tool("list_vixana_datasets", {}, role="data"))
    titles = [e["title"] for e in run_.events if e["type"] == "tool"]
    assert titles and all(t.startswith("[data] ") for t in titles)


# ------------------------------------------------------------------------------------------------ skill packs
def test_packs_are_known_github_addresses_and_install_only_from_github(tmp_path):
    for pack in skill_packs.PACKS.values():
        assert skill_packs.GITHUB.match(pack["repo"])
    packs = skill_packs.SkillPacks(tmp_path)
    for bad in ("http://github.com/a/b", "https://gitlab.com/a/b", "file:///x", "https://github.com/a", "git@github.com:a/b.git"):
        with pytest.raises(skill_packs.PackError):
            packs.install("custom-one", bad)
    with pytest.raises(skill_packs.PackError):
        packs.install("../escape", "https://github.com/a/b")
    with pytest.raises(skill_packs.PackError):
        packs.install("nothing-known")


def test_a_pack_installs_lists_its_skills_and_is_removed(tmp_path, monkeypatch):
    monkeypatch.setenv("VIXANA_HOME", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path / "u"))
    (tmp_path / "u").mkdir()
    origin = tmp_path / "origin"
    (origin / "skills" / "plan").mkdir(parents=True)
    (origin / "skills" / "plan" / "SKILL.md").write_text("---\ndescription: Plan before you build\n---\nWrite the plan.\n")
    for cmd in (["git", "init", "-q"], ["git", "add", "."], ["git", "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-qm", "x"]):
        subprocess.run(cmd, cwd=origin, check=True)
    packs = skill_packs.SkillPacks(tmp_path)
    target = packs.folder("mypack")
    job = {"status": "running", "lines": []}
    packs._git(job, ["git", "clone", "--depth", "1", "--", str(origin), str(target)], target)  # as install does, from a local copy
    assert job["status"] == "ok"
    row = next(p for p in packs.status() if p["id"] == "mypack")
    assert row["installed"] and row["skills"] == 1
    c = ToolContext("studio", "u", "t")
    assert "plan: Plan before you build" in run(c, "skills_list") and "Write the plan." in run(c, "skill_read", name="plan")
    assert packs.remove("mypack") is True and not target.exists()
    assert packs.remove("mypack") is False
    bad = {"status": "running", "lines": []}
    packs._git(bad, ["git", "clone", "--", str(tmp_path / "missing"), str(packs.folder("broken"))], packs.folder("broken"))
    assert bad["status"] == "error" and not packs.folder("broken").exists()  # a failed download leaves nothing behind
