"""R15/R16 release-engine fixture tests; synthetic Git and temporary paths only.

The historical OS probe class is excluded: it is a separate host-context gate.
"""
import copy
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest
from unittest import mock
from tools.release_engineering import release_engine as r
from tools.release_engineering import dependency_audit, custody_policy

class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='vixana-r15-fixture-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.repo = self.base / 'objects'; self.repo.mkdir()
        def git(*args):
            return subprocess.run(['git', '-C', str(self.repo), *args], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode().strip()
        self.git = git
        git('init', '-q'); git('config', 'user.name', 'Fixture'); git('config', 'user.email', 'fixture@example.invalid')
        (self.repo / 'base.txt').write_text('parent\n')
        git('add', 'base.txt'); git('commit', '-qm', 'parent')
        parent = git('rev-parse', 'HEAD')
        (self.repo / 'backend').mkdir()
        (self.repo / 'backend' / 'one.py').write_text('print("fixture only")\n')
        (self.repo / 'backend' / 'run.sh').write_text('#!/bin/sh\nexit 0\n')
        os.chmod(self.repo / 'backend' / 'run.sh', 0o755)
        git('add', 'backend/one.py', 'backend/run.sh'); git('commit', '-qm', 'accepted fixture')
        commit = git('rev-parse', 'HEAD'); tree = git('rev-parse', 'HEAD^{tree}')
        rows = []
        for raw in subprocess.run(['git', '-C', str(self.repo), 'ls-tree', '-r', '-z', 'HEAD'], check=True, stdout=subprocess.PIPE).stdout.split(b'\0'):
            if not raw: continue
            meta, name = raw.split(b'\t', 1); mode, kind, oid = meta.split(b' ')
            path = name.decode(); data = (self.repo / path).read_bytes()
            rows.append({'path': path, 'mode': mode.decode(), 'blob': oid.decode(), 'sha256': r.digest(data)})
        expected = {x['path']: x for x in rows}
        selected = {p: expected[p] for p in ('backend/one.py', 'backend/run.sh')}
        self.spec = {'commit': commit, 'parent': parent, 'tree': tree, 'candidate_tree': r.tree_oid(selected),
                     'candidate_count': 2, 'files': [{'path': p, 'git_mode': x['mode'], 'git_blob_sha': x['blob'], 'sha256': x['sha256']} for p, x in selected.items()]}
        self.att = {'commit': commit, 'tree': tree, 'files': rows}
        self.staging_parent = self.base / 'staging'; self.staging_parent.mkdir()
        self.releases_parent = self.base / 'releases'; self.releases_parent.mkdir()
        self.release_id = commit + '-' + tree
    def build(self): return r.build(self.repo, self.staging_parent, 'stage1', self.spec, self.att, pinned=False)
    def adopt(self, hook=None): return r.adopt(self.staging_parent / 'stage1', self.releases_parent, self.release_id, self.spec, self.att, pinned=False, hook=hook)
    def test_end_to_end_and_receipt(self):
        b = self.build(); a = self.adopt(); expected = r.contract(self.spec, self.att, pinned=False)
        self.assertEqual(a['file_count'], 3)
        self.assertEqual(r.attest(self.releases_parent / self.release_id, expected)['source_tree'], self.spec['tree'])
        package = r.receipt(self.spec, b, a)
        self.assertEqual(r.verify_receipt(package, self.releases_parent / self.release_id, self.spec, self.att, pinned=False)['state'], 'SOURCE_RECEIPT_RECONCILED__SELECTION_NOT_AUTHORIZED')
    def test_wrong_commit(self):
        s = dict(self.spec, commit='0'*40)
        with self.assertRaises(r.Rejected): r.build(self.repo, self.staging_parent, 'bad', s, self.att, pinned=False)
        self.assertFalse((self.staging_parent / 'bad').exists())
    def test_wrong_tree(self):
        s = dict(self.spec, tree='0'*40)
        with self.assertRaises(r.Rejected): r.build(self.repo, self.staging_parent, 'bad', s, self.att, pinned=False)
    def test_wrong_parent(self):
        s = dict(self.spec, parent='0'*40)
        with self.assertRaises(r.Rejected): r.build(self.repo, self.staging_parent, 'bad', s, self.att, pinned=False)
    def test_wrong_candidate_tree(self):
        s = dict(self.spec, candidate_tree='0'*40)
        with self.assertRaises(r.Rejected): r.contract(s, self.att, pinned=False)
    def test_altered_manifest(self):
        a = copy.deepcopy(self.att); a['files'][0]['sha256'] = '0'*64
        self.build()
        with self.assertRaises(r.Rejected): r.adopt(self.staging_parent/'stage1', self.releases_parent, self.release_id, self.spec, a, pinned=False)
    def test_missing_git_object(self):
        oid = next(x['blob'] for x in self.att['files'] if x['path'] == 'backend/one.py')
        obj = self.repo/'.git'/'objects'/oid[:2]/oid[2:]
        obj.unlink()
        with self.assertRaises(r.Rejected): self.build()
        self.assertTrue((self.staging_parent/'stage1').exists())
    def test_interrupted_build_retains_partial_stage(self):
        def hook(event, path):
            if event == 'before_object' and path == 'backend/one.py': raise OSError('synthetic interruption')
        with self.assertRaises(OSError): r.build(self.repo,self.staging_parent,'interrupted',self.spec,self.att,pinned=False,hook=hook)
        self.assertTrue((self.staging_parent/'interrupted').exists())
        with self.assertRaises(FileExistsError): r.build(self.repo,self.staging_parent,'interrupted',self.spec,self.att,pinned=False)
    def test_malicious_path(self):
        a = copy.deepcopy(self.att); a['files'][0]['path'] = '../escape'
        with self.assertRaises(r.Rejected): r.contract(self.spec, a, pinned=False)
    def test_forbidden_secret_path(self):
        a = copy.deepcopy(self.att); a['files'][0]['path'] = 'artifacts/.trial_authority.key'
        with self.assertRaises(r.Rejected): r.contract(self.spec, a, pinned=False)
    def test_repeated_build_retains_first(self):
        self.build()
        before = (self.staging_parent/'stage1'/'backend'/'one.py').read_bytes()
        with self.assertRaises(FileExistsError): self.build()
        self.assertEqual((self.staging_parent/'stage1'/'backend'/'one.py').read_bytes(), before)
    def test_extra_staging_file(self):
        self.build(); (self.staging_parent/'stage1'/'extra').write_text('bad')
        with self.assertRaises(r.Rejected): self.adopt()
        self.assertFalse((self.releases_parent/self.release_id).exists())
    def test_missing_staging_file(self):
        self.build(); (self.staging_parent/'stage1'/'backend'/'one.py').unlink()
        with self.assertRaises(r.Rejected): self.adopt()
        self.assertFalse((self.releases_parent/self.release_id).exists())
    def test_wrong_staging_mode(self):
        self.build(); (self.staging_parent/'stage1'/'backend'/'run.sh').chmod(0o644)
        with self.assertRaises(r.Rejected): self.adopt()
    def test_directory_symlink_substitution(self):
        self.build(); root=self.staging_parent/'stage1'; shutil.rmtree(root/'backend'); (root/'backend').symlink_to(self.repo/'backend')
        with self.assertRaises(r.Rejected): self.adopt()
    def test_symlink_substitution(self):
        self.build(); f=self.staging_parent/'stage1'/'backend'/'one.py'; f.unlink(); f.symlink_to(self.repo/'backend'/'one.py')
        with self.assertRaises(r.Rejected): self.adopt()
    def test_hardlink_substitution(self):
        self.build(); f=self.staging_parent/'stage1'/'backend'/'one.py'; os.link(f, self.base/'other-link')
        with self.assertRaises(r.Rejected): self.adopt()
    def test_source_changed_after_precheck(self):
        self.build()
        def hook(event, path):
            if event == 'before_file' and path == 'backend/one.py':
                (self.staging_parent/'stage1'/path).write_text('changed')
        with self.assertRaises(r.Rejected): self.adopt(hook)
        self.assertTrue((self.releases_parent/self.release_id).exists())
    def test_source_changed_during_copy(self):
        self.build()
        def hook(event, path):
            if event == 'before_write' and path == 'backend/one.py':
                (self.staging_parent/'stage1'/path).write_text('changed')
        with self.assertRaises(r.Rejected): self.adopt(hook)
        self.assertTrue((self.releases_parent/self.release_id).exists())
    def test_interrupted_adoption_retained(self):
        self.build()
        def hook(event, path):
            if event == 'before_file' and path == 'backend/one.py': raise OSError('synthetic interruption')
        with self.assertRaises(OSError): self.adopt(hook)
        self.assertTrue((self.releases_parent/self.release_id).exists())
        with self.assertRaises(FileExistsError): self.adopt()
    def test_existing_destination_preserved(self):
        self.build(); target=self.releases_parent/self.release_id; target.mkdir(); (target/'sentinel').write_text('keep')
        with self.assertRaises(FileExistsError): self.adopt()
        self.assertEqual((target/'sentinel').read_text(), 'keep')
    def test_fsync_failure_retains_partial(self):
        self.build()
        with mock.patch.object(r.os, 'fsync', side_effect=OSError('synthetic fsync')):
            with self.assertRaises(OSError): self.adopt()
        self.assertTrue((self.releases_parent/self.release_id).exists())
    def test_write_failure_retains_partial(self):
        self.build()
        with mock.patch.object(r,'_write_all',side_effect=OSError('synthetic disk full')):
            with self.assertRaises(OSError): self.adopt()
        self.assertTrue((self.releases_parent/self.release_id).exists())
    def test_release_mutation_before_final_attestation(self):
        self.build()
        def hook(event, path):
            if event == 'before_attest': (self.releases_parent/self.release_id/'backend'/'one.py').write_text('wrong')
        with self.assertRaises(r.Rejected): self.adopt(hook)
        self.assertTrue((self.releases_parent/self.release_id).exists())
    def test_modified_release_detected(self):
        b=self.build(); a=self.adopt(); p=self.releases_parent/self.release_id/'backend'/'one.py'; p.write_text('tampered')
        with self.assertRaises(r.Rejected): r.verify_receipt(r.receipt(self.spec,b,a), self.releases_parent/self.release_id,self.spec,self.att,pinned=False)
    def test_mode_drift_detected(self):
        self.build(); self.adopt(); p=self.releases_parent/self.release_id/'backend'/'run.sh'; p.chmod(0o644)
        with self.assertRaises(r.Rejected): r.attest(self.releases_parent/self.release_id,r.contract(self.spec,self.att,pinned=False))
    def test_receipt_tamper_detected(self):
        b=self.build(); a=self.adopt(); package=r.receipt(self.spec,b,a); package['receipt']['tree']='0'*40
        with self.assertRaises(r.Rejected): r.verify_receipt(package,self.releases_parent/self.release_id,self.spec,self.att,pinned=False)
    def test_receipt_state_forgery_detected_after_rehash(self):
        b=self.build(); a=self.adopt(); package=r.receipt(self.spec,b,a)
        package['receipt']['selection']='ACTIVE'; package['receipt_sha256']=r.sha_json(package['receipt'])
        with self.assertRaises(r.Rejected): r.verify_receipt(package,self.releases_parent/self.release_id,self.spec,self.att,pinned=False)
    def test_cross_release_substitution(self):
        b=self.build(); a=self.adopt(); package=r.receipt(self.spec,b,a)
        other=self.releases_parent/'other'; shutil.copytree(self.releases_parent/self.release_id,other)
        with self.assertRaises(r.Rejected): r.verify_receipt(package,other,self.spec,self.att,pinned=False)
    def test_disposable_seal_is_observable_but_not_custody(self):
        self.build(); self.adopt(); expected=r.contract(self.spec,self.att,pinned=False)
        result=r.seal_disposable(self.releases_parent/self.release_id,expected)
        self.assertEqual(result['file_count'],3)
        self.assertEqual(stat.S_IMODE((self.releases_parent/self.release_id/'backend'/'run.sh').stat().st_mode),0o555)
        # Same owner can chmod; this is intentionally not a runtime UID boundary.
        os.chmod(self.releases_parent/self.release_id/'backend'/'one.py',0o644)
        with self.assertRaises(r.Rejected): r.attest(self.releases_parent/self.release_id,expected,sealed=True)
    def test_unexpected_directory(self):
        self.build(); self.adopt(); (self.releases_parent/self.release_id/'surprise').mkdir()
        with self.assertRaises(r.Rejected): r.attest(self.releases_parent/self.release_id,r.contract(self.spec,self.att,pinned=False))
    def test_release_hardlink_detected(self):
        self.build(); self.adopt(); root=self.releases_parent/self.release_id
        os.link(root/'backend'/'one.py',self.base/'outside-hardlink')
        with self.assertRaises(r.Rejected): r.attest(root,r.contract(self.spec,self.att,pinned=False))
    def test_object_build_preserves_unrelated_worktree_and_git_admin(self):
        unrelated=self.repo/'unrelated.txt'; unrelated.write_text('user content')
        before=(unrelated.read_bytes(), (self.repo/'.git'/'index').read_bytes(), self.git('rev-parse','HEAD'))
        self.build()
        after=(unrelated.read_bytes(), (self.repo/'.git'/'index').read_bytes(), self.git('rev-parse','HEAD'))
        self.assertEqual(before,after)
    def test_production_pins_reject_fixture(self):
        with self.assertRaises(r.Rejected): r.contract(self.spec,self.att,pinned=True)
    def test_protected_repository_destination_refused(self):
        with mock.patch.object(r,'PROTECTED_REPO',self.base):
            with self.assertRaises(r.Rejected): self.build()
        self.assertFalse((self.staging_parent/'stage1').exists())
        self.build()
        with mock.patch.object(r,'PROTECTED_REPO',self.base):
            with self.assertRaises(r.Rejected): self.adopt()
        self.assertFalse((self.releases_parent/self.release_id).exists())
    def test_static_audit_matches_attested_bytes_without_import(self):
        self.build(); expected={x['path']:x for x in self.att['files']}
        module=expected['backend/one.py']; requirement=expected['base.txt']
        matrix={'module_count':1,'classification_counts':{'UNKNOWN_REQUIRES_EVIDENCE':1},
                'modules':{'backend.one':{'path':'backend/one.py','sha256':module['sha256'],'classification':'UNKNOWN_REQUIRES_EVIDENCE',
                    'dynamic_imports':[],'top_level_sensitive_calls':['print'],'import_time_environment_write':False,'external_import_roots':[]}},
                'declared_dependencies':{'base.txt':{'sha256':requirement['sha256'],'count':1,'unpinned':1}}}
        result=dependency_audit.audit(self.staging_parent/'stage1',self.spec,self.att,matrix,required_count=1,dependency_files=('base.txt',),pinned=False)
        self.assertEqual(result['module_count'],1)
        matrix['modules']['backend.one']['sha256']='0'*64
        with self.assertRaises(r.Rejected): dependency_audit.audit(self.staging_parent/'stage1',self.spec,self.att,matrix,required_count=1,dependency_files=('base.txt',),pinned=False)
    def test_custody_policy_observation_and_acl_drift(self):
        self.build(); self.adopt(); root=self.releases_parent/self.release_id
        expected=r.contract(self.spec,self.att,pinned=False)
        for path, st in r._actual_paths(root).items():
            if stat.S_ISDIR(st.st_mode): os.chmod(root/path,0o750)
        os.chmod(root,0o750)
        report=custody_policy.inspect(root,expected,owner_uid=os.getuid(),read_gid=os.getgid())
        self.assertFalse(report['production_custody_demonstrated'])
        target=root/'backend'/'one.py'
        if shutil.which('setfacl') is None:
            self.skipTest('setfacl unavailable; ACL drift not independently exercised')
        try:
            acl=subprocess.run(['setfacl','-m','u:65534:r--',str(target)],
                               capture_output=True,text=True)
        except OSError as exc:
            self.skipTest(f'setfacl cannot execute: {type(exc).__name__}')
        if acl.returncode:
            self.skipTest('setfacl or filesystem ACL unavailable; ACL drift not exercised')
        with self.assertRaises(r.Rejected): custody_policy.inspect(root,expected,owner_uid=os.getuid(),read_gid=os.getgid())


if __name__ == "__main__":
    unittest.main()
