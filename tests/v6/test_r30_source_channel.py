"""R18 minimal object-channel and remaining REC-1622 assertions, synthetic only."""
import copy
import json
import os
from pathlib import Path
import unittest
from unittest import mock

from . import test_r30_release_engineering as fixtures
from tools.release_engineering import source_channel as channel
from tools.release_engineering import release_engine as r
from tools.release_engineering import decision_validator as decisions


class SourceChannelTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.PipelineTests('test_end_to_end_and_receipt')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.base = self.fixture.base
        self.dest = self.base / 'channel'
        self.spec = self.base / 'spec.json'
        self.att = self.base / 'att.json'
        self.spec.write_text(json.dumps(self.fixture.spec))
        self.att.write_text(json.dumps(self.fixture.att))

    def create(self, **kwargs):
        return channel.create(self.fixture.repo, self.dest, self.spec, self.att, pinned=False, **kwargs)

    def test_object_identity_and_complete_channel_build_readback(self):
        self.assertEqual(channel.oid('blob', b'test\n'), '9daeafb9864cf43055ae93beb0afd6c7d144bfa4')
        before = (self.fixture.repo / '.git/index').read_bytes()
        result = self.create()
        self.assertEqual(result['file_count'], 3)
        self.assertEqual(result['object_types'], {'commit': 1, 'tree': 2, 'blob': 3})
        self.assertEqual(result['refs_copied'], 0)
        self.assertFalse(result['host_installation'])
        self.assertEqual(r.git(self.dest, 'for-each-ref'), b'')
        self.assertFalse((self.dest / 'backend').exists())
        self.assertFalse((self.dest / 'hooks').exists())
        self.assertEqual((self.fixture.repo / '.git/index').read_bytes(), before)
        built = r.build(self.dest, self.fixture.staging_parent, 'from-channel',
                        self.fixture.spec, self.fixture.att, pinned=False)
        self.assertEqual(built['file_count'], 3)
        self.assertEqual((self.fixture.staging_parent / 'from-channel/backend/one.py').read_bytes(),
                         (self.fixture.repo / 'backend/one.py').read_bytes())

    def test_create_only_preserves_existing_channel(self):
        self.create()
        before = {str(p.relative_to(self.dest)): p.read_bytes() for p in self.dest.rglob('*') if p.is_file()}
        with self.assertRaises(FileExistsError): self.create()
        self.assertEqual(before, {str(p.relative_to(self.dest)): p.read_bytes() for p in self.dest.rglob('*') if p.is_file()})

    def test_dangling_destination_symlink_refused(self):
        self.dest.symlink_to(self.base / 'absent')
        with self.assertRaises(FileExistsError): self.create()
        self.assertFalse((self.base / 'absent').exists())

    def test_source_overlap_refused_before_write(self):
        self.dest = self.fixture.repo / 'channel'
        with self.assertRaises(r.Rejected): self.create()
        self.assertFalse(self.dest.exists())

    def test_live_path_refused_before_write(self):
        self.dest = Path('/var/lib/vixana/releases/never-created-r30-fixture')
        with mock.patch.object(channel.os, 'mkdir') as mkdir:
            with self.assertRaises(r.Rejected): self.create()
            mkdir.assert_not_called()

    def test_shared_parent_refused(self):
        self.base.chmod(0o755)
        with self.assertRaisesRegex(r.Rejected, 'private'):
            self.create()
        self.assertFalse(self.dest.exists())

    def test_parent_symlink_refused(self):
        link = self.base / 'linked'
        link.symlink_to(self.fixture.staging_parent, target_is_directory=True)
        self.dest = link / 'channel'
        with self.assertRaises(OSError): self.create()
        self.assertFalse((self.fixture.staging_parent / 'channel').exists())

    def test_traversal_refused(self):
        self.dest = self.base / 'staging/../channel'
        with self.assertRaises(r.Rejected): self.create()

    def test_wrong_tree_and_duplicate_attestation_refused(self):
        modified = copy.deepcopy(self.fixture.att)
        modified['files'].append(modified['files'][0])
        self.att.write_text(json.dumps(modified))
        with self.assertRaises(r.Rejected): self.create()
        self.assertFalse(self.dest.exists())

    def test_bad_blob_sha_leaves_failed_channel(self):
        modified = copy.deepcopy(self.fixture.att)
        next(row for row in modified['files'] if row['path'] == 'base.txt')['sha256'] = '0' * 64
        self.att.write_text(json.dumps(modified))
        with self.assertRaisesRegex(r.Rejected, 'SHA-256'): self.create()
        self.assertTrue(self.dest.is_dir())

    def test_missing_source_object_refused_without_cleanup(self):
        row = self.fixture.att['files'][0]
        blob = row['blob']
        (self.fixture.repo / '.git/objects' / blob[:2] / blob[2:]).unlink()
        with self.assertRaises(r.Rejected): self.create()
        # Enumeration can succeed without blob content; failed fresh state is kept.
        if self.dest.exists():
            self.assertTrue(self.dest.is_dir())

    def test_rebound_destination_cannot_write_to_victim(self):
        victim = self.base / 'victim'; victim.mkdir()
        (victim / 'keep').write_bytes(b'preserve')
        moved = self.base / 'retained-channel'
        def substitute(event, objectid):
            self.dest.rename(moved)
            self.dest.symlink_to(victim, target_is_directory=True)
        with self.assertRaisesRegex(r.Rejected, 'substituted'):
            self.create(hook=substitute)
        self.assertEqual([p.name for p in victim.iterdir()], ['keep'])
        self.assertEqual((victim / 'keep').read_bytes(), b'preserve')
        self.assertTrue(moved.is_dir())

    def test_parent_history_and_untracked_content_not_copied(self):
        (self.fixture.repo / 'private-untracked').write_bytes(b'synthetic excluded content')
        self.create()
        with self.assertRaises(r.Rejected):
            r.git(self.dest, 'cat-file', 'commit', self.fixture.spec['parent'])
        raw = r.git(self.dest, 'ls-tree', '-r', self.fixture.spec['commit'])
        self.assertNotIn(b'private-untracked', raw)

    def test_production_pin_not_bypassed_by_default(self):
        with self.assertRaises(r.Rejected):
            channel.create(self.fixture.repo, self.dest, self.spec, self.att)
        self.assertFalse(self.dest.exists())

    def test_oversized_object_refused_and_retained(self):
        with mock.patch.object(channel, 'MAX_OBJECT_BYTES', 1):
            with self.assertRaises(r.Rejected): self.create()
        self.assertTrue(self.dest.is_dir())


class R18OwnerProposalTests(unittest.TestCase):
    def test_owner_document_has_no_mutation_authority(self):
        template = Path(__file__).with_name('fixtures') / 'r30' / 'r18_owner_proposal.json'
        document = json.loads(template.read_text())
        result = decisions.inspect(document)
        self.assertEqual(result['state'], 'INCOMPLETE_NO_AUTHORIZATION')
        self.assertEqual(len(result['missing']), 7)
