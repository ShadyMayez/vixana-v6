"""G2 historical materials assertions, isolated from authority-bearing fixtures."""
import copy
import hashlib
import os
from pathlib import Path
import tempfile
import unittest

from tools.release_engineering import commercial_materials as materials
from vixana_commercial.contracts import Refused, canonical


class MaterialsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'src').mkdir()
        (self.root / 'wheels').mkdir()
        self.source = self.root / 'src/mod.py'
        self.source.write_bytes(b'print("hello")\n')
        self.wheel = self.root / 'wheels/pkg-1.0-py3-none-any.whl'
        self.wheel.write_bytes(b'wheel contents\n')
        self.lock = {
            'schema': 'vixana.commercial.materials/1',
            'base_image': 'ubuntu:24.04@sha256:' + 'b' * 64,
            'host_packages': {p: {'version': '1.0.0', 'sha256': 'a' * 64} for p in materials.HOST_PACKAGES},
            'wheels': {self.wheel.name: hashlib.sha256(self.wheel.read_bytes()).hexdigest()},
            'source_digest': hashlib.sha256(canonical({'mod.py': hashlib.sha256(self.source.read_bytes()).hexdigest()})).hexdigest(),
        }
        self.write_lock()

    def write_lock(self):
        (self.root / 'materials.lock.json').write_bytes(canonical(self.lock))

    def refuse(self):
        with self.assertRaises((Refused, OSError)):
            materials.validate(self.root)

    def test_historical_exact_match_and_source_drift(self):
        self.assertEqual(materials.validate(self.root), self.lock)
        self.assertEqual(materials.validate(self.root), materials.validate(self.root))
        self.source.write_bytes(b'modified contents\n')
        self.refuse()

    def test_historical_unpinned_base_refused(self):
        self.lock['base_image'] = 'ubuntu:latest'
        self.write_lock()
        self.refuse()

    def test_extra_wheel_refused(self):
        (self.root / 'wheels/extra.whl').write_bytes(b'extra')
        self.refuse()

    def test_missing_wheel_refused(self):
        self.wheel.unlink()
        self.refuse()

    def test_wheel_drift_refused(self):
        self.wheel.write_bytes(b'changed')
        self.refuse()

    def test_wheel_symlink_refused(self):
        self.wheel.unlink()
        self.wheel.symlink_to(self.source)
        self.refuse()

    def test_source_symlink_is_not_silently_omitted(self):
        (self.root / 'src/hidden.py').symlink_to(self.source)
        self.refuse()

    def test_source_directory_symlink_refused(self):
        (self.root / 'src/loop').symlink_to(self.root / 'src', target_is_directory=True)
        self.refuse()

    def test_wheel_directory_symlink_refused(self):
        (self.root / 'wheels').rename(self.root / 'other')
        (self.root / 'wheels').symlink_to(self.root / 'other', target_is_directory=True)
        self.refuse()

    def test_hardlink_source_refused(self):
        os.link(self.source, self.root / 'linked.py')
        self.refuse()

    def test_special_source_file_refused_without_opening(self):
        os.mkfifo(self.root / 'src/blocked.py')
        self.refuse()

    def test_empty_source_refused_even_when_digest_matches(self):
        self.source.unlink()
        self.lock['source_digest'] = hashlib.sha256(canonical({})).hexdigest()
        self.write_lock()
        self.refuse()

    def test_malformed_lock_types_and_unknown_fields(self):
        original = copy.deepcopy(self.lock)
        for field, value in [('wheels', []), ('host_packages', []), ('schema', 'old'),
                             ('source_digest', 'g' * 64), ('extra', True),
                             ('base_image', '@sha256:' + 'b' * 64)]:
            with self.subTest(field=field):
                self.lock = {**original, field: value}
                self.write_lock()
                self.refuse()

    def test_package_version_bounds(self):
        for version in ('', '  ', '*', 1):
            with self.subTest(version=version):
                self.lock['host_packages']['runc']['version'] = version
                self.write_lock()
                self.refuse()

    def test_unsafe_wheel_names(self):
        for name in ('../escape.whl', 'nested/a.whl', 'nested\\a.whl'):
            with self.subTest(name=name):
                self.lock['wheels'] = {name: 'a' * 64}
                self.write_lock()
                self.refuse()

    def test_lock_symlink_refused(self):
        (self.root / 'materials.lock.json').rename(self.root / 'other.json')
        (self.root / 'materials.lock.json').symlink_to(self.root / 'other.json')
        self.refuse()

    def test_non_python_content_is_explicitly_outside_historical_digest(self):
        (self.root / 'src/data.txt').write_text('synthetic non-Python resource')
        self.assertEqual(materials.validate(self.root), self.lock)
