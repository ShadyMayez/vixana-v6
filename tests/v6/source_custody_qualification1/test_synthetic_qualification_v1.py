"""Frozen synthetic fixtures are in the qualification report directory."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "scripts/successor_preparation/source_custody_qualification1"
FIXTURE = ROOT / "backend/outputs/successor_preparation/successor_pre2/reviews/source_custody_qualification1/synthetic_fixture_contract.json"


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    import sys
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


custody = module("synthetic_custody_v1", SOURCE / "synthetic_custody_v1.py")
rows = module("synthetic_rows_v1", SOURCE / "synthetic_rows_v1.py")
old = module("physical_row_canonical_r1_challenge", ROOT / "scripts/successor_preparation/physical_row_canonical_r1.py")
fixture = json.loads(FIXTURE.read_text())


class CustodyTests(unittest.TestCase):
    def context(self):
        return custody.SourceContext("synthetic:test", "v1", "synthetic://fixture", "epoch-1", "raw-transfer-bytes")

    def ingest(self, case):
        body = case["body_utf8"].encode()
        with tempfile.TemporaryDirectory() as temp, custody.SyntheticCustody(Path(temp)) as store:
            return store.ingest(self.context(), [body], expected_bytes=case["expected_bytes"], max_bytes=case["max_bytes"], expected_sha256=case.get("expected_sha256", hashlib.sha256(body).hexdigest()))

    def test_frozen_vectors(self):
        for label, case in fixture["custody"].items():
            with self.subTest(label=label):
                if case["outcome"] == "RECEIPT":
                    self.assertEqual(self.ingest(case)["disposition"], "NEW")
                else:
                    with self.assertRaises(custody.CustodyError):
                        self.ingest(case)

    def test_interrupted_read_cleanup_and_partial_retry(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            def interrupted():
                yield b"ab"
                raise OSError("synthetic transport interruption")
            with custody.SyntheticCustody(path) as store:
                with self.assertRaises(OSError):
                    store.ingest(self.context(), interrupted(), expected_bytes=4, max_bytes=4, expected_sha256=hashlib.sha256(b"abcd").hexdigest())
                self.assertFalse(list(path.glob(".transfer-*")))
                with self.assertRaises(custody.CustodyError):
                    store.ingest(self.context(), [b"ab"], expected_bytes=4, max_bytes=4, expected_sha256=hashlib.sha256(b"abcd").hexdigest(), complete=False)
                receipt = store.ingest(self.context(), [b"ab", b"cd"], expected_bytes=4, max_bytes=4, expected_sha256=hashlib.sha256(b"abcd").hexdigest(), attempt=3)
                self.assertEqual(receipt["attempt"], 3)
            with custody.SyntheticCustody(path) as store:
                self.assertEqual(store.get(self.context())["sha256"], receipt["sha256"])
                self.assertEqual(store.ingest(self.context(), [b"abcd"], expected_bytes=4, max_bytes=4, expected_sha256=receipt["sha256"])["disposition"], "DUPLICATE")
                with self.assertRaises(custody.CustodyError):
                    store.ingest(self.context(), [b"ab"], expected_bytes=4, max_bytes=4, expected_sha256=receipt["sha256"], complete=False)
                with self.assertRaises(custody.CustodyError):
                    store.ingest(self.context(), [], expected_bytes=4, max_bytes=4, expected_sha256="0"*64)

    def test_storage_failure_and_restart_cleanup(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            with custody.SyntheticCustody(path) as store:
                with self.assertRaises(OSError):
                    store.ingest(self.context(), self._storage_failure(), expected_bytes=4, max_bytes=4, expected_sha256="0"*64)
                with patch.object(custody.os, "fsync", side_effect=OSError("synthetic fsync failure")):
                    with self.assertRaises(OSError):
                        store.ingest(self.context(), [b"abcd"], expected_bytes=4, max_bytes=4,
                                     expected_sha256=hashlib.sha256(b"abcd").hexdigest())
                self.assertFalse(list(path.glob(".transfer-*")))
            (path / ".transfer-crash").write_bytes(b"partial")
            (path / "blobs" / ("f"*64)).write_bytes(b"orphan")
            with custody.SyntheticCustody(path) as store:
                self.assertIsNone(store.get(self.context()))
            self.assertFalse((path / ".transfer-crash").exists())
            self.assertFalse((path / "blobs" / ("f"*64)).exists())

    @staticmethod
    def _storage_failure():
        yield b"ab"
        raise OSError("synthetic storage failure")

    def test_over_limit_generator_stops_at_first_excess(self):
        seen = []
        def source():
            for i in range(100):
                seen.append(i)
                yield b"x"
        with tempfile.TemporaryDirectory() as temp, custody.SyntheticCustody(Path(temp)) as store:
            with self.assertRaises(custody.CustodyError):
                store.ingest(self.context(), source(), expected_bytes=4, max_bytes=4, expected_sha256="0"*64)
        self.assertEqual(len(seen), 5)

    def test_reopen_rejects_same_size_tamper(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            with custody.SyntheticCustody(path) as store:
                receipt = store.ingest(self.context(), [b"abcd"], expected_bytes=4, max_bytes=4,
                                       expected_sha256=hashlib.sha256(b"abcd").hexdigest())
            (path / "blobs" / receipt["sha256"]).write_bytes(b"wxyz")
            with custody.SyntheticCustody(path) as store:
                with self.assertRaises(custody.CustodyError):
                    store.get(self.context())


class RowTests(unittest.TestCase):
    def columns(self):
        return [rows.Column(**c) for c in fixture["rows"]["columns"]]

    def test_numeric_golden_equivalence_and_separation(self):
        cols = self.columns()
        hashes = [hashlib.sha256(rows.row_bytes(cols, [rows.Cell(t), rows.Cell("?"), rows.Cell(None, True)])).hexdigest() for t in fixture["rows"]["equivalent_numeric_tokens"]]
        self.assertEqual(len(set(hashes)), 1)
        near = [hashlib.sha256(rows.row_bytes(cols, [rows.Cell(t), rows.Cell("?"), rows.Cell(None, True)])).hexdigest() for t in fixture["rows"]["distinct_numeric_tokens"]]
        self.assertEqual(len(set(near)), 2)
        self.assertEqual(rows.normalize_numeric("-0.0"), "0")
        self.assertEqual(rows.normalize_numeric("9007199254740993"), "9007199254740993")

    def test_missing_literal_empty_and_order(self):
        cols = self.columns()
        self.assertEqual([c.source_index for c in rows.canonical_columns(cols)], [1, 2, 0])
        base = [rows.Cell("1"), rows.Cell("?"), rows.Cell("")]
        missing = [rows.Cell("1"), rows.Cell(None, True), rows.Cell("")]
        self.assertNotEqual(rows.row_bytes(cols, base), rows.row_bytes(cols, missing))
        self.assertNotEqual(rows.row_bytes(cols, base), rows.row_bytes(cols, [rows.Cell("1"), rows.Cell("?"), rows.Cell(None, True)]))
        self.assertEqual(rows.row_bytes(cols, base), rows.row_bytes(list(reversed(cols)), base))

    def test_invalid_fail_closed(self):
        cols = self.columns()
        for token in fixture["rows"]["invalid_numeric_tokens"]:
            with self.subTest(token=token), self.assertRaises(ValueError):
                rows.row_bytes(cols, [rows.Cell(token), rows.Cell("x"), rows.Cell("y")])
        for type_name in fixture["rows"]["unsupported_types"]:
            with self.assertRaises(ValueError):
                rows.canonical_columns([rows.Column(0, "x", type_name, 0)])
        with self.assertRaises(ValueError):
            rows.row_bytes(cols, [rows.Cell("1"), "?", rows.Cell("x")])
        with self.assertRaises(ValueError):
            rows.canonical_columns([rows.Column(0, "a", "string", 0), rows.Column(1, "a", "string", 0)])

    def test_durable_multiset_reopen_and_rollback(self):
        cols = self.columns()
        cells = [rows.Cell("1"), rows.Cell("?"), rows.Cell(None, True)]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "rows.sqlite3"
            store = rows.SyntheticRowStore(path)
            h = store.add("synthetic:test", cols, cells)
            store.add("synthetic:test", cols, cells)
            store.commit()
            store.close()
            store = rows.SyntheticRowStore(path)
            self.assertEqual(store.snapshot()[0][-1], 2)
            self.assertEqual(store.snapshot()[0][2], h)
            self.assertTrue(store.snapshot()[0][1].startswith("synthetic-schema:"))
            store.add("synthetic:test", cols, [rows.Cell("2"), rows.Cell("?"), rows.Cell(None, True)])
            store.close()  # uncommitted work does not survive reopening
            store = rows.SyntheticRowStore(path)
            self.assertEqual(len(store.snapshot()), 1)
            store.close()


class ExistingR1Challenge(unittest.TestCase):
    def test_reachable_serializer_counterexamples(self):
        self.assertEqual(old.serialize_cell("x", "string", "?"), old.serialize_cell("x", "string", old.Cell(None, True)))
        self.assertNotEqual(old.serialize_cell("x", "string", old.Cell("?")), old.serialize_cell("x", "string", old.Cell(None, True)))
        self.assertEqual(old.serialize_cell("x", "string", ""), old.serialize_cell("x", "string", old.Cell("")))
        self.assertEqual(old.exact_decimal("1_000"), "1E+3")
        self.assertEqual(old.exact_decimal("١"), "1")
        self.assertEqual(old.exact_decimal("\u00a01\u00a0"), "1")
        self.assertEqual(old.parse_row("'?',?", [{"type":"string"},{"type":"string"}]), [old.Cell("?"), old.Cell(None, True)])
        self.assertNotEqual(old.serialize_cell("x", "numeric", old.Cell("1")), old.serialize_cell("x", "real", old.Cell("1")))
        self.assertEqual(old.serialize_cell("a", "string", old.Cell("x")), old.serialize_cell("a", "string", old.Cell("x")))


if __name__ == "__main__":
    unittest.main()
