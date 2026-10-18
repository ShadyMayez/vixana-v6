"""Synthetic OCI member tests; no image activation or application import."""
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from tools.recovery.r31_runtime import _extract_layers, materialize, selected


def layer(rows):
    raw=io.BytesIO()
    with tarfile.open(fileobj=raw,mode='w') as archive:
        for name,kind,value in rows:
            member=tarfile.TarInfo(name); member.type=kind
            if kind==tarfile.REGTYPE:
                member.size=len(value); archive.addfile(member,io.BytesIO(value))
            elif kind in (tarfile.SYMTYPE,tarfile.LNKTYPE):
                member.linkname=value; archive.addfile(member)
            else: archive.addfile(member)
    raw.seek(0)
    return tarfile.open(fileobj=raw,mode='r')


class RuntimeMaterializerTests(unittest.TestCase):
    def test_selected_subset_excludes_old_engine_and_unrequested_dependencies(self):
        for name in ('opt/vixana/backend/automl/v6/trial_authority.py',
                     'opt/vixana/r22_first_import_launcher.py',
                     'opt/vixana/venv/lib/python3.12/site-packages/cryptography/__init__.py',
                     'opt/vixana/venv/lib/python3.12/site-packages/numpy/__init__.py'):
            with self.subTest(name=name):self.assertFalse(selected(name))
        self.assertTrue(selected('opt/vixana/venv/lib/python3.12/site-packages/numpy/__init__.py',True))

    def test_regular_overlay_and_deferred_loader_links(self):
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp)/'root'
            with layer([('usr/bin/python3.12',tarfile.REGTYPE,b'old'),
                        ('lib',tarfile.SYMTYPE,'usr/lib')]) as first, \
                 layer([('usr/bin/python3.12',tarfile.REGTYPE,b'new')]) as second:
                records=_extract_layers([first,second],out)
            self.assertEqual((out/'usr/bin/python3.12').read_bytes(),b'new')
            self.assertEqual((out/'lib').readlink(),Path('usr/lib'))
            self.assertEqual(records['usr/bin/python3.12']['size'],3)
            self.assertFalse((out/'.objects').exists())

    def test_existing_output_is_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp);(out/'keep').write_text('user')
            with self.assertRaises(FileExistsError):_extract_layers([],out)
            self.assertEqual((out/'keep').read_text(),'user')

    def test_path_traversal_and_absolute_members_refused(self):
        for name in ('../escape','/usr/bin/python3.12','usr/lib/../escape','usr//lib/escape'):
            with self.subTest(name=name),tempfile.TemporaryDirectory() as temp:
                with layer([(name,tarfile.REGTYPE,b'x')]) as archive:
                    with self.assertRaises(ValueError):_extract_layers([archive],Path(temp)/'root')

    def test_duplicate_selected_members_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            rows=[('usr/bin/python3.12',tarfile.REGTYPE,b'x')]*2
            with layer(rows) as archive,self.assertRaises(ValueError):
                _extract_layers([archive],Path(temp)/'root')

    def test_special_nodes_hardlinks_whiteouts_and_link_escape_refused(self):
        rows=[('usr/lib/python3.12/x',tarfile.FIFOTYPE,''),
              ('usr/lib/python3.12/x',tarfile.LNKTYPE,'usr/bin/python3.12'),
              ('usr/lib/python3.12/.wh.x',tarfile.REGTYPE,b''),
              ('lib',tarfile.SYMTYPE,'../../outside')]
        for row in rows:
            with self.subTest(row=row),tempfile.TemporaryDirectory() as temp:
                with layer([row]) as archive,self.assertRaises(ValueError):
                    _extract_layers([archive],Path(temp)/'root')

    def test_no_selected_child_can_traverse_symlink(self):
        rows=[('usr/lib/python3.12',tarfile.SYMTYPE,'/outside'),
              ('usr/lib/python3.12/x',tarfile.REGTYPE,b'x')]
        with tempfile.TemporaryDirectory() as temp:
            with layer(rows) as archive,self.assertRaises(ValueError):
                _extract_layers([archive],Path(temp)/'root')

    def test_member_size_limit(self):
        with tempfile.TemporaryDirectory() as temp:
            with layer([('usr/bin/python3.12',tarfile.REGTYPE,b'xx')]) as archive:
                with patch('tools.recovery.r31_runtime.MAX_FILE',1),self.assertRaises(ValueError):
                    _extract_layers([archive],Path(temp)/'root')

    def test_unknown_origin_refused_before_output_created(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); origin=root/'origin';origin.write_bytes(b'not approved')
            with self.assertRaisesRegex(ValueError,'unrecognized'):
                materialize(origin,origin,root/'output')
            self.assertFalse((root/'output').exists())
