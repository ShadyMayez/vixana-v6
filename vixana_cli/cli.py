"""``vixana``: argparse subcommands with rich output. The UI goes to stderr; ``--json`` results go to stdout.

Exit codes: 0 ok, 1 error, 2 usage, 130 interrupted. The engine is imported lazily (``vixana_cli.engine``)."""

from __future__ import annotations

import argparse
import contextlib
import difflib
import json
import math
import os
import platform
import sys
import time
from importlib import metadata
from pathlib import Path
from typing import Any, Iterator

from . import __version__, banner, data
from .release import release_mode, scrub, scrub_obj
from . import engine as E
from . import account

COMMANDS = (
    ("fit", "DATA -t TARGET", "train a model and save it as a .vixana file"),
    ("predict", "MODEL DATA", "write predictions for new rows"),
    ("evaluate", "MODEL DATA", "score a model on rows that have the target"),
    ("info", "MODEL", "show a model's summary and leaderboard"),
    ("doctor", "", "check this machine and the engine install"),
    ("login", "[--google] [--server URL] [--device]", "sign in to your Vixana account"),
    ("logout", "", "sign out"),
    ("whoami", "", "show who is signed in"),
    ("jobs", "", "list the jobs on the Vixana server you signed in to"),
    ("compare", "list | install NAME | remove NAME | run DATA -t TARGET --with NAMES",
     "run AutoGluon, H2O, FLAML, LightAutoML or MLJAR next to Vixana on the same rows"),
    ("version", "", "print version information"),
)
NO_LOGIN_NEEDED = {"login", "logout", "whoami", "doctor", "version", None}
LEADERBOARD_ROWS = 8
DOCTOR_LIBRARIES = ("pandas", "numpy", "scikit-learn", "lightgbm", "catboost", "xgboost", "torch", "tabicl",
                    "cloudpickle", "rich", "pyarrow", "openpyxl", "psutil")
REQUIRED_LIBRARIES = {"pandas", "numpy", "scikit-learn", "lightgbm", "cloudpickle", "rich"}


class CliError(Exception):
    """A short, user-facing error (exit code 1)."""


class UI:
    def __init__(self, json_mode: bool = False, debug: bool = False, release: bool = False) -> None:
        from rich.console import Console
        self.err = Console(stderr=True, highlight=False)
        self.json = json_mode
        self.release = release
        self.debug = debug and not release

    def public(self, text: str) -> str:
        """``text`` without internal paths in release mode."""
        return scrub(text) if self.release else text

    def print(self, *objects: Any, **kwargs: Any) -> None:
        self.err.print(*objects, **kwargs)

    def footer(self) -> None:
        self.err.print(f"[dim]{banner.FOOTER}[/dim]")

    def emit(self, payload: dict[str, Any]) -> None:
        payload = scrub_obj(jsonable(payload)) if self.release else payload
        sys.stdout.write(json.dumps(jsonable(payload), indent=2) + "\n")
        sys.stdout.flush()


# ---------------------------------------------------------------- helpers
def jsonable(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    if obj is None or isinstance(obj, (str, bool, int)):
        return obj
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, Path):
        return str(obj)
    if hasattr(obj, "item"):  # numpy scalars
        try:
            return jsonable(obj.item())
        except (TypeError, ValueError):
            pass
    return str(obj)


def clock(seconds: float) -> str:
    seconds = int(max(0.0, seconds))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def file_size(path: Path) -> str:
    size = float(path.stat().st_size)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return ""


def fmt_metric(name: str, value: Any) -> str:
    if value is None:
        return "—"
    if name.startswith("rows_"):
        return f"{int(value)}"
    return f"{float(value):.4f}"


def task_label(task_type: str) -> str:
    return {"BINARY": "binary classification", "MULTICLASS": "multiclass classification",
            "REGRESSION": "regression"}.get(task_type, task_type.lower())


def missing_column(name: str, columns: Any) -> str:
    columns = [str(c) for c in columns]
    close = difflib.get_close_matches(name, columns, n=3)
    hint = f" Did you mean {', '.join(repr(c) for c in close)}?" if close else ""
    shown = ", ".join(columns[:12]) + (", …" if len(columns) > 12 else "")
    return f"column {name!r} is not in the data.{hint} Columns: {shown}"


def check_writable(path: Path) -> None:
    probe = path.resolve().parent
    while not probe.exists():
        probe = probe.parent
    if not os.access(probe, os.W_OK):
        raise CliError(f"cannot write to {path.resolve().parent}")


@contextlib.contextmanager
def engine_quiet(debug: bool) -> Iterator[None]:
    """Keep stdout clean for ``--json`` while the engine runs: Python and C-level writes go to stderr, and library
    warnings are hidden unless ``--debug``."""
    import warnings

    saved = None
    try:
        sys.stdout.flush()
        saved = os.dup(1)
        os.dup2(2, 1)
    except (OSError, ValueError, AttributeError):
        saved = None
    try:
        with contextlib.redirect_stdout(sys.stderr), warnings.catch_warnings():
            if not debug:
                warnings.simplefilter("ignore")
            yield
    finally:
        if saved is not None:
            sys.stdout.flush()
            os.dup2(saved, 1)
            os.close(saved)


def read_data(ui: UI, path: str) -> Any:
    with ui.err.status(f"Reading {path}", spinner="dots"):
        return data.read_table(path)


DATA_SUFFIXES = {".csv", ".tsv", ".txt", ".parquet", ".pq", ".feather", ".xlsx", ".xls", ".json", ".jsonl"}


def load_model(ui: UI, path: str) -> Any:
    p = Path(path)
    if not p.is_file():
        raise CliError(f"model file not found: {p}. Train one first: vixana fit DATA --target COLUMN")
    if p.suffix.lower() in DATA_SUFFIXES:
        raise CliError(f"{p.name} is a data file, not a Vixana model (models end in .vixana). "
                       "Put the model first: vixana predict MODEL DATA. To train a model from this file: "
                       f"vixana fit {p.name} --target COLUMN")
    with ui.err.status(f"Loading {p}", spinner="dots"), engine_quiet(ui.debug):
        try:
            return E.load_model(p)
        except TypeError as exc:
            raise CliError(f"{p} is not a Vixana model file ({exc})") from exc
        except ModuleNotFoundError:
            raise
        except Exception as exc:
            raise CliError(f"could not load {p}: {exc}") from exc


@contextlib.contextmanager
def stop_flag(active: bool) -> Iterator[Any]:
    """For the GPU engine (a worker process in its own session): Ctrl-C asks the engine to stop the worker, instead
    of leaving it running. In-process (CPU) fits keep the normal KeyboardInterrupt."""
    if not active:
        yield None
        return
    import signal

    flag = {"stop": False}
    previous = signal.signal(signal.SIGINT, lambda *_: flag.update(stop=True))
    try:
        yield lambda: flag["stop"]
    finally:
        signal.signal(signal.SIGINT, previous)


@contextlib.contextmanager
def gpu_session(model: Any) -> Iterator[None]:
    """Predicting with a GPU model: check the GPU environment first, stop its worker when done."""
    E.require_predict(model)
    try:
        yield
    finally:
        E.finish(model)


def cli_meta(model: Any) -> dict[str, Any]:
    return dict(model.__dict__.get("vixana_cli") or {})


def metrics_table(metrics: dict[str, Any], primary: str, title: str):
    from rich.table import Table

    table = Table(title=title, title_justify="left", title_style="bold", box=None, padding=(0, 2), show_header=False)
    table.add_column(style="cyan")
    table.add_column(justify="right")
    table.add_column(style="dim")
    for name, value in metrics.items():
        mark = "objective" if name == primary else ""
        table.add_row(name, f"[bold]{fmt_metric(name, value)}[/bold]" if mark else fmt_metric(name, value), mark)
    return table


def leaderboard_table(rows: list[dict[str, Any]], metric: str, limit: int | None = None, show_all: bool = False):
    """Completed candidates (by ensemble weight, then CV score), at most ``limit``; the others are counted by reason
    in the caption. ``show_all`` lists every candidate with its status."""
    from collections import Counter

    from rich import box
    from rich.console import Group
    from rich.table import Table
    from rich.text import Text

    completed = [r for r in rows if r.get("status") == "COMPLETED"]
    shown = rows if show_all else completed[:limit] if limit else completed
    title = "Leaderboard" if len(shown) == len(completed) or show_all else f"Leaderboard (top {len(shown)})"
    caption = None
    if not show_all and len(rows) > len(completed):
        reasons = Counter(f"{r.get('status', '').lower()}" + (f" ({r['note'].lower()})" if r.get("note") else "")
                          for r in rows if r.get("status") != "COMPLETED")
        caption = (f"{len(shown)} of {len(completed)} completed shown; other candidates: "
                   + ", ".join(f"{n} {why}" for why, n in reasons.most_common()))
    table = Table(title=title, title_justify="left", title_style="bold", header_style="dim", box=box.SIMPLE_HEAD,
                  padding=(0, 1))
    table.add_column("#", justify="right", style="dim")
    table.add_column("model", no_wrap=True)
    table.add_column(f"cv {metric}", justify="right", no_wrap=True)
    table.add_column("weight", justify="right")
    table.add_column("mode", style="dim")
    table.add_column("time", justify="right", style="dim")
    if show_all:
        table.add_column("status", style="dim", overflow="fold")
    for i, r in enumerate(shown, 1):
        weight = r.get("ensemble_weight") or 0.0
        cells = [str(i), r["model"], fmt_metric(metric, r.get("cv_score")),
                 f"[bold #7a5cff]{weight:.0%}[/]" if weight > 0 else "[dim]—[/dim]",
                 str(r.get("final_mode") or ""), f"{r.get('seconds', 0.0):.1f}s"]
        if show_all:
            status = r.get("status", "").lower()
            cells.append(f"{status}: {str(r['note']).lower()[:60]}" if r.get("note") else status)
        table.add_row(*cells)
    return Group(table, Text(caption, style="dim")) if caption else table


def key_values(pairs: list[tuple[str, Any]]):
    from rich.table import Table

    table = Table.grid(padding=(0, 2))
    table.add_column(style="dim")
    table.add_column()
    for k, v in pairs:
        table.add_row(k, str(v))
    return table


class FitStatus:
    """Live spinner: current engine step, elapsed time against the budget."""

    def __init__(self, ui: UI, budget: float | None) -> None:
        from rich.spinner import Spinner

        self.ui, self.budget = ui, budget
        self.start = time.perf_counter()
        self.message = "Starting"
        self.spinner = Spinner("dots", style="#00d4ff")
        self.live: Any = None

    def elapsed(self) -> float:
        return time.perf_counter() - self.start

    def __rich_console__(self, console: Any, options: Any):
        from rich.progress_bar import ProgressBar
        from rich.table import Table
        from rich.text import Text

        elapsed = self.elapsed()
        self.spinner.update(text=Text(f" {self.message}", style="bold"))
        grid = Table.grid(padding=(0, 1))
        cells: list[Any] = [self.spinner]
        if self.budget:
            cells.append(ProgressBar(total=self.budget, completed=min(elapsed, self.budget), width=24,
                                     complete_style="#00d4ff", finished_style="#7a5cff"))
            note = "  finishing" if elapsed > self.budget else ""
            cells.append(Text(f"{clock(elapsed)} / {clock(self.budget)}{note}", style="dim"))
        else:
            cells.append(Text(clock(elapsed), style="dim"))
        grid.add_row(*cells)
        yield grid

    def say(self, message: str) -> None:
        self.message = message
        self.ui.print(f"  [dim]{clock(self.elapsed())}[/dim]  {self.ui.public(message)}")

    def __enter__(self) -> "FitStatus":
        from rich.live import Live

        self.live = Live(self, console=self.ui.err, refresh_per_second=8, transient=True)
        self.live.__enter__()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.live.__exit__(*exc)


# ---------------------------------------------------------------- commands
def cmd_fit(args: argparse.Namespace, ui: UI) -> int:
    started = time.perf_counter()
    data_path = Path(args.data)
    out = Path(args.output) if args.output else Path(f"{data_path.stem}.vixana")
    if out.exists() and not args.force:
        raise CliError(f"{out} already exists; pass --force to overwrite it")
    if data_path.exists() and out.resolve() == data_path.resolve():
        raise CliError("the model path is the data file; choose another -o")
    check_writable(out)
    with ui.err.status(f"Checking the {args.engine} engine", spinner="dots"):
        engine = E.require(args.engine)
    df = read_data(ui, args.data)
    if args.target not in df.columns:
        raise CliError(missing_column(args.target, df.columns))
    labelled = int(df[args.target].notna().sum())
    if labelled == 0:
        raise CliError(f"target column {args.target!r} is empty")
    with ui.err.status("Loading the engine", spinner="dots"):
        E.bind_tabicl(verify=True)  # a checkpoint counts only if it matches the frozen sha256
        threads = args.threads or E.default_threads()
    n_rows, n_cols = df.shape
    ui.print(f"[bold]Training[/bold] on [cyan]{data_path.name}[/cyan]: {n_rows:,} rows × {n_cols - 1} feature columns,"
             f" target [cyan]{args.target}[/cyan]"
             + (f" ([yellow]{n_rows - labelled:,} rows without a target are skipped[/yellow])"
                if labelled < n_rows else ""))
    ui.print(f"[dim]engine {args.engine} ({engine['name']}) · budget {data.format_duration(args.time)} · "
             f"{threads} thread{'s' * (threads != 1)} · seed {args.seed} · task {args.task}[/dim]")
    status = FitStatus(ui, args.time)
    with status, engine_quiet(ui.debug), stop_flag(args.engine == "gpu") as should_stop:
        try:
            model = E.fit(args.engine, df, args.target, task=None if args.task == "auto" else args.task,
                          budget_s=args.time, seed=args.seed, threads=threads, progress=status.say,
                          should_stop=should_stop)
        except ValueError as exc:
            raise CliError(str(exc)) from exc
        except InterruptedError as exc:
            raise KeyboardInterrupt from exc
        except RuntimeError as exc:
            if "no completed candidate" in str(exc):
                raise CliError(f"{exc}; give it more time (--time)") from exc
            if args.engine == "gpu":
                raise CliError(str(exc)) from exc
            raise
    fit_seconds = status.elapsed()
    model.vixana_cli = {"cli_version": __version__, "engine": args.engine, "engine_name": engine["name"],
                        "data_file": data_path.name, "rows": n_rows,
                        "labelled_rows": labelled, "columns": n_cols, "feature_columns": n_cols - 1,
                        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "wall_seconds": round(fit_seconds, 2)}
    with ui.err.status(f"Saving {out}", spinner="dots"):
        from .model_io import UnsafeModelError
        try:
            E.save_model(model, out)
        except UnsafeModelError as exc:
            raise CliError(str(exc)) from exc
    total = time.perf_counter() - started
    summary, board = model.summary(), model.leaderboard()

    if ui.json:
        ui.emit({"model_path": str(out), "engine": args.engine, "rows": n_rows, "labelled_rows": labelled,
                 "columns": n_cols,
                 "target": args.target, "task_type": model.task_type, "metric_id": model.metric_id,
                 "oof_metrics": model.oof_metrics, "leaderboard": board, "summary": summary,
                 "fit_seconds": fit_seconds, "total_seconds": total})
        return 0
    ui.print()
    ui.print(f"[bold green]✓[/bold green] Trained in [bold]{data.format_duration(fit_seconds)}[/bold]"
             f" → [bold cyan]{out}[/bold cyan] [dim]({file_size(out)})[/dim]")
    if args.time and fit_seconds < EARLY_FINISH * args.time:
        ui.print(f"[dim]{EARLY_FINISH_NOTE}[/dim]")
    ui.print()
    ui.print(key_values(_model_pairs(model, summary)))
    ui.print()
    ui.print(metrics_table(model.oof_metrics, model.metric_id, "Cross-validated (out-of-fold) metrics"))
    ui.print()
    ui.print(leaderboard_table(board, model.metric_id, LEADERBOARD_ROWS))
    ui.print()
    ui.print(f"Saved [bold cyan]{out}[/bold cyan] · total {data.format_duration(total)}")
    ui.print(f"[dim]Next: vixana predict {out} NEW_DATA.csv[/dim]")
    ui.footer()
    return 0


def _model_pairs(model: Any, summary: dict[str, Any]) -> list[tuple[str, Any]]:
    meta = cli_meta(model)
    pairs: list[tuple[str, Any]] = []
    if meta:
        pairs.append(("Data", f"{meta.get('data_file', '?')} · {meta.get('rows', 0):,} rows × "
                              f"{meta.get('columns', 0)} columns"))
    pairs.append(("Target", model.target_col))
    task = task_label(model.task_type)
    if model.class_order:
        task += f" · classes {', '.join(model.class_order[:8])}{' …' if len(model.class_order) > 8 else ''}"
    pairs.append(("Task", task))
    metric = model.metric_id
    if model.positive_class is not None:
        metric += f" (positive class {model.positive_class})"
    pairs.append(("Metric", metric))
    pairs.append(("Engine", f"{E.model_engine(model)} · {summary['system']} · {summary['route']}"))
    pairs.append(("Settings", f"budget {data.format_duration(summary.get('budget_seconds'))} · "
                              f"{summary.get('threads')} thread{'s' * (summary.get('threads') != 1)} · seed {summary.get('seed')}"))
    if not summary.get("icl_checkpoint_available") and model.task_type != "REGRESSION":
        pairs.append(("Note", "TabICL checkpoint not found at train time; trained without TabICL"))
    return pairs


def cmd_predict(args: argparse.Namespace, ui: UI) -> int:
    import pandas as pd

    data_path = Path(args.data)
    out = Path(args.output) if args.output else Path(f"{data_path.stem}.predictions.csv")
    if data_path.exists() and out.exists() and out.resolve() == data_path.resolve():
        raise CliError("the output path is the input file; choose another -o")
    data.check_output_format(out)
    model = load_model(ui, args.model)
    if args.proba and model.task_type == "REGRESSION":
        raise CliError("--proba needs a classification model; this is a regression model")
    check_writable(out)
    df = read_data(ui, args.data)
    features = list(model.feature_names)
    missing = [c for c in features if c not in df.columns]
    if len(missing) == len(features):
        raise CliError(f"none of the model's {len(features)} training columns are in {data_path.name}")
    if missing:
        ui.print(f"[yellow]![/yellow] {len(missing)} training column(s) missing, treated as empty: "
                 f"{', '.join(missing[:8])}{' …' if len(missing) > 8 else ''}")
    started = time.perf_counter()
    with ui.err.status(f"Predicting {len(df):,} rows", spinner="dots"), engine_quiet(ui.debug), gpu_session(model):
        labels = model.predict(df)
        proba = model.predict_proba(df) if args.proba else None
    result = pd.DataFrame({"prediction": labels})
    if proba is not None:
        for i, c in enumerate(model.class_order):
            result[f"p_{c}"] = proba[:, i]
    data.write_table(result, out)
    seconds = time.perf_counter() - started
    if ui.json:
        ui.emit({"output_path": str(out), "rows": len(result), "columns": list(result.columns),
                 "missing_columns": missing, "seconds": seconds})
        return 0
    ui.print(f"[bold green]✓[/bold green] {len(result):,} predictions → [bold cyan]{out}[/bold cyan]"
             f" [dim]({data.format_duration(seconds)})[/dim]")
    if model.task_type == "REGRESSION":
        s = result["prediction"].describe()
        ui.print(f"[dim]prediction mean {s['mean']:.4g} · min {s['min']:.4g} · max {s['max']:.4g}[/dim]")
    else:
        counts = result["prediction"].value_counts()
        ui.print("[dim]" + " · ".join(f"{k}: {v:,}" for k, v in counts.head(8).items()) + "[/dim]")
    ui.footer()
    return 0


def cmd_evaluate(args: argparse.Namespace, ui: UI) -> int:
    import numpy as np
    import pandas as pd

    model = load_model(ui, args.model)
    df = read_data(ui, args.data)
    target = model.target_col
    if target not in df.columns:
        raise CliError(f"{Path(args.data).name} has no target column {target!r}; evaluate needs the true values")
    df = df[df[target].notna()].reset_index(drop=True)
    if model.task_type == "REGRESSION":
        y = pd.to_numeric(df[target], errors="coerce")
        df, y = df[y.notna()].reset_index(drop=True), y.dropna().to_numpy(dtype=float)
    if len(df) == 0:
        raise CliError(f"{Path(args.data).name} has no rows with a usable target value")
    with ui.err.status(f"Scoring {len(df):,} rows", spinner="dots"), engine_quiet(ui.debug), gpu_session(model):
        if model.task_type == "REGRESSION":
            pred = np.asarray(model.predict(df), dtype=float)
        else:
            pred = model.predict_proba(df)
            y = E.class_labels(df[target]).to_numpy(dtype=object)
        try:
            metrics = E.compute_task_metrics(model, y, pred)
        except ValueError as exc:
            raise CliError(f"could not score these rows: {exc}") from exc
    if ui.json:
        ui.emit({"rows": len(df), "target": target, "task_type": model.task_type, "metric_id": model.metric_id,
                 "metrics": metrics, "oof_metrics": model.oof_metrics})
        return 0
    ui.print(f"[bold]Evaluation[/bold] on [cyan]{Path(args.data).name}[/cyan]: {len(df):,} rows · "
             f"{task_label(model.task_type)} · target [cyan]{target}[/cyan]")
    if metrics.get("rows_unseen_class"):
        ui.print(f"[yellow]![/yellow] {int(metrics['rows_unseen_class'])} row(s) have a class the model never saw;"
                 " they are not scored")
    ui.print()
    ui.print(metrics_table(metrics, model.metric_id, "Metrics on these rows"))
    ui.footer()
    return 0


def cmd_info(args: argparse.Namespace, ui: UI) -> int:
    model = load_model(ui, args.model)
    summary, board = model.summary(), model.leaderboard()
    path = Path(args.model)
    if ui.json:
        ui.emit({"model_path": str(path), "engine": E.model_engine(model), "summary": summary, "leaderboard": board,
                 "cli": cli_meta(model)})
        return 0
    meta = cli_meta(model)
    ui.print(f"[bold cyan]{path}[/bold cyan] [dim]({file_size(path)})[/dim]")
    ui.print()
    pairs = _model_pairs(model, summary)
    if meta.get("trained_at"):
        pairs.append(("Trained", f"{meta['trained_at']} · {data.format_duration(meta.get('wall_seconds'))}"))
    if summary.get("small_data_guard"):
        pairs.append(("Guard", f"small-data guard on ({summary['small_data_guard']['train_rows']} rows)"))
    ui.print(key_values(pairs))
    ui.print()
    ui.print(metrics_table(model.oof_metrics, model.metric_id, "Cross-validated (out-of-fold) metrics"))
    ui.print()
    ui.print(leaderboard_table(board, model.metric_id, show_all=args.all))
    for note in summary.get("notes") or []:
        if str(note).rstrip().endswith(":"):
            continue
        ui.print(f"[dim]note: {ui.public(str(note))}[/dim]")
    ui.footer()
    return 0


def _memory() -> tuple[float | None, float | None]:
    try:
        import psutil
        vm = psutil.virtual_memory()
        return vm.total / 2**30, vm.available / 2**30
    except ImportError:
        pass
    try:
        info = {line.split(":")[0]: int(line.split()[1]) for line in Path("/proc/meminfo").read_text().splitlines()}
        return info["MemTotal"] / 2**20, info.get("MemAvailable", 0) / 2**20
    except (OSError, KeyError, ValueError, IndexError):
        return None, None


def _gpu_hardware() -> str | None:
    """``name, memory`` of the first NVIDIA GPU, from nvidia-smi (None without one)."""
    import shutil
    import subprocess

    if not shutil.which("nvidia-smi"):
        return None
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return out.splitlines()[0].strip() if out else None


def cmd_doctor(args: argparse.Namespace, ui: UI) -> int:
    checks: list[dict[str, Any]] = []

    def add(name: str, status: str, detail: str) -> None:
        checks.append({"check": name, "status": status, "detail": ui.public(detail)})

    py = sys.version_info
    add("python", "ok" if py >= (3, 10) else "fail",
        platform.python_version() if ui.release else f"{platform.python_version()} ({sys.executable})")
    add("platform", "ok", f"{platform.system()} {platform.release()} {platform.machine()}")
    usable = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count()
    add("cpus", "ok", f"{os.cpu_count()} logical, {usable} usable by this process")
    total, avail = _memory()
    add("memory", "ok" if total else "warn",
        f"{total:.1f} GiB total, {avail:.1f} GiB available" if total else "unknown")
    for lib in DOCTOR_LIBRARIES:
        try:
            add(lib, "ok", metadata.version(lib))
        except metadata.PackageNotFoundError:
            add(lib, "fail" if lib in REQUIRED_LIBRARIES else "warn", "not installed")
    try:
        with engine_quiet(ui.debug):
            freeze = E.freeze_check()
        expected = {k: v["name"] for k, v in E.ENGINES.items()}
        same = freeze["system"] == E.ENGINE_NAME and freeze["engines"] == expected
        where = "" if ui.release else f" ({E.ENGINE_MODULE})"
        add("engine cpu", "ok" if same else "fail",
            f"{freeze['engines']['cpu']}{where}" + ("" if same else f"; the CLI expects {expected}"))
        add("freeze", "ok", "consistent" if ui.release else
            f"frozen_routes {', '.join(freeze['routes'])}; small_data_guard "
            f"rows<{freeze['small_rows']}, prior {freeze['small_prior']:g}")
    except Exception as exc:  # noqa: BLE001 - doctor reports every failure
        add("engine cpu", "fail", f"{type(exc).__name__}: {exc}")
    gpu = _gpu_hardware()
    try:
        with engine_quiet(ui.debug):
            ok, reason = E.gpu_available(refresh=True)
            env = E.gpu_environment()
        detail = f"{E.ENGINES['gpu']['name']}: " + ("ready" if ok else reason) + (f"; GPU {gpu}" if gpu else "; no GPU")
        if not ui.release:
            detail += f"; python {env['python']}; models {env['models']}"
        add("engine gpu", "ok" if ok else "warn", detail)
    except Exception as exc:  # noqa: BLE001
        add("engine gpu", "warn", f"{type(exc).__name__}: {exc}")
    try:
        icl = E.tabicl_checkpoint(verify=True)
        if icl["path"] is not None:
            add("tabicl checkpoint", "ok", "present (sha256 matches the freeze record)" if ui.release else
                f"{icl['path']} ({icl['source']}; sha256 matches the freeze record)")
        else:
            bad = f"; sha256 mismatch: {', '.join(icl['rejected'])}" if icl["rejected"] else ""
            add("tabicl checkpoint", "warn", "missing (classification runs without TabICL)" + (
                "" if ui.release else f"; looked in {', '.join(icl['tried'])}{bad}; set VIXANA_TABICL_CHECKPOINT "
                                      f"or copy {E.TABICL_FILE} to {E.user_data_dir() / 'models' / 'tabicl'}"))
    except Exception as exc:  # noqa: BLE001
        add("tabicl checkpoint", "warn", f"{type(exc).__name__}: {exc}")
    failed = any(c["status"] == "fail" for c in checks)
    if ui.json:
        ui.emit({"ok": not failed, "checks": checks})
        return 1 if failed else 0
    from rich.table import Table

    table = Table(box=None, padding=(0, 2), show_header=False)
    table.add_column()
    table.add_column(style="bold", no_wrap=True)
    table.add_column(overflow="fold")
    marks = {"ok": "[green]✓[/green]", "warn": "[yellow]![/yellow]", "fail": "[red]✗[/red]"}
    for c in checks:
        table.add_row(marks[c["status"]], c["check"], c["detail"])
    ui.print(table)
    ui.print()
    ui.print("[bold red]Some required checks failed.[/bold red]" if failed else "[bold green]Ready.[/bold green]")
    ui.footer()
    return 1 if failed else 0


def cmd_version(args: argparse.Namespace, ui: UI) -> int:
    engines = {k: v["name"] for k, v in E.ENGINES.items()}
    info = {"vixana": __version__, "engine": E.ENGINE_NAME, "engines": engines, "default_engine": E.engine_default(),
            "execution_class": E.EXECUTION_CLASS, "python": platform.python_version()}
    if ui.json:
        ui.emit(info)
    else:
        listed = ", ".join(f"{k}={v}" for k, v in engines.items())
        print(f"vixana {__version__} (engines {listed}; {E.EXECUTION_CLASS}, python {info['python']})")
    return 0


def cmd_login(args: argparse.Namespace, ui: UI) -> int:
    from rich.markup import escape

    server = (args.server or "").rstrip("/") if args.server != "local" else ""
    website = not server and not args.google and bool(account.accounts_url())
    where = "your Vixana account" if website else server or "this computer"
    ui.print(f"Signing in to [bold]{escape(where)}[/bold]{'' if website else ' with Google'}…")
    try:
        acct = account.login(server=server, device=args.device, open_browser=not args.no_browser,
                             google=args.google, say=lambda m: ui.print(escape(m)))
    except account.AccountError as exc:
        raise CliError(str(exc)) from None
    if ui.json:
        ui.emit({"signed_in": True, "mode": acct["mode"], "server": acct.get("server"), "user": acct["user"]})
    else:
        ui.print(f"[green]✓[/green] Signed in as [bold]{escape(acct['user']['email'])}[/bold] ({escape(where)})")
    return 0


def cmd_logout(args: argparse.Namespace, ui: UI) -> int:
    acct = account.logout()
    if ui.json:
        ui.emit({"signed_out": bool(acct)})
    else:
        ui.print("Signed out." if acct else "You were not signed in.")
    return 0


def cmd_whoami(args: argparse.Namespace, ui: UI) -> int:
    acct = account.load()
    if ui.json:
        ui.emit({"signed_in": bool(acct), **({"mode": acct["mode"], "server": acct.get("server"),
                                               "user": acct["user"], "expires_at": acct["expires_at"]} if acct else {})})
        return 0 if acct else 1
    if not acct:
        ui.print("Not signed in. Run [bold]vixana login[/bold].")
        return 1
    from rich.markup import escape

    if acct.get("mode") == "vixana":
        try:
            acct = account.refresh_account(acct)
        except account.AccountError as exc:
            raise CliError(str(exc)) from None
    where = "Vixana account" if acct.get("mode") == "vixana" else acct.get("server") or "this computer"
    days = max(0, int((float(acct["expires_at"]) - time.time()) / 86400))
    ui.print(f"[bold]{escape(acct['user']['display_name'])}[/bold] <{escape(acct['user']['email'])}> · "
             f"{escape(where)} · session ends in {days} day(s)")
    return 0


def cmd_jobs(args: argparse.Namespace, ui: UI) -> int:
    try:
        jobs = account.server_get("/studio/jobs").get("jobs", [])
    except account.AccountError as exc:
        raise CliError(str(exc)) from None
    if ui.json:
        ui.emit({"jobs": jobs})
        return 0
    from rich.table import Table

    table = Table(title=f"{len(jobs)} job(s)", title_justify="left")
    for col in ("run", "name", "status", "target", "metric"):
        table.add_column(col)
    for j in jobs[:50]:
        table.add_row(str(j.get("run_id", ""))[:12], str(j.get("name") or ""), str(j.get("status", "")),
                      str(j.get("target") or ""), str(j.get("best_score") or j.get("metric") or ""))
    ui.print(table)
    return 0


def _comparison() -> tuple[Any, Any]:
    E.shared()  # sets up the engine's environment (user GPU environment, pretrained model) before the backend import
    import importlib

    return (importlib.import_module("backend.automl.comparison.run"),
            importlib.import_module("backend.automl.comparison.install"))


def cmd_compare(args: argparse.Namespace, ui: UI) -> int:
    run, inst = _comparison()
    action = args.compare_action or "list"
    if action == "list":
        systems = [s for s in run.available_systems() if not s.get("vixana")]
        if ui.json:
            ui.emit({"systems": systems, "folder": str(inst.compare_root())})
            return 0
        from rich.table import Table

        table = Table(title="Comparison systems", title_justify="left", title_style="bold", box=None,
                      padding=(0, 2))
        for col in ("name", "system", "installed", "size", "license"):
            table.add_column(col)
        for s in systems:
            state = "[green]yes[/green]" if s["installed"] else (f"[yellow]no[/yellow] [dim]({s['needs']})[/dim]"
                                                                  if s.get("needs") else "[dim]no[/dim]")
            table.add_row(f"[cyan]{s['system']}[/cyan]", s["label"], state,
                          f"≈ {s['size_gb']} GB" if s.get("size_gb") else "", s["license"])
        ui.print(table)
        ui.print()
        ui.print("[dim]Install one:[/dim] vixana compare install flaml270   [dim]· all of them:[/dim] "
                 "vixana compare install all")
        ui.print("[dim]Then:[/dim] vixana compare run data.csv -t TARGET --with flaml270,h2o --time 5m")
        return 0
    if action in ("install", "remove"):
        names = list(inst.SPECS) if args.names == ["all"] else args.names
        unknown = [n for n in names if n not in inst.SPECS]
        if unknown:
            raise CliError(f"unknown comparison system {unknown[0]!r}; choose from {', '.join(inst.SPECS)} or all")
        done = []
        for name in names:
            if action == "remove":
                if inst.remove(name):
                    ui.print(f"[green]✓[/green] removed {name}")
                    done.append(name)
                continue
            lacking = inst.missing_requirement(name)
            if lacking:
                ui.print(f"[yellow]skipped {name}:[/yellow] {lacking}")
                continue
            try:
                inst.install(name, say=lambda m: ui.print(f"  [dim]{m}[/dim]"))
            except Exception as exc:  # noqa: BLE001 - pip or venv failure; report and go on to the next system
                ui.print(f"[red]✗[/red] {name}: {exc}")
                continue
            done.append(name)
        if ui.json:
            ui.emit({action: done})
        return 0 if len(done) == len(names) or action == "remove" else 1
    # run
    data_path = Path(args.data)
    systems = run.normalize_systems(args.with_systems or "")
    if not systems:
        raise CliError("choose the systems to run with --with, for example --with flaml270,h2o "
                       "(vixana compare list shows them)")
    missing = [s for s in systems if not run.interpreter(s).is_file()]
    if missing:
        raise CliError(f"{', '.join(missing)} not installed; run: vixana compare install {' '.join(missing)}")
    E.require(args.engine)
    df = read_data(ui, args.data)
    if args.target not in df.columns:
        raise CliError(missing_column(args.target, df.columns))
    out = Path(args.output) if args.output else Path(f"{data_path.stem}.compare")
    out.mkdir(parents=True, exist_ok=True)
    threads = args.threads or E.default_threads()
    labels = ", ".join(run.LABELS[s] for s in systems)
    ui.print(f"[bold]Comparing[/bold] Vixana with {labels} on [cyan]{data_path.name}[/cyan]: one 80/20 split, "
             f"{data.format_duration(args.time)} each")
    status = FitStatus(ui, None)
    with status, engine_quiet(ui.debug), stop_flag(args.engine == "gpu") as should_stop:
        result = run.run_comparison(df=df, target_col=args.target, systems=systems, budget_seconds=args.time,
                                    threads=threads, seed=args.seed, run_dir=out,
                                    task_hint=None if args.task == "auto" else args.task, progress=status.say,
                                    should_stop=should_stop, engine=args.engine)
    board = result.to_dict()
    if ui.json:
        ui.emit({**board, "folder": str(out)})
        return 0
    from rich.table import Table

    metric = result.metric_id
    table = Table(title=f"Held-out {metric} on {result.holdout_rows:,} rows", title_justify="left",
                  title_style="bold", box=None, padding=(0, 2))
    for col in ("rank", "system", metric, "time", "status"):
        table.add_column(col)
    for r in sorted(result.results, key=lambda r: (r.rank is None, r.rank or 0)):
        table.add_row(str(r.rank or ""), r.label, "" if r.primary is None else f"{r.primary:.4f}",
                      data.format_duration(r.seconds) if r.seconds else "",
                      r.status if r.status == "COMPLETED" else f"[yellow]{r.status}[/yellow] {r.error[:60]}")
    ui.print()
    ui.print(table)
    ui.print()
    ui.print(f"Saved [bold cyan]{out}/comparison.csv[/bold cyan] and comparison.json")
    return 0


def show_home(ui: UI) -> int:
    fancy = banner.use_logo()
    ui.print(banner.render(fancy), soft_wrap=True, crop=False)
    ui.print(f"[bold]vixana {__version__}[/bold] [dim]· {E.ENGINE_NAME} · {banner.TAGLINE}[/dim]")
    ui.print()
    ui.print("Usage: [bold]vixana[/bold] [cyan]<command>[/cyan] [dim]\\[options][/dim]")
    ui.print()
    from rich.table import Table

    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold cyan")
    table.add_column(style="dim")
    table.add_column()
    for name, usage, text in COMMANDS:
        table.add_row(f"  {name}", usage, text)
    ui.print(table)
    ui.print()
    ui.print("[dim]Example:[/dim] vixana fit train.csv -t churn --time 10m")
    ui.print("[dim]Run[/dim] vixana <command> --help [dim]for options.[/dim]")
    ui.print()
    ui.footer()
    return 0


# ---------------------------------------------------------------- parser
# A run that ends well inside its budget did not stop short: every candidate finished. Filling the rest of the
# budget with more search was tested and rejected (docs/research/budget_fill_v1_result.md).
EARLY_FINISH = 0.9
EARLY_FINISH_NOTE = ("Finished before the time budget: every candidate model finished, "
                     "and more time would not change the result.")


def time_budget(text: str) -> float:
    try:
        return data.parse_duration(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a whole number, got {text!r}") from None
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--debug", action="store_true", default=argparse.SUPPRESS,
                        help=argparse.SUPPRESS if release_mode() else "show full tracebacks and library warnings")
    as_json = argparse.ArgumentParser(add_help=False)
    as_json.add_argument("--json", action="store_true", help="print a machine-readable JSON result on stdout")

    parser = argparse.ArgumentParser(
        prog="vixana", description="Vixana: local-first AutoML in your terminal. Your data stays on this machine.",
        epilog=banner.FOOTER, parents=[common])
    parser.add_argument("-V", "--version", action="store_true", help="print the version and exit")
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    fit = sub.add_parser("fit", parents=[common, as_json], help="train a model and save it as a .vixana file",
                         description="Train Vixana on a table and save the fitted model.")
    fit.add_argument("data", metavar="DATA", help="training table (csv, tsv, txt, parquet, feather, json, jsonl, xlsx)")
    fit.add_argument("-t", "--target", required=True, metavar="COL", help="the column to predict")
    fit.add_argument("--time", type=time_budget, default=time_budget("5m"), metavar="BUDGET",
                     help="training budget: 300, 90s, 5m, 1.5h, 1h30m (default 5m)")
    fit.add_argument("--task", choices=("auto", "classification", "regression"), default="auto",
                     help="task type (default auto)")
    fit.add_argument("--threads", type=positive_int, default=None, metavar="N",
                     help="CPU threads (default: VIXANA_CORE_THREADS, else half the CPUs up to 4)")
    fit.add_argument("--seed", type=int, default=42, help="random seed (default 42)")
    fit.add_argument("--engine", choices=E.engine_names(), default=E.engine_default(),
                     help="cpu = Core V5.7.1, gpu = G-final (default: VIXANA_ENGINE, else cpu)")
    fit.add_argument("-o", "--output", metavar="MODEL", help="model file to write (default <data stem>.vixana)")
    fit.add_argument("-f", "--force", action="store_true", help="overwrite an existing model file")
    fit.set_defaults(handler=cmd_fit)

    predict = sub.add_parser("predict", parents=[common, as_json], help="write predictions for new rows",
                             description="Predict new rows; extra columns (the target too) are ignored.")
    predict.add_argument("model", metavar="MODEL", help="a .vixana model file")
    predict.add_argument("data", metavar="DATA", help="table to predict")
    predict.add_argument("-o", "--output", metavar="OUT",
                         help="output table; format by extension (default <data stem>.predictions.csv)")
    predict.add_argument("--proba", action="store_true", help="also write p_<class> probability columns")
    predict.set_defaults(handler=cmd_predict)

    evaluate = sub.add_parser("evaluate", parents=[common, as_json], help="score a model on rows that have the target",
                              description="Score a model on a table that contains the target column.")
    evaluate.add_argument("model", metavar="MODEL", help="a .vixana model file")
    evaluate.add_argument("data", metavar="DATA", help="table with the target column")
    evaluate.set_defaults(handler=cmd_evaluate)

    info = sub.add_parser("info", parents=[common, as_json], help="show a model's summary and leaderboard")
    info.add_argument("model", metavar="MODEL", help="a .vixana model file")
    info.add_argument("--all", action="store_true", help="list every candidate, including ones not run or failed")
    info.set_defaults(handler=cmd_info)

    doctor = sub.add_parser("doctor", parents=[common, as_json], help="check this machine and the engine install")
    doctor.set_defaults(handler=cmd_doctor)

    login = sub.add_parser("login", parents=[common, as_json], help="sign in to your Vixana account",
                           description="Sign in on the Vixana website and link this computer to your account (like "
                                       "Claude Code). --google: sign in with Google on this computer only; --server: "
                                       "a Vixana server.")
    login.add_argument("--server", metavar="URL", default=account.default_server(),
                       help="Vixana server to sign in to (default: VIXANA_SERVER, else this computer; 'local' forces it)")
    login.add_argument("--device", action="store_true",
                       help="no browser here (SSH): show a code to enter at google.com/device on another device")
    login.add_argument("--no-browser", action="store_true", help="print the sign-in link instead of opening it")
    login.add_argument("--google", action="store_true",
                       help="sign in with Google directly, on this computer only (no Vixana account)")
    login.set_defaults(handler=cmd_login)
    logout = sub.add_parser("logout", parents=[common, as_json], help="sign out")
    logout.set_defaults(handler=cmd_logout)
    whoami = sub.add_parser("whoami", parents=[common, as_json], help="show who is signed in")
    whoami.set_defaults(handler=cmd_whoami)
    jobs = sub.add_parser("jobs", parents=[common, as_json], help="list the jobs on the Vixana server you signed in to")
    jobs.set_defaults(handler=cmd_jobs)

    compare = sub.add_parser("compare", parents=[common, as_json],
                             help="run other AutoML systems next to Vixana on the same rows",
                             description="Install AutoGluon, H2O, FLAML, LightAutoML or MLJAR (each in its own "
                                         "environment) and run them next to Vixana on one held-out split.")
    csub = compare.add_subparsers(dest="compare_action", metavar="<action>")
    csub.add_parser("list", parents=[common, as_json], help="show the systems and whether they are installed")
    for verb, text in (("install", "install systems (NAME ..., or all)"), ("remove", "remove installed systems")):
        p = csub.add_parser(verb, parents=[common, as_json], help=text)
        p.add_argument("names", nargs="+", metavar="NAME", help="system name from vixana compare list, or all")
    crun = csub.add_parser("run", parents=[common, as_json], help="train Vixana and the chosen systems, then rank them")
    crun.add_argument("data", metavar="DATA", help="table with the target column")
    crun.add_argument("-t", "--target", required=True, metavar="COL", help="the column to predict")
    crun.add_argument("--with", dest="with_systems", metavar="NAMES", help="comma-separated systems, e.g. flaml270,h2o")
    crun.add_argument("--time", type=time_budget, default=time_budget("5m"), metavar="BUDGET",
                      help="budget per system (default 5m)")
    crun.add_argument("--task", choices=("auto", "classification", "regression"), default="auto")
    crun.add_argument("--threads", type=positive_int, default=None, metavar="N")
    crun.add_argument("--seed", type=int, default=42)
    crun.add_argument("--engine", choices=E.engine_names(), default=E.engine_default())
    crun.add_argument("-o", "--output", metavar="DIR", help="folder for the results (default <data stem>.compare)")
    compare.set_defaults(handler=cmd_compare, compare_action=None)

    version = sub.add_parser("version", parents=[common, as_json], help="print version information")
    version.set_defaults(handler=cmd_version)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse: 0 for --help, 2 for usage errors
        return int(exc.code or 0) if isinstance(exc.code, int) else 2
    ui = UI(json_mode=bool(getattr(args, "json", False)), debug=bool(getattr(args, "debug", False)),
            release=release_mode())
    if args.version:
        args.command, args.handler = "version", cmd_version
    try:
        if not args.command:
            if interactive_ok():
                from .repl import run as run_repl
                return run_repl(ui)
            return show_home(ui)
        if account.login_required() and args.command not in NO_LOGIN_NEEDED and account.load() is None:
            raise CliError("sign in first: vixana login")
        return args.handler(args, ui)
    except KeyboardInterrupt:
        ui.print("[yellow]interrupted[/yellow]")
        return 130
    except (CliError, data.DataError, E.EngineUnavailable) as exc:
        return fail(ui, str(exc))
    except ModuleNotFoundError as exc:
        return fail(ui, f"missing Python package {exc.name!r}; run vixana doctor")
    except Exception as exc:  # noqa: BLE001 - short message unless --debug
        return fail(ui, f"{type(exc).__name__}: {exc}", hint=True)


def interactive_ok() -> bool:
    """``vixana`` with no command opens the interactive session on a real terminal (``VIXANA_NO_REPL=1`` turns it
    off); in pipes and scripts it prints the command list."""
    if os.environ.get("VIXANA_NO_REPL") == "1":
        return False
    try:
        return sys.stdin.isatty() and sys.stdout.isatty()
    except (AttributeError, ValueError):
        return False


def fail(ui: UI, message: str, hint: bool = False) -> int:
    """Exit code 1: a short message on stderr (the traceback with --debug); with --json also {"error": ...} on
    stdout."""
    from rich.markup import escape

    if ui.debug:
        ui.err.print_exception()
    message = ui.public(message)
    suffix = " [dim](--debug for the traceback)[/dim]" if hint and not ui.debug and not ui.release else ""
    ui.print(f"[bold red]error:[/bold red] {escape(message)}{suffix}")
    if ui.json:
        ui.emit({"error": message})
    return 1
