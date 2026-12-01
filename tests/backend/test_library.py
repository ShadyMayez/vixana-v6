"""The Data library (backend/library): datasets (upload, Excel, preview, keep, save, append), models uploaded from
anywhere (scikit-learn with the trust check, ONNX) and predicting with them, notebook uploads, the calls Vixana's
n8n nodes make (token, not session), and the n8n proxy's sign-in rule and stylesheet."""

from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.library.router import build_library_router
from backend.library.store import Library, LibraryError

CSV = b"age,plan,charge\n30,Basic,20\n41,Premium,90\n25,Premium,70\n52,Basic,25\n"


@pytest.fixture()
def home(tmp_path: Path) -> Path:
    (tmp_path / "outputs" / "run_abc").mkdir(parents=True)
    (tmp_path / "outputs" / "run_abc" / "customers.csv").write_bytes(CSV)
    (tmp_path / "outputs" / "run_abc" / "leaderboard.csv").write_bytes(b"a\n1\n")
    (tmp_path / "outputs" / "scoring").mkdir()
    (tmp_path / "outputs" / "scoring" / "run_abc_v1_predictions.csv").write_bytes(CSV)
    return tmp_path


@pytest.fixture()
def client(home: Path):
    token = {"value": ("tok-123", "local")}
    router, library = build_library_router(home, home / "outputs", node_auth=lambda: token["value"])
    app = FastAPI()
    app.include_router(router, prefix="/api")
    c = TestClient(app)
    c.token = token  # type: ignore[attr-defined]
    c.library = library  # type: ignore[attr-defined]
    return c


def test_datasets_found_upload_preview_keep(client: TestClient) -> None:
    listed = client.get("/api/studio/library/datasets").json()["datasets"]
    ids = {d["id"] for d in listed}
    assert "found:run_abc/customers.csv" in ids and "found:scoring/run_abc_v1_predictions.csv" in ids
    assert not any("leaderboard" in i for i in ids)  # experiment bookkeeping is not data

    up = client.post("/api/studio/library/datasets/upload", files=[("files", ("sales.csv", CSV, "text/csv"))])
    assert up.status_code == 200, up.text
    meta = up.json()["added"][0]
    assert meta["rows"] == 4 and meta["columns"] == ["age", "plan", "charge"]
    prev = client.get("/api/studio/library/datasets/preview", params={"id": meta["id"], "rows": 2}).json()
    assert prev["count"] == 4 and len(prev["rows"]) == 2 and prev["columns"][0]["name"] == "age"

    kept = client.post("/api/studio/library/datasets/keep", params={"id": "found:run_abc/customers.csv"}).json()
    assert kept["source"] == "kept"
    after = client.get("/api/studio/library/datasets").json()["datasets"]
    assert "found:run_abc/customers.csv" not in {d["id"] for d in after}  # shown once, as the kept copy
    assert (client.library.outputs_dir / "run_abc" / "customers.csv").exists()  # the original is untouched

    bad = client.post("/api/studio/library/datasets/upload", files=[("files", ("x.exe", b"MZ", "application/x"))])
    assert bad.status_code == 400
    assert client.get("/api/studio/library/datasets/preview", params={"id": "found:../../etc/passwd"}).status_code == 400


def test_excel_and_save_append(client: TestClient, tmp_path: Path) -> None:
    pytest.importorskip("openpyxl")
    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as w:
        pd.read_csv(io.BytesIO(CSV)).to_excel(w, sheet_name="First", index=False)
        pd.DataFrame({"x": [1, 2]}).to_excel(w, sheet_name="Second", index=False)
    meta = client.post("/api/studio/library/datasets/upload",
                       files=[("files", ("book.xlsx", buf.getvalue(), "application/octet-stream"))]).json()["added"][0]
    prev = client.get("/api/studio/library/datasets/preview", params={"id": meta["id"], "sheet": "Second"}).json()
    assert prev["sheets"] == ["First", "Second"] and prev["count"] == 2

    lib: Library = client.library
    one = lib.save_rows("local", "scored", [{"a": 1}], "new")
    lib.save_rows("local", one["name"], [{"a": 2}, {"a": 3}], "append")
    df = lib.load("local", lib.find_dataset("local", one["name"]))
    assert df["a"].tolist() == [1, 2, 3]


def _sk_model(tmp_path: Path) -> bytes:
    from sklearn.linear_model import LogisticRegression
    import joblib

    df = pd.read_csv(io.BytesIO(CSV))
    m = LogisticRegression().fit(df[["age", "charge"]], df["plan"])
    path = tmp_path / "m.joblib"
    joblib.dump(m, path)
    return path.read_bytes()


def test_sklearn_upload_needs_trust_then_predicts(client: TestClient, tmp_path: Path) -> None:
    blob = _sk_model(tmp_path)
    no = client.post("/api/studio/library/models/upload", data={"kind": "sklearn", "name": "plan model"},
                     files=[("files", ("m.joblib", blob, "application/octet-stream"))])
    assert no.status_code == 400 and "trust" in no.json()["detail"]
    ok = client.post("/api/studio/library/models/upload", data={"kind": "sklearn", "name": "plan model", "trust": "true"},
                     files=[("files", ("m.joblib", blob, "application/octet-stream"))])
    assert ok.status_code == 200, ok.text
    meta = ok.json()
    assert meta["features"] == ["age", "charge"] and set(meta["classes"]) == {"Basic", "Premium"}
    rows = [{"age": 30, "charge": 22.0, "note": "keep me"}]
    out = client.post("/api/studio/library/models/predict", params={"id": meta["id"]},
                      json={"rows": rows, "prefix": "plan_"}).json()["rows"]
    assert out[0]["note"] == "keep me" and out[0]["plan_prediction"] in ("Basic", "Premium")
    assert abs(out[0]["plan_p_Basic"] + out[0]["plan_p_Premium"] - 1) < 1e-9
    by_dataset = client.post("/api/studio/library/models/predict", params={"id": meta["id"]},
                             json={"dataset": "found:run_abc/customers.csv"}).json()["rows"]
    assert len(by_dataset) == 4
    listed = client.get("/api/studio/library/models").json()["models"]
    assert listed[0]["id"] == meta["id"] and listed[0]["source"] == "uploaded"
    assert client.delete("/api/studio/library/models", params={"id": meta["id"]}).json()["deleted"]


def test_onnx_upload_and_predict(client: TestClient) -> None:
    pytest.importorskip("onnxruntime")
    skl2onnx = pytest.importorskip("skl2onnx")
    from skl2onnx.common.data_types import FloatTensorType
    from sklearn.linear_model import LinearRegression

    x = np.array([[1.0, 2.0], [2.0, 1.0], [3.0, 5.0], [4.0, 2.0]], dtype=np.float32)
    y = x @ np.array([2.0, -1.0]) + 0.5
    onx = skl2onnx.convert_sklearn(LinearRegression().fit(x, y), initial_types=[("x", FloatTensorType([None, 2]))])
    meta = client.post("/api/studio/library/models/upload", data={"kind": "onnx", "name": "lin", "features": "a,b"},
                       files=[("files", ("lin.onnx", onx.SerializeToString(), "application/octet-stream"))]).json()
    assert meta["inputs"][0]["name"] == "x"
    out = client.post("/api/studio/library/models/predict", params={"id": meta["id"]},
                      json={"rows": [{"a": 3, "b": 1}]}).json()["rows"]
    assert abs(out[0]["prediction"] - 5.5) < 1e-4


def test_huggingface_folder_must_have_config(client: TestClient) -> None:
    r = client.post("/api/studio/library/models/upload", data={"kind": "huggingface", "name": "hf"},
                    files=[("files", ("model/weights.bin", b"x", "application/octet-stream"))])
    assert r.status_code == 400 and "config.json" in r.json()["detail"]
    ok = client.post("/api/studio/library/models/upload",
                     data={"kind": "huggingface", "hf_id": "distilbert-base-uncased-finetuned-sst-2-english",
                           "task": "sentiment-analysis", "text_column": "review"})
    assert ok.status_code == 200 and ok.json()["task"] == "sentiment-analysis"


def test_node_calls_need_the_token(client: TestClient, tmp_path: Path) -> None:
    assert client.get("/api/studio/library/node/datasets").status_code == 401
    assert client.get("/api/studio/library/node/datasets", headers={"X-Vixana-Node-Token": "nope"}).status_code == 401
    h = {"X-Vixana-Node-Token": "tok-123"}
    ds = client.get("/api/studio/library/node/datasets", headers=h).json()["datasets"]
    first = next(d for d in ds if d["id"] == "found:run_abc/customers.csv")
    rows = client.get("/api/studio/library/node/datasets/rows", params={"id": first["id"], "limit": 2}, headers=h).json()
    assert rows["rows"] == [{"age": 30, "plan": "Basic", "charge": 20}, {"age": 41, "plan": "Premium", "charge": 90}]
    saved = client.post("/api/studio/library/node/datasets/save", headers=h,
                        json={"name": "from n8n", "rows": [{"a": 1}]}).json()
    assert saved["rows"] == 1
    client.token["value"] = None  # n8n stopped: its token no longer works
    assert client.get("/api/studio/library/node/models", headers=h).status_code == 401


def test_bad_ids_are_refused(client: TestClient) -> None:
    lib: Library = client.library
    with pytest.raises(LibraryError):
        lib.dataset_path("local", "../x")
    with pytest.raises(LibraryError):
        lib.model_meta("local", "../../etc")
    with pytest.raises(LibraryError):
        lib.add_model("local", name="x", kind="sklearn", files=[("../../evil.joblib", b"x")], trust_pickle=True)


def test_notebook_upload(tmp_path: Path) -> None:
    nbformat = pytest.importorskip("nbformat")
    from backend.notebooks import build_notebook_router

    router, _ = build_notebook_router(tmp_path / "outputs", tmp_path / "workspaces")  # never the real home
    app = FastAPI()
    app.include_router(router, prefix="/api/studio")
    c = TestClient(app)
    nb = nbformat.v4.new_notebook(cells=[nbformat.v4.new_code_cell("print(1)")])
    r = c.post("/api/studio/notebooks/upload", files={"file": ("titanic eda.ipynb", nbformat.writes(nb), "application/json")})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "titanic eda"
    again = c.post("/api/studio/notebooks/upload", files={"file": ("titanic eda.ipynb", nbformat.writes(nb), "application/json")})
    assert again.json()["name"] == "titanic eda 2"
    assert c.post("/api/studio/notebooks/upload", files={"file": ("x.ipynb", b"not json", "application/json")}).status_code == 400
    assert c.post("/api/studio/notebooks/upload", files={"file": ("x.txt", b"{}", "text/plain")}).status_code == 400


def test_proxy_rules() -> None:
    from backend.n8n.proxy import PUBLIC, THEME_LINK

    assert PUBLIC.match("/n8n/webhook/abc/def") and PUBLIC.match("/n8n/form/xyz")
    assert not PUBLIC.match("/n8n/rest/workflows") and not PUBLIC.match("/n8n/")
    assert "n8n-theme.css?v=" in THEME_LINK
