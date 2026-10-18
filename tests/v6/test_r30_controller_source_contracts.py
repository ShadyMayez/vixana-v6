"""Historical controller/D3 source invariants, not runtime qualification."""
import ast
from pathlib import Path
import unittest
from tools.recovery.controller_qualification import describe_source,dependency_paths
from tools.recovery.ast_import_boundary import evaluated_calls

ROOT=Path(__file__).resolve().parents[2]/'backend/automl/v6'


def source(name):return (ROOT/(name+'.py')).read_text()


class SourceInspectionTests(unittest.TestCase):
    def test_source_is_never_executed(self):
        sample='raise RuntimeError("must never execute")\nclass C:\n x: int = dangerous()\n def f(self, a=other()):\n  return {"binding": forbidden()}\n'
        result=describe_source(sample)['C']
        self.assertEqual(result['field_defaults']['x'],'dangerous()')
        self.assertEqual(result['methods']['f']['defaults'],{'a':'other()'})
        self.assertEqual(result['methods']['f']['literal_dict_keys'],['binding'])

    def test_positional_and_keyword_default_positions(self):
        c=describe_source('class C:\n def f(self,a,/,b=1,*,c=2,d):pass\n')['C']['methods']['f']
        self.assertEqual(c['defaults'],{'b':'1','c':'2'})

    def test_dependency_paths_preserve_cycles_without_looping(self):
        self.assertEqual(dependency_paths('a',{'a':['b'],'b':['c'],'c':['a']}),
                         {'a':['a'],'b':['a','b'],'c':['a','b','c']})

    def test_decorators_defaults_and_class_body_are_eager(self):
        calls=evaluated_calls(ast.parse('@decorate()\ndef f(x=default()):\n deferred()\nclass C:\n value=construct()\n'))
        self.assertEqual({c['callee'] for c in calls},{'decorate','default','construct'})


class CurrentSourceHistoricalInvariants(unittest.TestCase):
    def test_unversioned_fold_record_keeps_legacy_default(self):
        cls=describe_source(source('bounded_improvement_controller'))['FoldEvidenceRecord']
        self.assertEqual(cls['field_defaults']['metric_version'],'LEGACY_METRIC_VERSION')

    def test_unversioned_coordinator_record_keeps_legacy_default(self):
        cls=describe_source(source('deterministic_coordinator'))['DeterministicCandidateRecord']
        self.assertEqual(cls['field_defaults']['metric_contract_version'],'LEGACY_METRIC_VERSION')

    def test_mixed_metric_version_refusal_still_in_verification_method(self):
        tree=ast.parse(source('bounded_improvement_controller'))
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='VixanaBudgetedImprovementController')
        method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='verify_evidence')
        strings=[n.value for n in ast.walk(method) if isinstance(n,ast.Constant) and isinstance(n.value,str)]
        self.assertTrue(any('Mixed or mismatched metric contract versions' in s for s in strings))

    def test_constructor_dependencies_are_explicit_not_silently_qualified(self):
        method=describe_source(source('bounded_improvement_controller'))['VixanaBudgetedImprovementController']['methods']['__init__']
        self.assertTrue({'DecisionLedger','SearchBudget','SimulatedTrialAuthorityAdapter'}<=set(method['syntactic_calls']))

    def test_d3_record_retains_provenance_and_new_class_order_binding(self):
        cls=describe_source(source('empirical_evidence'))['FoldFitEvidenceRecord']
        keys=set(cls['methods']['evidence_digest']['literal_dict_keys'])
        self.assertTrue({'worker_request_digest','token_id','candidate_digest','train_row_ids_hash',
                         'val_row_ids_hash','train_features_sha256','eval_targets_sha256',
                         'fitted_preprocessing_state_digest','artifact_sha256','class_order'}<=keys)

    def test_replay_retains_leakage_and_finite_input_guards(self):
        # Syntactic dependency preservation only, not a successful replay claim.
        method=describe_source(source('empirical_evidence'))['IndependentNumericalReplayVerifier']['methods']['verify_candidate_reconstruction']
        self.assertTrue({'math.isfinite','prediction_vectors','seen_folds.add','compute_metric_score'}<=set(method['syntactic_calls']))

    def test_imported_modules_do_not_include_protected_targets(self):
        import subprocess,sys
        code='import sys; import tools.recovery.controller_qualification; names=[n for n in sys.modules if n.startswith("backend.automl.v6")]; print(names); sys.exit(bool(names))'
        result=subprocess.run([sys.executable]+(['-O'] if sys.flags.optimize else [])+['-c',code],capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
