"""Role agents: the Vixana Agent hands one task of a project to a specialist and gets its report back.

``delegate(role, task)`` runs a sub-agent on the same model as the chat (any API provider or local Ollama) with the
role's own instructions and only the tools that role needs. What it does shows in the chat as tool cards labelled with the
role, and anything that runs, downloads or deploys still waits for the user's Approve (the sub-agent goes through the
chat's own approvals). A sub-agent cannot delegate further.

Agent programs (Claude Code, Codex, Antigravity, OpenCode) manage their own sub-agents: for them ``delegate`` returns the
role's brief, which the agent follows itself.

Phase 2 of ``docs/architecture/VIXANA_AGENT_AND_DATA_CENTER.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from .tool_types import READ, S, Tool, ToolContext, ToolError, obj

COMMON = ("vixana_guide", "memory_search", "memory_save", "skills_list", "skill_read")
FILES = ("workspace_overview", "read_file", "search_files", "edit_file", "write_file", "run_command")


@dataclass(frozen=True)
class Role:
    name: str
    brief: str
    tools: tuple[str, ...]


ROLES: dict[str, Role] = {r.name: r for r in (
    Role("data", "You are the data scout of a Vixana project. Find the data the request needs: say what columns and size "
         "would fit, search public datasets (search_public_datasets), check each candidate's license and that it really "
         "fits, then add the best one to the Data library (add_dataset_from_url; give the reason). Preview it "
         "(preview_dataset) and report: the dataset id, its rows and columns, the likely target column, problems you saw "
         "(missing values, leakage, tiny classes) and anything the user must decide. Never invent a dataset; if nothing fits, "
         "say so and what you would need from the user.",
         ("search_public_datasets", "add_dataset_from_url", "list_vixana_datasets", "preview_dataset", "studio_overview", *COMMON)),
    Role("trainer", "You are the trainer of a Vixana project. Using the Vixana engine, train and improve the model: preview the "
         "data, start an experiment (start_experiment) with a sensible time budget, follow it with inspect_experiment until "
         "it finishes, then open its setup notebook (read_notebook) and try to improve the score honestly in new cells "
         "(same metric, same folds, nothing fitted on scored rows). Report the engine's score, your best score, the "
         "difference with its direction, the run id and the model id.",
         ("list_vixana_datasets", "preview_dataset", "start_experiment", "list_experiments", "inspect_experiment",
          "list_notebooks", "read_notebook", "edit_notebook_cell", "run_notebook_cells", "list_vixana_models",
          "predict_with_model", "studio_overview", *COMMON)),
    Role("builder", "You are the builder of a Vixana project: front end, back end and the logic, in the attached project folder. "
         "Read the folder first, follow its style, make one coherent change at a time with exact edits, run the tests and "
         "the build, and fix what fails. Do not wire a model yourself unless told; leave a clear place for it. Report the "
         "files you changed, what you ran and what it returned.", (*FILES, *COMMON)),
    Role("wiring", "You are the wiring engineer of a Vixana project: connect a trained Vixana model to the application. Read the "
         "app's code, pick the right way (the model's batch prediction through Vixana, vixana.predict in Python, or a "
         "Vixana Model node in an automation), write the small piece of code or workflow, and test the whole path with "
         "sample rows from the user's data (predict_with_model first, then through the app). Report exactly what you "
         "tested and the result.",
         ("list_vixana_models", "predict_with_model", "list_vixana_datasets", "preview_dataset", *FILES, "automation_overview",
          "find_n8n_nodes", "n8n_node_details", "get_workflow", "save_workflow", "last_executions", *COMMON)),
    Role("reviewer", "You are the reviewer of a Vixana project. Check the work against the user's request and against what was "
         "reported: run the tests and the build, read the changed code, check the experiment's metric and that the score is "
         "honest (no leakage, same folds), and try the end-to-end path once. List what passes, what fails and what you "
         "could not check. Do not fix anything: say what is wrong and where.",
         ("workspace_overview", "read_file", "search_files", "run_command", "list_experiments", "inspect_experiment",
          "read_notebook", "list_vixana_models", "predict_with_model", "preview_dataset", *COMMON)),
)}


class RoleRun:
    """The little of a chat run that the agent loop needs, for a sub-agent: its own conversation and tools, the chat's
    model, events and approvals."""

    def __init__(self, parent: Any, role: Role) -> None:
        self.parent, self.role = parent, role
        self.ctx = parent.ctx
        self.model = parent.model
        self.thread = SimpleNamespace(state={})
        self.allowed = set(role.tools)
        self.system_prompt = role.brief
        self.answer: list[str] = []

    def emit(self, event: dict[str, Any]) -> None:
        if event.get("type") == "text":
            self.answer.append(event["delta"])  # the report goes back to the Vixana Agent, not onto the page
        elif event.get("type") == "error":
            self.parent.emit(event)

    async def use_tool(self, name: str, args: Any, call_id: str | None = None) -> tuple[bool, str]:
        if name not in self.allowed:
            return False, f"Error: the {self.role.name} role does not have the tool {name!r}."
        return await self.parent.use_tool(name, args, call_id, role=self.role.name)


async def _delegate(ctx: ToolContext, a: dict) -> Any:
    role = ROLES.get(str(a["role"]))
    if role is None:
        raise ToolError(f"no role {a['role']!r}; roles: {', '.join(ROLES)}")
    task = str(a["task"]).strip()
    if not task:
        raise ToolError("describe the task")
    parent = ctx.run
    agent = str(getattr(parent, "agent", "") or "")
    if parent is None or not agent.startswith("api:"):
        # an agent program runs its own sub-agents: it takes the role itself
        return (f"Act as the {role.name} now, with your own tools and Vixana's.\n\n{role.brief}\n\nTask: {task}\n\n"
                "Finish by reporting as that role would.")
    from .loop import run_api

    sub = RoleRun(parent, role)
    parent.emit({"type": "info", "text": f"{role.name} agent started"})
    await run_api(sub, agent[4:], task)
    report = "".join(sub.answer).strip()
    return f"[{role.name} report]\n{report or '(the agent gave no report)'}"


DELEGATE_TOOLS = [
    Tool("delegate", "Hand one task of a project to a role agent and get its report back. Roles: data (find and add the "
         "data), trainer (train in the Vixana engine and improve the notebook), builder (front end, back end and logic in the "
         "project folder), wiring (connect the trained model to the app and test it), reviewer (check everything). Give the "
         "role everything it needs in `task`: it does not see this chat. Update the task board with plan_tasks as each "
         "report comes in.", obj({"role": {"type": "string", "enum": list(ROLES)}, "task": S}, ["role", "task"]), "studio", READ,
         _delegate, lambda a: f"Delegated to the {a.get('role')} agent"),
]
