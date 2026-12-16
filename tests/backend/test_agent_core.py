"""The Vixana Agent's own tools: guide, page navigation, memory, skills, the task board, in every context."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.assistant import agent_core
from backend.assistant.prompts import PREAMBLE, PROMPTS
from backend.assistant.tools import TOOLS, ToolContext, ToolError, call_tool, tools_for


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("VIXANA_HOME", str(tmp_path / "vh"))
    monkeypatch.setenv("HOME", str(tmp_path / "user"))
    (tmp_path / "user").mkdir()
    return tmp_path


def run(ctx, tool, **args):
    return asyncio.run(call_tool(ctx, tool, args))


class FakeRun:
    def __init__(self):
        self.events, self.thread = [], SimpleNamespace(state={})

    def emit(self, event):
        self.events.append(event)


def ctx_of(kind="notebook", run=None):
    return ToolContext(kind, "u", "t", run=run)


def test_every_context_has_the_agents_tools():
    names = {t.name for t in agent_core.COMMON_TOOLS}
    assert {"vixana_guide", "navigate_to", "memory_save", "memory_search", "skills_list", "skill_read", "plan_tasks"} <= names
    for kind in ("notebook", "automation", "code", "studio"):
        assert names <= {t.name for t in tools_for(kind)}, kind
    assert all(PROMPTS[k].startswith(PREAMBLE) for k in PROMPTS)  # one identity everywhere


def test_the_guide_answers_by_topic_and_by_word():
    c = ctx_of()
    assert "local-first AutoML" in run(c, "vixana_guide", topic="about")
    pages = run(c, "vixana_guide", topic="pages")
    assert "/data?tab=" in pages and "/automl/create" in pages and "/ai" in pages
    assert "Improve a score" in run(c, "vixana_guide", topic="improve")  # a word the recipes mention
    assert "No section" in run(c, "vixana_guide", topic="zzzz-nothing")
    assert len(run(c, "vixana_guide")) > 2000


def test_navigation_only_goes_to_real_pages_and_tells_the_panel():
    fake = FakeRun()
    c = ctx_of(run=fake)
    assert "Opened /data?tab=projects" in run(c, "navigate_to", route="/data?tab=projects")
    run(c, "navigate_to", route="/models/run_abc123")
    assert fake.events == [{"type": "navigate", "to": "/data?tab=projects"}, {"type": "navigate", "to": "/models/run_abc123"}]
    for bad in ("https://evil.example", "/admin", "//evil.example", "/data?tab=secrets", "/../etc", "javascript:alert(1)"):
        with pytest.raises(ToolError):
            run(c, "navigate_to", route=bad)


def test_memory_saves_searches_updates_and_refuses_secrets(home):
    c = ctx_of()
    assert "Saved" in run(c, "memory_save", name="Churn project!", content="Target is churned; use ROC AUC. See [[data-sources]].",
                          description="the churn project", type="project")
    note = Path(agent_core.memory_dir()) / "churn-project.md"
    text = note.read_text()
    assert text.startswith("---\nname: churn-project\n") and "type: project" in text and "[[data-sources]]" in text
    assert "Updated" in run(c, "memory_save", name="churn-project", content="Target is churned; metric ROC AUC; budget 5 min.")
    found = run(c, "memory_search", query="what metric for churn")
    assert "ROC AUC" in found and "churn-project" in found
    assert "No notes match" in run(c, "memory_search", query="astronomy telescope")
    assert "churn-project" in run(c, "memory_list")
    for secret in ("my key is sk-abcdefghijklmnopqrstuvwx", "password: hunter2hunter2", "token = ghp_abcdefghijklmnopqrstuvwxyz"):
        with pytest.raises(ToolError, match="not for secrets"):
            run(c, "memory_save", name="creds", content=secret)
    with pytest.raises(ToolError):
        run(c, "memory_save", name="big", content="x" * 7000)
    with pytest.raises(ToolError):
        run(c, "memory_save", name="!!!", content="x")


def test_memory_folder_can_be_an_obsidian_vault(home, monkeypatch):
    vault = home / "vault"
    monkeypatch.setattr("backend.assistant.providers.settings", lambda: {"memory_dir": str(vault)})
    run(ctx_of(), "memory_save", name="hello", content="a note")
    assert (vault / "hello.md").is_file()


def test_skills_are_found_listed_and_readable_by_any_agent(home, tmp_path):
    skills = home / "user" / ".claude" / "skills"
    (skills / "tdd").mkdir(parents=True)
    (skills / "tdd" / "SKILL.md").write_text("---\nname: tdd\ndescription: Test first, then the code\n---\nWrite the failing test first.\n")
    (skills / "tdd" / "reference.md").write_text("more")
    ws = home / "proj"
    (ws / ".agents" / "skills" / "diagram").mkdir(parents=True)
    (ws / ".agents" / "skills" / "diagram" / "SKILL.md").write_text("---\ndescription: Draw diagrams\n---\nUse boxes.\n")
    c = ToolContext("code", "u", str(ws), workspace=ws)
    listing = run(c, "skills_list")
    assert "tdd: Test first, then the code" in listing and "diagram: Draw diagrams" in listing
    assert "tdd" in run(c, "skills_list", query="test") and "diagram" not in run(c, "skills_list", query="test")
    body = run(c, "skill_read", name="tdd")
    assert "Write the failing test first." in body and "reference.md" in body
    with pytest.raises(ToolError, match="no skill named"):
        run(c, "skill_read", name="../../etc/passwd")


def test_the_task_board_is_kept_with_the_chat(home):
    fake = FakeRun()
    c = ctx_of(run=fake)
    out = run(c, "plan_tasks", tasks=[{"title": "Find data", "role": "data", "status": "done"},
                                     {"title": "Train", "role": "trainer", "status": "doing"}, {"title": "Wire it"}])
    assert "1 of 3 done" in out and "[x] Find data  (data)" in out and "[~] Train" in out and "[ ] Wire it" in out
    assert [t["status"] for t in fake.thread.state["tasks"]] == ["done", "doing", "todo"]
    with pytest.raises(ToolError):
        run(c, "plan_tasks", tasks=[])
    with pytest.raises(ToolError):
        run(c, "plan_tasks", tasks=[{"role": "x"}])


def test_common_tools_do_not_leak_other_contexts():
    assert "run_command" not in {t.name for t in tools_for("notebook")}
    assert "read_cells" not in {t.name for t in tools_for("code")}
    assert TOOLS["plan_tasks"].context == "common"
