#!/usr/bin/env python3
"""Historical R24 references and documentary tests; no current runtime claim."""
import copy
import errno
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE=Path(__file__).resolve().parent/'fixtures/r30'
from tools.recovery.r24_document_validator import validate
from tools.recovery.r24_reference import fixture,digest,source_check
from tools.recovery.r24_reference import require as need

class R24Tests(unittest.TestCase):
    def test_science_fixture_exact_reference_identities(self):
        x=fixture()
        self.assertEqual(x['metric_digest_expected'],'d5cbf147a8acc8d19fd5528f5af8b198a64ef7398c1a2f0fb38a08ff4cda7316')
        self.assertEqual(x['task_digest_expected'],'4be8eedd18ced6aab973f9554b0024843aff0ba23ad8e3bd8ed79acaef049e95')
        self.assertEqual(x['split_policy_identity_expected'],'split:1.0.0:1301d1cfc37a925f517b50fbe2a7b5a50db824d9d1d4dd3ddad22c338a7d7669')
        self.assertEqual(x['scripted_decision_expected']['decision_id'],'decision_78aed0d890b1aa2fd11f')
        self.assertEqual(x,fixture())
        self.assertEqual(x['source_identity_status'], 'PINS_RECORDED_NOT_VERIFIED_BY_FIXTURE')

    def test_scientific_identity_changes_with_fixture(self):
        x=fixture();task=copy.deepcopy(x['task_fields'])
        task['class_labels']=['positive','negative']
        self.assertNotEqual(digest(task),x['task_digest_expected'])
        self.assertEqual(x['fit_or_token_actions'],0)

    def test_approval_template_is_document_only(self):
        x=json.loads((HERE/'r24_final_decisions.json').read_text())
        result=validate(x)
        self.assertFalse(result['actual_import_authorized'])
        self.assertFalse(result['live_git_cutover_authorized'])
        self.assertIn('independent_science_acceptance_receipt',result['first_import_missing_fields'])
        self.assertIn('owner_final_change_order',result['git_missing_fields'])

    def test_forged_approvals_cannot_become_permit(self):
        x=json.loads((HERE/'r24_final_decisions.json').read_text())
        g=x['git_cutover'];r=x['first_import']
        for name in ('operator','independent_verifier','maintenance_window_start_utc','maintenance_window_end_utc',
                     'frozen_private_inventory_sha256','frozen_complete_refs_sha256','independent_preflight_receipt','owner_final_change_order'):
            g[name]='claimed-'+name
        for name in ('operator','independent_science_reviewer','independent_science_acceptance_receipt',
                     'owner_final_execution_order','bounded_window_start_utc','bounded_window_end_utc',
                     'approved_unique_container_name','durable_external_stdout_path','durable_external_stderr_path',
                     'explicit_science_acceptance_of_observation_limits'):
            r[name]='claimed-'+name
        r['proposed_container_argv'][3]=r['approved_unique_container_name']
        result=validate(x)
        self.assertTrue(result['git_document_complete'])
        self.assertTrue(result['first_import_document_complete'])
        self.assertFalse(result['actual_import_authorized'])
        self.assertFalse(result['live_git_cutover_authorized'])

    def test_operator_reviewer_collision_rejected(self):
        x=json.loads((HERE/'r24_final_decisions.json').read_text())
        x['first_import']['operator']=x['first_import']['independent_science_reviewer']='same'
        with self.assertRaises(ValueError):validate(x)
        x['first_import']['operator']=x['first_import']['independent_science_reviewer']=None
        x['git_cutover']['operator']=x['git_cutover']['independent_verifier']='same'
        with self.assertRaises(ValueError):validate(x)

    def test_weakened_pid_limit_and_image_rejected(self):
        x=json.loads((HERE/'r24_final_decisions.json').read_text())
        x['first_import']['proposed_container_argv'][x['first_import']['proposed_container_argv'].index('--pids-limit')+1]='64'
        with self.assertRaises(ValueError):validate(x)
        x=json.loads((HERE/'r24_final_decisions.json').read_text())
        x['first_import']['image_digest']='sha256:'+'0'*64
        with self.assertRaises(ValueError):validate(x)

    def test_explicit_fail_closed_check_survives_optimized_python(self):
        with self.assertRaises(ValueError):need(False,'synthetic failure')

    def test_archived_kernel_observations_are_historical_only(self):
        x=json.loads((HERE/'r24_historical_security_observation.json').read_text())
        self.assertEqual((x['fork_errno'],x['network_errno'],x['root_create_errno'],x['source_create_errno']),
                         (errno.EAGAIN,errno.ENETUNREACH,errno.EROFS,errno.EROFS))
        self.assertEqual(x['output_create_errno'],0)
        self.assertEqual(x['status']['CapEff'],'0000000000000000')
        self.assertEqual(x['vixana_imports'],0)

    def test_noreplace_collision_preserves_both_fixture_files(self):
        from deploy.stage2.rehearse_untracked_transition import move_noreplace
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/'source';dest=root/'dest'
            source.write_bytes(b'old');dest.write_bytes(b'new')
            with self.assertRaises(OSError) as caught:move_noreplace(source,dest)
            self.assertEqual(caught.exception.errno,errno.EEXIST)
            self.assertEqual(source.read_bytes(),b'old')
            self.assertEqual(dest.read_bytes(),b'new')

if __name__=='__main__':unittest.main()


class HistoricalBoundaryTests(unittest.TestCase):
    def test_self_authorization_refused(self):
        for section, key in [('git_cutover','live_transition_authorized'),
                             ('first_import','actual_import_authorized')]:
            value = json.loads((HERE/'r24_final_decisions.json').read_text())
            value[section][key] = True
            with self.assertRaises(ValueError): validate(value)

    def test_current_head_cannot_replace_historical_pin(self):
        value = json.loads((HERE/'r24_final_decisions.json').read_text())
        value['git_cutover']['expected_head'] = '0'*40
        with self.assertRaises(ValueError): validate(value)

    def test_reference_source_verification_requires_explicit_bytes(self):
        from tools.recovery.r24_reference import SOURCES
        with self.assertRaises(TypeError): source_check()
        with self.assertRaises(ValueError): source_check({})
        with self.assertRaises(ValueError): source_check({name:b'not historical source' for name in SOURCES})

    def test_reference_import_performs_no_engine_import(self):
        import subprocess
        command = [sys.executable] + (['-O'] if sys.flags.optimize else []) + ['-c', '''
import sys
from tools.recovery.r24_reference import fixture
value=fixture()
if any(x.startswith('backend.automl.v6') for x in sys.modules):
    raise RuntimeError('unexpected engine import')
if value['actual_vixana_modules_imported'] != 0:
    raise RuntimeError('reference scope differs')
''']
        result = subprocess.run(command, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
