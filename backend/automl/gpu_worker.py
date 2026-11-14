"""RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED: G-final worker; runs in the GPU venv (``backend.automl.gpu_engine``).

    python -m backend.automl.gpu_worker fit <work_dir>   # job.pkl in, model.pkl + meta.json out
    python -m backend.automl.gpu_worker serve            # predictions; requests on stdin

Messages on both channels are length-prefixed pickles of plain data (``gpu_engine.send_message``). The real stdout
is kept for them; anything a library prints goes to stderr.
"""

from __future__ import annotations

import json
import os
import pickle
import sys
import traceback
from pathlib import Path
from typing import Any


def _channel() -> Any:
    out = os.fdopen(os.dup(1), "wb", buffering=0)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    return out


def fit(work: Path) -> int:
    from .gpu_engine import from_plain, model_meta, send_message
    from .vixana_core_g_final import VixanaGFinalModel

    channel = _channel()
    try:
        job = pickle.loads((work / "job.pkl").read_bytes())
        model = VixanaGFinalModel().fit(
            from_plain(job["frame"]), job["target"], task_hint=job["task_hint"], budget_seconds=job["budget_seconds"],
            seed=job["seed"], threads=job["threads"], n_eval_hint=job["n_eval_hint"],
            progress=lambda msg: send_message(channel, {"progress": msg}))
        model.save(work / "model.pkl")
        (work / "meta.json").write_text(json.dumps(model_meta(model)), encoding="utf-8")
        send_message(channel, {"done": True})
        return 0
    except Exception as exc:
        traceback.print_exc()
        send_message(channel, {"error": f"{type(exc).__name__}: {exc}"[:500]})
        return 1


def serve() -> int:
    import io

    import joblib
    import numpy as np

    from .gpu_engine import from_plain, read_message, send_message

    channel = _channel()
    stdin = sys.stdin.buffer
    models: dict[str, Any] = {}
    while True:
        try:
            msg = read_message(stdin)
        except EOFError:
            return 0
        try:
            if "model" in msg:
                models[msg["key"]] = joblib.load(io.BytesIO(msg["model"]))
                while len(models) > 4:
                    models.pop(next(iter(models)))
            if msg["key"] not in models:  # evicted: the client sends the model again
                send_message(channel, {"ok": False, "reload": True})
                continue
            model = models[msg["key"]]
            raw = model._raw_predictions(from_plain(msg["frame"]))
            send_message(channel, {"ok": True, "result": np.asarray(raw, dtype=float).tolist()})
        except Exception as exc:
            traceback.print_exc()
            send_message(channel, {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:500]})


def main(argv: list[str]) -> int:
    if argv[:1] == ["fit"] and len(argv) == 2:
        return fit(Path(argv[1]))
    if argv == ["serve"]:
        return serve()
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
