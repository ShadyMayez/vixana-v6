"""Synthetic-only streaming custody experiment. No network or production imports."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from typing import Iterable


class CustodyError(ValueError):
    pass


@dataclass(frozen=True)
class SourceContext:
    synthetic_id: str
    version: str
    endpoint: str
    acquisition_epoch: str
    representation: str

    def validate(self) -> None:
        if not self.synthetic_id.startswith("synthetic:") or not all((self.version, self.endpoint, self.acquisition_epoch, self.representation)):
            raise CustodyError("synthetic source context required")
        if not self.endpoint.startswith("synthetic://"):
            raise CustodyError("network endpoint forbidden")

    def key(self) -> str:
        self.validate()
        return hashlib.sha256(json.dumps(self.__dict__, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class SyntheticCustody:
    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.blobs = root / "blobs"
        self.blobs.mkdir(exist_ok=True)
        self.db = sqlite3.connect(root / "receipts.sqlite3")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS receipts (context_key TEXT PRIMARY KEY, receipt_json TEXT NOT NULL)")
        self.db.commit()
        # Interrupted uncommitted transfers cannot masquerade as retained receipts.
        for item in root.glob(".transfer-*"):
            if item.is_file():
                item.unlink()
        committed = {json.loads(row[0])["sha256"] for row in self.db.execute("SELECT receipt_json FROM receipts")}
        for item in self.blobs.iterdir():
            if item.is_file() and item.name not in committed:
                item.unlink()

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> "SyntheticCustody":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def get(self, context: SourceContext) -> dict | None:
        row = self.db.execute("SELECT receipt_json FROM receipts WHERE context_key=?", (context.key(),)).fetchone()
        if row is None:
            return None
        receipt = json.loads(row[0])
        blob = self.blobs / receipt["sha256"]
        if not blob.is_file() or blob.stat().st_size != receipt["bytes"]:
            raise CustodyError("committed blob absent or wrong size")
        digest256, digest512 = hashlib.sha256(), hashlib.sha512()
        with blob.open("rb") as retained:
            while block := retained.read(65536):
                digest256.update(block)
                digest512.update(block)
        if digest256.hexdigest() != receipt["sha256"] or digest512.hexdigest() != receipt["sha512"]:
            raise CustodyError("committed blob hash mismatch")
        return receipt

    def ingest(self, context: SourceContext, chunks: Iterable[bytes], *, expected_bytes: int,
               max_bytes: int, expected_sha256: str, attempt: int = 1,
               complete: bool = True) -> dict:
        context.validate()
        if not isinstance(expected_bytes, int) or not isinstance(max_bytes, int) or min(expected_bytes, max_bytes) < 0:
            raise CustodyError("invalid byte bounds")
        if expected_bytes > max_bytes or not isinstance(attempt, int) or attempt < 1:
            raise CustodyError("invalid transfer parameters")
        if len(expected_sha256) != 64 or any(c not in "0123456789abcdef" for c in expected_sha256):
            raise CustodyError("invalid expected digest")
        existing = self.get(context)
        if existing is not None:
            if existing["sha256"] != expected_sha256 or existing["bytes"] != expected_bytes:
                raise CustodyError("conflicting receipt for source context")
        fd, name = tempfile.mkstemp(prefix=".transfer-", dir=self.root)
        path = Path(name)
        count = 0
        sha256 = hashlib.sha256()
        sha512 = hashlib.sha512()
        try:
            with os.fdopen(fd, "wb") as output:
                for chunk in chunks:
                    if not isinstance(chunk, bytes):
                        raise CustodyError("non-byte stream chunk")
                    count += len(chunk)
                    if count > max_bytes or count > expected_bytes:
                        raise CustodyError("byte bound exceeded during read")
                    output.write(chunk)
                    sha256.update(chunk)
                    sha512.update(chunk)
                output.flush()
                os.fsync(output.fileno())
            if not complete or count != expected_bytes:
                raise CustodyError("incomplete or truncated transfer")
            if sha256.hexdigest() != expected_sha256:
                raise CustodyError("source hash mismatch")
            if existing is not None:
                return {**existing, "disposition": "DUPLICATE"}
            receipt = {
                "schema_version": "synthetic-custody-receipt/1",
                "context": context.__dict__, "context_key": context.key(),
                "bytes": count, "sha256": sha256.hexdigest(), "sha512": sha512.hexdigest(),
                "representation_boundary": context.representation,
                "attempt": attempt, "transfer_complete": True,
                "authority": "SYNTHETIC_ONLY_NONHISTORICAL"
            }
            target = self.blobs / receipt["sha256"]
            if target.exists():
                verify = hashlib.sha256()
                with target.open("rb") as retained:
                    while block := retained.read(65536):
                        verify.update(block)
                if target.stat().st_size != count or verify.hexdigest() != receipt["sha256"]:
                    raise CustodyError("content-addressed blob conflict")
                path.unlink()
            else:
                os.replace(path, target)
            self.db.execute("INSERT INTO receipts VALUES (?,?)", (context.key(), json.dumps(receipt, sort_keys=True)))
            self.db.commit()
            return {**receipt, "disposition": "NEW"}
        finally:
            if path.exists():
                path.unlink()
