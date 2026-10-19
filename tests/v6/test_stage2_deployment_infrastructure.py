"""Inactive Stage 2 deployment infrastructure tests; no protected host access."""
from dataclasses import replace
import hashlib
import inspect
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.automl.v6.canonical import canonical_bytes
from tools.release_engineering.stage2_broker_adapter import InertDispatchRecorder
from tools.release_engineering.stage2_broker_service import (
    BoundListener, BrokerService, adopt_systemd_listener_for_disposable_test,
    bind_protected_listener,
)
from tools.release_engineering.stage2_deployment import (
    CONFIG_SCHEMA, DeploymentConfig, evaluate_live_preflight, offline_validate,
    render_systemd_service, render_systemd_socket, render_tmpfiles_config,
    run_live_preflight, ubuntu_2404_owner_input_config,
)
from tools.release_engineering.stage2_deployment_manifest import (
    APPROVED_SOURCE_PATHS, REQUIRED_DEPENDENCIES, generate_deployment_manifest,
    manifest_bytes,
)
from tools.release_engineering.stage2_external_signer import (
    attach_detached_signature, construct_external_signing_request,
    request_detached_signature,
)
from tools.release_engineering.stage2_journal import ProtectedBrokerJournal
from tools.release_engineering.stage2_protocol import parse_canonical_ipc_message


NOW_MS = 1_000


def public_hex(private_key):
    return private_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()


def complete_config(private_key, *, active=False):
    supervisor_uid = os.geteuid()
    supervisor_gid = os.getegid()
    if supervisor_uid <= 0 or supervisor_gid <= 0:
        supervisor_uid, supervisor_gid = 1001, 1001
    return DeploymentConfig(
        service_name='vixana-stage2-broker.service',
        config_path=Path('/etc/vixana-stage2/broker.json'),
        broker_uid=0, broker_gid=0,
        supervisor_uid=supervisor_uid, supervisor_gid=supervisor_gid,
        worker_uid=supervisor_uid + 1000, worker_gid=supervisor_gid + 1000,
        owner_uid=supervisor_uid + 2000,
        socket_path=Path('/run/vixana-stage2/broker.sock'),
        socket_gid=supervisor_gid,
        supervisor_public_key_hex=public_hex(private_key),
        source_manifest_path=Path('/opt/vixana-stage2/release/manifests/source.json'),
        source_manifest_sha256='1' * 64,
        dependency_manifest_path=Path('/opt/vixana-stage2/release/manifests/dependencies.json'),
        dependency_lock_sha256='2' * 64,
        deployed_python_sha256='3' * 64,
        activation_digest='4' * 64,
        fold_plan_digests=('5' * 64, '6' * 64, '7' * 64),
        journal_mount_point=Path('/var/lib/vixana-stage2'),
        expected_filesystem_type='ext4',
        expected_mount_options_sha256='8' * 64,
        activation_enabled=active,
    )


def passing_observations(config):
    return {
        'linux': True, 'af_unix': True, 'so_peercred': True,
        'systemd': True, 'systemd_run': True, 'cgroup_v2': True,
        'broker_identity': True,
        'source_manifest_sha256': config.source_manifest_sha256,
        'dependency_manifest_sha256': config.dependency_lock_sha256,
        'python_sha256': config.deployed_python_sha256,
        'journal_parent_metadata': True, 'socket_parent_metadata': True,
        'journal_files_metadata': True, 'journal_mount_metadata': True,
        'installed_service_unit_sha256': hashlib.sha256(
            render_systemd_service(config, active=config.activation_enabled)).hexdigest(),
        'installed_socket_unit_sha256': hashlib.sha256(
            render_systemd_socket(config, active=config.activation_enabled)).hexdigest(),
        'installed_tmpfiles_sha256': hashlib.sha256(
            render_tmpfiles_config(config)).hexdigest(),
        'systemd_fragment_path': '/etc/systemd/system/' + config.service_name,
        'systemd_socket_fragment_path': (
            '/etc/systemd/system/' + config.service_name.removesuffix('.service')
            + '.socket'),
        'os_release': {'ID': 'ubuntu', 'VERSION_ID': '24.04'},
        'virtualization': 'kvm',
        'public_key_file_metadata': True,
        'public_key_hex': config.supervisor_public_key_hex,
        'effective_capabilities_zero': True,
        'bounding_capabilities_zero': True,
        'no_new_privileges': True,
        'seccomp_filter': True,
        'journal_mount': {
            'mount_point': str(config.journal_mount_point),
            'filesystem_type': config.expected_filesystem_type,
            'options': ['nodev', 'noexec', 'nosuid', 'rw'],
            'options_sha256': config.expected_mount_options_sha256,
        },
    }


class DeploymentConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.private_key = Ed25519PrivateKey.generate()

    def test_incomplete_configuration_is_reviewable_but_not_operational(self):
        config = ubuntu_2404_owner_input_config()
        result = offline_validate(config)
        self.assertEqual(result['status'], 'VALIDATED_INCOMPLETE')
        self.assertFalse(result['ready_for_live_preflight'])
        self.assertFalse(result['ready_for_activation'])
        self.assertFalse(result['protected_paths_observed'])
        self.assertFalse(
            result['external_signer_policy']['broker_private_key_access'])
        self.assertEqual(
            result['external_signer_policy']['private_key_provisioning'],
            'OWNER_CONTROLLED_UNRESOLVED')
        self.assertEqual(config.target_os_id, 'ubuntu')
        self.assertEqual(config.target_os_version_id, '24.04')
        self.assertEqual(config.target_deployment_kind, 'dedicated-vm')
        self.assertEqual(config.option_a_status,
                         'APPROVE_OPTION_A_EXACT_DEPLOYMENT_POLICY')
        self.assertEqual(config.broker_uid, 0)
        self.assertEqual(config.broker_gid, 0)
        self.assertEqual(config.broker_account_name, 'root')
        self.assertEqual(config.supervisor_account_name, 'vixana-stage2-runtime')
        self.assertEqual(config.worker_account_name, 'vixana-stage2-worker')
        self.assertEqual(config.administrator_account_name, 'shady')
        self.assertEqual(config.socket_group_name, 'vixana-stage2-read')
        self.assertEqual(config.service_name, 'vixana-stage2-broker.service')
        self.assertEqual(str(config.config_path), '/etc/vixana-stage2/broker.json')
        self.assertEqual(str(config.socket_path), '/run/vixana-stage2/broker.sock')
        self.assertEqual(str(config.supervisor_public_key_path),
                         '/etc/vixana-stage2/supervisor-ed25519.pub')
        self.assertEqual(str(config.journal_mount_point), '/var/lib/vixana-stage2')
        self.assertIsNone(config.supervisor_uid)
        self.assertIsNone(config.supervisor_gid)
        self.assertIsNone(config.worker_uid)
        self.assertIsNone(config.worker_gid)
        self.assertIsNone(config.socket_gid)
        self.assertIsNone(config.supervisor_public_key_hex)
        self.assertNotIn(b'1001', config.to_bytes())
        service = render_systemd_service(config)
        socket_unit = render_systemd_socket(config)
        tmpfiles = render_tmpfiles_config(config)
        self.assertIn(b'RefuseManualStart=yes', service)
        self.assertIn(b'SocketGroup=vixana-stage2-read', socket_unit)
        self.assertIn(
            b'd /var/lib/vixana-stage2/supervisor/inbox 0700 '
            b'vixana-stage2-runtime vixana-stage2-read -', tmpfiles)
        with self.assertRaises(PermissionError):
            config.policy()

    def test_canonical_configuration_roundtrip_and_unknown_fields_refused(self):
        config = complete_config(self.private_key)
        raw = config.to_bytes()
        self.assertEqual(DeploymentConfig.from_bytes(raw), config)
        value = json.loads(raw)
        value['unexpected'] = True
        with self.assertRaises(PermissionError):
            DeploymentConfig.from_bytes(canonical_bytes(value) + b'\n')
        with self.assertRaises(PermissionError):
            DeploymentConfig.from_bytes(raw.replace(b'"schema"', b'"schema" '))
        template = (Path(__file__).resolve().parents[2] / 'docs/engineering/recovery'
                    / 'STAGE2_PRIORITY_A_OPTION_A_CONFIG.json').read_bytes()
        self.assertEqual(template, ubuntu_2404_owner_input_config().to_bytes())

    def test_provisioning_packet_is_bounded_and_non_executable(self):
        packet_path = (
            Path(__file__).resolve().parents[2] / 'docs/engineering/recovery'
            / 'STAGE2_PRIORITY_A_VM_PROVISIONING_AUTHORIZATION_PACKET.json')
        packet = json.loads(packet_path.read_bytes())
        self.assertEqual(
            packet['decision_requested'],
            'AUTHORIZE_OPTION_A_VM_PROVISIONING_AND_INACTIVE_INSTALLATION')
        self.assertEqual(packet['status'], 'OWNER_AUTHORIZATION_REQUIRED')
        self.assertFalse(packet['executable_qualification_proposal'])
        self.assertFalse(packet['qualification_attempt_reserved'])
        self.assertTrue(all(value is False
                            for value in packet['current_authorization'].values()))
        self.assertEqual(
            packet['inactive_installation_artifacts'][
                '/etc/vixana-stage2/supervisor-ed25519.pub'],
            'DO_NOT_CREATE under provisioning/inactive-install authorization')
        self.assertIn(
            'service or socket enablement, start, restart or activation',
            packet['explicitly_excluded_from_requested_authorization'])

    def test_fedora_amendment_v2_orders_credentials_disks_and_gates_safely(self):
        recovery = (Path(__file__).resolve().parents[2]
                    / 'docs/engineering/recovery')
        amendment_path = (
            recovery / 'STAGE2_PRIORITY_A_FEDORA_HOST_ENABLEMENT_AMENDMENT.json')
        readiness_path = recovery / 'STAGE2_PRIORITY_A_QUALIFICATION_READINESS.json'
        amendment_raw = amendment_path.read_bytes()
        amendment = json.loads(amendment_raw)
        readiness = json.loads(readiness_path.read_bytes())
        self.assertEqual(
            amendment['schema'],
            'vixana.stage2.fedora-host-enablement-amendment/2')
        self.assertEqual(
            amendment['revision_from_v1']['superseded_raw_sha256'],
            '7393dafda2001834dc82fab4c8948a5f577be9aa957a020c6df0705490896260')
        self.assertEqual(
            amendment['decision_requested'],
            'AUTHORIZE_PRIORITY_A_FEDORA_HOST_ENABLEMENT_AND_VM_PROVISIONING_AMENDMENT_2')
        self.assertTrue(all(value is False
                            for value in amendment['current_authorization'].values()))
        install = amendment['exact_commands_if_approved']['VM_install']
        self.assertIn('serial=VIXANA_OS', install)
        self.assertNotIn('VIXANA_JOURNAL', install)
        self.assertNotIn('vixana-stage2-broker-q1-journal.qcow2', install)
        credential = amendment['temporary_administrator_credential']
        ordered = '\n'.join(credential['success_order'])
        self.assertLess(ordered.index('remove the byte-exact'),
                        ordered.index('fresh BatchMode'))
        self.assertLess(ordered.index('fresh BatchMode'),
                        ordered.index('delete the exact host'))
        self.assertLess(ordered.index('delete the exact host'),
                        ordered.index('remove the exact MAC'))
        self.assertIn('QUARANTINED_CREDENTIAL_REVOCATION_INCOMPLETE',
                      credential['failure_revocation'])
        access = amendment['post_network_guest_access']
        self.assertIn('libvirt serial console', access['mechanism'])
        self.assertIn('read-only virtiofs', access['release_transport'])
        self.assertIn('do not reattach a NIC', access['console_failure'])
        gates = amendment['mandatory_resource_gates']
        self.assertEqual(
            gates['constants']['memory_available_before_every_VM_start_bytes'],
            8 * 1024 ** 3)
        self.assertTrue(gates['before_VM_start']['swap_is_not_counted_as_available_memory'])
        self.assertEqual(gates['before_VM_start']['frequency'].count('every'), 1)
        self.assertTrue(amendment['identity_enforcement']['no_substitution'])
        self.assertEqual(
            readiness['host_enablement_amendment']['sha256'],
            hashlib.sha256(amendment_raw).hexdigest())

    def test_identity_path_key_and_privilege_conflicts_fail_closed(self):
        config = complete_config(self.private_key)
        changes = (
            {'broker_uid': 100}, {'broker_gid': 100},
            {'worker_uid': config.supervisor_uid},
            {'socket_gid': config.supervisor_gid + 1},
            {'socket_path': Path('/tmp/substitute.sock')},
            {'service_name': 'substitute.service'},
            {'config_path': Path('/tmp/config.json')},
            {'supervisor_public_key_hex': 'bad'},
            {'source_manifest_path': Path('/tmp/source.json')},
            {'journal_mount_point': Path('/tmp')},
            {'target_os_id': 'debian'},
            {'target_os_version_id': '25.04'},
            {'target_deployment_kind': 'container'},
            {'broker_account_name': 'vixana-stage2-broker'},
            {'supervisor_account_name': 'substitute'},
            {'worker_account_name': 'substitute'},
            {'administrator_account_name': 'root'},
            {'socket_group_name': 'substitute'},
            {'supervisor_public_key_path': Path('/tmp/key.pub')},
        )
        for change in changes:
            candidate = replace(config, **change)
            with self.subTest(change=change), self.assertRaises(PermissionError):
                candidate.require_complete()

    def test_root_journal_conflict_is_explicit_and_permissions_not_relaxed(self):
        config = complete_config(self.private_key)
        self.assertEqual(config.broker_uid, 0)
        self.assertTrue(offline_validate(config)['root_broker_explicitly_required'])
        unit = render_systemd_service(config)
        self.assertIn(b'RefuseManualStart=yes', unit)
        self.assertIn(b'User=0', unit)
        self.assertIn(b'Group=0', unit)
        self.assertIn(b'CapabilityBoundingSet=\n', unit)
        self.assertIn(b'AmbientCapabilities=\n', unit)
        self.assertIn(b'SecureBits=noroot-locked', unit)
        self.assertIn(b'PrivateDevices=yes', unit)
        self.assertIn(b'ProtectKernelModules=yes', unit)
        self.assertIn(b'RequiresMountsFor=/var/lib/vixana-stage2', unit)
        self.assertIn(b'ConditionPathIsMountPoint=/var/lib/vixana-stage2', unit)
        self.assertIn(b'RestrictNamespaces=yes', unit)
        self.assertIn(b'SystemCallFilter=@system-service', unit)
        self.assertIn(b'ReadWritePaths=/var/lib/vixana-stage2/runs', unit)
        self.assertNotIn(b'ReadWritePaths=/var/lib/vixana-stage2/runs /run/', unit)
        self.assertNotIn(b'--activate', unit)
        self.assertNotIn(b'Environment=', unit)
        self.assertIn(b'--systemd-socket', unit)
        socket_unit = render_systemd_socket(config)
        self.assertIn(b'RefuseManualStart=yes', socket_unit)
        self.assertNotIn(b'[Install]', socket_unit)
        tmpfiles = render_tmpfiles_config(config)
        self.assertIn(b'd /etc/vixana-stage2 0700 root root -\n', tmpfiles)
        self.assertIn(
            b'd /run/vixana-stage2 0750 root vixana-stage2-read -\n',
            tmpfiles)
        self.assertIn(b'd /var/lib/vixana-stage2 0700 root root -\n', tmpfiles)
        self.assertIn(b'd /var/lib/vixana-stage2/runs 0700 root root -\n', tmpfiles)
        active = render_systemd_service(replace(config, activation_enabled=True), active=True)
        self.assertNotIn(b'RefuseManualStart=yes', active)
        self.assertIn(b'--activate', active)
        self.assertIn(config.activation_digest.encode(), active)
        active_socket = render_systemd_socket(
            replace(config, activation_enabled=True), active=True)
        self.assertNotIn(b'RefuseManualStart=yes', active_socket)
        self.assertIn(b'WantedBy=sockets.target', active_socket)

    def test_live_preflight_refuses_before_collection_without_authorization(self):
        config = complete_config(self.private_key)
        with patch('tools.release_engineering.stage2_deployment.collect_live_observations') as collect:
            with self.assertRaises(PermissionError):
                run_live_preflight(
                    config, service_unit=render_systemd_service(config),
                    socket_unit=render_systemd_socket(config))
            collect.assert_not_called()

    def test_pure_preflight_catches_runtime_kernel_service_and_mount_failures(self):
        config = complete_config(self.private_key)
        unit = render_systemd_service(config)
        socket_unit = render_systemd_socket(config)
        self.assertEqual(evaluate_live_preflight(
            config, service_unit=unit, socket_unit=socket_unit,
            observations=passing_observations(config))['status'], 'PASS')
        for key in ('linux', 'so_peercred', 'systemd', 'cgroup_v2',
                    'journal_parent_metadata', 'socket_parent_metadata',
                    'journal_files_metadata', 'journal_mount_metadata',
                    'effective_capabilities_zero',
                    'bounding_capabilities_zero', 'no_new_privileges',
                    'seccomp_filter'):
            observations = passing_observations(config)
            observations[key] = False
            with self.subTest(key=key):
                self.assertEqual(evaluate_live_preflight(
                    config, service_unit=unit, socket_unit=socket_unit,
                    observations=observations)['status'],
                    'REFUSED')
        observations = passing_observations(config)
        observations['python_sha256'] = '9' * 64
        self.assertFalse(evaluate_live_preflight(
            config, service_unit=unit, socket_unit=socket_unit,
            observations=observations)['checks']['python_identity'])
        for key, value in (
                ('installed_service_unit_sha256', '9' * 64),
                ('installed_socket_unit_sha256', '9' * 64),
                ('installed_tmpfiles_sha256', '9' * 64),
                ('systemd_fragment_path', '/etc/systemd/system/substitute.service'),
                ('systemd_socket_fragment_path',
                 '/etc/systemd/system/substitute.socket'),
                ('os_release', {'ID': 'ubuntu', 'VERSION_ID': '22.04'}),
                ('virtualization', 'none'),
                ('public_key_file_metadata', False),
                ('public_key_hex', '9' * 64)):
            observations = passing_observations(config)
            observations[key] = value
            with self.subTest(key=key):
                self.assertEqual(evaluate_live_preflight(
                    config, service_unit=unit, socket_unit=socket_unit,
                    observations=observations)['status'],
                    'REFUSED')
        with self.assertRaises(PermissionError):
            evaluate_live_preflight(config, service_unit=unit + b'\n',
                                    socket_unit=socket_unit,
                                    observations=passing_observations(config))
        with self.assertRaises(PermissionError):
            evaluate_live_preflight(config, service_unit=unit,
                                    socket_unit=socket_unit + b'\n',
                                    observations=passing_observations(config))
        observations = passing_observations(config)
        observations['journal_mount']['options'].remove('noexec')
        self.assertEqual(evaluate_live_preflight(
            config, service_unit=unit, socket_unit=socket_unit,
            observations=observations)['status'], 'REFUSED')
        observations = passing_observations(config)
        observations['journal_mount']['filesystem_type'] = 'overlay'
        self.assertEqual(evaluate_live_preflight(
            config, service_unit=unit, socket_unit=socket_unit,
            observations=observations)['status'], 'REFUSED')
        observations = passing_observations(config)
        observations['journal_mount']['filesystem_type'] = 'fuse.sshfs'
        self.assertEqual(evaluate_live_preflight(
            config, service_unit=unit, socket_unit=socket_unit,
            observations=observations)['status'], 'REFUSED')


class ExternalSignerTests(unittest.TestCase):
    def setUp(self):
        self.private_key = Ed25519PrivateKey.generate()
        self.config = complete_config(self.private_key)

    def request(self, **changes):
        values = dict(
            run_id='a' * 32, fold_idx=0, nonce='b' * 32,
            token_id='tok_' + 'c' * 32, grant_digest='d' * 64,
            worker_request_bytes=b'inert worker request', expires_at_ms=2_000,
            now_ms=NOW_MS)
        values.update(changes)
        return construct_external_signing_request(self.config.policy(), **values)

    def test_detached_signer_produces_one_canonical_verifiable_frame(self):
        request = self.request()
        self.assertFalse(request.receipt()['signer_present'])
        signature = request_detached_signature(
            request, self.private_key.sign)
        frame = attach_detached_signature(
            request, signature=signature,
            pinned_public_key_hex=self.config.supervisor_public_key_hex)
        parsed = parse_canonical_ipc_message(frame)
        self.assertEqual(parsed['nonce'], 'b' * 32)
        self.assertEqual(parsed['signature'], signature.hex())

    def test_absent_wrong_or_malformed_signer_and_nonce_are_refused(self):
        request = self.request()
        with self.assertRaises(PermissionError):
            request_detached_signature(request, None)
        with self.assertRaises(PermissionError):
            request_detached_signature(request, lambda _raw: b'x')
        wrong = Ed25519PrivateKey.generate()
        with self.assertRaises(PermissionError):
            attach_detached_signature(
                request, signature=wrong.sign(request.canonical_unsigned_bytes),
                pinned_public_key_hex=self.config.supervisor_public_key_hex)
        with self.assertRaises(PermissionError):
            self.request(nonce='0' * 32)
        with self.assertRaises(PermissionError):
            self.request(expires_at_ms=NOW_MS + 60_001)


@unittest.skipIf(os.geteuid() <= 0 or os.getegid() <= 0,
                 'kernel peer fixture requires a non-root supervisor identity')
class BrokerServiceTests(unittest.TestCase):
    def setUp(self):
        self.private_key = Ed25519PrivateKey.generate()
        self.config = complete_config(self.private_key, active=True)
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / 'journal'
        self.root.mkdir(mode=0o700)
        self.journal = ProtectedBrokerJournal.for_disposable_test(
            self.config.policy(), self.root)
        self.addCleanup(self.journal.close)
        self.dispatcher = InertDispatchRecorder()

    def frame(self):
        request = construct_external_signing_request(
            self.config.policy(), run_id='a' * 32, fold_idx=0,
            nonce='b' * 32, token_id='tok_' + 'c' * 32,
            grant_digest='d' * 64, worker_request_bytes=b'inert worker request',
            expires_at_ms=2_000, now_ms=NOW_MS)
        signature = request_detached_signature(request, self.private_key.sign)
        return attach_detached_signature(
            request, signature=signature,
            pinned_public_key_hex=self.config.supervisor_public_key_hex)

    def exchange(self, frame, suffix):
        socket_path = Path(self.temporary.name) / suffix
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(socket_path))
        listener.listen(1)
        self.addCleanup(listener.close)
        service = BrokerService.for_disposable_test(
            config=self.config, journal=self.journal, dispatcher=self.dispatcher,
            socket_path=socket_path, clock_ms=lambda: NOW_MS)
        outcome = {}

        def serve():
            try:
                outcome['receipt'] = service.serve_listener_once(listener)
            except Exception as exc:
                outcome['error'] = exc

        thread = threading.Thread(target=serve)
        thread.start()
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.connect(str(socket_path))
            client.sendall(frame)
            response = bytearray()
            while b'\n' not in response:
                response.extend(client.recv(4096))
        thread.join(5)
        self.assertFalse(thread.is_alive())
        return outcome, parse_canonical_ipc_message(bytes(response))

    def test_service_wraps_existing_adapter_and_restart_replay_is_refused(self):
        frame = self.frame()
        outcome, response = self.exchange(frame, 'broker-one.sock')
        self.assertNotIn('error', outcome)
        self.assertTrue(response['authenticated'])
        self.assertFalse(response['worker_launched'])
        self.assertEqual(len(self.dispatcher.intents), 1)
        replay, refusal = self.exchange(frame, 'broker-two.sock')
        self.assertIsInstance(replay.get('error'), PermissionError)
        self.assertEqual(refusal['status'], 'REFUSED')
        self.assertEqual(len(self.dispatcher.intents), 1)

    def test_controlled_shutdown_and_inactive_construction(self):
        socket_path = Path(self.temporary.name) / 'shutdown.sock'
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(socket_path))
        listener.listen(1)
        self.addCleanup(listener.close)
        service = BrokerService.for_disposable_test(
            config=self.config, journal=self.journal, dispatcher=self.dispatcher,
            socket_path=socket_path, clock_ms=lambda: NOW_MS)
        stop = threading.Event()
        stop.set()
        result = service.serve_listener_once(listener, stop_event=stop)
        self.assertEqual(result['status'], 'CONTROLLED_SHUTDOWN_NO_REQUEST')
        inactive = replace(self.config, activation_enabled=False)
        inactive_root = Path(self.temporary.name) / 'inactive'
        inactive_root.mkdir(mode=0o700)
        with ProtectedBrokerJournal.for_disposable_test(
                inactive.policy(), inactive_root) as journal:
            with self.assertRaises(PermissionError):
                BrokerService.for_disposable_test(
                    config=inactive, journal=journal,
                    dispatcher=InertDispatchRecorder(), socket_path=socket_path)

    def test_bound_listener_cleanup_refuses_substituted_path(self):
        socket_path = Path(self.temporary.name) / 'owned.sock'
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(socket_path))
        info = socket_path.lstat()
        parent_fd = os.open(socket_path.parent, os.O_RDONLY | os.O_DIRECTORY)
        owned = BoundListener(listener, parent_fd, socket_path.name,
                              info.st_dev, info.st_ino)
        socket_path.unlink()
        socket_path.write_text('substitute')
        owned.close()
        self.assertEqual(socket_path.read_text(), 'substitute')

    def test_protected_bind_owns_creation_and_cleanup_path(self):
        source = inspect.getsource(bind_protected_listener)
        self.assertIn('listener.bind(str(config.socket_path))', source)
        self.assertIn('return BoundListener(', source)
        self.assertNotIn('mkdir', source)

    def test_disposable_systemd_socket_adoption_checks_identity_and_path(self):
        socket_path = Path(self.temporary.name) / 'systemd.sock'
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(socket_path))
        listener.listen(1)
        self.addCleanup(listener.close)
        environment = {
            'LISTEN_PID': str(os.getpid()), 'LISTEN_FDS': '1',
            'LISTEN_FDNAMES': 'stage2-broker',
        }
        adopted = adopt_systemd_listener_for_disposable_test(
            self.config, socket_path=socket_path, descriptor=listener.fileno(),
            environment=environment)
        self.addCleanup(adopted.close)
        self.assertEqual(adopted.getsockname(), str(socket_path))
        with self.assertRaises(PermissionError):
            adopt_systemd_listener_for_disposable_test(
                self.config, socket_path=socket_path,
                descriptor=listener.fileno(),
                environment={**environment, 'LISTEN_FDNAMES': 'substitute'})


class ManifestAndBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.private_key = Ed25519PrivateKey.generate()
        self.config = complete_config(self.private_key)
        self.repo = Path(__file__).resolve().parents[2]

    def test_allowlisted_manifest_separates_expected_from_unverified_observed(self):
        approved = ('tools/release_engineering/stage2_broker_plan.py',)
        with patch('tools.release_engineering.stage2_deployment_manifest.APPROVED_SOURCE_PATHS', approved):
            manifest = generate_deployment_manifest(self.repo, self.config)
            self.assertEqual(len(manifest['source_files']), 1)
            self.assertEqual(manifest['measurements']['python_sha256']['status'],
                             'UNVERIFIED')
            self.assertFalse(manifest['executable_proposal'])
            self.assertFalse(manifest['attempt_reserved'])
            self.assertTrue(manifest_bytes(manifest).endswith(b'\n'))
            observed = {
                'source_manifest_sha256': self.config.source_manifest_sha256,
                'dependency_lock_sha256': self.config.dependency_lock_sha256,
                'python_sha256': '9' * 64,
                'service_unit_sha256': manifest['measurements']['service_unit_sha256']['expected'],
                'socket_unit_sha256': manifest['measurements']['socket_unit_sha256']['expected'],
                'tmpfiles_sha256': manifest['measurements']['tmpfiles_sha256']['expected'],
                'mount_point': str(self.config.journal_mount_point),
                'filesystem_type': self.config.expected_filesystem_type,
                'mount_options_sha256': self.config.expected_mount_options_sha256,
                'os_id': 'ubuntu', 'os_version_id': '24.04',
                'deployment_kind': 'dedicated-vm', 'vm_identifier': None,
                'systemd_version': None, 'kernel_release': None,
                'public_key_sha256': manifest['measurements']['public_key_sha256']['expected'],
                'preflight_status': 'REFUSED',
            }
            compared = generate_deployment_manifest(
                self.repo, self.config, observed=observed)
            self.assertEqual(compared['measurements']['python_sha256']['status'],
                             'MISMATCH')
            self.assertEqual(compared['live_preflight_status'], 'REFUSED')

    def test_deployed_import_closure_and_runtime_dependencies_are_allowlisted(self):
        required_sources = {
            'tools/release_engineering/__init__.py',
            'backend/__init__.py',
            'backend/automl/__init__.py',
            'backend/automl/v6/__init__.py',
            'backend/automl/v6/authorization.py',
            'backend/automl/v6/contracts.py',
            'backend/automl/v6/lineage.py',
            'backend/automl/v6/metric_registry.py',
            'backend/automl/v6/policies.py',
        }
        self.assertTrue(required_sources.issubset(APPROVED_SOURCE_PATHS))
        self.assertEqual(REQUIRED_DEPENDENCIES,
                         ('python', 'cryptography', 'rfc8785'))

    def test_fresh_process_imports_no_controller_coordinator_or_private_key_loader(self):
        code = r'''
import importlib.abc, sys
blocked=('backend.automl.v6.controller','backend.automl.v6.coordinator',
         'backend.automl.v6.modeling_search','backend.automl.v6.modeling_executor')
class Guard(importlib.abc.MetaPathFinder):
 def find_spec(self, fullname, path=None, target=None):
  if fullname.startswith(blocked): raise RuntimeError(fullname)
sys.meta_path.insert(0, Guard())
from tools.release_engineering.stage2_broker_service import BrokerService
from tools.release_engineering.stage2_external_signer import ExternalSigningRequest
from tools.release_engineering.stage2_deployment_manifest import generate_deployment_manifest
if any(name.startswith(blocked) for name in sys.modules): raise RuntimeError('protected import')
'''
        result = subprocess.run(
            [sys.executable] + (['-O'] if sys.flags.optimize else []) + ['-c', code],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        signer_source = (self.repo / 'tools/release_engineering/stage2_external_signer.py').read_text()
        for forbidden in ('private_bytes', 'from_private_bytes', 'load_pem_private_key'):
            self.assertNotIn(forbidden, signer_source)


if __name__ == '__main__':
    unittest.main()
