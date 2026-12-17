"""Agents and the Data Center: a bucket limited to some agents is closed to the others in every Studio tool
(list, preview, predict by dataset, search), the Data Center tools, and a chat run stamps its agent on the context."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from backend.assistant.tools import TOOLS, ToolContext, ToolError, call_tool, tools_for
from backend.library.datacenter import norm_agent
from backend.library.store import Library, LibraryError

CSV = b"age,plan,charge\n30,Basic,20\n41,Premium,90\n"


def run(coro):
    return asyncio.run(coro)


@pytest.fixture()
def lib(tmp_path: Path) -> Library:
    library = Library(tmp_path, tmp_path / "outputs")
    library.center.threaded = False
    library.center.create_bucket("local", "Private")
    library.add_file("local", "salaries.csv", CSV, bucket="private")
    library.add_file("local", "weather.csv", b"day,temp\n1,20\n")
    library.center.update_bucket("local", "private", agents=["claude", "api"])
    return library


def ctx(lib: Library, agent: str) -> ToolContext:
    return ToolContext("studio", "local", "default", library=lib, outputs_dir=lib.outputs_dir, agent=agent)


def call(c: ToolContext, name: str, args: dict | None = None):
    return json.loads(run(call_tool(c, name, args or {})))


def test_agent_ids_are_normalised() -> None:
    assert norm_agent("Claude") == "claude-code" == norm_agent("claude-code")
    assert norm_agent(" API:Ollama ") == "api:ollama"


def test_the_library_lists_and_finds_only_what_an_agent_may_read(lib: Library) -> None:
    names = lambda agent: {d["name"] for d in lib.readable_datasets("local", agent)}  # noqa: E731
    assert names("") == names(None) == {"salaries.csv", "weather.csv"}  # the person reads everything
    assert names("claude-code") == names("api:ollama") == {"salaries.csv", "weather.csv"}  # listed: claude, api
    assert names("codex") == {"weather.csv"}
    with pytest.raises(LibraryError, match="codex may not read"):
        lib.find_dataset("local", "salaries.csv", agent="codex")
    assert lib.find_dataset("local", "private/salaries.csv", agent="claude-code")


def test_studio_tools_respect_the_agent(lib: Library) -> None:
    assert {d["name"] for d in call(ctx(lib, "codex"), "list_vixana_datasets")} == {"weather.csv"}
    with pytest.raises(ToolError, match="may not read"):
        call(ctx(lib, "codex"), "preview_dataset", {"dataset": "salaries.csv"})
    assert call(ctx(lib, "claude-code"), "preview_dataset", {"dataset": "salaries.csv"})["count"] == 2
    assert call(ctx(lib, ""), "preview_dataset", {"dataset": "salaries.csv"})["count"] == 2  # not an agent's chat


def test_data_center_tools_are_in_the_studio_context() -> None:
    names = {t.name for t in tools_for("studio")}
    assert {"data_center_buckets", "search_data_center", "data_object_details", "save_to_data_center",
            "tag_data_object"} <= names
    for dangerous in ("delete_data_object", "share_data_object"):
        assert dangerous not in TOOLS


def test_buckets_and_search_hide_what_the_agent_may_not_read(lib: Library) -> None:
    ids = lambda agent: {b["id"] for b in call(ctx(lib, agent), "data_center_buckets")}  # noqa: E731
    assert ids("codex") == {"main"} and ids("claude-code") == {"main", "private"} and ids("") == {"main", "private"}
    hits = lambda agent, q: {o["name"] for o in call(ctx(lib, agent), "search_data_center", {"query": q})}  # noqa: E731
    assert hits("codex", "salaries") == set() and hits("claude-code", "salaries") == {"salaries.csv"}
    assert hits("codex", "charge") == set()  # a column name of the closed object
    with pytest.raises(ToolError, match="may not use"):
        call(ctx(lib, "codex"), "search_data_center", {"bucket": "private"})
    assert [o["name"] for o in call(ctx(lib, "claude-code"), "search_data_center", {"bucket": "private"})] == ["salaries.csv"]


def test_details_save_and_tag(lib: Library) -> None:
    c = ctx(lib, "claude-code")
    d = call(c, "data_object_details", {"object": "salaries.csv"})
    assert d["profile"]["rows"] == 2 and d["columns"][0]["name"] == "age" and d["versions"][0]["current"]
    saved = call(c, "save_to_data_center", {"name": "scored.csv", "rows": [{"a": 1}, {"a": 2}], "bucket": "Private", "folder": "out"})
    assert saved["bucket"] == "private" and saved["rows"] == 2
    assert lib.find_dataset("local", "private/out/scored.csv")
    again = call(c, "save_to_data_center", {"name": "scored.csv", "rows": [{"a": 3}], "mode": "append", "bucket": "private"})
    assert again["version"] == 2 and len(lib.load("local", saved["id"])) == 3  # the earlier content is a version
    tagged = call(c, "tag_data_object", {"object": "scored.csv", "add_tags": ["Model-output", "x"], "note": "from the agent"})
    assert tagged["tags"] == ["model-output", "x"] and tagged["note"] == "from the agent"
    assert call(c, "tag_data_object", {"object": "scored.csv", "remove_tags": ["x"]})["tags"] == ["model-output"]
    with pytest.raises(ToolError, match="rows must be"):
        call(c, "save_to_data_center", {"name": "x.csv", "rows": []})
    with pytest.raises(ToolError, match="no bucket"):
        call(c, "save_to_data_center", {"name": "x.csv", "rows": [{"a": 1}], "bucket": "nope"})


def test_a_closed_agent_cannot_write_or_change_there(lib: Library) -> None:
    c = ctx(lib, "codex")
    with pytest.raises(ToolError, match="may not use"):
        call(c, "save_to_data_center", {"name": "x.csv", "rows": [{"a": 1}], "bucket": "private"})
    with pytest.raises(ToolError, match="may not read"):
        call(c, "data_object_details", {"object": "salaries.csv"})
    with pytest.raises(ToolError, match="may not read"):
        call(c, "tag_data_object", {"object": "salaries.csv", "add_tags": ["x"]})
    # replacing an object by name that sits in a closed bucket, while naming the open one, is refused too
    lib.save_rows("local", "same.csv", [{"a": 1}], bucket="private")
    with pytest.raises(ToolError, match="may not change"):
        call(c, "save_to_data_center", {"name": "same.csv", "rows": [{"a": 2}], "mode": "replace"})


def test_a_chat_run_stamps_its_agent_on_the_tool_context(lib: Library) -> None:
    from backend.assistant.runs import ChatRun

    c = ctx(lib, "")
    ChatRun(c, thread=None, agent="api:ollama", model="m", mode="ask")  # type: ignore[arg-type]
    assert c.agent == "api:ollama"
