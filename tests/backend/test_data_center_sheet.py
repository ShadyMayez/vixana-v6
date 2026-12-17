"""The Data Center's spreadsheet API (backend/library/sheets.py): open a file as sheets, save the edits back as a new
version of the same file or as a new file, for CSV, TSV, XLSX (formulas, several sheets, dates and the cached results
of formulas), Parquet and JSON lines; and the assistant's cell tools with per-bucket agent access."""

from __future__ import annotations

import asyncio
import datetime
import json
from pathlib import Path

import openpyxl
import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.assistant.tools import ToolContext, ToolError, call_tool
from backend.library import sheets as sh
from backend.library.router import build_library_router
from backend.library.store import Library, LibraryError

BASE = "/api/studio/library/center"
CSV = b"name,qty,price\nbolt,3,1.5\nnut,007,0.25\nwasher,,\n"


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    router, library = build_library_router(tmp_path, tmp_path / "outputs", node_auth=lambda: ("t", "local"))
    app = FastAPI()
    app.include_router(router, prefix="/api")
    c = TestClient(app)
    c.library = library  # type: ignore[attr-defined]
    return c


def add(c: TestClient, name: str, data: bytes) -> dict:
    r = c.post(f"{BASE}/upload", files=[("files", (name, data))])
    assert r.status_code == 200, r.text
    return r.json()["added"][0]


def workbook(path: Path) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.append(["a", "b", "total"])
    ws.append([1, 2, "=A2+B2"])
    ws.append([3, 4, "=A3+B3"])
    ws["D2"] = datetime.datetime(2024, 1, 2)
    ws["A1"].font = openpyxl.styles.Font(bold=True)
    wb.create_sheet("Notes")["A1"] = "hello"
    wb.save(path)


def put(c: TestClient, oid: str, sheets: list, **body):
    return c.put(f"{BASE}/sheet", params={"id": oid}, json={"sheets": sheets, **body})


# ------------------------------------------------------------------------------------------------ CSV and TSV
def test_csv_opens_as_cells_keeps_text_numbers_and_saves_a_version(client: TestClient) -> None:
    obj = add(client, "parts.csv", CSV)
    book = client.get(f"{BASE}/sheet", params={"id": obj["id"]}).json()
    assert book["format"] == "csv" and book["editable"] and not book["multi_sheet"] and not book["formulas"]
    assert book["sheets"][0]["name"] == "parts"  # named after the file, not its stored name
    rows = book["sheets"][0]["rows"]
    assert rows[0] == ["name", "qty", "price"] and rows[1] == ["bolt", 3, 1.5]
    assert rows[2][1] == "007"  # leading zeros stay as typed
    assert rows[3] == ["washer", None, None]
    sheet = book["sheets"][0]
    sheet["rows"][1][1] = 4
    sheet["rows"].append(["screw", 10, 0.1])
    saved = put(client, obj["id"], [sheet], base_version=1).json()
    assert saved["version"] == 2 and saved["rows"] == 4 and saved["id"] == obj["id"]
    lib: Library = client.library  # type: ignore[attr-defined]
    text = lib.dataset_path("local", obj["id"]).read_bytes().decode()
    assert "\r" not in text  # plain newlines, as the file had
    assert text == "name,qty,price\nbolt,4,1.5\nnut,007,0.25\nwasher,,\nscrew,10,0.1\n"  # 007 and the empty cells as they were
    df = lib.load("local", obj["id"])
    assert df.loc[0, "qty"] == 4 and df.loc[3, "name"] == "screw"
    versions = client.get(f"{BASE}/object", params={"id": obj["id"]}).json()["version_list"]
    assert [v["n"] for v in versions] == [2, 1]
    assert client.get(f"{BASE}/versions/preview", params={"id": obj["id"], "n": 1}).json()["count"] == 3  # the old rows
    assert b"007" in client.get(f"{BASE}/versions/download", params={"id": obj["id"], "n": 1}).content


def test_a_stale_save_is_refused_and_a_save_as_new_makes_a_new_object(client: TestClient) -> None:
    obj = add(client, "parts.csv", CSV)
    sheet = client.get(f"{BASE}/sheet", params={"id": obj["id"]}).json()["sheets"][0]
    assert put(client, obj["id"], [sheet], base_version=1).status_code == 200
    stale = put(client, obj["id"], [sheet], base_version=1)
    assert stale.status_code == 400 and "newer version" in stale.json()["detail"]
    new = put(client, obj["id"], [sheet], mode="new", name="parts-2").json()
    assert new["name"] == "parts-2.csv" and new["id"] != obj["id"] and new["source"] == "edited"
    assert put(client, obj["id"], [sheet], mode="new", name="parts-2.csv").status_code == 400  # name taken
    auto = put(client, obj["id"], [sheet], mode="new").json()
    assert auto["name"] == "parts (edited).csv"


def test_tsv_keeps_tabs_and_text_formats_hold_one_sheet(client: TestClient) -> None:
    obj = add(client, "t.tsv", b"a\tb\n1\t2\n")
    book = client.get(f"{BASE}/sheet", params={"id": obj["id"]}).json()
    sheet = book["sheets"][0]
    sheet["rows"][1][1] = "x,y"
    assert put(client, obj["id"], [sheet]).status_code == 200
    lib: Library = client.library  # type: ignore[attr-defined]
    path = lib.dataset_path("local", obj["id"])
    assert path.read_text() == 'a\tb\n1\tx,y\n'
    two = put(client, obj["id"], [sheet, {**sheet, "name": "Other"}])
    assert two.status_code == 400 and "holds one sheet" in two.json()["detail"]


def test_a_truncated_file_cannot_be_saved_and_bad_sheet_names_are_refused(client: TestClient) -> None:
    obj = add(client, "parts.csv", CSV)
    sheet = client.get(f"{BASE}/sheet", params={"id": obj["id"]}).json()["sheets"][0]
    assert put(client, obj["id"], [{**sheet, "truncated": True}]).status_code == 400
    assert put(client, obj["id"], []).status_code == 400
    with pytest.raises(LibraryError):
        sh.check_payload([{"name": "a/b", "rows": []}], {"format": "xlsx", "multi_sheet": True})
    with pytest.raises(LibraryError):
        sh.check_payload([{"name": "A", "rows": []}, {"name": "a", "rows": []}], {"format": "xlsx", "multi_sheet": True})


# ------------------------------------------------------------------------------------------------ XLSX
def test_xlsx_edits_formulas_sheets_dates_and_results_for_other_readers(client: TestClient, tmp_path: Path) -> None:
    src = tmp_path / "w.xlsx"
    workbook(src)
    obj = add(client, "w.xlsx", src.read_bytes())
    book = client.get(f"{BASE}/sheet", params={"id": obj["id"]}).json()
    assert book["multi_sheet"] and book["formulas"]
    data, notes = book["sheets"]
    assert data["name"] == "Data" and data["formulas"] == {"1,2": "=A2+B2", "2,2": "=A3+B3"}
    assert data["rows"][1][3] == "2024-01-02T00:00:00"  # a date is served as ISO text
    # the person edits a number, adds a formula (the editor computed its value), renames a sheet, adds one, drops none
    data["rows"][1][0] = 10
    data["rows"][1][2] = 12
    data["rows"].append(["x", "y", "xy"])
    data["formulas"]["3,2"] = '=A4&B4'
    notes["name"] = "Remarks"
    payload = [{**data, "source": "Data"}, {**notes, "source": "Notes"}, {"name": "Extra", "rows": [[1, 2], [3, 4]], "formulas": {"1,1": "=A2*2"}}]
    payload[2]["rows"][1][1] = 6
    saved = put(client, obj["id"], payload, base_version=1).json()
    assert saved["version"] == 2
    lib: Library = client.library  # type: ignore[attr-defined]
    path = lib.dataset_path("local", obj["id"])
    frames = pd.read_excel(path, sheet_name=None)
    assert list(frames) == ["Data", "Remarks", "Extra"]
    assert frames["Data"].loc[0, "total"] == 12 and frames["Data"].loc[2, "total"] == "xy"  # results are in the file
    assert frames["Extra"].iloc[0, 1] == 6
    wb = openpyxl.load_workbook(path)
    assert wb["Data"]["C2"].value == "=A2+B2" and wb["Data"]["C4"].value == "=A4&B4"  # still formulas
    assert wb["Data"]["A1"].font.bold  # formatting of cells that were not touched is kept
    assert isinstance(wb["Data"]["D2"].value, datetime.datetime)  # the date is still a date
    assert wb["Remarks"]["A1"].value == "hello"
    # drop a sheet and a row, then reopen
    again = client.get(f"{BASE}/sheet", params={"id": obj["id"]}).json()
    keep = [{**s, "source": s["name"]} for s in again["sheets"] if s["name"] != "Extra"]
    keep[0]["rows"].pop()
    assert put(client, obj["id"], keep, base_version=2).status_code == 200
    final = client.get(f"{BASE}/sheet", params={"id": obj["id"]}).json()
    assert [s["name"] for s in final["sheets"]] == ["Data", "Remarks"] and len(final["sheets"][0]["rows"]) == 3
    assert final["sheets"][0]["formulas"]["1,2"] == "=A2+B2"
    assert client.get(f"{BASE}/object", params={"id": obj["id"]}).json()["version"] == 3


def test_a_workbook_made_by_other_software_without_results_opens_with_empty_formula_cells(tmp_path: Path) -> None:
    src = tmp_path / "w.xlsx"
    workbook(src)  # openpyxl writes formulas without their results
    book = sh.open_sheets(src)
    assert book["sheets"][0]["rows"][1][2] is None and book["sheets"][0]["formulas"]["1,2"] == "=A2+B2"


# ------------------------------------------------------------------------------------------------ Parquet and JSON lines
@pytest.mark.parametrize("name,write", [
    ("t.parquet", lambda df, p: df.to_parquet(p, index=False)),
    ("t.jsonl", lambda df, p: df.to_json(p, orient="records", lines=True)),
])  # .json is left out: the library stores <id>.json for the file and for its metadata (an older problem)
def test_table_formats_open_with_a_header_row_and_save_numbers_as_numbers(client: TestClient, tmp_path: Path, name: str, write) -> None:
    df = pd.DataFrame({"city": ["Cairo", "Giza"], "pop": [10.5, 4.0], "n": [1, 2]})
    write(df, tmp_path / name)
    obj = add(client, name, (tmp_path / name).read_bytes())
    book = client.get(f"{BASE}/sheet", params={"id": obj["id"]}).json()
    sheet = book["sheets"][0]
    assert sheet["rows"][0] == ["city", "pop", "n"] and sheet["rows"][1][0] == "Cairo"
    sheet["rows"][2][2] = 20
    sheet["rows"][0][2] = "count"
    assert put(client, obj["id"], [sheet]).status_code == 200
    lib: Library = client.library  # type: ignore[attr-defined]
    out = lib.load("local", obj["id"])
    assert list(out.columns) == ["city", "pop", "count"] and out["count"].tolist() == [1, 20]
    assert pd.api.types.is_numeric_dtype(out["pop"])


def test_cell_references() -> None:
    assert sh.parse_a1("A1") == (0, 0) and sh.parse_a1("AB12") == (11, 27) and sh.parse_a1(" c3 ") == (2, 2)
    with pytest.raises(LibraryError):
        sh.parse_a1("1A")


# ------------------------------------------------------------------------------------------------ assistant
def run(coro):
    return asyncio.run(coro)


def tool(lib: Library, agent: str, name: str, args: dict):
    ctx = ToolContext("studio", "local", "default", library=lib, outputs_dir=lib.outputs_dir, agent=agent)
    return json.loads(run(call_tool(ctx, name, args)))


def test_the_assistant_reads_and_edits_cells_and_every_edit_is_a_version(tmp_path: Path) -> None:
    lib = Library(tmp_path, tmp_path / "outputs")
    lib.center.threaded = False
    src = tmp_path / "w.xlsx"
    workbook(src)
    meta = lib.add_file("local", "w.xlsx", src.read_bytes())
    read = tool(lib, "claude-code", "read_data_sheet", {"object": "w.xlsx", "rows": 2})
    assert read["rows"][0] == ["a", "b", "total", None] and read["sheets"] == ["Data", "Notes"]
    out = tool(lib, "claude-code", "edit_data_sheet", {"object": "w.xlsx", "edits": [
        {"cell": "A2", "value": 100}, {"cell": "C3", "formula": "=A3*10"}, {"cell": "E1", "value": "note"}]})
    assert out["edited"] == 3 and out["version"] == 2
    book = lib.center.open_sheet("local", meta["id"])
    data = book["sheets"][0]
    assert data["rows"][1][0] == 100 and data["rows"][0][4] == "note" and data["formulas"]["2,2"] == "=A3*10"
    assert [v["n"] for v in lib.center.detail("local", meta["id"])["version_list"]] == [2, 1]
    with pytest.raises(ToolError, match="not a cell"):
        tool(lib, "claude-code", "edit_data_sheet", {"object": "w.xlsx", "edits": [{"cell": "!!", "value": 1}]})
    with pytest.raises(ToolError, match="no sheet"):
        tool(lib, "claude-code", "edit_data_sheet", {"object": "w.xlsx", "sheet": "Nope", "edits": [{"cell": "A1", "value": 1}]})


def test_a_closed_bucket_keeps_the_assistant_from_reading_or_editing_cells(tmp_path: Path) -> None:
    lib = Library(tmp_path, tmp_path / "outputs")
    lib.center.create_bucket("local", "Private")
    lib.add_file("local", "salaries.csv", CSV, bucket="private")
    lib.center.update_bucket("local", "private", agents=["claude-code"])
    for name, args in (("read_data_sheet", {"object": "salaries.csv"}),
                       ("edit_data_sheet", {"object": "salaries.csv", "edits": [{"cell": "A1", "value": "x"}]})):
        with pytest.raises(ToolError, match="may not read"):
            tool(lib, "codex", name, args)
    assert tool(lib, "claude-code", "read_data_sheet", {"object": "salaries.csv"})["rows"][0] == ["name", "qty", "price"]
    # a file Vixana wrote is not editable until it is kept in a bucket
    (tmp_path / "outputs" / "run_a").mkdir(parents=True)
    (tmp_path / "outputs" / "run_a" / "d.csv").write_bytes(CSV)
    with pytest.raises(ToolError, match="keep it in a bucket"):
        tool(lib, "claude-code", "edit_data_sheet", {"object": "d.csv", "edits": [{"cell": "A1", "value": "x"}]})
