"""Adversarial tests for the keyless local native authorization candidate."""
from dataclasses import replace
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import unittest

from tools.release_engineering import stage2_protocol as protocol
from tools.release_engineering.stage2_broker_adapter import (
    AuthenticatedBrokerAdapter, InertDispatchRecorder,
)
from tools.release_engineering.stage2_broker_service import LocalBrokerService
from tools.release_engineering.stage2_journal import ProtectedBrokerJournal
from tools.release_engineering.stage2_local_authorization import (
    LOCAL_AUTHORIZATION_MODE, LOCAL_SOCKET_PATH, MAX_AUTH_TTL_MS,
    LocalAuthorizationLedger, LocalAuthorizationRecord,
    LocalAuthorizationVerifier, local_policy_identity,
    LocalBrokerConfig, _load_local_authorization_at,
)
from .test_r30_broker_plan import policy as base_policy


NOW_MS = 1_000_000


@unittest.skipIf(os.geteuid() == 0,
                 "local operator contract requires a non-root interactive identity")
class LocalAuthorizationTests(unittest.TestCase):
    def setUp(self):
        uid, gid = os.geteuid(), os.getegid()
        self.policy = replace(
            base_policy(), supervisor_uid=uid, supervisor_gid=gid,
            worker_uid=uid + 1000, worker_gid=max(1, gid + 1000),
            owner_uid=uid + 2000, supervisor_public_key_hex=None,
            authorization_mode=LOCAL_AUTHORIZATION_MODE,
        )
        self.authorization = LocalAuthorizationRecord(
            authorization_id="a" * 32,
            operator_uid=uid,
            operator_gid=gid,
            broker_policy_sha256=local_policy_identity(self.policy),
            source_manifest_sha256=self.policy.source_manifest_sha256,
            dependency_lock_sha256=self.policy.dependency_lock_sha256,
            activation_digest=self.policy.activation_digest,
            fold_plan_digests=self.policy.fold_plan_digests,
            issued_at_ms=NOW_MS,
            expires_at_ms=NOW_MS + 1000,
        )
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        os.chmod(self.root, 0o700)
        self.ledger = LocalAuthorizationLedger.for_disposable_test(
            self.root / "authorization", self.authorization)
        self.addCleanup(self.ledger.close)
        self.verifier = LocalAuthorizationVerifier(self.authorization, self.ledger)
        (self.root / "journal").mkdir(mode=0o700)
        self.journal = ProtectedBrokerJournal.for_disposable_test(
            self.policy, self.root / "journal")
        self.addCleanup(self.journal.close)
        self.dispatcher = InertDispatchRecorder()
        self.adapter = AuthenticatedBrokerAdapter(
            policy=self.policy, verifier=self.verifier, journal=self.journal,
            dispatcher=self.dispatcher, clock_ms=lambda: NOW_MS)

    def request(self, **changes):
        value = {
            "schema_version": protocol.SCHEMA,
            "operation": "PARK_FROZEN_FOLD",
            "run_id": "a" * 32,
            "fold_idx": 0,
            "nonce": "1" * 32,
            "expires_at_ms": NOW_MS + 500,
            "token_id": "tok_" + "2" * 32,
            "plan_digest": self.policy.fold_plan_digests[0],
            "source_manifest_sha256": self.policy.source_manifest_sha256,
            "dependency_lock_sha256": self.policy.dependency_lock_sha256,
            "activation_digest": self.policy.activation_digest,
            "grant_digest": "3" * 64,
            "worker_request_sha256": "4" * 64,
            "authorization_id": self.authorization.authorization_id,
            "authorization_digest": self.authorization.authorization_digest,
        }
        value.update(changes)
        return value

    def exchange(self, raw: bytes):
        server, client = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        result = {}

        def target():
            try:
                result["receipt"] = self.adapter.handle_connection(server)
            except BaseException as exc:  # capture the broker refusal for assertions
                result["error"] = exc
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
        result["response"] = bytes(response)
        return result

    def test_local_authority_accepts_exact_operator_and_records_inert_dispatch(self):
        request = self.request()
        result = self.exchange(protocol.encode_ipc_message(request))
        self.assertNotIn("error", result)
        receipt = result["receipt"]
        self.assertEqual(receipt["status"], "AUTHENTICATED_INERT_DISPATCH_RECORDED")
        self.assertTrue(receipt["authenticated"])
        self.assertFalse(receipt["execution_authorized"])
        self.assertFalse(receipt["worker_launched"])
        self.assertEqual(self.ledger.state()["status"], "CONSUMED")
        self.assertEqual(len(self.dispatcher.intents), 1)

    def test_replay_is_refused_before_second_dispatch(self):
        request = self.request()
        first = self.exchange(protocol.encode_ipc_message(request))
        self.assertNotIn("error", first)
        replay = self.exchange(protocol.encode_ipc_message(request))
        self.assertIsInstance(replay.get("error"), PermissionError)
        self.assertEqual(len(self.dispatcher.intents), 1)

    def test_wrong_peer_and_wrong_source_digest_are_refused(self):
        with self.assertRaises(PermissionError):
            self.verifier.verify(
                self.request(),
                peer_credentials=protocol.PeerCredentials(os.getpid(), os.geteuid() + 1, os.getegid()),
                policy=self.policy, now_ms=NOW_MS)
        with self.assertRaises(PermissionError):
            self.verifier.verify(
                self.request(source_manifest_sha256="f" * 64),
                peer_credentials=protocol.PeerCredentials(os.getpid(), os.geteuid(), os.getegid()),
                policy=self.policy, now_ms=NOW_MS)
        self.assertEqual(self.ledger.state()["status"], "AVAILABLE")

    def test_authorization_identity_and_operation_are_bound(self):
        peer = protocol.PeerCredentials(os.getpid(), os.geteuid(), os.getegid())
        with self.assertRaises(PermissionError):
            self.verifier.verify(
                self.request(authorization_digest="0" * 64), peer_credentials=peer,
                policy=self.policy, now_ms=NOW_MS)
        with self.assertRaises(PermissionError):
            self.verifier.verify(
                self.request(operation="RECOVER_FROZEN_RUN"), peer_credentials=peer,
                policy=self.policy, now_ms=NOW_MS)
        self.assertEqual(self.ledger.state()["status"], "AVAILABLE")

    def test_interrupted_consumption_fails_closed_and_cannot_retry(self):
        request_sha256 = "5" * 64
        with self.assertRaisesRegex(RuntimeError, "synthetic interruption"):
            self.ledger.consume(request_sha256=request_sha256,
                                peer_uid=os.geteuid(), now_ms=NOW_MS,
                                _fault_after_pending=True)
        self.assertEqual(self.ledger.state()["status"], "PENDING")
        restored = LocalAuthorizationLedger.for_disposable_test(
            self.root / "authorization", self.authorization)
        with self.assertRaisesRegex(PermissionError, "pending"):
            restored.consume(request_sha256=request_sha256,
                             peer_uid=os.geteuid(), now_ms=NOW_MS)

    def test_local_policy_has_no_public_key_dependency(self):
        self.assertEqual(self.policy.authorization_mode, LOCAL_AUTHORIZATION_MODE)
        self.assertIsNone(self.policy.supervisor_public_key_hex)
        self.policy.validate()

    def test_authorization_record_round_trips_canonical_bytes(self):
        restored = LocalAuthorizationRecord.from_bytes(self.authorization.to_bytes())
        self.assertEqual(restored, self.authorization)
        tampered = self.authorization.to_bytes().replace(b'"attempt_limit":1', b'"attempt_limit":2')
        with self.assertRaises(PermissionError):
            LocalAuthorizationRecord.from_bytes(tampered)

    def test_authorization_lifetime_is_bounded_and_clock_validated(self):
        exact = replace(
            self.authorization,
            expires_at_ms=self.authorization.issued_at_ms + MAX_AUTH_TTL_MS)
        exact.validate()
        exact.validate(now_ms=exact.expires_at_ms - 1)
        with self.assertRaises(PermissionError):
            exact.validate(now_ms=exact.expires_at_ms)
        with self.assertRaises(PermissionError):
            exact.validate(now_ms=exact.issued_at_ms - 1)
        with self.assertRaises(PermissionError):
            replace(exact, expires_at_ms=exact.issued_at_ms + MAX_AUTH_TTL_MS + 1).validate()
        with self.assertRaises(PermissionError):
            replace(exact, expires_at_ms=exact.issued_at_ms).validate()

    def test_malformed_or_future_issued_timestamp_fails_closed(self):
        value = self.authorization.to_mapping()
        value["issued_at_ms"] = "1000000"
        with self.assertRaises(PermissionError):
            LocalAuthorizationRecord.from_bytes(
                json.dumps(value, separators=(",", ":"), sort_keys=True).encode() + b"\n")
        missing = self.authorization.to_mapping()
        del missing["issued_at_ms"]
        with self.assertRaises(PermissionError):
            LocalAuthorizationRecord.from_bytes(
                json.dumps(missing, separators=(",", ":"), sort_keys=True).encode() + b"\n")
        future = replace(self.authorization, issued_at_ms=NOW_MS + 1,
                         expires_at_ms=NOW_MS + 1001)
        with self.assertRaises(PermissionError):
            future.validate(now_ms=NOW_MS)

    def test_local_service_wiring_requires_explicit_activation_and_no_key(self):
        service_policy = replace(self.policy, enabled=True)
        service_authorization = replace(
            self.authorization,
            broker_policy_sha256=local_policy_identity(service_policy),
        )
        service_ledger = LocalAuthorizationLedger.for_disposable_test(
            self.root / "service-authorization", service_authorization)
        (self.root / "service-journal").mkdir(mode=0o700)
        service_journal = ProtectedBrokerJournal.for_disposable_test(
            service_policy, self.root / "service-journal")
        self.addCleanup(service_journal.close)
        config = LocalBrokerConfig(
            policy=service_policy, authorization=service_authorization,
            socket_path=LOCAL_SOCKET_PATH, activation_enabled=True)
        service = LocalBrokerService(
            config=config, journal=service_journal, ledger=service_ledger,
            dispatcher=self.dispatcher, clock_ms=lambda: NOW_MS)
        self.assertIsInstance(service.adapter.verifier, LocalAuthorizationVerifier)
        self.assertIsNone(service.config.policy.supervisor_public_key_hex)

    def test_descriptor_rooted_record_loader_rejects_symlink_and_hardlink(self):
        root = self.root / "policy"
        root.mkdir(mode=0o700)
        record_path = root / "local-authorization.json"
        record_path.write_bytes(self.authorization.to_bytes())
        os.chmod(record_path, 0o600)
        uid, gid = os.geteuid(), os.getegid()
        self.assertEqual(
            _load_local_authorization_at(
                root, record_path.name, uid=uid, gid=gid,
                strict_intermediates=False), self.authorization)
        record_path.unlink()
        record_path.symlink_to(self.root / "elsewhere")
        with self.assertRaises((PermissionError, OSError)):
            _load_local_authorization_at(
                root, record_path.name, uid=uid, gid=gid,
                strict_intermediates=False)
        record_path.unlink()
        record_path.write_bytes(self.authorization.to_bytes())
        os.chmod(record_path, 0o600)
        os.link(record_path, root / "hardlink")
        with self.assertRaises(PermissionError):
            _load_local_authorization_at(
                root, record_path.name, uid=uid, gid=gid,
                strict_intermediates=False)

    def test_descriptor_rooted_loader_rejects_parent_substitution_and_metadata(self):
        root = self.root / "policy"
        root.mkdir(mode=0o700)
        record_path = root / "local-authorization.json"
        record_path.write_bytes(self.authorization.to_bytes())
        os.chmod(record_path, 0o644)
        with self.assertRaises(PermissionError):
            _load_local_authorization_at(
                root, record_path.name, uid=os.geteuid(), gid=os.getegid(),
                strict_intermediates=False)
        os.chmod(record_path, 0o600)
        alias = self.root / "policy-alias"
        alias.symlink_to(root, target_is_directory=True)
        with self.assertRaises((PermissionError, OSError)):
            _load_local_authorization_at(
                alias, record_path.name, uid=os.geteuid(), gid=os.getegid(),
                strict_intermediates=False)

    def test_ledger_rejects_symlink_state_and_wrong_directory_mode(self):
        root = self.root / "ledger-metadata"
        ledger = LocalAuthorizationLedger.for_disposable_test(root, self.authorization)
        ledger.close()
        os.chmod(root, 0o750)
        with self.assertRaises(PermissionError):
            LocalAuthorizationLedger.for_disposable_test(root, self.authorization)
        os.chmod(root, 0o700)
        state = root / LocalAuthorizationLedger.STATE
        state.unlink()
        state.symlink_to(self.root / "not-state")
        with self.assertRaises((PermissionError, OSError)):
            LocalAuthorizationLedger.for_disposable_test(root, self.authorization)

    def test_ledger_concurrency_allows_exactly_one_consumption(self):
        results = []
        lock = threading.Lock()

        def consume(value):
            try:
                outcome = self.ledger.consume(
                    request_sha256=value * 64, peer_uid=os.geteuid(), now_ms=NOW_MS)
                result = outcome["status"]
            except BaseException as exc:
                result = type(exc).__name__
            with lock:
                results.append(result)

        threads = [threading.Thread(target=consume, args=(str(index + 5),))
                   for index in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5)
        self.assertEqual(len(results), 2)
        self.assertEqual(results.count("CONSUMED"), 1)
        self.assertEqual(results.count("PermissionError"), 1)

    def test_consumed_state_is_fail_closed_after_interruption(self):
        with self.assertRaisesRegex(RuntimeError, "consumed state"):
            self.ledger.consume(
                request_sha256="6" * 64, peer_uid=os.geteuid(), now_ms=NOW_MS,
                _fault_after_consumed=True)
        self.assertEqual(self.ledger.state()["status"], "CONSUMED")
        with self.assertRaises(PermissionError):
            self.ledger.consume(
                request_sha256="7" * 64, peer_uid=os.geteuid(), now_ms=NOW_MS)

    def test_lock_replacement_and_state_corruption_fail_closed(self):
        lock_path = self.root / "authorization" / LocalAuthorizationLedger.LOCK
        replacement = self.root / "replacement-lock"
        replacement.write_bytes(b"")
        os.chmod(replacement, 0o600)
        os.replace(replacement, lock_path)
        with self.assertRaises(PermissionError):
            self.ledger.consume(
                request_sha256="8" * 64, peer_uid=os.geteuid(), now_ms=NOW_MS)

        restored_root = self.root / "corrupt-authorization"
        restored = LocalAuthorizationLedger.for_disposable_test(
            restored_root, self.authorization)
        restored.close()
        (restored_root / LocalAuthorizationLedger.STATE).write_bytes(b"not-json\n")
        with self.assertRaises(PermissionError):
            LocalAuthorizationLedger.for_disposable_test(
                restored_root, self.authorization)

        canonical_root = self.root / "noncanonical-authorization"
        canonical = LocalAuthorizationLedger.for_disposable_test(
            canonical_root, self.authorization)
        canonical.close()
        raw = (canonical_root / LocalAuthorizationLedger.STATE).read_bytes()
        (canonical_root / LocalAuthorizationLedger.STATE).write_bytes(
            raw.replace(b'"status":"AVAILABLE"', b'"status": "AVAILABLE"'))
        with self.assertRaises(PermissionError):
            LocalAuthorizationLedger.for_disposable_test(
                canonical_root, self.authorization)

    def test_record_parser_rejects_unknown_and_duplicate_fields(self):
        value = self.authorization.to_mapping()
        value["unexpected"] = True
        with self.assertRaises(PermissionError):
            LocalAuthorizationRecord.from_bytes(
                json.dumps(value, separators=(",", ":"), sort_keys=True).encode() + b"\n")
        raw = self.authorization.to_bytes().rstrip(b"\n")
        duplicate = raw[:-1] + b',"schema":"' + LOCAL_AUTHORIZATION_MODE.encode() + b'"}' + b"\n"
        with self.assertRaises(PermissionError):
            LocalAuthorizationRecord.from_bytes(duplicate)

