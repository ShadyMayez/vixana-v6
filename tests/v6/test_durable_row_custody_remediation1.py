"""Restart, checkpoint and deliberate primary-fingerprint collision tests."""

import sqlite3
from pathlib import Path

import pytest

from scripts.successor_preparation.durable_row_custody_r1 import RowCollisionError, RowCustody


def test_duplicate_multiplicity_and_reopen(tmp_path: Path) -> None:
    db = tmp_path / 'rows.sqlite'
    with RowCustody(db) as store:
        primary, secondary = store.add_row(1, b'first')
        store.add_row(1, b'first')
        store.add_row(2, b'first')
    with RowCustody(db) as store:
        store.add_row(1, b'first')
        assert store.connection.execute(
            'SELECT row_sha512 FROM row_identity WHERE row_sha256=?', (primary,)
        ).fetchone() == (secondary,)
        assert store.connection.execute(
            'SELECT did,count FROM did_row_counts ORDER BY did'
        ).fetchall() == [(1, 3), (2, 1)]


def test_injected_primary_collision_survives_restart(tmp_path: Path) -> None:
    db = tmp_path / 'rows.sqlite'
    forced = lambda _: '0' * 64
    with RowCustody(db, sha256=forced) as store:
        store.add_row(1, b'different row A')
    with RowCustody(db, sha256=forced) as store:
        with pytest.raises(RowCollisionError, match='row identity conflict'):
            store.add_row(2, b'different row B')
        assert store.connection.execute('SELECT count(*) FROM did_row_counts').fetchone() == (1,)


def test_checkpoint_backup_includes_committed_wal_rows(tmp_path: Path) -> None:
    db = tmp_path / 'live.sqlite'
    snap = tmp_path / 'snapshot.sqlite'
    with RowCustody(db) as store:
        store.add_row(7, b'committed row')
        store.commit()
        with sqlite3.connect(snap) as copy:
            store.connection.backup(copy)
        with sqlite3.connect(f'file:{snap}?mode=ro', uri=True) as reader:
            assert reader.execute('SELECT did,count FROM did_row_counts').fetchall() == [(7, 1)]
