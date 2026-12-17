"""The Data library: everything Vixana keeps for a user, in one place.

- **Datasets**: tables you uploaded or kept (CSV, Excel, Parquet, JSON, …), in
  ``<studio>/library/<user>/datasets/<id>.<ext>`` with ``<id>.json`` beside each. Files Vixana already made
  elsewhere (an experiment's training data, prediction files) are *found* and listed where they are; keeping one
  copies it in. Nothing outside the library is moved or deleted.
- **Models**: the models you trained here (finished experiments), and models you uploaded from anywhere:
  ``.vixana`` files, scikit-learn (joblib / pickle), ONNX, and Hugging Face models (a folder or a model id), in
  ``<studio>/library/<user>/models/<id>/`` with ``model.json``.
- **Predict** with any of them on rows (``predict``), for the n8n nodes, notebooks and the Data page. Trained and
  ``.vixana`` models replay their fitted state; nothing is ever refitted.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

TABLE_SUFFIXES = (".csv", ".tsv", ".txt", ".parquet", ".pq", ".feather", ".json", ".jsonl", ".xlsx", ".xls")
MODEL_KINDS = ("vixana", "sklearn", "onnx", "huggingface")
HF_TASKS = ("text-classification", "sentiment-analysis", "zero-shot-classification", "token-classification",
            "summarization", "translation", "text-generation", "fill-mask", "question-answering",
            "feature-extraction", "image-classification")
# records an experiment writes about itself: not the user's data
BOOKKEEPING = {"metrics.json", "leaderboard.json", "comparison.json", "comparison.csv", "gate5_custody.json",
               "run_logs.json", "model_card.json", "evidence.json", "state_transitions.jsonl"}
ID = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
MAX_ROWS_OUT = 50_000


class LibraryError(ValueError):
    """Shown to the user as it is."""


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", text).strip("-").lower()[:40] or "item"


def _now() -> float:
    return time.time()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    tmp.replace(path)


def read_table(path: Path, sheet: str | int | None = None) -> pd.DataFrame:
    from vixana_cli.data import DataError
    from vixana_cli.data import read_table as cli_read

    if path.suffix.lower() in (".xlsx", ".xls") and sheet not in (None, ""):
        try:
            return pd.read_excel(path, sheet_name=sheet)
        except ImportError as exc:
            raise LibraryError("Excel support is not installed (openpyxl); install it in Data › Settings") from exc
    try:
        return cli_read(path)
    except ImportError as exc:
        raise LibraryError(f"cannot open {path.suffix} files here: {exc}") from exc
    except DataError as exc:
        raise LibraryError(str(exc)) from exc


def jsonable(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Rows as plain JSON values (NaN -> None, numpy and timestamps -> Python)."""
    return json.loads(df.to_json(orient="records", date_format="iso", default_handler=str))


def describe(df: pd.DataFrame) -> list[dict[str, Any]]:
    out = []
    for col in df.columns:
        s = df[col]
        out.append({"name": str(col), "type": str(s.dtype), "missing": int(s.isna().sum()),
                    "unique": int(s.nunique(dropna=True)) if len(s) <= 200_000 else None})
    return out


class Library:
    def __init__(self, studio_home: Path, outputs_dir: Path) -> None:
        self.root = studio_home / "library"
        self.outputs_dir = outputs_dir
        self._models: Any = None  # automations.nodes.ModelBox, made on first use
        from .datacenter import DataCenter

        self.center = DataCenter(self)  # buckets, versions, search, shares, rules (see datacenter.py)

    # ---------------------------------------------------------------------------------------- folders
    def datasets_dir(self, user: str) -> Path:
        path = self.root / _slug(user) / "datasets"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def models_dir(self, user: str) -> Path:
        path = self.root / _slug(user) / "models"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def modelbox(self) -> Any:
        if self._models is None:
            from backend.automations.nodes import ModelBox

            self._models = ModelBox(self.outputs_dir)
        return self._models

    # ---------------------------------------------------------------------------------------- datasets
    def datasets(self, user: str) -> list[dict[str, Any]]:
        kept = []
        for meta_path in sorted(self.datasets_dir(user).glob("*.json")):
            meta = _read_json(meta_path)
            if meta.get("id") and (self.datasets_dir(user) / meta.get("file", "")).is_file():
                kept.append({**meta, "kept": True})
        kept.sort(key=lambda m: -float(m.get("created") or 0))
        return kept + self.found(user, {m.get("origin") for m in kept})

    def found(self, user: str, already: set[Any]) -> list[dict[str, Any]]:  # noqa: ARG002 - per-user later
        """Tables Vixana made elsewhere: experiments' training data and prediction files."""
        out: list[dict[str, Any]] = []
        for run_dir in sorted(self.outputs_dir.glob("run_*"), key=lambda p: -p.stat().st_mtime):
            for f in run_dir.glob("*"):
                if f.suffix.lower() not in TABLE_SUFFIXES or f.name in ("leaderboard.csv", "oof_predictions.csv"):
                    continue
                if f.name.startswith(("core_", "studio_")) or f.name in BOOKKEEPING or not f.is_file():
                    continue
                out.append(self._found(f, "experiment", f"{run_dir.name}/{f.name}"))
        scoring = self.outputs_dir / "scoring"
        for f in sorted(scoring.glob("*"), key=lambda p: -p.stat().st_mtime) if scoring.exists() else []:
            if f.suffix.lower() in TABLE_SUFFIXES:
                out.append(self._found(f, "prediction", f"scoring/{f.name}"))
        return [m for m in out if m["origin"] not in already]

    def _found(self, path: Path, source: str, rel: str) -> dict[str, Any]:
        st = path.stat()
        return {"id": "found:" + rel, "name": path.name, "file": rel, "format": path.suffix.lower().lstrip("."),
                "size": st.st_size, "created": st.st_mtime, "source": source, "origin": rel, "kept": False}

    def dataset_path(self, user: str, dataset_id: str) -> Path:
        if dataset_id.startswith("found:"):
            rel = dataset_id[6:]
            path = (self.outputs_dir / rel).resolve()
            if not path.is_relative_to(self.outputs_dir.resolve()) or not path.is_file():
                raise LibraryError("that file is no longer there")
            return path
        if not ID.match(dataset_id):
            raise LibraryError("not a dataset id")
        meta = _read_json(self.datasets_dir(user) / f"{dataset_id}.json")
        path = self.datasets_dir(user) / str(meta.get("file") or "")
        if not meta or not path.is_file():
            raise LibraryError("dataset not found")
        return path

    def find_dataset(self, user: str, ref: str, agent: str | None = None) -> str:
        """A dataset id from an id, a name (``vixana.load("customers")``) or a path (``bucket/folder/name``).
        With ``agent`` set, only objects in buckets that agent may read are found."""
        items = self.datasets(user)
        if agent:
            allowed = {o["id"] for o in self.center.objects(user, agent=agent)}
            items = [m for m in items if m["id"] in allowed]
        for m in items:
            if ref in (m["id"], m["name"], Path(str(m["name"])).stem):
                return m["id"]
        for m in items:  # a path: bucket/folder/name, or folder/name in the Library bucket
            path = self.center.path_of(m)
            if ref in (path, path.split("/", 1)[-1] if path.startswith("main/") else path):
                return m["id"]
        if agent and any(ref in (m["id"], m["name"], Path(str(m["name"])).stem) for m in self.datasets(user)):
            raise LibraryError(f"{agent} may not read the bucket that holds {ref!r}")
        raise LibraryError(f"no dataset called {ref!r}")

    def readable_datasets(self, user: str, agent: str | None = None) -> list[dict[str, Any]]:
        """``datasets()`` limited to what ``agent`` may read (every bucket for the person: ``agent`` empty)."""
        items = self.datasets(user)
        if not agent:
            return items
        allowed = {o["id"] for o in self.center.objects(user, agent=agent)}
        return [m for m in items if m["id"] in allowed]

    def load(self, user: str, dataset_id: str, sheet: str | int | None = None) -> pd.DataFrame:
        return read_table(self.dataset_path(user, dataset_id), sheet)

    def preview(self, user: str, dataset_id: str, rows: int = 50, sheet: str | None = None) -> dict[str, Any]:
        path = self.dataset_path(user, dataset_id)
        sheets: list[str] = []
        if path.suffix.lower() in (".xlsx", ".xls"):
            try:
                sheets = [str(s) for s in pd.ExcelFile(path).sheet_names]
            except ImportError as exc:
                raise LibraryError("Excel support is not installed (openpyxl)") from exc
        df = read_table(path, sheet)
        return {"rows": jsonable(df.head(rows)), "count": int(len(df)), "columns": describe(df), "sheets": sheets}

    def add_file(self, user: str, name: str, data: bytes, source: str = "uploaded", origin: str | None = None,
                 note: str = "", bucket: str | None = None, folder: str = "") -> dict[str, Any]:
        suffix = Path(name).suffix.lower()
        if suffix not in TABLE_SUFFIXES:
            raise LibraryError(f"{suffix or 'this file'} is not a table Vixana reads ({', '.join(TABLE_SUFFIXES)})")
        dataset_id = f"{_slug(Path(name).stem)}-{secrets.token_hex(3)}"
        (self.datasets_dir(user) / f"{dataset_id}{suffix}").write_bytes(data)
        return self._index(user, dataset_id, name, suffix, source, origin, note, bucket, folder)

    def _index(self, user: str, dataset_id: str, name: str, suffix: str, source: str, origin: str | None,
               note: str, bucket: str | None = None, folder: str = "") -> dict[str, Any]:
        from .datacenter import folder_path, profile_table, schema_of

        folder = folder_path(folder)
        path = self.datasets_dir(user) / f"{dataset_id}{suffix}"
        try:
            df = read_table(path)
            rows, columns = int(len(df)), [str(c) for c in df.columns]
            profile, schema = profile_table(df), schema_of(df)
        except LibraryError as exc:
            path.unlink(missing_ok=True)
            raise LibraryError(f"could not read {name}: {exc}") from exc
        if bucket:
            self.center._bucket(self.center.state(user), bucket)  # noqa: SLF001 - a bucket that exists
        meta = {"id": dataset_id, "name": name, "file": path.name, "format": suffix.lstrip("."), "rows": rows,
                "columns": columns[:200], "size": path.stat().st_size, "created": _now(), "source": source,
                "origin": origin, "note": note, "bucket": bucket or "main", "folder": folder, "tags": [],
                "version": 1, "schema": schema, "profile": profile}
        _write_json(path.parent / f"{dataset_id}.json", meta)
        self.center.emit(user, "created", meta)
        return meta

    # ---------------------------------------------------------------------------------------- preparation
    def source(self, user: str, dataset_id: str, sheet: str | None = None) -> pd.DataFrame:
        """A dataset's table, kept in memory while its file does not change (the editor pages through it)."""
        path = self.dataset_path(user, dataset_id)
        key = (str(path), path.stat().st_mtime_ns, sheet or "")
        cached = getattr(self, "_source", None)
        if cached is None or cached[0] != key:
            self._source = (key, read_table(path, sheet))
        return self._source[1]

    def prepare(self, user: str, dataset_id: str, steps: list[dict[str, Any]], offset: int = 0, limit: int = 100,
                sheet: str | None = None) -> dict[str, Any]:
        """One page of the dataset with the steps applied, for the Data editor."""
        from .prepare import apply_steps

        df = apply_steps(self.source(user, dataset_id, sheet), steps)
        offset = max(0, min(offset, max(0, len(df) - 1)))
        return {"rows": jsonable(df.iloc[offset:offset + max(1, min(limit, 500))]), "count": int(len(df)),
                "offset": offset, "columns": describe(df)}

    def save_prepared(self, user: str, dataset_id: str, steps: list[dict[str, Any]], name: str, fmt: str = "csv",
                      sheet: str | None = None, bucket: str | None = None, folder: str = "") -> dict[str, Any]:
        """The result of the steps as a new dataset; the source is left as it was. The new one keeps the recipe.
        Saving under the name of an object that is already in that bucket and folder adds a version of it instead:
        the earlier one is kept and can be restored."""
        from vixana_cli.data import write_table

        from .datacenter import folder_path
        from .prepare import apply_steps

        df = apply_steps(self.source(user, dataset_id, sheet), steps)
        suffix = "." + (fmt or "csv").lstrip(".").lower()
        if suffix not in (".csv", ".xlsx", ".parquet", ".json"):
            raise LibraryError("save as csv, xlsx, parquet or json")
        name = name.strip()[:120] or "prepared"
        final = name if name.lower().endswith(suffix) else name + suffix
        recipe = {"source": dataset_id, "steps": steps}
        target_bucket, target_folder = bucket or "main", folder_path(folder)
        same = next((o for o in self.center.objects(user, bucket=target_bucket, folder=target_folder, recursive=False)
                     if o["kept"] and o["name"] == final), None)
        if same is not None:
            meta = self.center._meta(user, same["id"])  # noqa: SLF001
            return self.center.write_version(user, meta, df, suffix=suffix, label=f"prepared from {dataset_id}",
                                             extra={"recipe": recipe})
        new_id = f"{_slug(Path(name).stem)}-{secrets.token_hex(3)}"
        write_table(df, self.datasets_dir(user) / f"{new_id}{suffix}")
        meta = self._index(user, new_id, final, suffix, "prepared", dataset_id, "", bucket, folder)
        meta["recipe"] = recipe
        _write_json(self.datasets_dir(user) / f"{new_id}.json", meta)
        return meta

    def recipes(self, user: str) -> list[dict[str, Any]]:
        return [{"id": d["id"], "name": d["name"], "steps": d["recipe"]["steps"]}
                for d in self.datasets(user) if d.get("recipe", {}).get("steps")]

    def prepare_rows(self, user: str, rows: list[dict[str, Any]], steps: list[dict[str, Any]],
                     recipe: str | None = None) -> list[dict[str, Any]]:
        """The same steps on new rows (the n8n node): a saved recipe first, then the node's own steps. Edits made at
        row positions belong to the table they were made on and are skipped."""
        from .prepare import apply_steps

        if recipe:
            found = next((r for r in self.recipes(user) if r["id"] == recipe or r["name"] == recipe), None)
            if found is None:
                raise LibraryError(f"no saved recipe {recipe!r}")
            steps = [*found["steps"], *steps]
        return jsonable(apply_steps(pd.DataFrame(rows), steps, skip_positional=True)) if rows else []

    def keep(self, user: str, dataset_id: str) -> dict[str, Any]:
        if not dataset_id.startswith("found:"):
            raise LibraryError("it is already in the library")
        path = self.dataset_path(user, dataset_id)
        return self.add_file(user, path.name, path.read_bytes(), source="kept", origin=dataset_id[6:])

    def save_rows(self, user: str, name: str, rows: list[dict[str, Any]], mode: str = "new",
                  fmt: str = "csv", bucket: str | None = None, folder: str = "") -> dict[str, Any]:
        """Keep rows (from n8n, a notebook) as a dataset. ``mode``: new, replace (same name) or append. Replacing
        or appending keeps what the object held as an earlier version."""
        from vixana_cli.data import write_table

        df = pd.DataFrame(rows)
        existing = next((m for m in self.datasets(user) if m.get("kept") and m["name"] == name), None)
        if existing and mode in ("replace", "append"):
            path = self.datasets_dir(user) / existing["file"]
            if mode == "append":
                df = pd.concat([read_table(path), df], ignore_index=True)
            meta = self.center.write_version(user, self.center._meta(user, existing["id"]), df,  # noqa: SLF001
                                             label=mode)
            meta.pop("kept", None)
            return meta
        suffix = "." + fmt.lstrip(".") if fmt else ".csv"
        dataset_id = f"{_slug(Path(name).stem)}-{secrets.token_hex(3)}"
        write_table(df, self.datasets_dir(user) / f"{dataset_id}{suffix}")
        return self._index(user, dataset_id, name if Path(name).suffix else name + suffix, suffix, "saved", None, "",
                           bucket, folder)

    def rename_dataset(self, user: str, dataset_id: str, name: str) -> dict[str, Any]:
        meta_path = self.datasets_dir(user) / f"{dataset_id}.json"
        meta = _read_json(meta_path)
        if not meta or not ID.match(dataset_id):
            raise LibraryError("only datasets in the library can be renamed")
        meta["name"] = name.strip()[:120] or meta["name"]
        _write_json(meta_path, meta)
        return meta

    def delete_dataset(self, user: str, dataset_id: str) -> bool:
        if not ID.match(dataset_id):
            raise LibraryError("only datasets in the library can be deleted here")
        meta_path = self.datasets_dir(user) / f"{dataset_id}.json"
        meta = _read_json(meta_path)
        if not meta:
            return False
        (self.datasets_dir(user) / str(meta.get("file") or "")).unlink(missing_ok=True)
        meta_path.unlink(missing_ok=True)
        self.center.drop_versions(user, dataset_id)
        return True

    # ---------------------------------------------------------------------------------------- models
    def models(self, user: str) -> list[dict[str, Any]]:
        from backend.automations.nodes import experiments

        trained = [{"id": e["run_id"], "name": e["name"], "kind": "vixana", "source": "trained",
                    "task": e["task_type"], "target": e["target"], "metric": e["metric"], "score": e["score"],
                    "system": e["system"], "dataset": e["dataset"], "created": e["finished_at"],
                    "classes": e["class_order"]} for e in experiments(self.outputs_dir)]
        uploaded = []
        for meta_path in self.models_dir(user).glob("*/model.json"):
            meta = _read_json(meta_path)
            if meta.get("id"):
                uploaded.append({**meta, "source": "uploaded"})
        uploaded.sort(key=lambda m: -float(m.get("created") or 0))
        return uploaded + trained

    def model_meta(self, user: str, model_id: str) -> dict[str, Any]:
        if not ID.match(model_id):
            raise LibraryError("not a model id")
        meta = _read_json(self.models_dir(user) / model_id / "model.json")
        if meta:
            return {**meta, "source": "uploaded", "dir": str(self.models_dir(user) / model_id)}
        if (self.outputs_dir / model_id).is_dir():
            return {"id": model_id, "kind": "vixana", "source": "trained"}
        raise LibraryError(f"no model {model_id!r}")

    def add_model(self, user: str, *, name: str, kind: str, files: list[tuple[str, bytes]],
                  hf_id: str = "", task: str = "", text_column: str = "", features: list[str] | None = None,
                  trust_pickle: bool = False) -> dict[str, Any]:
        """Upload a model. ``files``: (relative name, bytes); a Hugging Face folder comes as many files."""
        if kind not in MODEL_KINDS:
            raise LibraryError(f"model kind must be one of {', '.join(MODEL_KINDS)}")
        if kind == "sklearn" and not trust_pickle:
            raise LibraryError("scikit-learn files (joblib / pickle) can run code when they are opened. Upload only "
                               "files you trust, and tick that you trust this one.")
        if kind == "huggingface" and task and task not in HF_TASKS:
            raise LibraryError(f"task must be one of {', '.join(HF_TASKS)}")
        if not files and not (kind == "huggingface" and hf_id):
            raise LibraryError("no model file")
        model_id = f"{_slug(name or (files[0][0] if files else hf_id))}-{secrets.token_hex(3)}"
        folder = self.models_dir(user) / model_id
        folder.mkdir(parents=True)
        try:
            names = []
            for rel, data in files:
                target = (folder / "files" / rel).resolve()
                if not target.is_relative_to((folder / "files").resolve()):
                    raise LibraryError(f"bad file name {rel!r}")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                names.append(rel)
            meta: dict[str, Any] = {"id": model_id, "name": name or (names[0] if names else hf_id), "kind": kind,
                                    "files": names[:200], "created": _now(), "hf_id": hf_id or None,
                                    "task": task or None, "text_column": text_column or None,
                                    "features": features or None, "trusted": bool(trust_pickle)}
            meta.update(self._inspect(folder, meta))
            meta["size"] = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
            _write_json(folder / "model.json", meta)
            return meta
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise

    def _main_file(self, folder: Path, meta: dict[str, Any]) -> Path:
        suffixes = {"vixana": (".vixana", ".pkl"), "sklearn": (".joblib", ".pkl", ".pickle"), "onnx": (".onnx",)}
        for rel in meta.get("files") or []:
            if Path(rel).suffix.lower() in suffixes.get(meta["kind"], ()):
                return folder / "files" / rel
        raise LibraryError(f"no {meta['kind']} model file among the uploaded files")

    def _inspect(self, folder: Path, meta: dict[str, Any]) -> dict[str, Any]:
        """What the model needs and gives, read from the file (shown on its card)."""
        kind = meta["kind"]
        if kind == "vixana":
            model = self.modelbox.load(self._main_file(folder, meta))
            return {"features": [str(c) for c in model.feature_names], "task": model.task_type,
                    "target": model.target_col, "classes": [str(c) for c in (model.class_order or [])],
                    "system": model.summary().get("system", "")}
        if kind == "onnx":
            import onnxruntime as ort

            session = ort.InferenceSession(str(self._main_file(folder, meta)), providers=["CPUExecutionProvider"])
            inputs = [{"name": i.name, "shape": [d if isinstance(d, int) else None for d in i.shape], "type": i.type}
                      for i in session.get_inputs()]
            outputs = [o.name for o in session.get_outputs()]
            return {"inputs": inputs, "outputs": outputs}
        if kind == "sklearn":
            import joblib

            model = joblib.load(self._main_file(folder, meta))
            features = [str(c) for c in getattr(model, "feature_names_in_", [])] or meta.get("features")
            return {"features": features, "estimator": type(model).__name__,
                    "classes": [str(c) for c in getattr(model, "classes_", [])] or None,
                    "task": "classification" if hasattr(model, "predict_proba") else "regression"}
        if kind == "huggingface":
            config = folder / "files" / "config.json"
            info = _read_json(config) if config.exists() else {}
            if not meta.get("files") and not meta.get("hf_id"):
                raise LibraryError("give a Hugging Face model id or upload its folder")
            if meta.get("files") and not config.exists() and not any(
                    Path(f).name == "config.json" for f in meta["files"]):
                raise LibraryError("a Hugging Face model folder has a config.json; upload the whole folder")
            return {"architecture": (info.get("architectures") or [None])[0],
                    "labels": list((info.get("id2label") or {}).values())[:50] or None,
                    "task": meta.get("task") or "text-classification"}
        return {}

    def delete_model(self, user: str, model_id: str) -> bool:
        if not ID.match(model_id):
            raise LibraryError("not a model id")
        folder = self.models_dir(user) / model_id
        if not (folder / "model.json").exists():
            raise LibraryError("only uploaded models can be deleted here; trained ones belong to their experiment")
        shutil.rmtree(folder)
        return True

    # ---------------------------------------------------------------------------------------- predict
    def predict(self, user: str, model_id: str, rows: list[dict[str, Any]], *, probabilities: bool = True,
                prefix: str = "", text_column: str = "", task_options: dict[str, Any] | None = None
                ) -> list[dict[str, Any]]:
        if len(rows) > MAX_ROWS_OUT:
            raise LibraryError(f"at most {MAX_ROWS_OUT} rows per call")
        meta = self.model_meta(user, model_id)
        df = pd.DataFrame(rows)
        out = df.copy()
        if not len(df):
            return []
        kind = meta["kind"]
        if kind == "vixana":
            path = (self.modelbox.experiment_model(model_id) if meta["source"] == "trained"
                    else self._main_file(Path(meta["dir"]), meta))
            model = self.modelbox.load(path)
            frame = df.reset_index(drop=True)
            with self.modelbox.predicting(model):
                labels = model.predict(frame)
                proba = model.predict_proba(frame) if probabilities and model.task_type != "REGRESSION" else None
            out[f"{prefix}prediction"] = np.asarray(labels)
            if proba is not None:
                for i, cls in enumerate(model.class_order):
                    out[f"{prefix}p_{cls}"] = np.asarray(proba)[:, i]
        elif kind == "sklearn":
            import joblib

            model = joblib.load(self._main_file(Path(meta["dir"]), meta))
            features = meta.get("features")
            missing = [f for f in features or [] if f not in df.columns]
            if missing:
                raise LibraryError(f"the rows lack the model's input columns {', '.join(missing[:12])} "
                                   f"(they have {', '.join(map(str, list(df.columns)[:12]))})")
            x = df[features] if features else df
            out[f"{prefix}prediction"] = np.asarray(model.predict(x)).tolist()
            if probabilities and hasattr(model, "predict_proba"):
                proba = np.asarray(model.predict_proba(x))
                for i, cls in enumerate(getattr(model, "classes_", range(proba.shape[1]))):
                    out[f"{prefix}p_{cls}"] = proba[:, i]
        elif kind == "onnx":
            out = self._predict_onnx(meta, df, out, prefix)
        elif kind == "huggingface":
            out = self._predict_hf(meta, df, out, prefix, text_column or meta.get("text_column") or "",
                                   task_options or {})
        return jsonable(out)

    def _predict_onnx(self, meta: dict[str, Any], df: pd.DataFrame, out: pd.DataFrame, prefix: str) -> pd.DataFrame:
        import onnxruntime as ort

        session = ort.InferenceSession(str(self._main_file(Path(meta["dir"]), meta)), providers=["CPUExecutionProvider"])
        inputs = session.get_inputs()
        if len(inputs) == 1:
            features = meta.get("features") or [c for c in df.columns]
            missing = [f for f in features if f not in df.columns]
            if missing:
                raise LibraryError(f"the rows lack the model's input columns {', '.join(missing[:12])}")
            dtype = np.float32 if "float" in inputs[0].type else np.int64 if "int64" in inputs[0].type else None
            x = df[features].to_numpy(dtype=dtype) if dtype is not None else df[features].to_numpy()
            feed = {inputs[0].name: x}
        else:  # one input per column (skl2onnx with named inputs)
            feed = {}
            for i in inputs:
                if i.name not in df.columns:
                    raise LibraryError(f"the model needs a column {i.name!r}")
                col = df[[i.name]].to_numpy()
                feed[i.name] = col.astype(np.float32) if "float" in i.type else col.astype(np.int64) \
                    if "int64" in i.type else col.astype(str)
        results = session.run(None, feed)
        names = [o.name for o in session.get_outputs()]
        first = np.asarray(results[0])
        out[f"{prefix}prediction"] = first.reshape(len(df), -1)[:, 0] if first.ndim > 1 and first.shape[-1] == 1 \
            else first.tolist() if first.ndim > 1 else first
        for name, value in zip(names[1:], results[1:]):
            if isinstance(value, list) and value and isinstance(value[0], dict):  # zipmap: class -> probability
                for cls in value[0]:
                    out[f"{prefix}p_{cls}"] = [v[cls] for v in value]
            else:
                arr = np.asarray(value)
                if arr.ndim == 2 and arr.shape[0] == len(df):
                    for j in range(arr.shape[1]):
                        out[f"{prefix}{name}_{j}"] = arr[:, j]
        return out

    def _predict_hf(self, meta: dict[str, Any], df: pd.DataFrame, out: pd.DataFrame, prefix: str,
                    text_column: str, options: dict[str, Any]) -> pd.DataFrame:
        try:
            from transformers import pipeline
        except ImportError as exc:
            raise LibraryError("Hugging Face support is not installed; install it in Data › Models") from exc
        if not text_column or text_column not in df.columns:
            raise LibraryError(f"choose the column with the model's input (one of: {', '.join(map(str, df.columns))})")
        source = str(Path(meta["dir"]) / "files") if meta.get("files") else meta["hf_id"]
        key = ("hf", source, meta.get("task"))
        cache = getattr(self, "_hf", {})
        pipe = cache.get(key)
        if pipe is None:
            pipe = pipeline(meta.get("task") or "text-classification", model=source)
            self._hf = {key: pipe}  # keep one: these models are large
        texts = [str(t) for t in df[text_column].tolist()]
        task = meta.get("task") or "text-classification"
        if task == "zero-shot-classification":
            labels = options.get("labels") or []
            if not labels:
                raise LibraryError("zero-shot classification needs candidate labels")
            results = pipe(texts, candidate_labels=labels)
            out[f"{prefix}label"] = [r["labels"][0] for r in results]
            out[f"{prefix}score"] = [r["scores"][0] for r in results]
        else:
            results = pipe(texts)
            if results and isinstance(results[0], dict):
                for key_name in results[0]:
                    out[f"{prefix}{key_name}"] = [r.get(key_name) for r in results]
            else:
                out[f"{prefix}result"] = [json.dumps(r, default=str) for r in results]
        return out
