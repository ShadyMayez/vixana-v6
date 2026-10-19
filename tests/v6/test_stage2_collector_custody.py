"""Inert collector custody tests; no host collection, service, worker or fit."""
from dataclasses import replace
import subprocess
import sys
import unittest

from tools.release_engineering.stage2_collector_custody import (
    InertCollectorCustody, PROCESS_SCHEMA, RESOURCE_SCHEMA,
)
from tools.release_engineering.stage2_protocol import encode_ipc_message
from tools.release_engineering.stage2_terminal import (
    CancellationExpectation, TerminalWindow,
)

from .test_r30_stage2_evidence import synthetic_bundle
from .test_stage2_broker_adapter import AdapterFixture, park_event, signed_request


class CollectorCustodyTests(AdapterFixture):
    def expectation(self):
        return replace(
            synthetic_bundle()['expected'],
            source_sha256=self.policy.source_manifest_sha256,
            dependency_sha256=self.policy.dependency_lock_sha256,
            request_sha256='4' * 64,
            authorization_sha256='5' * 64,
        )

    def collector(self):
        return InertCollectorCustody(
            policy=self.policy, journal=self.journal,
            expectations=(self.expectation(),))

    @staticmethod
    def terminal(expected, window, **changes):
        value = {
            **expected.binding(), 'schema_version': 'vixana.offline.terminal/1',
            'kind': 'terminal', 'result': 'oom-kill', 'exit_code': 137,
            'worker_oom': 1, 'aggregate_oom': 0, 'descendants': 0,
            'armed_ns': window.armed_ns, 'deadline_ns': window.effective_deadline_ns,
            'observed_ns': window.armed_ns + 1,
        }
        value.update(changes)
        return value

    @staticmethod
    def resource(expected, terminal, **changes):
        control_group = ('/vixana-stage2.slice/vixana-stage2-' +
                         expected.run_id + '-f0.service')
        value = {
            'schema': RESOURCE_SCHEMA, 'run_id': expected.run_id,
            'fold_idx': expected.fold_idx, 'invocation_id': expected.launch_id,
            'pid': 123, 'pid_start_ticks': 456,
            'parent_pid': 100, 'parent_pid_start_ticks': 200,
            'control_group': control_group,
            'process_tree': [{
                'schema': PROCESS_SCHEMA, 'pid': 123, 'pid_start_ticks': 456,
                'parent_pid': 100, 'parent_pid_start_ticks': 200,
                'control_group': control_group,
            }],
            'cpu_usage_usec': 10, 'memory_current_bytes': 1024,
            'memory_peak_bytes': 2048,
            'worker_oom': terminal['worker_oom'],
            'aggregate_oom': terminal['aggregate_oom'],
            'descendants': terminal['descendants'],
            'observed_ns': terminal['observed_ns'],
            'source': 'INERT_CALLER_SUPPLIED',
        }
        value.update(changes)
        return value

    def start_observed(self):
        request = signed_request(self.private_key, self.policy)
        result = self.exchange(encode_ipc_message(request))
        self.assertNotIn('error', result)
        expected = self.expectation()
        collector = self.collector()
        window = TerminalWindow(10, 10, 210_000_000_010)
        collector.arm(fold_idx=0, armed_ns=window.armed_ns,
                      run_deadline_ns=window.run_deadline_ns)
        collector.observe_process(
            fold_idx=0, invocation_id=expected.launch_id, pid=123,
            pid_start_ticks=456,
            control_group='/vixana-stage2.slice/vixana-stage2-' +
                          expected.run_id + '-f0.service')
        return request, expected, collector, window

    def test_protected_collector_requires_committed_launch_observation(self):
        expected = self.expectation()
        collector = self.collector()
        self.journal.append(park_event())
        with self.assertRaises(PermissionError):
            collector.arm(fold_idx=0, armed_ns=10,
                          run_deadline_ns=210_000_000_010)
        self.assertEqual(self.journal.recover()['count'], 1)
        self.journal.append({
            'event': 'LAUNCH_OBSERVED', 'run_id': expected.run_id, 'fold_idx': 0,
            'token_id': 'tok_' + '2' * 32, 'park_request_sha256': '4' * 64,
            'dispatch_sha256': '6' * 64, 'dispatch_id': '8' * 32,
            'authenticated_peer_sha256': '7' * 64,
        })
        collector.arm(fold_idx=0, armed_ns=10,
                      run_deadline_ns=210_000_000_010)
        self.assertEqual(self.journal.recover()['events'][-1]['event'],
                         'COLLECTOR_ARMED')

    def test_failure_terminal_and_resource_identities_are_durable_and_immutable(self):
        _request, expected, collector, window = self.start_observed()
        terminal = self.terminal(expected, window)
        result = collector.record_terminal(
            fold_idx=0, window=window, terminal=terminal,
            resource_observation=self.resource(expected, terminal))
        self.assertEqual(result['outcome'], 'WORKER_OOM_NO_RETRY')
        self.assertFalse(result['authenticated'])
        state = self.journal.recover()
        self.assertEqual(state['events'][-1]['event'], 'TERMINAL_RECORDED')
        with self.assertRaises(PermissionError):
            collector.record_terminal(
                fold_idx=0, window=window, terminal=terminal,
                resource_observation=self.resource(expected, terminal))

    def test_cancellation_request_is_not_terminal_but_cancelled_outcome_closes_slot(self):
        request, expected, collector, window = self.start_observed()
        cancellation_expected = CancellationExpectation('d' * 32, '6' * 64, 10)
        cancellation = {
            **expected.binding(), 'nonce': cancellation_expected.nonce,
            'cancel_request_sha256': cancellation_expected.cancel_request_sha256,
            'requested_ns': cancellation_expected.requested_ns,
            'schema_version': 'vixana.offline.cancellation/1',
            'kind': 'cancellation', 'status': 'REQUEST_RECORDED',
        }
        self.journal.append({
            'event': 'CANCEL_REQUESTED', 'run_id': expected.run_id, 'fold_idx': 0,
            'nonce': cancellation_expected.nonce, 'token_id': request['token_id'],
            'park_request_sha256': request['worker_request_sha256'],
            'invocation_id': expected.launch_id,
            'control_group': '/vixana-stage2.slice/vixana-stage2-' +
                             expected.run_id + '-f0.service',
        })
        self.assertEqual(self.journal.recover()['events'][-1]['event'],
                         'CANCEL_REQUESTED')
        terminal = self.terminal(
            expected, window, result='cancelled', exit_code=0, worker_oom=0)
        result = collector.record_terminal(
            fold_idx=0, window=window, terminal=terminal,
            resource_observation=self.resource(expected, terminal),
            cancellation=cancellation,
            expected_cancellation=cancellation_expected)
        self.assertEqual(result['outcome'], 'CANCELLED_REPORTED_NO_RETRY')
        self.assertEqual(self.journal.recover()['events'][-1]['event'],
                         'TERMINAL_RECORDED')

    def test_success_and_resource_substitution_are_refused_without_mutation(self):
        _request, expected, collector, window = self.start_observed()
        terminal = self.terminal(
            expected, window, result='success', exit_code=0, worker_oom=0)
        before = self.journal.snapshot()
        with self.assertRaises(PermissionError):
            collector.record_terminal(
                fold_idx=0, window=window, terminal=terminal,
                resource_observation=self.resource(expected, terminal))
        self.assertEqual(self.journal.snapshot(), before)
        terminal = self.terminal(expected, window)
        for changes in ({'pid': True}, {'pid': 999}, {'pid_start_ticks': 999},
                        {'parent_pid': True}, {'memory_peak_bytes': 1},
                        {'process_tree': []}):
            with self.subTest(changes=changes), self.assertRaises(PermissionError):
                collector.record_terminal(
                    fold_idx=0, window=window, terminal=terminal,
                    resource_observation=self.resource(expected, terminal, **changes))
            self.assertEqual(self.journal.snapshot(), before)

    def test_descendant_escape_cgroup_substitution_and_pid_reuse_are_refused(self):
        _request, expected, collector, window = self.start_observed()
        terminal = self.terminal(expected, window, descendants=1)
        resource = self.resource(expected, terminal)
        root = resource['process_tree'][0]
        resource['process_tree'].append({
            'schema': PROCESS_SCHEMA, 'pid': 124, 'pid_start_ticks': 457,
            'parent_pid': 123, 'parent_pid_start_ticks': 456,
            'control_group': resource['control_group'],
        })
        before = self.journal.snapshot()
        collector.record_terminal(fold_idx=0, window=window, terminal=terminal,
                                  resource_observation=resource)
        self.assertNotEqual(self.journal.snapshot(), before)

        variants = []
        for kind in ('escape', 'cgroup', 'reuse', 'root_parent_cycle'):
            candidate = self.resource(expected, terminal)
            descendant = {
                'schema': PROCESS_SCHEMA, 'pid': 124, 'pid_start_ticks': 457,
                'parent_pid': 123, 'parent_pid_start_ticks': 456,
                'control_group': candidate['control_group'],
            }
            if kind == 'escape':
                descendant.update(parent_pid=999, parent_pid_start_ticks=999)
            elif kind == 'cgroup':
                descendant['control_group'] = '/escaped.slice'
            elif kind == 'reuse':
                descendant.update(pid=123, pid_start_ticks=456)
            else:
                candidate.update(parent_pid=124, parent_pid_start_ticks=457)
                candidate['process_tree'][0].update(
                    parent_pid=124, parent_pid_start_ticks=457)
            candidate['process_tree'].append(descendant)
            variants.append((kind, candidate))
        # Use a fresh collector per refusal because the valid case above is terminal.
        for kind, candidate in variants:
            with self.subTest(kind=kind), self.assertRaises(PermissionError):
                InertCollectorCustody._resource_identity(
                    candidate, expected=expected, terminal=terminal,
                    unit={'pid': 123, 'pid_start_ticks': 456})

    def test_collector_boundary_imports_no_operational_runtime(self):
        code = r'''
import importlib.abc, sys
allowed={'backend.automl.v6', *['backend.automl.v6.'+name for name in
 ('authorization','canonical','contracts','lineage','metric_registry','policies',
  'prediction_contracts')]}
class Guard(importlib.abc.MetaPathFinder):
 def find_spec(self, fullname, path=None, target=None):
  if fullname.startswith('backend.automl.v6') and fullname not in allowed:
   raise RuntimeError('protected runtime import '+fullname)
sys.meta_path.insert(0, Guard())
from tools.release_engineering.stage2_collector_custody import InertCollectorCustody
if {name for name in sys.modules if name.startswith('backend.automl.v6')}-allowed:
 raise RuntimeError('unexpected protected import')
'''
        result = subprocess.run(
            [sys.executable] + (['-O'] if sys.flags.optimize else []) + ['-c', code],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
