"""Inert launcher contract tests; these tests never invoke Gate 1 or import V6."""
import json
from pathlib import Path
import tempfile
import unittest

from tools.recovery.controller_sandbox import (
    MODES, sha, validate_approval, verify_qualification, verify_committed_launcher,
)


class ControllerSandboxContractTests(unittest.TestCase):
    def test_live_decision_requires_independent_exact_scope(self):
        value=dict(schema='vixana.r31.live-decision/1', gate='GATE_1_IMPORT_ONLY',
            proposal_sha256='a'*64, science_reviewer='science-person',
            science_decision_id='science-record-1', owner='owner-person',
            owner_decision_id='owner-record-1', approved=True,
            scope='single controller import; no construction or method calls')
        validate_approval(value, 'a'*64)
        for change in ({'proposal_sha256':'b'*64}, {'owner':'science-person'},
                       {'science_decision_id':'pending'}, {'gate':'GATE_2_CONSTRUCTION'},
                       {'scope':'controller import and construction'}, {'approved':False}):
            with self.subTest(change=change), self.assertRaises(PermissionError):
                validate_approval({**value, **change}, 'a'*64)

    def test_qualification_requires_every_receipt_and_log(self):
        with tempfile.TemporaryDirectory() as temp:
            package=Path(temp);digest='a'*64;attempts=[]
            for optimized in (False, True):
                for mode in MODES:
                    directory=package/'attempts'/(mode+('-optimized' if optimized else '-normal'))
                    directory.mkdir(parents=True)
                    receipt=dict(mode=mode,optimized=optimized,proposal_sha256=digest,
                        passed=True,actual_controller_import=False,
                        stdout_sha256=sha(b'out'),stderr_sha256=sha(b''))
                    (directory/'receipt.json').write_text(json.dumps(receipt))
                    (directory/'stdout.log').write_bytes(b'out')
                    (directory/'stderr.log').write_bytes(b'')
                    attempts.append(receipt)
            summary=dict(schema='vixana.r31.synthetic-qualification/1',
                proposal_sha256=digest,passed=True,actual_controller_import=False,attempts=attempts)
            (package/'qualification.json').write_text(json.dumps(summary))
            self.assertEqual(len(verify_qualification(package,digest)['attempts']),len(MODES)*2)
            for changed in (attempts[:-1], attempts[:-1]+[attempts[0]]):
                (package/'qualification.json').write_text(json.dumps({**summary,'attempts':changed}))
                with self.assertRaises(PermissionError):verify_qualification(package,digest)
            (package/'qualification.json').write_text(json.dumps(summary))
            (package/'attempts/inert-normal/stdout.log').write_bytes(b'tampered')
            with self.assertRaises(PermissionError):verify_qualification(package,digest)

    def test_synthetic_mode_set_excludes_real_import(self):
        self.assertNotIn('gate1',MODES)
        self.assertIn('closed_stdio_wall',MODES)

    def test_documentary_descendant_keeps_exact_committed_file_boundary(self):
        repo=Path(__file__).resolve().parents[2]
        path='tools/recovery/r31_seccomp.py'
        digest=sha((repo/path).read_bytes())
        proposal=dict(source_commit='e2ead50e91d15d3ef4a93138e52299dfdf10b58e',
            launcher_files={path:digest},source_files={path:digest})
        verify_committed_launcher(repo,proposal)
        with self.assertRaises(PermissionError):
            verify_committed_launcher(repo,{**proposal,'launcher_files':{path:'0'*64}})
        with self.assertRaises(PermissionError):
            verify_committed_launcher(repo,{**proposal,'source_commit':'0'*40})


if __name__=='__main__':unittest.main()
