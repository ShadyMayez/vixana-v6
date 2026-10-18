"""Synthetic doctor inputs and proof structure; no authority/crypto fixture."""
from dataclasses import asdict, replace, FrozenInstanceError
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from vixana_commercial import doctor
from vixana_commercial.contracts import AuthorityCompletionProofV1 as Proof, Refused, canonical, strict_json, digest


class ProofStructureTests(unittest.TestCase):
    def setUp(self):
        self.proof = Proof('commercial-qualification/1', 'issuer', 'broker', 'a'*64,
                           'attempt', 'b'*64, 'c'*64, 'COMPLETED', 0)

    def test_roundtrip_all_states_and_namespaces(self):
        for state in ('COMPLETED', 'CANCELLED', 'FAILED', 'INCOMPLETE_FINALIZATION'):
            for namespace in ('commercial-qualification/1', 'commercial-production/1'):
                value = replace(self.proof, completion_state=state, namespace=namespace)
                self.assertEqual(Proof.parse(strict_json(canonical(value))), value)

    def test_signature_is_opaque_structure_not_authentication(self):
        self.assertEqual(self.proof.signature, '')
        forged = replace(self.proof, signature='unverified synthetic text')
        self.assertEqual(self.proof.unsigned(), forged.unsigned())
        self.assertNotEqual(digest(self.proof), digest(forged))
        self.assertFalse(hasattr(forged, 'verify'))

    def test_every_missing_field_and_extra_field_refused(self):
        for name in asdict(self.proof):
            value = asdict(self.proof); del value[name]
            with self.subTest(name=name), self.assertRaises(Refused): Proof.parse(value)
        value = asdict(self.proof); value['authorized'] = True
        with self.assertRaises(Refused): Proof.parse(value)

    def test_invalid_structural_fields(self):
        invalid = {'namespace': ['', None], 'schema': ['v0'],
                   'issuer': ['../issuer'], 'audience': [''], 'attempt_id': ['x'*97],
                   'plan_digest': ['A'*64], 'grant_digest': ['g'*64], 'receipt_digest': ['a'*63],
                   'committed_at': [True, -1, 2**63, 1.5],
                   'completion_state': ['RUNNING'], 'signature': [None, 1]}
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(Refused):
                    replace(self.proof, **{field: value})
        with self.assertRaises(FrozenInstanceError): self.proof.committed_at = 1


class DoctorTests(unittest.TestCase):
    def test_uid_zero_is_not_admitted(self):
        self.assertEqual(doctor.check_privilege(uid=0)['status'], 'FAIL')
        self.assertEqual(doctor.check_privilege(uid=123)['status'], 'INFO')

    def test_platform_match_only(self):
        args = dict(system='Linux', arch='x86_64', kernel='synthetic', os_release='ID=ubuntu\nVERSION_ID="24.04"')
        result = doctor.check_platform(**args)
        self.assertEqual(result['role'], 'HISTORICAL_TARGET_MATCH')
        self.assertEqual(result['status'], 'INFO')
        args['system'] = 'Other'
        self.assertEqual(doctor.check_platform(**args)['role'], 'UNQUALIFIED_HOST')

    def test_missing_memory_not_reported_as_zero_capacity(self):
        result = doctor.check_memory(meminfo='malformed')
        self.assertIsNone(result['total_bytes']); self.assertFalse(result['observation_valid'])
        result = doctor.check_memory(meminfo='MemTotal: 2048 kB\nMemAvailable: 1024 kB')
        self.assertEqual(result['total_bytes'], 2**21); self.assertTrue(result['observation_valid'])
        self.assertFalse(doctor.check_memory(meminfo='MemTotal: 1 kB\nMemAvailable: 2 kB')['observation_valid'])

    def test_missing_controller_file_is_unknown_not_v1(self):
        with patch.object(doctor, '_read', return_value=None):
            self.assertEqual(doctor.check_cgroups()['version'], 'unknown')
        self.assertEqual(doctor.check_cgroups(controllers='cpu memory pids')['missing_controllers'], [])
        self.assertEqual(doctor.check_cgroups(controllers='cpu pids')['missing_controllers'], ['memory'])

    def test_socket_presence_does_not_claim_liveness(self):
        result = doctor.check_runtime(uid=123, docker_binary='', rootless_socket=True, system_socket=True)
        self.assertEqual(result['runtime_liveness'], 'UNVERIFIED')
        self.assertEqual(result['status'], 'INFO')

    def test_mount_component_matching_not_string_prefix(self):
        mounts = '/dev/a / ext4 rw 0 0\n/dev/b /data xfs rw,pquota 0 0'
        self.assertEqual(doctor.check_storage('/database', mounts=mounts)['filesystem'], 'ext4')
        self.assertTrue(doctor.check_storage('/data/child', mounts=mounts)['project_quota_option'])

    def test_only_exact_project_quota_options(self):
        for option in ('usrquota', 'grpquota', 'noquota', 'pquota=off'):
            with self.subTest(option=option):
                self.assertFalse(doctor.check_storage('/data', mounts=f'/dev/a /data xfs rw,{option} 0 0')['project_quota_option'])
        for option in ('pquota', 'prjquota'):
            self.assertTrue(doctor.check_storage('/data', mounts=f'/dev/a /data xfs rw,{option} 0 0')['project_quota_option'])

    def test_escaped_mountpoint_and_unknown(self):
        self.assertEqual(doctor.check_storage('/space dir/a', mounts=r'/dev/a /space\040dir xfs rw,prjquota 0 0')['mountpoint'], '/space dir')
        self.assertEqual(doctor.check_storage('/data', mounts='')['filesystem'], 'unknown')

    def test_file_read_is_bounded_and_failure_explicit(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'fact'
            self.assertIsNone(doctor._read(path))
            path.write_text('x'*(1024*1024+1)); self.assertIsNone(doctor._read(path))
            path.write_text('observed'); self.assertEqual(doctor._read(path), 'observed')

    def test_aggregate_never_authorizes_execution(self):
        facts = [dict(check=n, status='INFO', details='synthetic', role='UNQUALIFIED_HOST')
                 for n in ('user_privilege', 'platform', 'memory', 'cgroups', 'runtime', 'storage')]
        from contextlib import ExitStack
        with ExitStack() as stack:
            for name, fact in zip(('privilege','platform','memory','cgroups','runtime','storage'), facts):
                stack.enter_context(patch.object(doctor, 'check_'+name, return_value=fact))
            result = doctor.diagnose_host()
        self.assertEqual(result['overall'], 'INFO'); self.assertFalse(result['execution_authorized'])
        self.assertIn('not established', doctor.format_doctor_report(result))
