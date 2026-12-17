"""Spreadsheet view of a library file, for the Data Center's editor (an open-source spreadsheet component in the Studio).

``open_sheets`` turns a file into sheets of plain cell values (and formulas for .xlsx); ``save_sheets`` writes the edited
sheets back to a file of the same kind:

- **.csv .tsv .txt**: one sheet, written with the same delimiter; a formula is saved as its value (text files hold no formulas).
- **.xlsx**: every sheet, with formulas. The original workbook is edited in place, so the formatting of cells that were
  not touched stays; only cells whose value changed are written. Charts and pictures in the file are not kept by the
  library that writes it, so the Data Center saves a *version* and the earlier file stays.
  The values the editor computed for formulas are written beside them, so other programs (and ``vixana.load``) read results.
- **.parquet .pq .feather .json .jsonl**: one sheet, a header row and values (no formulas); numbers are written as numbers.
- **.xls**: opens (values), and saves as a new .xlsx.
"""

from __future__ import annotations

import csv
import datetime as dt
import re
import os
import tempfile
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

MAX_ROWS = 100_000
MAX_COLS = 300
TEXT = (".csv", ".tsv", ".txt")
TABLE = (".parquet", ".pq", ".feather", ".json", ".jsonl")
NUMBER = re.compile(r"^-?(0|[1-9]\d*)(\.\d+)?([eE][-+]?\d+)?$")
ERROR = re.compile(r"^#(DIV/0!|N/A|NAME\?|NULL!|NUM!|REF!|VALUE!)$")


def _err(message: str) -> Exception:
    from .store import LibraryError

    return LibraryError(message)


# ------------------------------------------------------------------------------------------------ cell values
def _cell(text: str) -> Any:
    """A CSV field as a cell: a number when it reads back to exactly the same text, else the text; empty is nothing."""
    if text == "":
        return None
    if not NUMBER.match(text) or len(text) > 16 or text == "-0":
        return text
    if not re.search(r"[.eE]", text):
        return int(text)
    value = float(text)
    return value if repr(value) == text else text  # "1.50" stays as typed


def _plain(value: Any) -> Any:
    """A value as JSON: numbers, text and booleans stay; dates become ISO text; nothing for missing."""
    if value is None:
        return None
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, bool) or isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        return None if value != value else value
    try:
        import numpy as np

        if isinstance(value, np.generic):
            return _plain(value.item())
    except ImportError:  # pragma: no cover
        pass
    try:
        import pandas as pd

        if value is pd.NaT or (not isinstance(value, (list, dict)) and pd.isna(value)):
            return None
        if isinstance(value, pd.Timestamp):
            return value.isoformat()
    except (ImportError, TypeError, ValueError):
        pass
    return str(value)


def _trim(rows: list[list[Any]]) -> list[list[Any]]:
    """Drop empty rows at the bottom and empty columns at the right (a grid has many of both)."""
    while rows and all(v is None or v == "" for v in rows[-1]):
        rows.pop()
    width = max((max((i + 1 for i, v in enumerate(r) if v is not None and v != ""), default=0) for r in rows), default=0)
    return [list(r[:width]) + [None] * (width - len(r[:width])) for r in rows]


def _a1(row: int, col: int) -> str:
    letters = ""
    n = col + 1
    while n:
        n, rem = divmod(n - 1, 26)
        letters = chr(65 + rem) + letters
    return f"{letters}{row + 1}"


def parse_a1(ref: str) -> tuple[int, int]:
    m = re.fullmatch(r"\s*([A-Za-z]{1,3})(\d{1,7})\s*", ref or "")
    if not m:
        raise _err(f"{ref!r} is not a cell like B2")
    col = 0
    for ch in m.group(1).upper():
        col = col * 26 + ord(ch) - 64
    return int(m.group(2)) - 1, col - 1


# ------------------------------------------------------------------------------------------------ open
def open_sheets(path: Path) -> dict[str, Any]:
    """``{"format", "sheets": [{"name", "rows", "formulas", "truncated"}], "formulas": bool, "saves_as": ...}``."""
    suffix = path.suffix.lower()
    if suffix in TEXT:
        sheets = [_open_text(path)]
        return {"format": suffix.lstrip("."), "sheets": sheets, "formulas": False, "multi_sheet": False,
                "saves_as": None, "truncated": sheets[0]["truncated"]}
    if suffix == ".xlsx":
        sheets = _open_xlsx(path)
        return {"format": "xlsx", "sheets": sheets, "formulas": True, "multi_sheet": True, "saves_as": None,
                "truncated": any(s["truncated"] for s in sheets)}
    if suffix == ".xls" or suffix in TABLE:
        sheets = _open_frames(path)
        return {"format": suffix.lstrip("."), "sheets": sheets, "formulas": False, "multi_sheet": suffix == ".xls",
                "saves_as": ".xlsx" if suffix == ".xls" else None, "truncated": any(s["truncated"] for s in sheets)}
    raise _err(f"{suffix or 'this file'} cannot be opened as a spreadsheet")


def _open_text(path: Path) -> dict[str, Any]:
    from vixana_cli.data import _sniff_separator

    delimiter = "\t" if path.suffix.lower() == ".tsv" else _sniff_separator(path)
    rows: list[list[Any]] = []
    truncated = False
    csv.field_size_limit(1 << 24)
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
        for i, record in enumerate(csv.reader(fh, delimiter=delimiter)):
            if i >= MAX_ROWS:
                truncated = True
                break
            if len(record) > MAX_COLS:
                truncated = True
                record = record[:MAX_COLS]
            rows.append([_cell(v) for v in record])
    return {"name": path.stem[:31] or "Sheet1", "rows": _trim(rows), "formulas": {}, "truncated": truncated,
            "delimiter": delimiter}


def _open_xlsx(path: Path) -> list[dict[str, Any]]:
    try:
        import openpyxl
    except ImportError as exc:
        raise _err("Excel support is not installed (openpyxl)") from exc
    try:
        book = openpyxl.load_workbook(path, data_only=False)
        cached = openpyxl.load_workbook(path, data_only=True)
    except Exception as exc:  # noqa: BLE001 - a file that is not a workbook
        raise _err(f"could not open the workbook: {exc}") from exc
    out = []
    for ws in book.worksheets:
        vals = cached[ws.title]
        truncated = ws.max_row > MAX_ROWS or ws.max_column > MAX_COLS
        rows: list[list[Any]] = []
        formulas: dict[str, str] = {}
        for r, row in enumerate(ws.iter_rows(min_row=1, max_row=min(ws.max_row, MAX_ROWS), max_col=min(ws.max_column, MAX_COLS))):
            line: list[Any] = []
            for c, cell in enumerate(row):
                raw = cell.value
                if isinstance(raw, str) and raw.startswith("=") and cell.data_type == "f":
                    formulas[f"{r},{c}"] = raw
                    line.append(_plain(vals.cell(row=r + 1, column=c + 1).value))
                else:
                    line.append(_plain(raw))
            rows.append(line)
        out.append({"name": ws.title, "rows": _trim(rows), "formulas": formulas, "truncated": truncated})
    return out


def _open_frames(path: Path) -> list[dict[str, Any]]:
    import pandas as pd

    from .store import read_table

    frames: dict[str, Any]
    if path.suffix.lower() == ".xls":
        try:
            frames = pd.read_excel(path, sheet_name=None)
        except ImportError as exc:
            raise _err("old .xls files need the xlrd package") from exc
    else:
        frames = {path.stem[:31] or "Sheet1": read_table(path)}
    out = []
    for name, df in frames.items():
        truncated = len(df) > MAX_ROWS or df.shape[1] > MAX_COLS
        df = df.iloc[:MAX_ROWS, :MAX_COLS]
        rows = [[str(c) for c in df.columns]] + [[_plain(v) for v in rec] for rec in df.itertuples(index=False, name=None)]
        out.append({"name": str(name)[:31], "rows": rows, "formulas": {}, "truncated": truncated})
    return out


# ------------------------------------------------------------------------------------------------ save
def check_payload(sheets: Any, info: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(sheets, list) or not sheets:
        raise _err("a workbook needs at least one sheet")
    if len(sheets) > 1 and not info["multi_sheet"]:
        raise _err(f"a {info['format'].upper()} file holds one sheet; save as .xlsx to keep several")
    seen: set[str] = set()
    for s in sheets:
        name = str(s.get("name") or "").strip()
        if not name or len(name) > 31 or re.search(r"[\[\]:*?/\\]", name) or name.lower() in seen:
            raise _err(f"sheet name {name!r} is not allowed (up to 31 characters, no []:*?/\\ and no repeats)")
        seen.add(name.lower())
        s["name"] = name
        rows = s.get("rows")
        if not isinstance(rows, list) or len(rows) > MAX_ROWS + 1000 or any(not isinstance(r, list) for r in rows):
            raise _err(f"sheet {name!r}: rows must be a list of lists")
        s["rows"] = _trim([[_plain(v) for v in r[:MAX_COLS]] for r in rows])
        s["formulas"] = {k: str(v) for k, v in (s.get("formulas") or {}).items() if str(v).startswith("=")}
    return sheets


def _number_text(v: Any) -> str:
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float) and v == int(v) and abs(v) < 1e15:
        return str(int(v))
    return "" if v is None else str(v)


def save_sheets(source: Path | None, out: Path, sheets: list[dict[str, Any]], suffix: str) -> None:
    """Write ``sheets`` (already checked) to ``out`` as a file of kind ``suffix``; ``source`` is the file they came from."""
    suffix = suffix.lower()
    if suffix in TEXT:
        delimiter = "\t" if suffix == ".tsv" else ","
        if source is not None and source.suffix.lower() == suffix and suffix != ".csv":
            from vixana_cli.data import _sniff_separator

            delimiter = "\t" if suffix == ".tsv" else _sniff_separator(source)
        with out.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, delimiter=delimiter, lineterminator="\n")
            for row in sheets[0]["rows"]:
                w.writerow([_number_text(v) for v in row])
    elif suffix in TABLE:
        _save_frame(out, sheets[0]["rows"], suffix)
    elif suffix == ".xlsx":
        _save_xlsx(source if source is not None and source.suffix.lower() == ".xlsx" else None, out, sheets)
    else:
        raise _err(f"cannot save a spreadsheet as {suffix}")


def _save_frame(out: Path, rows: list[list[Any]], suffix: str) -> None:
    import pandas as pd

    from vixana_cli.data import write_table

    if not rows:
        raise _err("a table needs a header row")
    names: list[str] = []
    for i, h in enumerate(rows[0]):
        name = str(h).strip() if h not in (None, "") else f"column_{i + 1}"
        while name in names:
            name += "_"
        names.append(name)
    body = [r + [None] * (len(names) - len(r)) for r in rows[1:]]
    df = pd.DataFrame(body, columns=names)
    for col in df.columns:
        s = df[col]
        if s.map(lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) or v is None).all():
            df[col] = pd.to_numeric(s)
    write_table(df, out)


def _save_xlsx(source: Path | None, out: Path, sheets: list[dict[str, Any]]) -> None:
    try:
        import openpyxl
    except ImportError as exc:
        raise _err("Excel support is not installed (openpyxl)") from exc
    book = openpyxl.load_workbook(source) if source is not None else openpyxl.Workbook()
    if source is None:
        book.remove(book.active)
    keep = {s.get("source") or s["name"] for s in sheets if source is not None and (s.get("source") or s["name"]) in book.sheetnames}
    for title in list(book.sheetnames):
        if source is not None and title not in keep:
            del book[title]
    ordered = []
    cached: dict[int, dict[tuple[int, int], Any]] = {}
    for s in sheets:
        origin = s.get("source") or s["name"]
        ws = book[origin] if source is not None and origin in book.sheetnames else book.create_sheet(s["name"])
        if ws.title != s["name"]:
            ws.title = s["name"]
        ordered.append(ws)
        _write_cells(ws, s)
    book._sheets = ordered  # noqa: SLF001 - the order the person arranged
    for i, s in enumerate(sheets):
        cached[i] = {}
        for key in s["formulas"]:
            r, c = (int(n) for n in key.split(","))
            cached[i][(r, c)] = s["rows"][r][c] if r < len(s["rows"]) and c < len(s["rows"][r]) else None
    book.active = 0
    tmp = out.with_name(out.name + ".tmp")
    book.save(tmp)
    _inject_cached(tmp, out, cached)
    tmp.unlink(missing_ok=True)


def _write_cells(ws: Any, s: dict[str, Any]) -> None:
    rows, formulas = s["rows"], s["formulas"]
    width = max((len(r) for r in rows), default=0)
    for r, row in enumerate(rows):
        for c in range(width):
            want: Any = formulas.get(f"{r},{c}", row[c] if c < len(row) else None)
            if want == "":
                want = None
            cell = ws.cell(row=r + 1, column=c + 1)
            have = cell.value
            have = have if (isinstance(have, str) and have.startswith("=")) else _plain(have)
            if have == want:
                continue  # untouched: keeps its formatting and its date type
            cell.value = want
    if ws.max_row > len(rows):
        ws.delete_rows(len(rows) + 1, ws.max_row - len(rows))
    if ws.max_column > width:
        ws.delete_cols(width + 1, ws.max_column - width)


def _inject_cached(src: Path, dst: Path, cached: dict[int, dict[tuple[int, int], Any]]) -> None:
    """openpyxl writes a formula with no result; add the values the editor computed, so readers that do not
    recalculate (pandas, ``vixana.load``) see numbers instead of blanks."""
    cell = re.compile(r'<c r="([A-Z]+)(\d+)"([^>]*)><f>(.*?)</f><v\s*(?:/>|></v>)</c>', re.S)

    def col_index(letters: str) -> int:
        n = 0
        for ch in letters:
            n = n * 26 + ord(ch) - 64
        return n - 1

    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            m = re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", item.filename)
            if m and (int(m.group(1)) - 1) in cached:
                values = cached[int(m.group(1)) - 1]

                def put(mm: re.Match[str]) -> str:
                    v = values.get((int(mm.group(2)) - 1, col_index(mm.group(1))))
                    attrs = re.sub(r'\s+t="[^"]*"', "", mm.group(3))
                    f = mm.group(4)
                    head = f'<c r="{mm.group(1)}{mm.group(2)}"{attrs}'
                    if v is None or v == "":
                        return f"{head}><f>{f}</f><v></v></c>"
                    if isinstance(v, bool):
                        return f'{head} t="b"><f>{f}</f><v>{int(v)}</v></c>'
                    if isinstance(v, (int, float)):
                        return f"{head}><f>{f}</f><v>{v!r}</v></c>"
                    if ERROR.match(str(v)):
                        return f'{head} t="e"><f>{f}</f><v>{escape(str(v))}</v></c>'
                    return f'{head} t="str"><f>{f}</f><v>{escape(str(v))}</v></c>'

                data = cell.sub(put, data.decode("utf-8")).encode("utf-8")
            zout.writestr(item, data)


# ------------------------------------------------------------------------------------------------ cell edits for agents
def apply_edits(sheets: list[dict[str, Any]], sheet: str | None, edits: list[dict[str, Any]]) -> int:
    """Set cells by A1 reference: ``{"cell": "B2", "value": 5}`` or ``{"cell": "C2", "formula": "=A2+B2"}``."""
    target = next((s for s in sheets if s["name"] == sheet), None) if sheet else sheets[0]
    if target is None:
        raise _err(f"no sheet {sheet!r}; the sheets are {', '.join(s['name'] for s in sheets)}")
    if len(edits) > 5000:
        raise _err("at most 5000 cell edits at once")
    for e in edits:
        r, c = parse_a1(str(e.get("cell") or ""))
        if r >= MAX_ROWS or c >= MAX_COLS:
            raise _err(f"{e.get('cell')} is outside the sheet")
        while len(target["rows"]) <= r:
            target["rows"].append([])
        row = target["rows"][r]
        row.extend([None] * (c + 1 - len(row)))
        if e.get("formula"):
            target["formulas"][f"{r},{c}"] = str(e["formula"])
            row[c] = None  # the editor's engine computes it when the file is opened
        else:
            target["formulas"].pop(f"{r},{c}", None)
            row[c] = _plain(e.get("value"))
    return len(edits)


def new_file(suffix: str) -> Path:
    fd, name = tempfile.mkstemp(prefix="_sheet-", suffix=suffix)
    os.close(fd)
    return Path(name)


__all__ = ["open_sheets", "save_sheets", "check_payload", "apply_edits", "parse_a1", "new_file"]
