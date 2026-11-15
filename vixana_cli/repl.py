"""The interactive session: ``vixana`` with no command on a terminal.

A prompt with history, tab completion (commands and file paths) and a status line (account, engine, folder).
Slash commands run the same code as the one-shot commands, so ``/fit train.csv -t churn`` is exactly
``vixana fit train.csv -t churn``; the leading slash is optional for those. Uses ``prompt_toolkit`` (BSD-3-Clause)
when installed, plain ``input()`` otherwise.
"""

from __future__ import annotations

import os
import shlex
import sys
from pathlib import Path
from typing import Any, Callable

from . import __version__, account, banner
from . import engine as E

RUN_COMMANDS = ("fit", "predict", "evaluate", "info", "doctor", "login", "logout", "whoami", "jobs", "version")
LOCAL_COMMANDS: dict[str, str] = {
    "help": "show this list",
    "engine": "show or set the engine: /engine cpu | gpu",
    "models": "list .vixana model files in this folder",
    "cd": "change folder: /cd PATH",
    "ls": "list data and model files here",
    "clear": "clear the screen",
    "exit": "leave Vixana (also /quit, Ctrl-D)",
}
DATA_SUFFIXES = {".csv", ".tsv", ".txt", ".parquet", ".feather", ".json", ".jsonl", ".xlsx", ".vixana"}


def history_path() -> Path:
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "vixana"
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        base = Path(os.environ["LOCALAPPDATA"]) / "Vixana"
    base.mkdir(parents=True, exist_ok=True)
    return base / "history"


def status_line() -> str:
    acct = account.load()
    who = acct["user"]["email"] if acct else "not signed in"
    where = (acct.get("server") or "local") if acct else "local"
    return f" {who} · {where} · engine {E.engine_default()} · {Path.cwd().name or Path.cwd()} · /help"


def welcome(ui: Any) -> None:
    from rich.panel import Panel
    from rich.text import Text

    ui.print(banner.render(banner.use_logo()), soft_wrap=True, crop=False)
    acct = account.load()
    body = Text()
    body.append(f"Vixana {__version__}", style="bold")
    body.append(f" · {E.ENGINE_NAME}\n", style="dim")
    body.append(f"folder  {Path.cwd()}\n", style="dim")
    if acct:
        body.append("account ", style="dim")
        body.append(acct["user"]["email"], style="green")
        body.append(f" ({acct.get('server') or 'this computer'})\n", style="dim")
    else:
        body.append("account ", style="dim")
        body.append("not signed in — /login\n", style="yellow")
    body.append("\n/help for commands · /fit DATA -t COLUMN to train · Ctrl-D to leave", style="dim")
    ui.print(Panel(body, border_style="#7a5cff", expand=False))


def show_help(ui: Any) -> None:
    from rich.table import Table

    from .cli import COMMANDS

    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold cyan")
    table.add_column(style="dim")
    table.add_column()
    for name, usage, text in COMMANDS:
        table.add_row(f"/{name}", usage, text)
    for name, text in LOCAL_COMMANDS.items():
        table.add_row(f"/{name}", "", text)
    ui.print(table)
    ui.print("[dim]Add --help to any command for its options, e.g.[/dim] /fit --help")


def list_files(ui: Any, only_models: bool = False) -> None:
    here = Path.cwd()
    found = sorted(p for p in here.glob("**/*") if p.is_file() and p.suffix.lower() in DATA_SUFFIXES
                   and (not only_models or p.suffix == ".vixana") and len(p.relative_to(here).parts) <= 3)
    if not found:
        ui.print("[dim]no " + ("model" if only_models else "data or model") + " files here[/dim]")
        return
    for p in found[:60]:
        ui.print(f"  {p.relative_to(here)}  [dim]{p.stat().st_size / 1e6:.1f} MB[/dim]")


def handle(line: str, ui: Any, run_cli: Callable[[list[str]], int]) -> bool:
    """Run one input line. False means leave the session."""
    line = line.strip()
    if not line:
        return True
    try:
        words = shlex.split(line, posix=os.name != "nt")
    except ValueError as exc:
        ui.print(f"[red]{exc}[/red]")
        return True
    head = words[0].lstrip("/").lower()
    rest = words[1:]
    if head in ("exit", "quit", "q"):
        return False
    if head in ("help", "?"):
        show_help(ui)
    elif head == "clear":
        ui.err.clear()
    elif head == "engine":
        if not rest:
            ui.print(f"engine: {E.engine_default()} ({', '.join(E.engine_names())} available)")
        elif rest[0] in E.engine_names():
            os.environ["VIXANA_ENGINE"] = rest[0]
            ui.print(f"engine set to {rest[0]} for this session")
        else:
            ui.print(f"[red]unknown engine {rest[0]!r}[/red] (choose {', '.join(E.engine_names())})")
    elif head == "cd":
        target = Path(rest[0] if rest else Path.home()).expanduser()
        try:
            os.chdir(target)
            ui.print(f"[dim]{Path.cwd()}[/dim]")
        except OSError as exc:
            ui.print(f"[red]{exc.strerror}: {target}[/red]")
    elif head == "ls":
        list_files(ui)
    elif head == "models":
        list_files(ui, only_models=True)
    elif head in RUN_COMMANDS:
        run_cli([head, *rest])
    else:
        ui.print(f"[yellow]unknown command {words[0]!r}[/yellow] — /help lists them")
    return True


def _prompt_session() -> Any | None:
    try:
        from prompt_toolkit import PromptSession
        from prompt_toolkit.completion import Completer, Completion, PathCompleter
        from prompt_toolkit.document import Document
        from prompt_toolkit.history import FileHistory
    except ModuleNotFoundError:
        return None

    names = [f"/{c}" for c in (*RUN_COMMANDS, *LOCAL_COMMANDS)]
    paths = PathCompleter(expanduser=True)

    class VixanaCompleter(Completer):
        def get_completions(self, document: Any, complete_event: Any):  # type: ignore[no-untyped-def]
            text = document.text_before_cursor
            if " " not in text:
                for name in names:
                    if name.startswith(text if text.startswith("/") else "/" + text):
                        yield Completion(name if text.startswith("/") else name[1:], start_position=-len(text))
                return
            word = text.split(" ")[-1]
            if word.startswith("-"):
                return
            yield from paths.get_completions(Document(word, len(word)), complete_event)

    return PromptSession(history=FileHistory(str(history_path())), completer=VixanaCompleter(),
                         complete_while_typing=False, bottom_toolbar=status_line)


def run(ui: Any) -> int:
    from .cli import main as cli_main

    def run_cli(argv: list[str]) -> int:
        try:
            return cli_main(argv)
        except SystemExit as exc:  # pragma: no cover - main() returns codes, argparse --help exits
            return int(exc.code or 0) if isinstance(exc.code, int) else 0

    welcome(ui)
    if account.login_required() and account.load() is None:
        ui.print("[yellow]Sign in to use Vixana:[/yellow] /login  (or /login --device over SSH)")
    session = _prompt_session()
    while True:
        try:
            if session is not None:
                from prompt_toolkit.formatted_text import HTML

                line = session.prompt(HTML("<ansibrightmagenta><b>›</b></ansibrightmagenta> "))
            else:
                line = input("› ")
        except KeyboardInterrupt:
            continue
        except EOFError:
            break
        try:
            if not handle(line, ui, run_cli):
                break
        except KeyboardInterrupt:
            ui.print("[yellow]interrupted[/yellow]")
    ui.print("[dim]bye[/dim]")
    return 0


if __name__ == "__main__":  # pragma: no cover
    from .cli import UI

    sys.exit(run(UI()))
