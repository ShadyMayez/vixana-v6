"""Historical broker planning only: no systemd, socket, key or worker call."""
from dataclasses import replace
import unittest
from tools.release_engineering import stage2_broker_plan as b
from tools.release_engineering import stage2_resource_profile as r


def policy():
    return b.FrozenBrokerPolicy(101,101,102,102,103,'a'*64,'b'*64,'c'*64,'d'*64,
        'e'*64,('1'*64,'2'*64,'3'*64),b.PROTECTED_RELEASE_ROOT,b.PROTECTED_PYTHON,
        b.PROTECTED_RUN_PARENT,b.PROTECTED_SUPERVISOR_INBOX,b.PROTECTED_BROKER_JOURNAL)


class BrokerPlanTests(unittest.TestCase):
    def test_all_folds_deterministic_and_bound_to_output(self):
        for fold in range(3):
            p=policy(); p.validate(); command=b.fixed_systemd_command(p,run_id='a'*32,fold_idx=fold)
            self.assertEqual(command,b.fixed_systemd_command(p,run_id='a'*32,fold_idx=fold))
            self.assertIn(f'--unit=vixana-stage2-{"a"*32}-f{fold}.service',command)
            self.assertEqual(command[-1],str(b.PROTECTED_RUN_PARENT/('a'*32)/'worker-output'/f'fold_{fold}_response.json'))
            self.assertEqual(command[-3],str(b.PROTECTED_RUN_PARENT/('a'*32)/'input'/f'fold_{fold}_request.json'))
            self.assertEqual(str(b.fixed_gate_socket('a'*32,fold)),f'/run/vixana-stage2/gates/{"a"*32}-f{fold}.sock')
            self.assertFalse(p.enabled)

    def test_resource_and_isolation_bytes(self):
        command=b.fixed_systemd_command(policy(),run_id='a'*32,fold_idx=0)
        for item in ('--property=Slice=vixana-stage2.slice','--property=MemoryMax=805306368','--property=MemorySwapMax=0',
                     '--property=TasksMax=16','--property=CPUQuota=100%', '--property=RuntimeMaxSec=60',
                     '--property=KillMode=control-group','--property=NoNewPrivileges=yes',
                     '--property=ProtectControlGroups=yes','--property=ProtectSystem=strict',
                     '--property=PrivateNetwork=yes','--property=RestrictAddressFamilies=AF_UNIX',
                     '--property=User=102','--property=Group=102',
                     '--setenv=OPENBLAS_NUM_THREADS=1','--setenv=OMP_NUM_THREADS=1','--setenv=MKL_NUM_THREADS=1'):
            with self.subTest(item=item):self.assertIn(item,command)
        self.assertEqual(command[0],'/usr/bin/systemd-run')
        self.assertTrue(any('backend.automl.v6.stage2_worker_child' in part for part in command))
        self.assertFalse(any('/bin/sh' in part or '--uid=' in part for part in command))
        self.assertIn('-I',command);self.assertIn('-B',command)
        self.assertEqual(r.STAGE2_AGGREGATE_MEMORY_BYTES,1024**3)
        self.assertEqual(r.STAGE2_TOTAL_DEADLINE_SECONDS,210.)

    def test_proposed_first_fold_thresholds_preserved_as_data(self):
        self.assertEqual(r.STAGE2_FIRST_FOLD_WORKER_STOP_BYTES,644245094)
        self.assertEqual(r.STAGE2_FIRST_FOLD_AGGREGATE_STOP_BYTES,858993459)
        self.assertEqual(r.STAGE2_FIRST_FOLD_WALL_STOP_SECONDS,48.0)

    def test_run_and_fold_injection_refused(self):
        for run in ('../escape','a'*31,'A'*32,1,None,'a'*32+'\n'):
            with self.subTest(run=run),self.assertRaises(PermissionError):b.fixed_unit_name(run,0)
        for fold in (-1,3,True,1.0,'1'):
            with self.subTest(fold=fold),self.assertRaises(PermissionError):b.fixed_gate_socket('a'*32,fold)

    def test_uid_types_distinctness_and_root_refused(self):
        for field in ('supervisor_uid','supervisor_gid','worker_uid','worker_gid','owner_uid'):
            for value in (0,-1,True,1.5):
                with self.subTest(field=field,value=value),self.assertRaises(PermissionError):replace(policy(),**{field:value}).validate()
        with self.assertRaises(PermissionError):replace(policy(),worker_uid=101).validate()
        with self.assertRaises(PermissionError):replace(policy(),enabled=1).validate()

    def test_all_frozen_digest_fields(self):
        for field in ('supervisor_public_key_hex','source_manifest_sha256','dependency_lock_sha256','deployed_python_sha256','activation_digest'):
            with self.subTest(field=field),self.assertRaises(PermissionError):replace(policy(),**{field:'A'*64}).validate()
        for folds in ((),('a'*64,),['a'*64]*3,('a'*64,'b'*64,'bad')):
            with self.subTest(folds=folds),self.assertRaises(PermissionError):replace(policy(),fold_plan_digests=folds).validate()

    def test_fixed_paths_cannot_be_redirected(self):
        from pathlib import Path
        for field in ('deployed_source_root','deployed_python','protected_run_parent','supervisor_inbox','broker_journal'):
            for path in (Path('/tmp/substitute'),Path('../relative'),'invalid'):
                with self.subTest(field=field,path=path),self.assertRaises(PermissionError):replace(policy(),**{field:path}).validate()

    def test_module_contains_no_submission_or_verifier_api(self):
        for name in ('verify_broker_request','verify_protected_launch','subprocess','socket','Ed25519PublicKey'):
            self.assertFalse(hasattr(b,name))
