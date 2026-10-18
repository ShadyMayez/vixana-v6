"""Disposable file operations; cross-UID kernel observations are simulated.

No real worker, supervisor identity, ownership change or scientific acceptance.
"""
import hashlib
import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from tools.release_engineering import artifact_custody as a


class ArtifactCustodyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.source=self.root/'source';self.dest=self.root/'dest'
        self.source.mkdir(mode=0o700);self.dest.mkdir(mode=0o700)
        self.name='fold_0_predictions.json';self.path=self.source/self.name;self.path.write_bytes(b'{"synthetic":true}')
        self.supervisor=os.geteuid();self.worker=self.supervisor+1
        self.real_stat=os.fstat
        # Simulated roles affect metadata only; all IO remains same-UID fixtures.
        self.worker_inodes={self.source.stat().st_ino,self.path.stat().st_ino}
        self.private_dirs={self.source.stat().st_ino,self.dest.stat().st_ino}
        self.patch=patch.object(a.os,'fstat',side_effect=self.fake_stat);self.patch.start();self.addCleanup(self.patch.stop)

    def fake_stat(self,fd):
        info=self.real_stat(fd)
        values={key:getattr(info,key) for key in ('st_dev','st_ino','st_mode','st_uid','st_nlink','st_size','st_mtime_ns')}
        if info.st_ino in self.worker_inodes:values['st_uid']=self.worker
        elif stat.S_ISDIR(info.st_mode) and info.st_ino not in self.private_dirs:
            values['st_uid']=0;values['st_mode'] &= ~0o022
        return SimpleNamespace(**values)

    def ingest(self,**kw):
        return a.ingest_worker_artifact(staging_dir=self.source,accepted_dir=self.dest,name=self.name,
                                        worker_uid=self.worker,supervisor_uid=self.supervisor,**kw)

    def test_copies_and_independently_hashes_bounded_bytes(self):
        result=self.ingest();raw=self.path.read_bytes()
        self.assertEqual((self.dest/self.name).read_bytes(),raw)
        self.assertEqual(result,dict(name=self.name,sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw),status='COPIED_UNVERIFIED_SCIENCE'))
        self.assertEqual(stat.S_IMODE((self.dest/self.name).stat().st_mode),0o600)

    def test_collision_preserves_both_files_and_removes_temp(self):
        (self.dest/self.name).write_bytes(b'prior')
        with self.assertRaises(PermissionError):self.ingest()
        self.assertEqual((self.dest/self.name).read_bytes(),b'prior')
        self.assertEqual(list(self.dest.iterdir()),[self.dest/self.name])
        self.assertEqual(self.path.read_bytes(),b'{"synthetic":true}')

    def test_source_symlink_refused(self):
        self.path.unlink();self.path.symlink_to(self.dest/'victim')
        with self.assertRaises(OSError):self.ingest()
        self.assertEqual(list(self.dest.iterdir()),[])

    def test_source_hardlink_refused(self):
        os.link(self.path,self.source/'alias')
        with self.assertRaises(PermissionError):self.ingest()

    def test_fifo_refused_without_blocking(self):
        self.path.unlink();os.mkfifo(self.path)
        with self.assertRaises(PermissionError):self.ingest()

    def test_size_and_invalid_limit_refused(self):
        for limit in (1,0,-1,True,a.MAX_ARTIFACT_BYTES+1):
            with self.subTest(limit=limit),self.assertRaises(PermissionError):self.ingest(max_bytes=limit)

    def test_name_injection_refused(self):
        for name in ('../escape','fold_3_model.joblib','other.json','fold_0_predictions.json\n'):
            self.name=name
            with self.subTest(name=name),self.assertRaises(PermissionError):self.ingest()

    def test_directory_symlink_and_public_directory_refused(self):
        alias=self.root/'alias';alias.symlink_to(self.source,target_is_directory=True)
        with self.assertRaises(OSError):a._open_private_directory(alias,owner_uid=self.worker)
        self.dest.chmod(0o755)
        with self.assertRaises(PermissionError):self.ingest()

    def test_real_untrusted_ancestor_refused(self):
        self.patch.stop()
        # The real /tmp ancestor is writable; this is an actual refusal, not
        # a successful cross-UID custody claim.
        parent=self.root/'public';parent.mkdir(mode=0o777);parent.chmod(0o777)
        child=parent/'child';child.mkdir(mode=0o700)
        with self.assertRaises(PermissionError):a._open_private_directory(child,owner_uid=self.supervisor)

    def test_source_growth_refused_before_destination_write(self):
        original=os.read;called=False
        def mutate(fd,count):
            nonlocal called
            if not called:
                called=True
                with self.path.open('ab') as stream:stream.write(b'changed')
            return original(fd,count)
        with patch.object(a.os,'read',side_effect=mutate):
            with self.assertRaises(PermissionError):self.ingest()
        self.assertEqual(list(self.dest.iterdir()),[])

    def test_short_writes_complete(self):
        original=os.write
        with patch.object(a.os,'write',side_effect=lambda fd,data:original(fd,data[:2])):self.ingest()
        self.assertEqual((self.dest/self.name).read_bytes(),self.path.read_bytes())

    def test_zero_write_refused_and_temp_removed(self):
        with patch.object(a.os,'write',return_value=0):
            with self.assertRaises(OSError):self.ingest()
        self.assertEqual(list(self.dest.iterdir()),[])

    def test_readonly_contract_refuses_root_and_equal_roles(self):
        for worker,supervisor in ((0,1),(1,0),(1,1),(True,2)):
            with self.subTest(worker=worker,supervisor=supervisor),self.assertRaises(PermissionError):
                a.ingest_worker_artifact(staging_dir=self.source,accepted_dir=self.dest,name=self.name,worker_uid=worker,supervisor_uid=supervisor)
