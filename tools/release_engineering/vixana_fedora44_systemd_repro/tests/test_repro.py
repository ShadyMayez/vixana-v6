import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('vixana_repro', HERE / 'repro.py')
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)


class ReproductionHarnessTests(unittest.TestCase):
    def setUp(self):
        self.profile = r.read_profile(r.DEFAULT_PROFILE)

    def test_all_nine_cases_unique(self):
        self.assertEqual(len(r.CASE_NAMES), 9)
        self.assertEqual(len(set(r.CASE_NAMES)), 9)

    def test_profile_rejects_unapproved_property(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'profile.json'
            f.write_text(json.dumps({'parent_properties': {'ExecStart': 'bad'},
                                     'worker_properties': {}}))
            with self.assertRaises(ValueError):
                r.read_profile(f)

    def test_profile_rejects_multiline_values(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'profile.json'
            f.write_text(json.dumps({'parent_properties': {'User': 'test\nInjected=yes'},
                                     'worker_properties': {}}))
            with self.assertRaises(ValueError):
                r.read_profile(f)

    def test_profile_matches_attempt09_parent_and_worker_unit_contract(self):
        parent = self.profile['parent_properties']
        worker = self.profile['worker_properties']
        self.assertEqual(parent['User'], 'root')
        self.assertEqual(parent['Group'], 'root')
        self.assertEqual(parent['Delegate'], 'cpu memory pids')
        self.assertEqual(parent['DelegateSubgroup'], 'gate6-manager')
        self.assertEqual(parent['CapabilityBoundingSet'], 'CAP_SETUID CAP_SETGID')
        self.assertEqual(parent['AmbientCapabilities'], 'CAP_SETUID CAP_SETGID')
        self.assertEqual(parent['BindPaths'],
                         r.LAB_BIND_PATH_TEMPLATE)
        self.assertEqual(parent['RuntimeDirectoryMode'], '0700')
        self.assertEqual(worker['User'], 'vixana-stage2-worker')
        self.assertEqual(worker['Group'], '61002')
        self.assertEqual(worker['CapabilityBoundingSet'], '')
        self.assertEqual(worker['AmbientCapabilities'], '')
        self.assertEqual(worker['OOMPolicy'], 'kill')
        self.assertNotIn('MemoryOOMGroup', worker)

    def test_parent_bind_path_binds_random_unit_identity(self):
        properties, _ = r.case_properties('nested_wait_pipe_delegated', self.profile)
        args = r.property_args(properties, unit='vixana-repro-1234abcd-nested-wait-pipe-delegated-p')
        self.assertIn('-p', args)
        self.assertIn('BindPaths=/sys/fs/cgroup/system.slice/'
                      'vixana-repro-1234abcd-nested-wait-pipe-delegated-p.service:'
                      '/run/vixana-gate6-probe/cgroup', args)
        with self.assertRaisesRegex(ValueError, 'exact generated lab parent unit'):
            r.property_args(properties)

    def test_profile_rejects_unapproved_bind_path(self):
        with tempfile.TemporaryDirectory(dir=HERE.parent) as d:
            f = Path(d) / 'profile.json'
            f.write_text(json.dumps({'parent_properties': {'BindPaths': '/etc:/tmp'},
                                     'worker_properties': {}}))
            with self.assertRaisesRegex(ValueError, 'exact lab parent cgroup'):
                r.read_profile(f)

    def test_guest_controls_require_enforcing_selinux_and_cgroup_controllers(self):
        original = Path.read_text

        def fake_read_text(path, *args, **kwargs):
            if str(path) == '/sys/fs/selinux/enforce':
                return '0\n'
            if str(path) == '/sys/fs/cgroup/cgroup.controllers':
                return 'cpu memory pids'
            return original(path, *args, **kwargs)

        with patch.object(Path, 'read_text', fake_read_text):
            with self.assertRaisesRegex(RuntimeError, 'SELinux Enforcing'):
                r.assert_guest_controls()

        def missing_pids(path, *args, **kwargs):
            if str(path) == '/sys/fs/selinux/enforce':
                return '1\n'
            if str(path) == '/sys/fs/cgroup/cgroup.controllers':
                return 'cpu memory'
            return original(path, *args, **kwargs)

        with patch.object(Path, 'read_text', missing_pids):
            with self.assertRaisesRegex(RuntimeError, 'cpu/memory/pids'):
                r.assert_guest_controls()

    def test_audit_query_uses_c_locale_date_and_bounded_time_range(self):
        with patch.object(r.shutil, 'which', return_value='/usr/sbin/ausearch'), \
             patch.object(r, 'bound_query', return_value={'status': 'completed'}) as query:
            r.capture_case_logs('1234abcd', 'nested_pipe',
                                '2026-10-29 21:09:10', '2026-10-29 21:09:15')
        audit_calls = [call.args[0] for call in query.call_args_list
                       if call.args[0][0] == 'ausearch']
        self.assertEqual(len(audit_calls), 1)
        self.assertEqual(audit_calls[0][-6:],
                         ['-ts', '10/29/26', '21:09:10', '-te', '10/29/26', '21:09:15'])

    def test_cleanup_records_both_exact_units_and_command_outcomes(self):
        outcomes = [
            {'status': 'completed', 'returncode': 5, 'stderr': 'not loaded'},
            {'status': 'completed', 'returncode': 0, 'stderr': ''},
        ]
        with patch.object(r, 'bound_query', side_effect=outcomes) as query:
            records = r.cleanup_lab_units('1234abcd', 'nested_pipe')
        self.assertEqual([record['result'] for record in records], outcomes)
        self.assertEqual([record['unit'] for record in records], [
            'vixana-repro-1234abcd-nested-pipe-w.service',
            'vixana-repro-1234abcd-nested-pipe-p.service',
        ])
        self.assertEqual(query.call_count, 2)

    def test_case_cleanup_runs_and_is_recorded_after_collection_failure(self):
        started = r.dt.datetime.now().astimezone()
        since = (started - r.dt.timedelta(seconds=1)).strftime('%Y-%m-%d %H:%M:%S')
        with tempfile.TemporaryDirectory(dir=HERE.parent) as d:
            case_path = Path(d) / 'case.json'
            with patch.object(r, 'command_result', return_value={
                    'status': 'completed', 'returncode': 1}), \
                 patch.object(r, 'capture_case_logs', side_effect=RuntimeError('diagnostic failed')), \
                 patch.object(r, 'bound_query', return_value={
                     'status': 'completed', 'returncode': 0}) as query:
                outcome = r.execute_lab_case(
                    ['marker-only'], '1234abcd', 'nested_pipe', case_path, started, since)
            data = json.loads(case_path.read_text())
        self.assertEqual(outcome['returncode'], 1)
        self.assertEqual(data['collection_error']['message'], 'diagnostic failed')
        self.assertEqual(len(data['cleanup']), 2)
        self.assertEqual(query.call_count, 2)
        self.assertEqual(data['qualification'], 'NOT_APPLICABLE_LAB_ONLY')

    def test_plain_cases_do_not_inject_production_properties(self):
        for name in r.CASE_NAMES[:7]:
            self.assertEqual(r.case_properties(name, self.profile), ({}, {}))

    def test_restricted_vs_delegated_diff_only_two_parameters(self):
        ap, aw = r.case_properties('nested_wait_pipe_restricted', self.profile)
        bp, bw = r.case_properties('nested_wait_pipe_delegated', self.profile)
        self.assertEqual(aw, bw)
        self.assertEqual(set(bp) - set(ap), {'Delegate', 'DelegateSubgroup'})

    def test_wait_pipe_invocation(self):
        cmd = r.build_worker_command('nested_wait_pipe', 'abcd1234', self.profile)
        self.assertIn('--wait', cmd)
        self.assertIn('--pipe', cmd)
        self.assertIn('--collect', cmd)
        self.assertEqual(cmd[-2:], ['-c', r.MARKER_CODE])

    def test_non_wait_does_not_accidentally_wait(self):
        cmd = r.build_worker_command('nested_pipe', 'abcd1234', self.profile)
        self.assertIn('--pipe', cmd)
        self.assertNotIn('--wait', cmd)

    def test_marker_code_is_harmless_and_executes(self):
        cp = subprocess.run([sys.executable, '-c', r.MARKER_CODE],
                            capture_output=True, text=True, timeout=3)
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertIn('VIXANA_LAB_MARKER:', cp.stdout)
        data = json.loads(cp.stdout.split('VIXANA_LAB_MARKER:')[1])
        self.assertEqual(len(data['stdio']), 3)
        self.assertIn('cgroup', data)

    def test_capture_is_bounded(self):
        cp = r.command_result([sys.executable, '-c', "print('a'*20000)"], limit=500)
        self.assertEqual(cp['returncode'], 0)
        self.assertEqual(len(cp['stdout']), 500)
        self.assertTrue(cp['stdout_truncated'])
        self.assertGreater(cp['stdout_bytes'], 20000)

    def test_nonzero_status_preserved(self):
        cp = r.command_result([sys.executable, '-c', 'import sys; sys.exit(7)'])
        self.assertEqual(cp['status'], 'completed')
        self.assertEqual(cp['returncode'], 7)

    def test_timeout_is_bounded(self):
        cp = r.command_result([sys.executable, '-c', 'import time; time.sleep(5)'], timeout=.3)
        self.assertEqual(cp['status'], 'timeout')

    def test_guard_rejects_non_vm(self):
        with patch.object(r.os, 'geteuid', return_value=0), \
             patch.object(r, 'vm_detected', return_value=False):
            with self.assertRaisesRegex(RuntimeError, 'VM not detected|virtualization'):
                r.assert_disposable_vm()

    def test_guard_rejects_protected_host(self):
        with patch.object(r.os, 'geteuid', return_value=0), \
             patch.object(r, 'vm_detected', return_value=True), \
             patch.object(r, 'assert_fedora_44'), \
             patch.object(r, 'assert_guest_controls'), \
             patch.object(r, 'machine_id', return_value=r.PROTECTED_MACHINE_ID):
            with self.assertRaisesRegex(RuntimeError, 'protected Fedora'):
                r.assert_disposable_vm()

    def test_armed_guest_marker_required(self):
        with tempfile.TemporaryDirectory(dir=HERE.parent) as d, \
             patch.object(r.os, 'geteuid', return_value=0), \
             patch.object(r, 'vm_detected', return_value=True), \
             patch.object(r, 'assert_fedora_44'), \
             patch.object(r, 'assert_guest_controls'), \
             patch.object(r, 'machine_id', return_value='a'*32), \
             patch.object(r, 'MARKER_PATH', Path(d) / 'not-there'):
            with self.assertRaisesRegex(RuntimeError, 'Not armed'):
                r.assert_disposable_vm()

    def test_fedora_guard_rejects_non_fedora(self):
        with patch.object(Path, 'read_text', return_value='ID=debian\nVERSION_ID=13\n'):
            with self.assertRaisesRegex(RuntimeError, 'Fedora 44'):
                r.assert_fedora_44()

    def test_unit_id_is_scoped(self):
        unit = r.unit_id('abcd1234', 'nested_pipe', 'w')
        self.assertTrue(unit.startswith('vixana-repro-abcd1234-'))
        self.assertNotIn('_', unit)


if __name__ == '__main__':
    unittest.main()
