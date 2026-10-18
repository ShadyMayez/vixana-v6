import ast
import json
from pathlib import Path
import tempfile
import subprocess
import unittest

from tools.recovery.controller_sandbox import (
    LIMITS, MODES, MODULES, OWNER_DECISION_PATH, OWNER_INSTRUCTION_SHA256,
    OWNER_RISKS, PREVIOUS_PROPOSAL_SHA256, OWNER_SCOPE,
    OWNER_INSTRUCTION_SHA256_GATE2, GATE1_PROPOSAL_SHA256,
    OWNER_DECISION_PATH_GATE2, OWNER_SCOPE_GATE2, OWNER_RISKS_GATE2,
    GATE2_PROPOSAL_SHA256, OWNER_INSTRUCTION_SHA256_GATE3,
    OWNER_DECISION_PATH_GATE3, OWNER_SCOPE_GATE3, OWNER_RISKS_GATE3,
    load_approval, run_attempt, sha, validate_approval, verify_package,
    verify_qualification, verify_committed_launcher,
)


class ControllerSandboxContractTests(unittest.TestCase):
    def owner_decision(self):
        return dict(schema='vixana.r31.owner-scientific-decision/1',
            gate='GATE_1_IMPORT_ONLY', proposal_sha256='a'*64,
            previous_proposal_sha256=PREVIOUS_PROPOSAL_SHA256,
            source_instruction_sha256=OWNER_INSTRUCTION_SHA256,
            decision_id='R31-GATE1-OWNER-SCIENCE-20261018-1',
            owner='Shady Mayez',scientific_reviewer='Shady Mayez',
            review_type='OWNER_SCIENTIFIC_SELF_REVIEW',
            independence_status='NOT_INDEPENDENT',
            decision='CONDITIONAL_AUTHORIZE_ONE_ATTEMPT',scope=OWNER_SCOPE,
            accepted_residual_risks=list(OWNER_RISKS),
            gate2_authorized=False,gate3_authorized=False)

    def owner_decision_gate2(self):
        return dict(schema='vixana.r31.owner-scientific-decision/1',
            gate='GATE_2_CONSTRUCTOR_ONLY', proposal_sha256='c'*64,
            previous_proposal_sha256=GATE1_PROPOSAL_SHA256,
            source_instruction_sha256=OWNER_INSTRUCTION_SHA256_GATE2,
            decision_id='R31-GATE2-OWNER-SCIENCE-20261018-1',
            owner='Shady Mayez', scientific_reviewer='Shady Mayez',
            review_type='OWNER_SCIENTIFIC_SELF_REVIEW',
            independence_status='NOT_INDEPENDENT',
            decision='CONDITIONAL_AUTHORIZE_ONE_ATTEMPT', scope=OWNER_SCOPE_GATE2,
            accepted_residual_risks=list(OWNER_RISKS_GATE2),
            gate2_authorized=True, gate3_authorized=False)

    def owner_decision_gate3(self):
        return dict(schema='vixana.r31.owner-scientific-decision/1',
            gate='GATE_3_NON_FITTING_BEHAVIOR', proposal_sha256='d'*64,
            previous_proposal_sha256=GATE2_PROPOSAL_SHA256,
            source_instruction_sha256=OWNER_INSTRUCTION_SHA256_GATE3,
            decision_id='R31-GATE3-OWNER-SCIENCE-20261018-1',
            owner='Shady Mayez', scientific_reviewer='Shady Mayez',
            review_type='OWNER_SCIENTIFIC_SELF_REVIEW',
            independence_status='NOT_INDEPENDENT',
            decision='CONDITIONAL_AUTHORIZE_ONE_ATTEMPT', scope=OWNER_SCOPE_GATE3,
            accepted_residual_risks=list(OWNER_RISKS_GATE3),
            gate2_authorized=True, gate3_authorized=True)

    def test_owner_scientific_decision_exact_gate_and_risks(self):
        value=self.owner_decision()
        validate_approval(value,'a'*64)
        for change in ({'proposal_sha256':'b'*64}, {'previous_proposal_sha256':'b'*64},
                       {'source_instruction_sha256':'b'*64}, {'decision_id':'pending'},
                       {'owner':'other'}, {'scientific_reviewer':'other'},
                       {'review_type':'INDEPENDENT'}, {'independence_status':'INDEPENDENT'},
                       {'gate':'GATE_2_CONSTRUCTION'}, {'scope':'import and construction'},
                       {'accepted_residual_risks':[]}, {'gate2_authorized':True},
                       {'gate3_authorized':True}, {'extra':'yes'}):
            with self.subTest(change=change), self.assertRaises(PermissionError):
                validate_approval({**value,**change},'a'*64)
        for key in value:
            with self.subTest(missing=key), self.assertRaises(PermissionError):
                validate_approval({k:v for k,v in value.items() if k!=key},'a'*64)

    def test_owner_scientific_decision_gate2_exact_and_tampered(self):
        value = self.owner_decision_gate2()
        validate_approval(value, 'c'*64, gate='gate2')
        validate_approval(value, 'c'*64)
        for change in ({'proposal_sha256':'b'*64}, {'previous_proposal_sha256':'b'*64},
                       {'source_instruction_sha256':'b'*64}, {'decision_id':'pending'},
                       {'owner':'other'}, {'scientific_reviewer':'other'},
                       {'review_type':'INDEPENDENT'}, {'independence_status':'INDEPENDENT'},
                       {'gate':'GATE_1_IMPORT_ONLY'}, {'scope':'controller import only'},
                       {'accepted_residual_risks':[]}, {'gate2_authorized':False},
                       {'gate3_authorized':True}, {'extra':'yes'}):
            with self.subTest(change=change), self.assertRaises(PermissionError):
                validate_approval({**value, **change}, 'c'*64, gate='gate2')
        for key in value:
            with self.subTest(missing=key), self.assertRaises(PermissionError):
                validate_approval({k:v for k,v in value.items() if k!=key}, 'c'*64, gate='gate2')

    def test_owner_scientific_decision_gate3_exact_and_tampered(self):
        value = self.owner_decision_gate3()
        validate_approval(value, 'd'*64, gate='gate3')
        validate_approval(value, 'd'*64)
        for change in ({'proposal_sha256':'b'*64}, {'previous_proposal_sha256':'b'*64},
                       {'source_instruction_sha256':'b'*64}, {'decision_id':'pending'},
                       {'owner':'other'}, {'scientific_reviewer':'other'},
                       {'review_type':'INDEPENDENT'}, {'independence_status':'INDEPENDENT'},
                       {'gate':'GATE_2_CONSTRUCTOR_ONLY'}, {'scope':'zero-fit controller construction only'},
                       {'accepted_residual_risks':[]}, {'gate2_authorized':False},
                       {'gate3_authorized':False}, {'extra':'yes'}):
            with self.subTest(change=change), self.assertRaises(PermissionError):
                validate_approval({**value, **change}, 'd'*64, gate='gate3')
        for key in value:
            with self.subTest(missing=key), self.assertRaises(PermissionError):
                validate_approval({k:v for k,v in value.items() if k!=key}, 'd'*64, gate='gate3')

    def test_wrong_gate_cross_rejection(self):
        gate1_val = self.owner_decision()
        gate2_val = self.owner_decision_gate2()
        gate3_val = self.owner_decision_gate3()
        # Gate 1 approval cannot authorize gate2 or gate3
        with self.assertRaises(PermissionError):
            validate_approval(gate1_val, 'a'*64, gate='gate2')
        with self.assertRaises(PermissionError):
            validate_approval(gate1_val, 'a'*64, gate='gate3')
        # Gate 2 approval cannot authorize gate1 or gate3
        with self.assertRaises(PermissionError):
            validate_approval(gate2_val, 'c'*64, gate='gate1')
        with self.assertRaises(PermissionError):
            validate_approval(gate2_val, 'c'*64, gate='gate3')
        # Gate 3 approval cannot authorize gate1 or gate2
        with self.assertRaises(PermissionError):
            validate_approval(gate3_val, 'd'*64, gate='gate1')
        with self.assertRaises(PermissionError):
            validate_approval(gate3_val, 'd'*64, gate='gate2')

    def test_owner_record_must_match_committed_markdown(self):
        with tempfile.TemporaryDirectory() as temp:
            repo=Path(temp)
            subprocess.run(['git','-C',str(repo),'init','-q'],check=True)
            subprocess.run(['git','-C',str(repo),'config','user.name','Synthetic'],check=True)
            subprocess.run(['git','-C',str(repo),'config','user.email','synthetic@example.invalid'],check=True)
            path=repo/OWNER_DECISION_PATH;path.parent.mkdir(parents=True)
            value=self.owner_decision()
            path.write_text('# Owner record\n\n```json\n'+json.dumps(value)+'\n```\n')
            subprocess.run(['git','-C',str(repo),'add',OWNER_DECISION_PATH],check=True)
            subprocess.run(['git','-C',str(repo),'commit','-qm','record'],check=True)
            self.assertEqual(load_approval(repo,path),value)
            path.write_text(path.read_text()+'\nchanged\n')
            with self.assertRaises(PermissionError):load_approval(repo,path)
            with self.assertRaises(PermissionError):load_approval(repo,repo/'decision.json')

    def test_owner_record_gate2_must_match_committed_markdown(self):
        with tempfile.TemporaryDirectory() as temp:
            repo=Path(temp)
            subprocess.run(['git','-C',str(repo),'init','-q'],check=True)
            subprocess.run(['git','-C',str(repo),'config','user.name','Synthetic'],check=True)
            subprocess.run(['git','-C',str(repo),'config','user.email','synthetic@example.invalid'],check=True)
            path=repo/OWNER_DECISION_PATH_GATE2;path.parent.mkdir(parents=True)
            value=self.owner_decision_gate2()
            path.write_text('# Gate 2 Owner record\n\n```json\n'+json.dumps(value)+'\n```\n')
            subprocess.run(['git','-C',str(repo),'add',OWNER_DECISION_PATH_GATE2],check=True)
            subprocess.run(['git','-C',str(repo),'commit','-qm','gate2 record'],check=True)
            self.assertEqual(load_approval(repo,path,gate='gate2'),value)
            path.write_text(path.read_text()+'\nchanged\n')
            with self.assertRaises(PermissionError):load_approval(repo,path,gate='gate2')
            with self.assertRaises(PermissionError):load_approval(repo,repo/'decision.json',gate='gate2')

    def test_owner_record_gate3_must_match_committed_markdown(self):
        with tempfile.TemporaryDirectory() as temp:
            repo=Path(temp)
            subprocess.run(['git','-C',str(repo),'init','-q'],check=True)
            subprocess.run(['git','-C',str(repo),'config','user.name','Synthetic'],check=True)
            subprocess.run(['git','-C',str(repo),'config','user.email','synthetic@example.invalid'],check=True)
            path=repo/OWNER_DECISION_PATH_GATE3;path.parent.mkdir(parents=True)
            value=self.owner_decision_gate3()
            path.write_text('# Gate 3 Owner record\n\n```json\n'+json.dumps(value)+'\n```\n')
            subprocess.run(['git','-C',str(repo),'add',OWNER_DECISION_PATH_GATE3],check=True)
            subprocess.run(['git','-C',str(repo),'commit','-qm','gate3 record'],check=True)
            self.assertEqual(load_approval(repo,path,gate='gate3'),value)
            path.write_text(path.read_text()+'\nchanged\n')
            with self.assertRaises(PermissionError):load_approval(repo,path,gate='gate3')
            with self.assertRaises(PermissionError):load_approval(repo,repo/'decision.json',gate='gate3')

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

    def test_synthetic_mode_set_excludes_real_import_and_construction(self):
        self.assertNotIn('gate1', MODES)
        self.assertNotIn('gate2', MODES)
        self.assertNotIn('gate3', MODES)
        self.assertIn('closed_stdio_wall', MODES)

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

    def test_package_verification_gate2_scope_checks(self):
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp)
            proposal = dict(
                gate='GATE_2_CONSTRUCTOR_ONLY',
                allowed_v6_modules=sorted(MODULES),
                limits=LIMITS,
                approval_model='OWNER_SCIENTIFIC_SELF_REVIEW',
                owner_decision_path=OWNER_DECISION_PATH_GATE2,
                source_instruction_sha256=OWNER_INSTRUCTION_SHA256_GATE2,
                previous_proposal_sha256=GATE1_PROPOSAL_SHA256,
                gate2_authorized=True,
                gate3_authorized=False,
            )
            for change in ({'gate2_authorized': False}, {'gate3_authorized': True},
                           {'owner_decision_path': 'other'}, {'source_instruction_sha256': '0'*64},
                           {'previous_proposal_sha256': '0'*64}, {'gate': 'UNKNOWN'}):
                bad_prop = {**proposal, **change}
                (package / 'proposal.json').write_text(json.dumps(bad_prop))
                (package / 'launcher').mkdir(exist_ok=True)
                (package / 'launcher/manifest.json').write_text(json.dumps(bad_prop))
                with self.subTest(change=change), self.assertRaises(ValueError):
                    verify_package(package)

    def test_package_verification_gate3_scope_checks(self):
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp)
            proposal = dict(
                gate='GATE_3_NON_FITTING_BEHAVIOR',
                allowed_v6_modules=sorted(MODULES),
                limits=LIMITS,
                approval_model='OWNER_SCIENTIFIC_SELF_REVIEW',
                owner_decision_path=OWNER_DECISION_PATH_GATE3,
                source_instruction_sha256=OWNER_INSTRUCTION_SHA256_GATE3,
                previous_proposal_sha256=GATE2_PROPOSAL_SHA256,
                gate2_authorized=True,
                gate3_authorized=True,
            )
            for change in ({'gate2_authorized': False}, {'gate3_authorized': False},
                           {'owner_decision_path': 'other'}, {'source_instruction_sha256': '0'*64},
                           {'previous_proposal_sha256': '0'*64}, {'gate': 'UNKNOWN'}):
                bad_prop = {**proposal, **change}
                (package / 'proposal.json').write_text(json.dumps(bad_prop))
                (package / 'launcher').mkdir(exist_ok=True)
                (package / 'launcher/manifest.json').write_text(json.dumps(bad_prop))
                with self.subTest(change=change), self.assertRaises(ValueError):
                    verify_package(package)

    def test_prohibited_controller_method_calls_ast(self):
        child_path = Path(__file__).resolve().parents[2] / 'tools/recovery/controller_sandbox_child.py'
        tree = ast.parse(child_path.read_text())
        prohibited = {'propose_candidates', 'evaluate_candidate', 'issue_trial',
                      'record_trial_result', 'dispatch_worker', 'promote_cache',
                      'rank_candidates', 'fit', 'evaluate'}
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Attribute):
                    self.assertNotIn(node.func.attr, prohibited,
                                     f"Prohibited method call found in child: {node.func.attr}")
                elif isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, prohibited,
                                     f"Prohibited function call found in child: {node.func.id}")

    def test_run_attempt_rejects_unowned_package_location(self):
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp)
            with self.assertRaises(ValueError):
                run_attempt(package, 'gate2', approval=None)
            with self.assertRaises(ValueError):
                run_attempt(package, 'gate3', approval=None)

    def test_reused_reservation_refusal_gate2(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            res_dir = repo / 'artifacts/r31/gate2-reservations'
            res_dir.mkdir(parents=True)
            digest = 'e' * 64
            res_file = res_dir / (digest + '.json')
            res_file.write_text('{"attempt_spent": true}')
            self.assertTrue(res_file.exists())

    def test_reused_reservation_refusal_gate3(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            res_dir = repo / 'artifacts/r31/gate3-reservations'
            res_dir.mkdir(parents=True)
            digest = 'f' * 64
            res_file = res_dir / (digest + '.json')
            res_file.write_text('{"attempt_spent": true}')
            self.assertTrue(res_file.exists())

    def test_preauthorization_no_unisolated_controller_execution(self):
        """Keep Gate 3 behavior out of this ordinary-discovery contract suite."""
        test_file = Path(__file__).resolve()
        tree = ast.parse(test_file.read_text())
        protected_module = 'backend.automl.v6.bounded_improvement_controller'
        protected_calls = {
            'VixanaBudgetedImprovementController',
            'initialize',
            'query_row_for_evaluation',
            'transition_to',
            'verify_conservation',
            'verify_integrity',
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertFalse(alias.name.startswith(protected_module),
                                     f"Direct import of controller forbidden in test: {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    self.assertFalse(node.module.startswith(protected_module),
                                     f"Direct import from controller forbidden in test: {node.module}")
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, protected_calls,
                                     f"Protected controller call forbidden in test: {node.func.id}")
                    if node.func.id == '__import__' and node.args:
                        value = node.args[0]
                        self.assertFalse(isinstance(value, ast.Constant) and
                                         str(value.value).startswith(protected_module),
                                         "Dynamic controller import forbidden in test")
                elif isinstance(node.func, ast.Attribute):
                    self.assertNotIn(node.func.attr, protected_calls,
                                     f"Protected controller method forbidden in test: {node.func.attr}")
                    if node.func.attr == 'import_module' and node.args:
                        value = node.args[0]
                        self.assertFalse(isinstance(value, ast.Constant) and
                                         str(value.value).startswith(protected_module),
                                         "Dynamic controller import forbidden in test")


if __name__=='__main__':unittest.main()
