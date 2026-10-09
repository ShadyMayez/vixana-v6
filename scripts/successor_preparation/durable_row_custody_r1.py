"""Durable SHA-256/SHA-512 row commitment custody for a new evidence generation."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from typing import Callable


class RowCollisionError(RuntimeError):
    pass


class RowCustody:
    def __init__(self, path: Path, *, sha256: Callable[[bytes], str] | None = None) -> None:
        self.connection = sqlite3.connect(path)
        self.connection.execute('PRAGMA journal_mode=WAL')
        self.connection.execute('PRAGMA synchronous=FULL')
        self.sha256 = sha256 or (lambda value: hashlib.sha256(value).hexdigest())
        self.connection.executescript('''
            CREATE TABLE IF NOT EXISTS row_identity (
                row_sha256 TEXT PRIMARY KEY,
                row_sha512 TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS did_row_counts (
                did INTEGER NOT NULL,
                row_sha256 TEXT NOT NULL,
                count INTEGER NOT NULL CHECK (count > 0),
                PRIMARY KEY (did, row_sha256),
                FOREIGN KEY (row_sha256) REFERENCES row_identity(row_sha256)
            );
        ''')
        self.connection.execute('PRAGMA foreign_keys=ON')

    def add_row(self, did: int, canonical_bytes: bytes) -> tuple[str, str]:
        primary = self.sha256(canonical_bytes)
        secondary = hashlib.sha512(canonical_bytes).hexdigest()
        if len(primary) != 64 or any(ch not in '0123456789abcdef' for ch in primary):
            raise ValueError('invalid primary row digest')
        existing = self.connection.execute(
            'SELECT row_sha512 FROM row_identity WHERE row_sha256=?', (primary,)
        ).fetchone()
        if existing is not None and existing[0] != secondary:
            raise RowCollisionError(f'SHA-256 row identity conflict: {primary}')
        self.connection.execute(
            'INSERT OR IGNORE INTO row_identity(row_sha256,row_sha512) VALUES (?,?)',
            (primary, secondary),
        )
        self.connection.execute('''
            INSERT INTO did_row_counts(did,row_sha256,count) VALUES (?,?,1)
            ON CONFLICT(did,row_sha256) DO UPDATE SET count=count+1
        ''', (did, primary))
        return primary, secondary

    def commit(self) -> None:
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> 'RowCustody':
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        if exc_type is None:
            self.commit()
        else:
            self.connection.rollback()
        self.close()
