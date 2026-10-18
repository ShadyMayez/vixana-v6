"""Synthetic R16 readback and external-proof rejection boundaries."""
import datetime as dt
import json
import unittest
from unittest import mock

from . import test_r30_release_engineering as fixtures
from . import test_r30_r16_custody as custody
from tools.release_engineering import release_engine as r
from tools.release_engineering import r16_authorization as auth
from tools.release_engineering import r16_offline_verify as offline


class OfflineAttestationTests(unittest.TestCase):
    def test_reconciles_fixture_then_rejects_tampered_tree(self):
        fixture = fixtures.PipelineTests('test_end_to_end_and_receipt')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        root = fixture.base
        (root / 'accepted_spec.json').write_text(json.dumps(fixture.spec))
        (root / 'SOURCE_TREE_AND_MODE_ATTESTATION.json').write_text(json.dumps(fixture.att))
        pin = {k: fixture.spec[k] for k in ('commit', 'parent', 'tree', 'candidate_tree', 'candidate_count')}
        pin['source_count'] = len(fixture.att['files'])
        with mock.patch.object(r, 'PIN', pin):
            result = offline.verify(root)
            self.assertEqual(result['source_files'], 3)
            self.assertEqual(result['candidate_entries'], 2)
            self.assertFalse(result['host_git_objects_read'])
            fixture.att['files'][0]['blob'] = '0' * 40
            (root / 'SOURCE_TREE_AND_MODE_ATTESTATION.json').write_text(json.dumps(fixture.att))
            with self.assertRaises(r.Rejected):
                offline.verify(root)


class ExternalProofTests(unittest.TestCase):
    fixture = custody.SyntheticAuthorizationTests.fixture
    authorize = custody.SyntheticAuthorizationTests.authorize

    def test_external_proof_mutations_fail_before_host_io(self):
        mutations = {
            'nonce': 'wrong-attempt', 'phase': 'CONTINUE', 'host_identity': 'other-host',
            'authenticated': 1, 'revoked': True, 'scope_sha256': '0' * 64,
            'checked_at': '2000-01-01T00:00:00+00:00',
            'valid_until': (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)).isoformat(),
        }
        for field, value in mutations.items():
            with self.subTest(field=field):
                document, order, verifier, nss = self.fixture()
                original = verifier.verify_live_installation
                def altered(*args):
                    return {**original(*args), field: value}
                verifier.verify_live_installation = altered
                with self.assertRaises(ValueError):
                    self.authorize(document, order, verifier, nss)

    def test_incomplete_adapter_cannot_issue_permit(self):
        document, order, verifier, nss = self.fixture()
        verifier.verify_live_installation = None
        with self.assertRaises(r.Rejected):
            self.authorize(document, order, verifier, nss)
