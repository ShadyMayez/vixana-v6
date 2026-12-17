"""The tool classes every tool module shares (kept apart so a module that defines tools can import them first)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

READ, EDIT, RUN = "read", "edit", "run"
MAX_RESULT_CHARS = 24000


class ToolError(Exception):
    """A tool could not do what was asked; the message goes back to the model."""


@dataclass
class Tool:
    name: str
    description: str
    schema: dict[str, Any]
    context: str  # "notebook" | "automation"
    risk: str
    run: Callable[["ToolContext", dict[str, Any]], Awaitable[Any]]
    title: Callable[[dict[str, Any]], str] = field(default=lambda a: "")


@dataclass
class ToolContext:
    """What a tool call may touch: one notebook or one automation of one user."""

    kind: str
    user: str
    target: str  # notebook path (notebooks/… or jobs/…) or automation id
    notebook: Any = None  # NotebookWorkspace
    automations: Any = None  # backend.automations.service.Automations (its files folder is the agent's folder)
    outputs_dir: Any = None
    n8n: Any = None  # backend.n8n.client.N8nClient: automations are n8n workflows
    library: Any = None  # backend.library.store.Library: the user's datasets and models
    workspace: Any = None  # pathlib.Path: the project folder of a ``code`` or ``studio`` chat
    api_base: str = ""  # this backend's own address (for tools that start work through its API) and the caller's headers
    api_headers: Any = None
    run: Any = None  # the ChatRun this call belongs to (set by it): tools that talk to the panel or the thread use it
    notebook_files: Any = None  # backend.notebooks.NotebookFiles (for ``studio`` cross-notebook access)
    kernel_pool: Any = None  # backend.notebooks.KernelPool
    deploy: Any = None  # backend.deploy.coolify.Deploy
    agent: str = ""  # the chat's agent id (claude-code, codex, api:ollama, …): Data Center bucket access is by agent
    automl_runs: Any = None  # dict[str, dict]: active/in-memory AutoML runs


def obj(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required or [], "additionalProperties": False}


S = {"type": "string"}


