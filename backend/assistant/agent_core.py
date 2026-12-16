"""The Vixana Agent's own abilities, in every context (notebook, automation, code, studio).

Whatever program does the thinking (Claude Code, Codex, Antigravity, OpenCode, a local Ollama, an API key), these tools
make it Vixana's agent:

- ``vixana_guide``  what Vixana is and how to use each page (``knowledge/vixana_guide.md``);
- ``navigate_to``   send the user's window to a page;
- ``memory_*``      notes that outlive a chat, as Markdown files in a folder that opens as an Obsidian vault;
- ``skills_list`` / ``skill_read``  skills found on this computer, readable by any agent (API-provider agents too);
- ``plan_tasks``    the task board of a chat.

Phase 1 of ``docs/architecture/VIXANA_AGENT_AND_DATA_CENTER.md``.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from .tool_types import EDIT, READ, S, Tool, ToolContext, ToolError, obj

KNOWLEDGE = Path(__file__).parent / "knowledge" / "vixana_guide.md"
# the pages the agent may send the user to (a path, optionally with a query for the Data tabs)
ROUTES = re.compile(
    r"^/(|automl|automl/create|automl/run_[A-Za-z0-9]+|ai|notebooks|notebooks/[^\s?#]+|data|data\?tab=(datasets|models|notebooks|automations|projects)"
    r"|data/edit|models|models/[A-Za-z0-9_.:\-]+|automations|automations/workflow/[A-Za-z0-9_\-]+|code|deploy|docs|settings/ai|settings/automations)$")
SECRET = re.compile(r"(sk-[A-Za-z0-9_\-]{16,}|ghp_[A-Za-z0-9]{20,}|xox[bap]-[A-Za-z0-9\-]{10,}|AIza[0-9A-Za-z_\-]{30,}"
                    r"|(?i:(api[_-]?key|secret|password|passwd|token)\s*[:=]\s*\S{8,}))")
MAX_NOTE = 6000


# ------------------------------------------------------------------------------------------------ guide
def guide_sections() -> dict[str, str]:
    try:
        text = KNOWLEDGE.read_text(encoding="utf-8")
    except OSError:
        return {}
    out: dict[str, str] = {}
    for block in re.split(r"^## ", text, flags=re.MULTILINE)[1:]:
        title, _, body = block.partition("\n")
        out[title.strip().lower()] = body.strip()
    return out


async def _guide(ctx: ToolContext, a: dict) -> Any:
    sections = guide_sections()
    topic = str(a.get("topic") or "").strip().lower()
    if not topic or topic == "all":
        return "\n\n".join(f"## {k}\n{v}" for k, v in sections.items()) or "The guide is not installed."
    hits = {k: v for k, v in sections.items() if topic in k}
    if not hits:  # a word from the question: the sections that mention it
        hits = {k: v for k, v in sections.items() if topic in v.lower()}
    if not hits:
        return f"No section for {topic!r}. Topics: {', '.join(sections)}."
    return "\n\n".join(f"## {k}\n{v}" for k, v in hits.items())


async def _navigate(ctx: ToolContext, a: dict) -> Any:
    route = str(a.get("route") or "").strip()
    if not ROUTES.match(route):
        raise ToolError(f"{route!r} is not a page of Vixana. Call vixana_guide('pages') for the list.")
    run = getattr(ctx, "run", None)
    if run is not None:
        run.emit({"type": "navigate", "to": route})
    return f"Opened {route} in the user's window."


# ------------------------------------------------------------------------------------------------ memory
def memory_dir() -> Path:
    from .providers import assistant_home, settings

    chosen = str(settings().get("memory_dir") or "").strip()
    folder = Path(chosen).expanduser() if chosen else assistant_home().parent / "agent-memory"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9_\-]+", "-", name.strip().lower()).strip("-")[:60]
    if not slug:
        raise ToolError("give the note a short name")
    return slug


def _read_note(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    meta: dict[str, str] = {}
    body = text
    m = re.match(r"^---\n(.*?)\n---\n?", text, re.DOTALL)
    if m:
        body = text[m.end():]
        for line in m.group(1).splitlines():
            k, _, v = line.partition(":")
            meta[k.strip()] = v.strip()
    return {"name": meta.get("name") or path.stem, "description": meta.get("description", ""), "type": meta.get("type", ""),
            "updated": meta.get("updated", ""), "body": body.strip(), "file": path.name}


async def _memory_save(ctx: ToolContext, a: dict) -> Any:
    name = _slug(str(a["name"]))
    body = str(a["content"]).strip()
    if not body:
        raise ToolError("the note is empty")
    if len(body) > MAX_NOTE:
        raise ToolError(f"keep a note under {MAX_NOTE} characters; split it")
    if SECRET.search(body) or SECRET.search(str(a.get("description") or "")):
        raise ToolError("this looks like a key, token or password; notes are not for secrets. Say what it is for instead.")
    kind = str(a.get("type") or "note")
    if kind not in ("note", "user", "project", "decision", "howto"):
        kind = "note"
    path = memory_dir() / f"{name}.md"
    existed = path.exists()
    head = f"---\nname: {name}\ndescription: {' '.join(str(a.get('description') or '').split())[:160]}\ntype: {kind}\nupdated: {time.strftime('%Y-%m-%d')}\n---\n"
    path.write_text(head + body + "\n", encoding="utf-8")
    return f"{'Updated' if existed else 'Saved'} the note {name}. Link related notes with [[their-name]]."


def _score(note: dict[str, str], words: list[str]) -> int:
    hay_name = (note["name"] + " " + note["description"]).lower()
    hay_body = note["body"].lower()
    return sum(3 * (w in hay_name) + (w in hay_body) for w in words)


async def _memory_search(ctx: ToolContext, a: dict) -> Any:
    words = [w for w in re.findall(r"[a-z0-9_]+", str(a.get("query") or "").lower()) if len(w) > 2]
    notes = [_read_note(p) for p in sorted(memory_dir().glob("*.md"))[:500]]
    if not words:
        notes.sort(key=lambda n: n["updated"], reverse=True)
        found = notes[:5]
    else:
        scored = sorted(((n, _score(n, words)) for n in notes), key=lambda x: -x[1])
        found = [n for n, sc in scored if sc > 0][:6]
    if not found:
        return "No notes match. Nothing is remembered about this yet."
    return "\n\n".join(f"### {n['name']} ({n['type'] or 'note'}, {n['updated'] or 'undated'})\n{n['body'][:900]}" for n in found)


async def _memory_list(ctx: ToolContext, a: dict) -> Any:
    notes = [_read_note(p) for p in sorted(memory_dir().glob("*.md"))[:500]]
    notes.sort(key=lambda n: n["updated"], reverse=True)
    if not notes:
        return "Memory is empty."
    return "\n".join(f"- {n['name']} [{n['type'] or 'note'}] {n['description']}" for n in notes[:60])


# ------------------------------------------------------------------------------------------------ skills
def skill_roots(workspace: Path | None = None) -> list[Path]:
    from backend.auth.config import vixana_home

    home = Path.home()
    roots = [home / ".claude" / "skills", home / ".agents" / "skills", vixana_home() / "skills"]
    if workspace is not None:
        roots += [workspace / ".claude" / "skills", workspace / ".agents" / "skills"]
    repo = Path(__file__).resolve().parents[2]
    roots += [repo / ".claude" / "skills", repo / ".agents" / "skills"]
    return roots


def discover_skills(workspace: Path | None = None, limit: int = 300) -> list[dict[str, str]]:
    """Skills (a folder with a SKILL.md) found on this computer; the first of a name wins."""
    from backend.auth.config import vixana_home

    found: dict[str, dict[str, str]] = {}
    for base in skill_roots(workspace):
        if not base.is_dir():
            continue
        deep = base == vixana_home() / "skills"  # packs cloned here keep their skills a few folders down
        pattern = ("*/SKILL.md", "*/*/SKILL.md", "*/*/*/SKILL.md") if deep else ("*/SKILL.md",)
        for skill_md in sorted(p for pat in pattern for p in base.glob(pat) if ".git" not in p.parts):
            name = skill_md.parent.name
            if name in found:
                continue
            desc = ""
            try:
                head = skill_md.read_text(encoding="utf-8", errors="replace")[:1500]
                m = re.search(r"^description:\s*(.+)$", head, re.MULTILINE)
                if m:
                    desc = m.group(1).strip().strip("\"'")[:160]
            except OSError:
                continue
            found[name] = {"name": name, "description": desc, "path": str(skill_md)}
            if len(found) >= limit:
                return list(found.values())
    return list(found.values())


async def _skills_list(ctx: ToolContext, a: dict) -> Any:
    items = discover_skills(ctx.workspace)
    query = str(a.get("query") or "").lower().strip()
    if query:
        items = [s for s in items if query in s["name"].lower() or query in s["description"].lower()]
    if not items:
        return "No skills found" + (f" for {query!r}." if query else " on this computer.")
    return "\n".join(f"- {s['name']}: {s['description']}" for s in items[:80])


async def _skill_read(ctx: ToolContext, a: dict) -> Any:
    name = str(a["name"]).strip()
    skill = next((s for s in discover_skills(ctx.workspace) if s["name"] == name), None)
    if skill is None:
        raise ToolError(f"no skill named {name!r}; call skills_list")
    path = Path(skill["path"])
    text = path.read_text(encoding="utf-8", errors="replace")
    others = sorted(p.name for p in path.parent.iterdir() if p.name != "SKILL.md")[:20]
    extra = f"\n\n[Other files in this skill: {', '.join(others)}]" if others else ""
    return text[:20000] + extra + ("\n… [cut]" if len(text) > 20000 else "")


# ------------------------------------------------------------------------------------------------ tasks
STATES = ("todo", "doing", "done", "blocked")


async def _plan_tasks(ctx: ToolContext, a: dict) -> Any:
    tasks = a.get("tasks")
    if not isinstance(tasks, list) or not tasks or len(tasks) > 40:
        raise ToolError("tasks must be a list of 1 to 40 items, each with a title")
    board = []
    for t in tasks:
        if not isinstance(t, dict) or not str(t.get("title") or "").strip():
            raise ToolError("each task needs a title")
        state = str(t.get("status") or "todo")
        board.append({"title": str(t["title"]).strip()[:160], "role": str(t.get("role") or "")[:40],
                      "status": state if state in STATES else "todo"})
    run = getattr(ctx, "run", None)
    if run is not None:
        run.thread.state["tasks"] = board
    marks = {"todo": "[ ]", "doing": "[~]", "done": "[x]", "blocked": "[!]"}
    done = sum(t["status"] == "done" for t in board)
    lines = [f"{marks[t['status']]} {t['title']}" + (f"  ({t['role']})" if t["role"] else "") for t in board]
    return f"Task board, {done} of {len(board)} done:\n" + "\n".join(lines)


TASK = obj({"title": S, "role": {"type": "string", "description": "Who does it: data, trainer, builder, wiring, reviewer, or you"},
            "status": {"type": "string", "enum": list(STATES)}}, ["title"])
COMMON_TOOLS = [
    Tool("vixana_guide", "What Vixana is and how to use it: its pages, recipes (train, improve, predict, automate, build a "
         "project) and limits. Call it before answering any 'how do I' or 'where is' question about Vixana. Topics: about, "
         "pages, recipes, limits; or a word to look for.", obj({"topic": S}), "common", READ, _guide,
         lambda a: f"Read the Vixana guide{': ' + a['topic'] if a.get('topic') else ''}"),
    Tool("navigate_to", "Take the user's window to a Vixana page, e.g. /data?tab=projects, /automl/create, /models/<id>, "
         "/automations, /code, /ai. Use it when the user asks to open or see something, and say what you opened.",
         obj({"route": S}, ["route"]), "common", READ, _navigate, lambda a: f"Opened {a.get('route')}"),
    Tool("memory_search", "Search what you remember about the user, their projects and past decisions (notes that outlive "
         "a chat). Call it at the start of a new task. Empty query: the newest notes.", obj({"query": S}), "common", READ,
         _memory_search, lambda a: f"Looked in memory: {a.get('query') or 'newest'}"),
    Tool("memory_list", "List every note in memory with its one-line description.", obj({}), "common", READ, _memory_list,
         lambda a: "Listed memory"),
    Tool("memory_save", "Remember something durable: a preference, a project fact, a decision and why, a how-to that worked. "
         "One topic per note; the same name updates the note. Never store keys, tokens or passwords. Link related notes "
         "with [[name]].", obj({"name": S, "content": S, "description": S,
                                "type": {"type": "string", "enum": ["note", "user", "project", "decision", "howto"]}},
                               ["name", "content"]), "common", EDIT, _memory_save, lambda a: f"Remembered {a.get('name')}"),
    Tool("skills_list", "Skills available on this computer (Superpowers, design, testing, diagrams, ...). Optional word to "
         "filter. Check it before a specialised job.", obj({"query": S}), "common", READ, _skills_list,
         lambda a: f"Listed skills{': ' + a['query'] if a.get('query') else ''}"),
    Tool("skill_read", "Read one skill's instructions (its SKILL.md) and follow them for the job at hand.",
         obj({"name": S}, ["name"]), "common", READ, _skill_read, lambda a: f"Read the skill {a.get('name')}"),
    Tool("plan_tasks", "Write or update the task board of this chat for a goal with several steps (get data, train, improve, "
         "build, wire, test). Send the whole list each time with each task's status; keep one task 'doing'.",
         obj({"tasks": {"type": "array", "items": TASK}}, ["tasks"]), "common", EDIT, _plan_tasks,
         lambda a: f"Updated the task board ({len(a.get('tasks') or [])} tasks)"),
]
