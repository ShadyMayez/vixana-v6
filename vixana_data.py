"""Vixana's Data section from a notebook. Every Studio notebook has it as ``vixana``::

    vixana.datasets()                      # what is in Data › Datasets (a table)
    df = vixana.load("customers")          # a dataset by name or id -> pandas DataFrame (CSV, Excel, Parquet, …)
    vixana.save(df, "scored customers")    # keep a DataFrame in Data › Datasets
    vixana.models()                        # trained and uploaded models
    out = vixana.predict("run_…", df)      # predict with one; trained models are never refitted

It reads the same library the app shows, for the user who opened the notebook.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pandas as pd


def _library() -> Any:
    from backend.library.store import Library

    studio = Path(os.environ.get("VIXANA_STUDIO_HOME") or Path.cwd())
    outputs = Path(os.environ.get("VIXANA_OUTPUTS_DIR") or studio / "outputs")
    return Library(studio, outputs)


def _user() -> str:
    return os.environ.get("VIXANA_LIBRARY_USER") or "local"


def datasets() -> pd.DataFrame:
    rows = _library().datasets(_user())
    return pd.DataFrame([{k: d.get(k) for k in ("name", "id", "rows", "format", "source", "kept")} for d in rows])


def load(name: str, sheet: str | int | None = None) -> pd.DataFrame:
    lib = _library()
    return lib.load(_user(), lib.find_dataset(_user(), name), sheet)


def save(df: pd.DataFrame, name: str, mode: str = "new", fmt: str = "csv") -> dict[str, Any]:
    """``mode``: new, replace (a dataset with the same name) or append."""
    import json

    rows = json.loads(df.to_json(orient="records", date_format="iso", default_handler=str))
    return _library().save_rows(_user(), name, rows, mode, fmt)


def models() -> pd.DataFrame:
    rows = _library().models(_user())
    return pd.DataFrame([{k: m.get(k) for k in ("name", "id", "kind", "source", "task", "target", "score")}
                         for m in rows])


def predict(model: str, df: pd.DataFrame, **options: Any) -> pd.DataFrame:
    import json

    lib = _library()
    ids = {m["id"]: m for m in lib.models(_user())}
    if model not in ids:
        match = [m["id"] for m in ids.values() if m.get("name") == model]
        if not match:
            raise ValueError(f"no model called {model!r}; see vixana.models()")
        model = match[0]
    rows = json.loads(df.to_json(orient="records", date_format="iso", default_handler=str))
    return pd.DataFrame(lib.predict(_user(), model, rows, **options))
