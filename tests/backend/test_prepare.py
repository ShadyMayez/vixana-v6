"""Data preparation (backend/library/prepare.py): the editor's steps, the formula language, saving a new version with
its recipe, and the node repeating a recipe on new rows."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.library.prepare import apply_steps, formula
from backend.library.router import build_library_router
from backend.library.store import LibraryError

CSV = b"age,plan,charge\n30,Basic,20\n41,Premium,90\n25,Premium,\n52,Basic,25\n52,Basic,25\n"


def frame() -> pd.DataFrame:
    return pd.DataFrame({"age": [30, 41, 25, 52, 52], "plan": ["Basic", "Premium", "Premium", "Basic", "Basic"],
                         "charge": [20.0, 90.0, None, 25.0, 25.0]})


def test_steps_edit_rows_and_columns_without_touching_the_source() -> None:
    df = frame()
    out = apply_steps(df, [
        {"op": "set_cell", "row": 0, "column": "age", "value": "31"},
        {"op": "fill_missing", "column": "charge", "method": "median"},
        {"op": "drop_duplicates"},
        {"op": "add_column", "name": "yearly", "formula": "charge * 12"},
        {"op": "filter_rows", "column": "plan", "operator": "=", "value": "Basic", "keep": False},
        {"op": "rename", "column": "charge", "to": "monthly"},
        {"op": "sort", "column": "age", "ascending": False},
    ])
    assert out["age"].tolist() == [41, 25] and out["monthly"].tolist() == [90.0, 25.0]
    assert out["yearly"].tolist() == [1080.0, 300.0]
    pd.testing.assert_frame_equal(df, frame())
    cut = apply_steps(df, [{"op": "keep_range", "start": 2, "end": 3}, {"op": "delete_rows", "rows": [0]}])
    assert cut["age"].tolist() == [25]
    assert apply_steps(df, [{"op": "set_type", "column": "age", "type": "text"},
                            {"op": "replace", "column": "age", "find": "30", "value": "thirty"}])["age"][0] == "thirty"


def test_formulas_cannot_reach_python() -> None:
    df = frame()
    assert formula(df, 'age > 40 and plan == "Basic"').tolist() == [False, False, False, True, True]
    assert formula(df, 'col("age") + 1').tolist()[0] == 31
    for bad in ["__import__('os')", "age.__class__", "open('x')", "[c for c in age]", "age ** 9999999", "nope + 1",
                "age.to_csv('x')"]:
        with pytest.raises(LibraryError):
            formula(df, bad)


def test_errors_name_the_step() -> None:
    with pytest.raises(LibraryError, match="step 2 .*not a number"):
        apply_steps(frame(), [{"op": "drop_duplicates"}, {"op": "set_cell", "row": 0, "column": "age", "value": "x"}])
    with pytest.raises(LibraryError, match="no column"):
        apply_steps(frame(), [{"op": "drop_columns", "columns": ["zz"]}])


def test_editor_api_saves_a_version_and_the_node_repeats_it(tmp_path: Path) -> None:
    router, library = build_library_router(tmp_path, tmp_path / "outputs", node_auth=lambda: ("t", "local"))
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    source = library.add_file("local", "customers.csv", CSV)
    steps = [{"op": "delete_rows", "rows": [0]}, {"op": "fill_missing", "column": "charge", "method": "value", "value": "5"},
             {"op": "add_column", "name": "yearly", "formula": "charge * 12"}]
    page = client.post("/studio/library/datasets/prepare", json={"id": source["id"], "steps": steps, "limit": 2}).json()
    assert page["count"] == 4 and len(page["rows"]) == 2 and page["rows"][0]["yearly"] == 1080
    saved = client.post("/studio/library/datasets/prepare/save",
                        json={"id": source["id"], "steps": steps, "name": "clean"}).json()
    assert saved["rows"] == 4 and saved["source"] == "prepared"
    assert len(library.load("local", source["id"])) == 5  # the source is as it was
    head = {"x-vixana-node-token": "t"}
    recipes = client.get("/studio/library/node/recipes", headers=head).json()["recipes"]
    assert recipes[0]["id"] == saved["id"]
    # on new rows the row deletion is skipped; the rest is repeated
    out = client.post("/studio/library/node/prepare", headers=head,
                      json={"recipe": saved["id"], "rows": [{"age": 20, "plan": "Basic", "charge": None}]}).json()
    assert out["rows"] == [{"age": 20, "plan": "Basic", "charge": 5.0, "yearly": 60.0}]
    assert client.post("/studio/library/node/prepare", json={"rows": []}).status_code == 401
