"""Table reading/writing by file extension and time-budget parsing. pandas is imported lazily."""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

READ_FORMATS = (".csv", ".tsv", ".txt", ".parquet", ".pq", ".feather", ".json", ".jsonl", ".xlsx", ".xls")
WRITE_FORMATS = (".csv", ".tsv", ".txt", ".parquet", ".pq", ".feather", ".json", ".jsonl", ".xlsx")
_DURATION = re.compile(r"^(?:(?P<h>\d+(?:\.\d+)?)h)?(?:(?P<m>\d+(?:\.\d+)?)m)?(?:(?P<s>\d+(?:\.\d+)?)s)?$")


class DataError(Exception):
    """A user-facing problem with an input or output file."""


def parse_duration(text: str) -> float:
    """``300``, ``90s``, ``5m``, ``1.5h``, ``1h30m`` -> seconds; anything else raises ``ValueError``."""
    raw = str(text).strip().lower()
    if re.fullmatch(r"\d+(?:\.\d+)?", raw):
        seconds = float(raw)
    else:
        match = _DURATION.match(raw)
        if not raw or not match or not any(match.groupdict().values()):
            raise ValueError(f"invalid time {text!r}: use seconds or units, e.g. 300, 90s, 5m, 1.5h, 1h30m")
        parts = {k: float(v) for k, v in match.groupdict().items() if v}
        seconds = 3600 * parts.get("h", 0.0) + 60 * parts.get("m", 0.0) + parts.get("s", 0.0)
    if seconds <= 0:
        raise ValueError(f"invalid time {text!r}: the budget must be more than zero")
    return seconds


def format_duration(seconds: float | None) -> str:
    if seconds is None:
        return "no limit"
    seconds = max(0.0, float(seconds))
    if seconds < 60:
        return f"{seconds:.1f}s"
    h, rest = divmod(int(round(seconds)), 3600)
    m, s = divmod(rest, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else f"{m}m{s:02d}s"


def _sniff_separator(path: Path) -> str:
    with path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
        sample = handle.read(64 * 1024)
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        first = sample.splitlines()[0] if sample else ""
        counts = {sep: first.count(sep) for sep in ",;\t|"}
        best = max(counts, key=counts.get)
        return best if counts[best] else ","


def read_table(path: str | Path) -> Any:
    import pandas as pd

    path = Path(path)
    if not path.exists():
        raise DataError(f"file not found: {path}")
    if path.is_dir():
        raise DataError(f"{path} is a directory, not a data file")
    suffix = path.suffix.lower()
    try:
        if suffix in (".csv", ".txt", ""):
            df = pd.read_csv(path, sep=_sniff_separator(path), low_memory=False)
        elif suffix == ".tsv":
            df = pd.read_csv(path, sep="\t", low_memory=False)
        elif suffix in (".parquet", ".pq"):
            df = pd.read_parquet(path)
        elif suffix == ".feather":
            df = pd.read_feather(path)
        elif suffix == ".jsonl":
            df = pd.read_json(path, lines=True)
        elif suffix == ".json":
            try:
                df = pd.read_json(path)
            except ValueError:
                df = pd.read_json(path, lines=True)
        elif suffix in (".xlsx", ".xls"):
            df = pd.read_excel(path)
        else:
            raise DataError(f"unsupported file type {suffix!r}; use one of {', '.join(READ_FORMATS)}")
    except DataError:
        raise
    except ImportError as exc:
        raise DataError(f"reading {suffix} files needs an extra library: {exc}") from exc
    except Exception as exc:
        raise DataError(f"could not read {path}: {exc}") from exc
    if df.shape[1] == 0 or len(df) == 0:
        raise DataError(f"{path} has no rows or no columns")
    df.columns = [str(c) for c in df.columns]
    return df


def check_output_format(path: str | Path) -> str:
    suffix = Path(path).suffix.lower()
    if suffix not in WRITE_FORMATS and suffix != "":
        raise DataError(f"unsupported output type {suffix!r}; use one of {', '.join(WRITE_FORMATS)}")
    return suffix


def write_table(df: Any, path: str | Path) -> Path:
    path = Path(path)
    suffix = check_output_format(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if suffix in (".csv", ".txt", ""):
            df.to_csv(path, index=False)
        elif suffix == ".tsv":
            df.to_csv(path, sep="\t", index=False)
        elif suffix in (".parquet", ".pq"):
            df.to_parquet(path, index=False)
        elif suffix == ".feather":
            df.reset_index(drop=True).to_feather(path)
        elif suffix == ".json":
            df.to_json(path, orient="records", indent=1)
        elif suffix == ".jsonl":
            df.to_json(path, orient="records", lines=True)
        elif suffix == ".xlsx":
            df.to_excel(path, index=False)
    except ImportError as exc:
        raise DataError(f"writing {suffix} files needs an extra library: {exc}") from exc
    return path
