import copy
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import unittest
from unittest import mock
import datetime as dt

from tools.release_engineering import release_engine as r
from tools.release_engineering import r16_authorization
from tools.release_engineering import r16_install
from tools.release_engineering import r16_policy
from tools.release_engineering import r16_readback
from tools.release_engineering import r16_os_denial
from tools.release_engineering import r16_offline_verify
from tools.release_engineering import r16_account_gate
from . import test_r30_release_engineering as r15_tests
from . import test_r30_decision_validator as r14_tests
from tools.release_engineering import decision_validator as r14


class R16PolicyTests(unittest.TestCase):
    setUp = r15_tests.PipelineTests.setUp
    build = r15_tests.PipelineTests.build
    adopt = r15_tests.PipelineTests.adopt

    def test_integrated_transfer_policy_independent_readback(self):
        self.build()
        result = r16_install.rehearse_install(self.staging_parent/'stage1', self.releases_parent,
                                               self.spec, self.att, owner_uid=os.getuid(), read_gid=os.getgid())
        self.assertEqual(result['independent_readback']['file_count'], 3)
        self.assertFalse(result['host_custody_qualified'])
        self.assertFalse(result['selected'])
        root = self.releases_parent / self.release_id
        self.assertEqual(stat.S_IMODE(root.stat().st_mode), 0o750)
        self.assertEqual(stat.S_IMODE((root/'backend'/'run.sh').stat().st_mode), 0o755)

    def test_no_host_permit_rejected(self):
        self.build()
        with self.assertRaises(r.Rejected):
            r16_install.install_host_candidate(self.staging_parent/'stage1', self.spec, self.att, permit=None)
        self.assertFalse((self.releases_parent/self.release_id).exists())

    def test_rehearsal_rejects_live_and_protected_paths_before_write(self):
        for path in ('/var/lib/vixana/releases/unused', '/home/shady/Vixana-V6-automl/unused'):
            with self.assertRaises(r.Rejected):
                r16_policy.rehearse(path, {}, owner_uid=os.getuid(), read_gid=os.getgid())

    def test_policy_interruption_quarantines_candidate(self):
        self.build(); self.adopt()
        root = self.releases_parent/self.release_id
        expected = r.contract(self.spec,self.att,pinned=False)
        def interrupt(event, path):
            if event == 'before_directory' and path == 'backend':
                raise OSError('synthetic power loss before policy completion')
        with self.assertRaises(OSError):
            r16_policy.rehearse(root, expected, owner_uid=os.getuid(), read_gid=os.getgid(),hook=interrupt)
        self.assertTrue(root.exists())
        with self.assertRaises(FileExistsError): self.adopt()

    def test_policy_rejects_extra_file(self):
        self.build(); self.adopt()
        root = self.releases_parent/self.release_id
        (root/'unexpected').write_text('preserve')
        with self.assertRaises(r.Rejected):
            r16_policy.rehearse(root,r.contract(self.spec,self.att,pinned=False),owner_uid=os.getuid(),read_gid=os.getgid())
        self.assertEqual((root/'unexpected').read_text(),'preserve')

    def test_selinux_label_failure_retains_unselected_candidate(self):
        self.build(); self.adopt(); root=self.releases_parent/self.release_id
        with mock.patch.object(r16_policy.os,'setxattr',side_effect=OSError('synthetic label failure')):
            with self.assertRaises(OSError):
                r16_policy.rehearse(root,r.contract(self.spec,self.att,pinned=False),
                                     owner_uid=os.getuid(),read_gid=os.getgid(),
                                     selinux_label='synthetic_u:object_r:synthetic_t:s0')
        self.assertTrue(root.exists())
        with self.assertRaises(FileExistsError): self.adopt()

    def test_independent_readback_detects_source_change(self):
        self.build(); self.adopt(); root=self.releases_parent/self.release_id
        r16_policy.rehearse(root,r.contract(self.spec,self.att,pinned=False),owner_uid=os.getuid(),read_gid=os.getgid())
        (root/'backend'/'one.py').write_text('changed')
        with self.assertRaises(r.Rejected):
            r16_readback.readback(root,self.spec,self.att,owner_uid=os.getuid(),read_gid=os.getgid(),pinned=False)

    def test_independent_readback_detects_mode_and_extra_path(self):
        self.build(); self.adopt(); root=self.releases_parent/self.release_id
        r16_policy.rehearse(root,r.contract(self.spec,self.att,pinned=False),owner_uid=os.getuid(),read_gid=os.getgid())
        (root/'backend'/'run.sh').chmod(0o644)
        with self.assertRaises(r.Rejected):
            r16_readback.readback(root,self.spec,self.att,owner_uid=os.getuid(),read_gid=os.getgid(),pinned=False)
        (root/'backend'/'run.sh').chmod(0o755)
        (root/'outside').write_text('not accepted')
        with self.assertRaises(r.Rejected):
            r16_readback.readback(root,self.spec,self.att,owner_uid=os.getuid(),read_gid=os.getgid(),pinned=False)

    def test_independent_readback_detects_symlink(self):
        self.build(); self.adopt(); root=self.releases_parent/self.release_id
        r16_policy.rehearse(root,r.contract(self.spec,self.att,pinned=False),owner_uid=os.getuid(),read_gid=os.getgid())
        (root/'backend'/'one.py').unlink()
        (root/'backend'/'one.py').symlink_to(self.repo/'backend'/'one.py')
        with self.assertRaises((OSError,r.Rejected)):
            r16_readback.readback(root,self.spec,self.att,owner_uid=os.getuid(),read_gid=os.getgid(),pinned=False)

    def test_acl_rejected_and_preserved(self):
        if not shutil.which('setfacl'):
            self.skipTest('setfacl unavailable')
        self.build(); self.adopt(); root=self.releases_parent/self.release_id
        target=root/'backend'/'one.py'
        p=subprocess.run(['setfacl','-m',f'u:{os.getuid()}:r--',str(target)],capture_output=True,text=True)
        if p.returncode:
            self.skipTest('filesystem ACL unavailable: '+p.stderr[:120])
        with self.assertRaises(r.Rejected):
            r16_policy.rehearse(root,r.contract(self.spec,self.att,pinned=False),owner_uid=os.getuid(),read_gid=os.getgid())
        self.assertTrue(target.exists())

    def test_ancestor_dac_reports_not_os_denial(self):
        self.build(); self.adopt(); root=self.releases_parent/self.release_id
        r16_policy.rehearse(root,r.contract(self.spec,self.att,pinned=False),owner_uid=os.getuid(),read_gid=os.getgid())
        observation=r16_readback.ancestor_policy(root,owner_uid=os.getuid(),runtime_groups={os.getgid()},stop=self.releases_parent)
        self.assertFalse(observation['syscall_denial_checked'])

    def test_ancestor_rejects_runtime_group_write(self):
        self.build(); self.adopt(); root=self.releases_parent/self.release_id
        r16_policy.rehearse(root,r.contract(self.spec,self.att,pinned=False),owner_uid=os.getuid(),read_gid=os.getgid())
        self.releases_parent.chmod(0o770)
        with self.assertRaises(r.Rejected):
            r16_readback.ancestor_policy(root,owner_uid=os.getuid(),
                                         runtime_groups={os.getgid()},stop=self.releases_parent)

    def test_untrusted_verifier_rejected_before_host_action(self):
        class SelfDeclared:
            production_trust_anchor=False
        with self.assertRaises(r.Rejected):
            r16_authorization.authorize_installation({}, {}, SelfDeclared())

    def test_kernel_denial_fixture_or_explicit_unavailable(self):
        result = r16_os_denial.run()
        if result['state'] == 'UNAVAILABLE':
            self.skipTest(result['reason'])
        self.assertEqual(len(result['cases']), 6)
        self.assertTrue(all(x['state'] == 'OS_DENIED' for x in result['cases']))
        self.assertFalse(result['service_identity_checked'])

    def test_repeated_integrated_install_preserves_first(self):
        self.build()
        first=r16_install.rehearse_install(self.staging_parent/'stage1',self.releases_parent,self.spec,self.att,
                                            owner_uid=os.getuid(),read_gid=os.getgid())
        before=(self.releases_parent/self.release_id/'backend'/'one.py').read_bytes()
        with self.assertRaises(FileExistsError):
            r16_install.rehearse_install(self.staging_parent/'stage1',self.releases_parent,self.spec,self.att,
                                           owner_uid=os.getuid(),read_gid=os.getgid())
        self.assertEqual((self.releases_parent/self.release_id/'backend'/'one.py').read_bytes(),before)


class SyntheticAuthorizationTests(unittest.TestCase):
    def fixture(self):
        document = r14_tests.proposed()
        start = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)
        end = start + dt.timedelta(minutes=30)
        document['scope']['installation_experiment_window'] = {'start': start.isoformat(), 'end': end.isoformat()}
        r14_tests.bind(document)
        nss = r14_tests.FakeNSS(True)
        scope = r14.digest_scope(document)
        release_id=document['accepted_source']['commit']+'-'+document['accepted_source']['merged_tree']
        path='/var/lib/vixana/releases/'+release_id
        order={'action':r16_authorization.ACTION,'release_id':release_id,'release_path':path,
               'scope_sha256':scope,'post_creation_receipt_ref':'synthetic-post-receipt',
               'administrator_principal_id':'admin-id','reviewer_principal_id':'reviewer-id',
               'selinux_label':'system_u:object_r:synthetic_t:s0','read_only_source_channel':'fixture-only',
               'approved_host_paths':document['scope']['allowed_host_paths'],
               'failure_policy':'QUARANTINE_NO_AUTO_CLEANUP'}
        class FixtureVerifier(r14_tests.FakeVerifier):
            production_trust_anchor=True  # Synthetic test flag; never a production adapter.
            revoked=False
            wrong_binding=False
            def verify_installation_order(self, value):
                return {'authenticated':True,'action':value['action'],'scope_sha256':value['scope_sha256'],
                        'release_path':value['release_path'],'administrator_principal_id':'admin-id',
                        'reviewer_principal_id':'reviewer-id','host_identity':'synthetic-host',
                        'approved_window_start':document['scope']['installation_experiment_window']['start'],
                        'approved_window_end':document['scope']['installation_experiment_window']['end']}
            def verify_gate_receipt(self, ref):
                return {'authenticated':True,'state':'POST_CREATION_NSS_VERIFIED_HOST_POLICY_PENDING',
                        'scope_sha256':scope,'host_identity':'synthetic-host',
                        'checked_at':(start-dt.timedelta(minutes=1)).isoformat(),
                        'nss_mapping_sha256':r16_authorization._current_nss(document,nss)}
            def verify_live_installation(self, order_hash, nonce, phase):
                checked=r16_authorization._utcnow()
                return {'authenticated':True,'revoked':self.revoked,'scope_sha256':scope,
                        'order_sha256':'0'*64 if self.wrong_binding else order_hash,
                        'host_identity':'synthetic-host','nonce':nonce,'phase':phase,
                        'checked_at':checked.isoformat(),
                        'valid_until':(checked+dt.timedelta(seconds=30)).isoformat()}
        return document,order,FixtureVerifier(),nss

    def authorize(self,document,order,verifier,nss):
        with mock.patch.object(r16_authorization.os,'geteuid',return_value=0), \
             mock.patch.object(r16_authorization.socket,'getfqdn',return_value='synthetic-host'):
            return r16_authorization.authorize_installation(document,order,verifier,nss=nss)

    def test_synthetic_host_gate_checks_order_and_post_gate(self):
        document,order,verifier,nss=self.fixture()
        permit=self.authorize(document,order,verifier,nss)
        self.assertEqual(permit.release_path,order['release_path'])

    def test_host_gate_rejects_order_path_change(self):
        document,order,verifier,nss=self.fixture()
        order['release_path']='/var/lib/vixana/releases/other'
        with self.assertRaises(r14.Invalid): self.authorize(document,order,verifier,nss)

    def test_host_gate_rejects_current_group_drift(self):
        document,order,verifier,nss=self.fixture()
        nss.memberships['vixana-runtime-r14']={2002}
        with self.assertRaises(r14.Invalid): self.authorize(document,order,verifier,nss)

    def test_host_gate_rejects_untrusted_change_order(self):
        document,order,verifier,nss=self.fixture()
        original=verifier.verify_installation_order
        def reject(value):
            result=original(value); result['authenticated']=False; return result
        verifier.verify_installation_order=reject
        with self.assertRaises(r14.Invalid): self.authorize(document,order,verifier,nss)

    def test_host_gate_rejects_replayed_nss_receipt(self):
        document,order,verifier,nss=self.fixture()
        original=verifier.verify_gate_receipt
        def old(value):
            result=original(value); result['nss_mapping_sha256']='0'*64; return result
        verifier.verify_gate_receipt=old
        with self.assertRaises(r14.Invalid): self.authorize(document,order,verifier,nss)

    def test_permit_expires_before_first_host_mutation(self):
        document,order,verifier,nss=self.fixture()
        permit=self.authorize(document,order,verifier,nss)
        late=permit.expires_at+dt.timedelta(seconds=1)
        with mock.patch.object(r16_authorization,'_utcnow',return_value=late), \
             mock.patch.object(r16_authorization.os,'geteuid',return_value=0):
            with self.assertRaises(r.Rejected):
                r16_install.install_host_candidate('/var/lib/vixana/staging/absent',{}, {},permit=permit)
        self.assertEqual(permit._state,'ISSUED')

    def test_live_revocation_stops_active_permit(self):
        document,order,verifier,nss=self.fixture()
        permit=self.authorize(document,order,verifier,nss)
        with mock.patch.object(r16_authorization.os,'geteuid',return_value=0), \
             mock.patch.object(r16_authorization.socket,'getfqdn',return_value='synthetic-host'):
            permit.begin()
            verifier.revoked=True
            with self.assertRaises(r14.Invalid): permit.revalidate()
            permit.finish()
            with self.assertRaises(r.Rejected): permit.begin()

    def test_revocation_before_first_host_write_rejected(self):
        document,order,verifier,nss=self.fixture()
        permit=self.authorize(document,order,verifier,nss)
        verifier.revoked=True
        with mock.patch.object(r16_authorization.os,'geteuid',return_value=0), \
             mock.patch.object(r16_authorization.socket,'getfqdn',return_value='synthetic-host'):
            with self.assertRaises(r14.Invalid):
                r16_install.install_host_candidate('/var/lib/vixana/staging/absent',{}, {},permit=permit)
        self.assertEqual(permit._state,'ISSUED')

    def test_live_proof_order_binding_checked_each_time(self):
        document,order,verifier,nss=self.fixture()
        permit=self.authorize(document,order,verifier,nss)
        with mock.patch.object(r16_authorization.os,'geteuid',return_value=0), \
             mock.patch.object(r16_authorization.socket,'getfqdn',return_value='synthetic-host'):
            permit.begin()
            verifier.wrong_binding=True
            with self.assertRaises(r14.Invalid): permit.revalidate()
            permit.finish()

    def test_active_permit_expiry_stops_continuation(self):
        document,order,verifier,nss=self.fixture()
        permit=self.authorize(document,order,verifier,nss)
        with mock.patch.object(r16_authorization.os,'geteuid',return_value=0), \
             mock.patch.object(r16_authorization.socket,'getfqdn',return_value='synthetic-host'):
            permit.begin()
            late=permit.expires_at+dt.timedelta(seconds=1)
            with mock.patch.object(r16_authorization,'_utcnow',return_value=late):
                with self.assertRaises(r.Rejected): permit.revalidate()
            permit.finish()

    def test_nss_group_drift_stops_active_permit(self):
        document,order,verifier,nss=self.fixture()
        permit=self.authorize(document,order,verifier,nss)
        with mock.patch.object(r16_authorization.os,'geteuid',return_value=0), \
             mock.patch.object(r16_authorization.socket,'getfqdn',return_value='synthetic-host'):
            permit.begin()
            nss.memberships['vixana-runtime-r14']={2002}
            with self.assertRaises(r14.Invalid): permit.revalidate()
            permit.finish()

    def test_policy_entry_rejects_inactive_permit_before_path_use(self):
        document,order,verifier,nss=self.fixture()
        permit=self.authorize(document,order,verifier,nss)
        with self.assertRaises(r.Rejected):
            r16_policy.apply_host_authorized('/var/lib/vixana/releases/absent',{},
                owner_uid=0,read_gid=permit.runtime_read_gid,
                selinux_label=permit.selinux_label,authorization=permit)

    def test_before_create_release_hook_prevents_first_write(self):
        fixture=r15_tests.PipelineTests('test_end_to_end_and_receipt')
        fixture.setUp()
        try:
            fixture.build()
            def refuse(event,path):
                if event=='before_create_release': raise r.Rejected('expired external order')
            with self.assertRaises(r.Rejected):
                r.adopt(fixture.staging_parent/'stage1',fixture.releases_parent,
                        fixture.release_id,fixture.spec,fixture.att,pinned=False,hook=refuse)
            self.assertFalse((fixture.releases_parent/fixture.release_id).exists())
        finally:
            fixture.doCleanups()

    def test_copy_chunk_hook_can_quarantine_partial_candidate(self):
        fixture=r15_tests.PipelineTests('test_end_to_end_and_receipt')
        fixture.setUp()
        try:
            fixture.build()
            def refuse(event,path):
                if event=='before_chunk': raise r.Rejected('revoked during transfer')
            with self.assertRaises(r.Rejected):
                r.adopt(fixture.staging_parent/'stage1',fixture.releases_parent,
                        fixture.release_id,fixture.spec,fixture.att,pinned=False,hook=refuse)
            self.assertTrue((fixture.releases_parent/fixture.release_id).is_dir())
        finally:
            fixture.doCleanups()


class SyntheticAccountGateTests(unittest.TestCase):
    def test_precreation_order_is_review_only(self):
        decision=r14_tests.proposed()
        now=r14_tests.NOW
        scope=r14.digest_scope(decision)
        start=(now+dt.timedelta(hours=1)).isoformat()
        end=(now+dt.timedelta(hours=2)).isoformat()
        order={'action':r16_account_gate.ACTION,'scope_sha256':scope,'host_identity':'synthetic-host',
               'accounts_and_groups':{key:decision['identities'][key] for key in ('builder','runtime','runtime_read_group')},
               'administrator_principal_id':'admin-id','reviewer_principal_id':'reviewer-id',
               'start':start,'end':end,'failure_policy':'STOP_ON_COLLISION_NO_AUTO_CLEANUP'}
        class V(r14_tests.FakeVerifier):
            production_trust_anchor=True
            def verify_account_order(self, value):
                return {key:value[key] for key in ('action','scope_sha256','host_identity',
                  'administrator_principal_id','reviewer_principal_id','start','end')} | {'authenticated':True}
        with mock.patch.object(r16_account_gate.socket,'getfqdn',return_value='synthetic-host'):
            result=r16_account_gate.review(decision,order,V(),nss=r14_tests.FakeNSS(),now=now)
            self.assertFalse(result['host_mutation_performed'])
            order['accounts_and_groups']['builder']['uid']=0
            with self.assertRaises(r14.Invalid):
                r16_account_gate.review(decision,order,V(),nss=r14_tests.FakeNSS(),now=now)


if __name__ == '__main__': unittest.main()
