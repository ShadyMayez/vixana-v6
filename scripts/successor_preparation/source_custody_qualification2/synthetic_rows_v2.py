"""Restricted synthetic typed-cell row remediation; never issues authoritative schemas."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import unicodedata

ASCII_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,6})?\Z", re.ASCII)
MAX_TOKEN = 4096
MAX_EXPONENT = 10000


@dataclass(frozen=True)
class Column:
    source_index: int
    name: str
    type: str
    occurrence: int


@dataclass(frozen=True)
class Cell:
    value: str | None
    missing: bool = False


def _field(value: str) -> bytes:
    raw = value.encode("utf-8")
    return str(len(raw)).encode("ascii") + b":" + raw


def normalize_numeric(token: str) -> str:
    if not isinstance(token, str) or len(token) > MAX_TOKEN or not ASCII_DECIMAL.fullmatch(token):
        raise ValueError("unsupported numeric token")
    try:
        value = Decimal(token)
        if abs(value.as_tuple().exponent) > MAX_EXPONENT:
            raise ValueError("numeric exponent bound")
        if value.is_zero():
            return "0"
        sign, digits, exponent = value.as_tuple()
        while digits[-1] == 0:
            digits = digits[:-1]
            exponent += 1
        return str(Decimal((sign, digits, exponent)))
    except (InvalidOperation, OverflowError) as exc:
        raise ValueError("unsupported numeric token") from exc


def canonical_columns(columns: list[Column]) -> list[Column]:
    if not columns or sorted(c.source_index for c in columns) != list(range(len(columns))):
        raise ValueError("source columns must be contiguous and nonempty")
    seen: dict[str, int] = {}
    normalized = []
    for col in sorted(columns, key=lambda c: c.source_index):
        if col.type not in {"numeric", "nominal", "string"} or not isinstance(col.name, str):
            raise ValueError("unsupported column type or name")
        name = unicodedata.normalize("NFC", col.name)
        expected = seen.get(name, 0)
        if col.occurrence != expected:
            raise ValueError("duplicate occurrence mismatch")
        seen[name] = expected + 1
        normalized.append(Column(col.source_index, name, col.type, col.occurrence))
    return sorted(normalized, key=lambda c: (c.name.encode("utf-8"), c.occurrence))


def row_bytes(columns: list[Column], cells: list[Cell]) -> bytes:
    ordered = canonical_columns(columns)
    if len(cells) != len(columns):
        raise ValueError("cell count mismatch")
    parts = []
    for col in ordered:
        cell = cells[col.source_index]
        if not isinstance(cell, Cell) or (cell.missing and cell.value is not None):
            raise ValueError("typed cell required")
        if cell.missing:
            tag, value = "MISSING", ""
        else:
            if cell.value is None or not isinstance(cell.value, str):
                raise ValueError("nonmissing string value required")
            tag = "VALUE"
            value = normalize_numeric(cell.value) if col.type == "numeric" else unicodedata.normalize("NFC", cell.value)
        parts.extend((_field(col.name), _field(col.type), _field(tag), _field(value)))
    return b"".join(parts)


def schema_context(columns: list[Column]) -> str:
    # The source index is mapping provenance, not canonical logical schema identity.
    # This remains a tagged diagnostic context, not the frozen authoritative digest.
    spec = [{"name": c.name, "type": c.type, "occurrence": c.occurrence}
            for c in canonical_columns(columns)]
    return "synthetic-schema:" + hashlib.sha256(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def source_to_canonical_mapping(columns: list[Column]) -> list[int]:
    """Return source indices in canonical column order; never hash this as schema."""
    return [c.source_index for c in canonical_columns(columns)]


class SyntheticRowStore:
    def __init__(self, path: Path) -> None:
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS counts (source_id TEXT, schema_context TEXT, row_sha256 TEXT, row_sha512 TEXT, count INTEGER NOT NULL CHECK(count>0), PRIMARY KEY(source_id,schema_context,row_sha256))")
        self.db.commit()

    def add(self, source_id: str, columns: list[Column], cells: list[Cell]) -> str:
        if not source_id.startswith("synthetic:"):
            raise ValueError("synthetic source required")
        raw = row_bytes(columns, cells)
        h256, h512 = hashlib.sha256(raw).hexdigest(), hashlib.sha512(raw).hexdigest()
        context = schema_context(columns)
        existing = self.db.execute("SELECT row_sha512 FROM counts WHERE source_id=? AND schema_context=? AND row_sha256=?", (source_id, context, h256)).fetchone()
        if existing and existing[0] != h512:
            raise ValueError("row digest conflict")
        self.db.execute("INSERT INTO counts VALUES (?,?,?,?,1) ON CONFLICT(source_id,schema_context,row_sha256) DO UPDATE SET count=count+1", (source_id, context, h256, h512))
        return h256

    def snapshot(self) -> list[tuple]:
        return self.db.execute("SELECT source_id,schema_context,row_sha256,row_sha512,count FROM counts ORDER BY source_id,schema_context,row_sha256").fetchall()

    def commit(self) -> None:
        self.db.commit()

    def close(self) -> None:
        self.db.close()
