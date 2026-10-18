"""Connected synthetic Stage 2 integration; no protected execution."""
from dataclasses import replace
import copy
import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest

from backend.automl.v6.canonical import canonical_digest
from tools.recovery.controller_qualification import analyze
from tools.recovery.historical_replay import HistoricalEvidenceError
from tools.release_engineering import stage2_protocol as protocol
from tools.release_engineering.stage2_evidence import (
    DatasetCustodyExpectation, EvidenceRefused, verify_dataset_custody,
)
from tools.release_engineering.stage2_integration import run_synthetic_rehearsal
from tools.release_engineering.stage2_journal import DurableJournal
from tools.release_engineering.stage2_offline_session import OfflineBrokerSession
from .test_r30_broker_plan import policy
from .test_r30_historical_replay import oof_fixture, refresh_manifest
from .test_r30_stage2_evidence import synthetic_bundle


def custody_fixture():
    source = b'synthetic-feature-bytes-v1'
    targets = b'synthetic-target-bytes-v1'
    source_sha = hashlib.sha256(source).hexdigest()
    target_sha = hashlib.sha256(targets).hexdigest()
    rows = ('a', 'b', 'c', 'd', 'heldout-e', 'heldout-f')
    development = rows[:4]
    protected = rows[4:]
    folds = ((('c', 'd'), ('a', 'b')), (('a', 'b'), ('c', 'd')))
    content = canonical_digest({'source_id': 'synthetic-stage2-v1', 'target_column': 'target',
                                'source_sha256': source_sha, 'target_sha256': target_sha,
                                'row_ids': rows})
    split = canonical_digest({'development_row_ids': development,
                              'protected_row_ids': protected, 'folds': folds})
    return DatasetCustodyExpectation('synthetic-stage2-v1', 'target', source_sha,
        target_sha, content, split, rows, development, protected, folds), source, targets


def integration_fixture(root: Path):
    custody, source, targets = custody_fixture()
    verifier = protocol.SyntheticPeerVerifier(b'inert-stage2-test-key-material', 101)
    pol = replace(policy(), source_manifest_sha256=custody.source_sha256)
    expectations = []
    steps = []
    for fold in range(2):
        bundle = synthetic_bundle(fold)
        expected = replace(bundle.pop('expected'), source_sha256=custody.source_sha256,
                           dependency_sha256=pol.dependency_lock_sha256,
                           launch_id=('b' if fold == 0 else 'd') * 32,
                           boot_id='c' * 32)
        for row in bundle['records']:
            row.update(expected.binding())
        armed = 10 + fold
        deadline = 210000000010
        bundle['records'][1].update(armed_ns=armed, observed_ns=20 + fold,
                                    deadline_ns=armed + 60000000000)
        unsigned = dict(schema_version=protocol.SCHEMA, operation='PARK_FROZEN_FOLD',
            run_id=expected.run_id, fold_idx=fold, nonce=str(fold + 1) * 32,
            expires_at_ms=2000, token_id='tok_' + str(fold + 1) * 32,
            plan_digest=pol.fold_plan_digests[fold], source_manifest_sha256=pol.source_manifest_sha256,
            dependency_lock_sha256=pol.dependency_lock_sha256, activation_digest=pol.activation_digest,
            grant_digest=expected.authorization_sha256, worker_request_sha256=expected.request_sha256)
        park = verifier.sign(unsigned)
        control = verifier.sign(dict(schema_version=protocol.SCHEMA, operation='INGEST_FROZEN_FOLD',
            run_id=expected.run_id, fold_idx=fold, token_id=park['token_id'],
            park_request_sha256=expected.request_sha256, nonce=str(fold + 7) * 32,
            expires_at_ms=2000, invocation_id=expected.launch_id,
            control_group='/vixana-stage2.slice/' + protocol.fixed_unit_name(expected.run_id, fold)))
        expectations.append(expected)
        steps.append(dict(park_frame=protocol.encode_ipc_message(park),
            ingest_frame=protocol.encode_ipc_message(control), peer_uid=101, now_ms=1000,
            armed_ns=armed, run_deadline_ns=deadline, invocation_id=expected.launch_id,
            pid=100 + fold, pid_start_ticks=200 + fold,
            control_group=control['control_group'], evidence=bundle))
    journal = DurableJournal(root)
    session = OfflineBrokerSession(pol, tuple(expectations), journal=journal, peer_verifier=verifier)
    records, options = oof_fixture()
    options['expected_source_digest'] = custody.source_sha256
    options['expected_split_digest'] = custody.split_digest
    refresh_manifest(records, options)
    handoff = dict(schema='vixana.stage2.inert-controller-handoff/1',
        run_id=expectations[0].run_id, candidate_id=expectations[0].candidate_id,
        source_sha256=custody.source_sha256, content_commitment=custody.content_commitment,
        split_digest=custody.split_digest, execution_kind='INERT_NON_FITTING_SUBSTITUTE',
        protected_controller_executed=False)
    return dict(custody=custody, source_bytes=source, target_bytes=targets,
                controller_handoff=handoff, session=session, fold_steps=tuple(steps),
                replay_records=records, replay_options=options)


class DurableIntegrationTests(unittest.TestCase):
    def test_synthetic_peer_verification_and_tampering(self):
        verifier = protocol.SyntheticPeerVerifier(b'0123456789abcdef', 101)
        signed = verifier.sign({'operation': 'fixture'})
        self.assertTrue(verifier.verify(signed, peer_uid=101)['synthetic_peer_authenticated'])
        self.assertFalse(verifier.verify(signed, peer_uid=101)['authenticated'])
        with self.assertRaises(PermissionError):
            verifier.verify({**signed, 'operation': 'substituted'}, peer_uid=101)
        with self.assertRaises(PermissionError):
            verifier.verify(signed, peer_uid=102)

    def test_durable_write_crash_recovery_and_tamper_refusal(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            journal = DurableJournal(root)
            event = dict(event='PARK_RESERVED', run_id='a' * 32, fold_idx=0,
                nonce='1' * 32, token_id='tok_' + '1' * 32,
                worker_request_sha256='1' * 64, park_envelope_sha256='2' * 64, ordinal=1)
            with self.assertRaisesRegex(RuntimeError, 'injected crash'):
                journal.append(event, _fault_after_journal=True)
            restored = DurableJournal(root)
            self.assertEqual(restored.recover()['count'], 1)
            raw = (root / DurableJournal.JOURNAL).read_bytes()
            (root / DurableJournal.JOURNAL).write_bytes(raw.replace(b'"ordinal":1', b'"ordinal":2'))
            with self.assertRaises(PermissionError):
                DurableJournal(root)

    def test_dataset_custody_rejects_byte_and_partition_substitution(self):
        custody, source, targets = custody_fixture()
        self.assertEqual(verify_dataset_custody(custody, source_bytes=source,
                                               target_bytes=targets)['rows'], 6)
        with self.assertRaises(EvidenceRefused):
            verify_dataset_custody(custody, source_bytes=source + b'x', target_bytes=targets)
        with self.assertRaises(EvidenceRefused):
            replace(custody, protected_row_ids=('d', 'heldout-e', 'heldout-f'))
        with self.assertRaises(EvidenceRefused):
            replace(custody, folds=((('c', 'd'), ('a', 'b')),))

    def test_full_synthetic_non_fitting_rehearsal(self):
        with tempfile.TemporaryDirectory() as temp:
            result = run_synthetic_rehearsal(**integration_fixture(Path(temp)))
        self.assertEqual(result['status'], 'SYNTHETIC_STAGE2_INTEGRATION_PASSED')
        self.assertEqual(result['journal_count'], 8)
        self.assertEqual(result['oof_rows'], 4)
        self.assertTrue(result['synthetic_peer_authenticated'])
        for field in ('protected_controller_executed', 'protected_coordinator_executed',
                      'worker_launched', 'physical_fit_performed', 'authenticated',
                      'actually_qualified', 'science_accepted'):
            self.assertFalse(result[field])

    def test_rehearsal_propagates_custody_lifecycle_and_oof_failure(self):
        variants = ('custody', 'lifecycle', 'oof')
        for variant in variants:
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as temp:
                values = integration_fixture(Path(temp))
                if variant == 'custody':
                    values['source_bytes'] += b'tamper'
                    error = EvidenceRefused
                elif variant == 'lifecycle':
                    steps = list(values['fold_steps'])
                    steps[0] = {**steps[0], 'invocation_id': 'f' * 32}
                    values['fold_steps'] = tuple(steps)
                    error = PermissionError
                else:
                    values['replay_records'].pop()
                    error = HistoricalEvidenceError
                with self.assertRaises(error):
                    run_synthetic_rehearsal(**values)

    def test_static_coordinator_boundary_is_complete_and_nonexecuting(self):
        result = analyze(Path(__file__).resolve().parents[2])
        boundary = result['coordinator_boundary']
        self.assertEqual(boundary['potential_eager_module_count'], 32)
        self.assertTrue(boundary['reaches_modeling_search'])
        self.assertTrue(boundary['reaches_modeling_executor'])
        self.assertTrue(boundary['static_only'])
        self.assertFalse(result['actual_engine_import'])
        self.assertFalse(result['execution_authorized'])

    def test_rehearsal_fresh_process_denies_protected_runtime_imports(self):
        code = r'''
import importlib.abc, sys, tempfile
from pathlib import Path
allowed={'backend.automl.v6', *['backend.automl.v6.'+name for name in
 ('authorization','canonical','contracts','lineage','metric_contract','metric_registry',
  'policies','prediction_contracts')]}
class Guard(importlib.abc.MetaPathFinder):
 def find_spec(self, fullname, path=None, target=None):
  if fullname.startswith('backend.automl.v6') and fullname not in allowed:
   raise RuntimeError('protected runtime import '+fullname)
sys.meta_path.insert(0, Guard())
from tests.v6.test_stage2_integration_completion import integration_fixture
from tools.release_engineering.stage2_integration import run_synthetic_rehearsal
with tempfile.TemporaryDirectory() as temp:
 result=run_synthetic_rehearsal(**integration_fixture(Path(temp)))
if result['protected_controller_executed'] or result['protected_coordinator_executed']:
 raise RuntimeError('protected execution claim')
'''
        result = subprocess.run([sys.executable] + (['-O'] if sys.flags.optimize else []) +
                                ['-c', code], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
