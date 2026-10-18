"""Authenticated inactive broker and protected-custody tests; never launch."""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.automl.v6.canonical import canonical_bytes
from tools.release_engineering.stage2_broker_adapter import (
    AuthenticatedBrokerAdapter, InertDispatchRecorder,
)
from tools.release_engineering.stage2_journal import (
    OfflineJournal, ProtectedBrokerJournal, ZERO,
)
from tools.release_engineering import stage2_protocol as protocol
from .test_r30_broker_plan import policy as base_policy


NOW_MS = 1_000_000


def active_fixture_policy(public_key_hex: str):
    uid, gid = os.geteuid(), os.getegid()
    if uid == 0:
        raise unittest.SkipTest('kernel peer test requires the configured non-root supervisor identity')
    return replace(base_policy(), supervisor_uid=uid, supervisor_gid=gid,
                   worker_uid=uid + 1000, worker_gid=max(1, gid + 1000),
                   owner_uid=uid + 2000, supervisor_public_key_hex=public_key_hex)


def signed_request(private_key: Ed25519PrivateKey, policy, **changes):
    unsigned = {
        'schema_version': protocol.SCHEMA,
        'operation': 'PARK_FROZEN_FOLD',
        'run_id': 'a' * 32,
        'fold_idx': 0,
        'nonce': '1' * 32,
        'expires_at_ms': NOW_MS + 1000,
        'token_id': 'tok_' + '2' * 32,
        'plan_digest': policy.fold_plan_digests[0],
        'source_manifest_sha256': policy.source_manifest_sha256,
        'dependency_lock_sha256': policy.dependency_lock_sha256,
        'activation_digest': policy.activation_digest,
        'grant_digest': '3' * 64,
        'worker_request_sha256': '4' * 64,
    }
    unsigned.update(changes)
    return {**unsigned, 'signature': private_key.sign(canonical_bytes(unsigned)).hex()}


def park_event(fold=0, *, nonce='1', token='2'):
    return {
        'event': 'PARK_RESERVED', 'run_id': 'a' * 32, 'fold_idx': fold,
        'nonce': nonce * 32, 'token_id': 'tok_' + token * 32,
        'worker_request_sha256': '4' * 64,
        'park_envelope_sha256': '5' * 64, 'ordinal': fold + 1,
    }


class AdapterFixture(unittest.TestCase):
    def setUp(self):
        self.private_key = Ed25519PrivateKey.generate()
        public = self.private_key.public_key().public_bytes_raw().hex()
        self.policy = active_fixture_policy(public)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        os.chmod(self.root, 0o700)
        self.journal = ProtectedBrokerJournal.for_disposable_test(self.policy, self.root)
        self.addCleanup(self.journal.close)
        self.dispatcher = InertDispatchRecorder()
        self.adapter = AuthenticatedBrokerAdapter(
            policy=self.policy,
            verifier=protocol.Ed25519PeerVerifier(public),
            journal=self.journal,
            dispatcher=self.dispatcher,
            clock_ms=lambda: NOW_MS,
        )

    def exchange(self, raw: bytes):
        server, client = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        result = {}
        def target():
            try:
                result['receipt'] = self.adapter.handle_connection(server)
            except BaseException as exc:
                result['error'] = exc
            finally:
                server.close()
        thread = threading.Thread(target=target)
        thread.start()
        client.sendall(raw)
        client.shutdown(socket.SHUT_WR)
        response = bytearray()
        while True:
            block = client.recv(4096)
            if not block:
                break
            response.extend(block)
        client.close()
        thread.join(5)
        self.assertFalse(thread.is_alive())
        result['response'] = bytes(response)
        return result


class AuthenticationAndAdapterTests(AdapterFixture):
    def test_real_pathname_unix_listener_serves_exactly_one_request(self):
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        socket_path = self.root / 'inactive-broker.sock'
        listener.bind(str(socket_path))
        listener.listen(1)
        result = {}
        def target():
            try:
                result['receipt'] = self.adapter.serve_one(listener)
            except BaseException as exc:
                result['error'] = exc
            finally:
                listener.close()
        thread = threading.Thread(target=target)
        thread.start()
        request = signed_request(self.private_key, self.policy)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.connect(str(socket_path))
            client.sendall(protocol.encode_ipc_message(request))
            response = bytearray()
            while b'\n' not in response:
                response.extend(client.recv(4096))
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertNotIn('error', result)
        self.assertEqual(protocol.parse_canonical_ipc_message(bytes(response)),
                         result['receipt'])
        self.assertEqual(len(self.dispatcher.intents), 1)
        self.assertEqual(self.dispatcher.intents[0]['dispatch_kind'], 'INERT_RECORD_ONLY')
        self.assertFalse(self.dispatcher.intents[0]['worker_launch_authorized'])

    def test_kernel_peer_to_terminal_recovery_and_replay_refusal(self):
        request = signed_request(self.private_key, self.policy)
        result = self.exchange(protocol.encode_ipc_message(request))
        self.assertNotIn('error', result)
        receipt = result['receipt']
        self.assertEqual(receipt['status'], 'AUTHENTICATED_INERT_DISPATCH_RECORDED')
        self.assertTrue(receipt['authenticated'])
        self.assertEqual(receipt['peer']['peer_pid'], os.getpid())
        self.assertEqual(receipt['peer']['peer_uid'], os.geteuid())
        self.assertEqual(receipt['peer']['peer_gid'], os.getegid())
        self.assertEqual(receipt['terminal']['event'], 'LAUNCH_OBSERVED')
        self.assertEqual(len(self.dispatcher.intents), 1)
        self.assertFalse(receipt['worker_launched'])
        self.assertFalse(receipt['execution_authorized'])
        self.assertFalse(receipt['science_accepted'])
        state = self.journal.recover()
        self.assertEqual(state['count'], 2)
        self.assertEqual([row['event'] for row in state['events']],
                         ['PARK_RESERVED', 'LAUNCH_OBSERVED'])
        replay = self.exchange(protocol.encode_ipc_message(request))
        self.assertIsInstance(replay.get('error'), PermissionError)
        self.assertEqual(len(self.dispatcher.intents), 1)
        self.assertEqual(self.journal.recover()['count'], 2)

    def test_dispatch_failure_is_durable_terminal_and_spent(self):
        self.dispatcher.fail_code = 'INERT_FAILURE'
        request = signed_request(self.private_key, self.policy)
        result = self.exchange(protocol.encode_ipc_message(request))
        self.assertNotIn('error', result)
        self.assertEqual(result['receipt']['status'], 'AUTHENTICATED_INERT_DISPATCH_FAILED')
        events = self.journal.recover()['events']
        self.assertEqual(events[-1]['event'], 'LAUNCH_FAILED')
        self.assertEqual(events[-1]['failure_code'], 'INERT_FAILURE')
        with self.assertRaises(PermissionError):
            self.journal.append({**events[-1], 'previous_sha256': None})
        replay = self.exchange(protocol.encode_ipc_message(request))
        self.assertIsInstance(replay.get('error'), PermissionError)
        self.assertEqual(len(self.dispatcher.intents), 1)

    def test_cancellation_after_inert_dispatch_preserves_spent_reservation(self):
        request = signed_request(self.private_key, self.policy)
        result = self.exchange(protocol.encode_ipc_message(request))
        self.assertNotIn('error', result)
        cancellation = {
            'event': 'CANCEL_REQUESTED', 'run_id': request['run_id'],
            'fold_idx': request['fold_idx'], 'nonce': '8' * 32,
            'token_id': request['token_id'],
            'park_request_sha256': request['worker_request_sha256'],
            'invocation_id': '0' * 32,
            'control_group': '/vixana-stage2.slice/vixana-stage2-' +
                             request['run_id'] + '-f0.service',
        }
        self.journal.append(cancellation)
        with self.assertRaises(PermissionError):
            self.journal.append(cancellation)
        self.assertEqual(self.journal.recover()['events'][-1]['event'], 'CANCEL_REQUESTED')

    def test_signature_key_tamper_identity_and_time_refusals_do_not_mutate(self):
        good = signed_request(self.private_key, self.policy)
        alien = Ed25519PrivateKey.generate()
        cases = []
        cases.append({**good, 'signature': alien.sign(canonical_bytes(
            {k: v for k, v in good.items() if k != 'signature'})).hex()})
        cases.append({**good, 'worker_request_sha256': '9' * 64})
        cases.append({**good, 'signature': 'a' * 126})
        cases.append(signed_request(self.private_key, self.policy,
                                    expires_at_ms=NOW_MS))
        cases.append(signed_request(self.private_key, self.policy,
                                    expires_at_ms=NOW_MS + 60001))
        cases.append(signed_request(self.private_key, self.policy,
                                    plan_digest='9' * 64))
        for index, request in enumerate(cases):
            with self.subTest(index=index):
                result = self.exchange(protocol.encode_ipc_message(request))
                self.assertIsInstance(result.get('error'), PermissionError)
                self.assertFalse(json.loads(result['response'])['authenticated'])
                self.assertEqual(self.journal.recover()['count'], 0)
                self.assertEqual(self.dispatcher.intents, [])

    def test_kernel_credentials_cannot_be_spoofed_by_request_fields(self):
        request = signed_request(self.private_key, self.policy)
        unsigned = {k: v for k, v in request.items() if k != 'signature'}
        for field in ('pid', 'uid', 'gid'):
            changed = {**unsigned, field: 1}
            changed['signature'] = self.private_key.sign(canonical_bytes(changed)).hex()
            with self.subTest(field=field):
                result = self.exchange(protocol.encode_ipc_message(changed))
                self.assertIsInstance(result.get('error'), PermissionError)
        self.assertEqual(self.journal.recover()['count'], 0)

    def test_direct_verifier_rejects_wrong_kernel_uid_gid_and_policy_key(self):
        request = signed_request(self.private_key, self.policy)
        verifier = protocol.Ed25519PeerVerifier(self.policy.supervisor_public_key_hex)
        credentials = protocol.PeerCredentials(os.getpid(), os.geteuid(), os.getegid())
        self.assertTrue(verifier.verify(request, peer_credentials=credentials,
                                        policy=self.policy, now_ms=NOW_MS)['authenticated'])
        for changed in (
            replace(credentials, uid=credentials.uid + 1),
            replace(credentials, gid=credentials.gid + 1),
        ):
            with self.assertRaises(PermissionError):
                verifier.verify(request, peer_credentials=changed,
                                policy=self.policy, now_ms=NOW_MS)
        wrong_policy = replace(self.policy, supervisor_public_key_hex='f' * 64)
        with self.assertRaises(PermissionError):
            verifier.verify(request, peer_credentials=credentials,
                            policy=wrong_policy, now_ms=NOW_MS)

    def test_malformed_oversized_multiframe_and_noncanonical_refused(self):
        request = signed_request(self.private_key, self.policy)
        canonical = protocol.encode_ipc_message(request)
        noncanonical = json.dumps(request, separators=(', ', ': ')).encode() + b'\n'
        cases = (b'{}', canonical + canonical, b'x' * (protocol.MAX_IPC_BYTES + 1),
                 noncanonical, b'{"x":1,"x":2}\n')
        for index, raw in enumerate(cases):
            with self.subTest(index=index):
                result = self.exchange(raw)
                self.assertIsInstance(result.get('error'), PermissionError)
                self.assertEqual(self.journal.recover()['count'], 0)
                self.assertEqual(self.dispatcher.intents, [])

    def test_failed_journal_commit_prevents_dispatch(self):
        request = signed_request(self.private_key, self.policy)
        self.journal._fault_injector = lambda phase: (_ for _ in ()).throw(
            OSError('injected')) if phase == 'before_journal_write' else None
        result = self.exchange(protocol.encode_ipc_message(request))
        self.assertIsInstance(result.get('error'), OSError)
        self.assertEqual(self.dispatcher.intents, [])
        self.journal._fault_injector = None
        self.assertEqual(self.journal.recover()['count'], 0)

    def test_crash_after_reservation_commit_never_relaunches(self):
        request = signed_request(self.private_key, self.policy)
        fired = False
        def fault(phase):
            nonlocal fired
            if phase == 'after_directory_fsync' and not fired:
                fired = True
                raise RuntimeError('synthetic process interruption after commit')
        self.journal._fault_injector = fault
        result = self.exchange(protocol.encode_ipc_message(request))
        self.assertIsInstance(result.get('error'), RuntimeError)
        self.assertEqual(self.dispatcher.intents, [])
        self.journal._fault_injector = None
        self.assertEqual(self.journal.recover()['count'], 1)
        replay = self.exchange(protocol.encode_ipc_message(request))
        self.assertIsInstance(replay.get('error'), PermissionError)
        self.assertEqual(self.dispatcher.intents, [])
        self.assertEqual(self.journal.recover()['count'], 1)

    def test_simultaneous_replay_dispatches_exactly_once(self):
        request = signed_request(self.private_key, self.policy)
        raw = protocol.encode_ipc_message(request)
        barrier = threading.Barrier(3)
        results = []
        def exchange():
            barrier.wait()
            results.append(self.exchange(raw))
        threads = [threading.Thread(target=exchange) for _ in range(2)]
        for thread in threads:
            thread.start()
        barrier.wait()
        for thread in threads:
            thread.join(5)
            self.assertFalse(thread.is_alive())
        self.assertEqual(sum('receipt' in result for result in results), 1)
        self.assertEqual(sum(isinstance(result.get('error'), PermissionError)
                             for result in results), 1)
        self.assertEqual(len(self.dispatcher.intents), 1)
        self.assertEqual(self.journal.recover()['count'], 2)


class ProtectedJournalTests(unittest.TestCase):
    def setUp(self):
        private = Ed25519PrivateKey.generate()
        self.policy = active_fixture_policy(private.public_key().public_bytes_raw().hex())

    def root(self, parent):
        root = Path(parent) / 'custody'
        root.mkdir(mode=0o700)
        os.chmod(root, 0o700)
        return root

    def test_metadata_single_writer_and_hardlink_refusal(self):
        with tempfile.TemporaryDirectory() as temp:
            root = self.root(temp)
            journal = ProtectedBrokerJournal.for_disposable_test(self.policy, root)
            for name in (journal.JOURNAL, journal.ANCHOR, journal.LOCK):
                info = (root / name).stat()
                self.assertEqual(info.st_mode & 0o777, 0o600)
                self.assertEqual(info.st_uid, os.geteuid())
                self.assertEqual(info.st_nlink, 1)
            with self.assertRaisesRegex(PermissionError, 'writer'):
                ProtectedBrokerJournal.for_disposable_test(self.policy, root)
            journal.close()
            os.link(root / journal.JOURNAL, root / 'journal-hardlink')
            with self.assertRaisesRegex(PermissionError, 'link count'):
                ProtectedBrokerJournal.for_disposable_test(self.policy, root)

    def test_symlink_relative_mode_and_unexpected_type_refusal(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            real = self.root(temp)
            link = base / 'linked'
            link.symlink_to(real, target_is_directory=True)
            with self.assertRaises(PermissionError):
                ProtectedBrokerJournal.for_disposable_test(self.policy, link)
            actual_parent = base / 'actual-parent'
            actual_parent.mkdir(mode=0o700)
            nested = actual_parent / 'nested'
            nested.mkdir(mode=0o700)
            parent_link = base / 'parent-link'
            parent_link.symlink_to(actual_parent, target_is_directory=True)
            with self.assertRaises(OSError):
                ProtectedBrokerJournal.for_disposable_test(
                    self.policy, parent_link / 'nested')
            with self.assertRaises(PermissionError):
                ProtectedBrokerJournal.for_disposable_test(self.policy, Path('relative'))
            os.chmod(real, 0o755)
            with self.assertRaisesRegex(PermissionError, 'mode'):
                ProtectedBrokerJournal.for_disposable_test(self.policy, real)
        with tempfile.TemporaryDirectory() as temp:
            root = self.root(temp)
            (root / ProtectedBrokerJournal.JOURNAL).mkdir(mode=0o600)
            (root / ProtectedBrokerJournal.ANCHOR).write_bytes(b'{}\n')
            os.chmod(root / ProtectedBrokerJournal.ANCHOR, 0o600)
            with self.assertRaises(PermissionError):
                ProtectedBrokerJournal.for_disposable_test(self.policy, root)

    def test_anchor_missing_corruption_chain_torn_and_multi_record_divergence(self):
        mutations = ('missing-anchor', 'corrupt-anchor', 'duplicate-anchor',
                     'noncanonical-anchor', 'torn', 'rechain', 'two-ahead')
        for mutation in mutations:
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as temp:
                root = self.root(temp)
                journal = ProtectedBrokerJournal.for_disposable_test(self.policy, root)
                journal.append(park_event())
                raw, tail, count = journal.snapshot()
                journal.close()
                if mutation == 'missing-anchor':
                    (root / ProtectedBrokerJournal.ANCHOR).unlink()
                elif mutation == 'corrupt-anchor':
                    (root / ProtectedBrokerJournal.ANCHOR).write_bytes(b'{}\n')
                elif mutation == 'duplicate-anchor':
                    anchor_path = root / ProtectedBrokerJournal.ANCHOR
                    anchor_path.write_bytes(anchor_path.read_bytes().replace(
                        b'{"count":1,', b'{"count":1,"count":1,'))
                elif mutation == 'noncanonical-anchor':
                    anchor_path = root / ProtectedBrokerJournal.ANCHOR
                    anchor_path.write_bytes(anchor_path.read_bytes().replace(b'":', b'": ', 1))
                elif mutation == 'torn':
                    (root / ProtectedBrokerJournal.JOURNAL).write_bytes(raw[:-1])
                elif mutation == 'rechain':
                    (root / ProtectedBrokerJournal.JOURNAL).write_bytes(
                        raw.replace(b'"nonce":"1', b'"nonce":"9'))
                else:
                    candidate = OfflineJournal.restore(raw, expected_tail=tail, expected_count=count)
                    candidate.append(park_event(1, nonce='6', token='7'))
                    candidate.append(park_event(2, nonce='8', token='9'))
                    (root / ProtectedBrokerJournal.JOURNAL).write_bytes(candidate.snapshot()[0])
                with self.assertRaises(PermissionError):
                    ProtectedBrokerJournal.for_disposable_test(self.policy, root)

    def test_fault_boundaries_have_deterministic_recovery(self):
        phases = {
            'before_journal_write': 0,
            'after_journal_write': 1,
            'after_journal_fsync': 1,
            'before_anchor_create': 1,
            'after_anchor_write': 1,
            'after_anchor_fsync': 1,
            'after_anchor_replace': 1,
            'after_directory_fsync': 1,
        }
        for phase, expected_count in phases.items():
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as temp:
                root = self.root(temp)
                def fault(current):
                    if current == phase:
                        raise RuntimeError('injected ' + phase)
                journal = ProtectedBrokerJournal.for_disposable_test(
                    self.policy, root, fault_injector=fault)
                with self.assertRaisesRegex(RuntimeError, 'injected'):
                    journal.append(park_event())
                journal.close()
                restored = ProtectedBrokerJournal.for_disposable_test(self.policy, root)
                self.assertEqual(restored.recover()['count'], expected_count)
                restored.close()

    def test_fresh_process_recovery_and_replay_preservation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = self.root(temp)
            journal = ProtectedBrokerJournal.for_disposable_test(self.policy, root)
            journal.append(park_event())
            journal.close()
            code = r'''
import os, sys
from dataclasses import replace
from pathlib import Path
from tests.v6.test_r30_broker_plan import policy as base_policy
from tools.release_engineering.stage2_journal import ProtectedBrokerJournal
pol=replace(base_policy(),supervisor_uid=os.geteuid(),supervisor_gid=os.getegid(),
 worker_uid=os.geteuid()+1000,worker_gid=max(1,os.getegid()+1000),owner_uid=os.geteuid()+2000,
 supervisor_public_key_hex=sys.argv[2])
j=ProtectedBrokerJournal.for_disposable_test(pol,Path(sys.argv[1]))
state=j.recover();j.close()
raise SystemExit(0 if state['count']==1 and state['reserved_attempts']==1 else 3)
'''
            result = subprocess.run(
                [sys.executable] + (['-O'] if sys.flags.optimize else []) +
                ['-c', code, str(root), self.policy.supervisor_public_key_hex],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_launch_transition_identity_and_terminal_immutability(self):
        with tempfile.TemporaryDirectory() as temp:
            root = self.root(temp)
            journal = ProtectedBrokerJournal.for_disposable_test(self.policy, root)
            journal.append(park_event())
            failed = {
                'event': 'LAUNCH_FAILED', 'run_id': 'a' * 32, 'fold_idx': 0,
                'token_id': 'tok_' + '2' * 32, 'park_request_sha256': '4' * 64,
                'dispatch_sha256': '6' * 64, 'dispatch_id': '0' * 32,
                'authenticated_peer_sha256': '7' * 64, 'failure_code': 'INERT_FAILURE',
            }
            journal.append(failed)
            for event in (failed, {**park_event(), 'nonce': '8' * 32}):
                with self.assertRaises(PermissionError):
                    journal.append(event)
            self.assertEqual(journal.recover()['count'], 2)
            journal.close()


class ImportBoundaryTests(unittest.TestCase):
    def test_adapter_has_no_protected_runtime_import(self):
        code = r'''
import importlib.abc,sys
allowed={'backend.automl.v6', *['backend.automl.v6.'+name for name in
 ('authorization','canonical','contracts','lineage','metric_registry','policies')]}
class Guard(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname.startswith('backend.automl.v6') and fullname not in allowed:
   raise RuntimeError('protected import '+fullname)
sys.meta_path.insert(0,Guard())
from tools.release_engineering.stage2_broker_adapter import AuthenticatedBrokerAdapter
if {n for n in sys.modules if n.startswith('backend.automl.v6')}-allowed:
 raise RuntimeError('unexpected protected import')
'''
        result = subprocess.run([sys.executable] + (['-O'] if sys.flags.optimize else []) +
                                ['-c', code], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
