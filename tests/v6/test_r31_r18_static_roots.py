"""Static-only R18 root checks over inert snippets and committed source."""
import unittest
from pathlib import Path
import ast
from tools.recovery.r18_static_roots import analyze, inspect_sources, scoped_calls


class R18StaticRootsTests(unittest.TestCase):
    def test_scope_distinguishes_module_class_and_deferred_function(self):
        tree=ast.parse('importlib.util.find_spec("a")\nclass A:\n x=importlib.util.find_spec("b")\n def later(self):\n  return importlib.util.find_spec("c")\n')
        self.assertEqual([x['scope'] for x in scoped_calls(tree,'importlib.util.find_spec')],
                         ['module','class','function'])

    def test_current_committed_sources_match_reviewed_shape_without_import(self):
        result=analyze(Path(__file__).resolve().parents[2])
        self.assertTrue(result['observation']['historical_direct_root_shape_matches'])
        self.assertEqual(len(result['observation']['learner_find_spec_calls']),6)
        self.assertEqual(len(result['observation']['bridge_construction_calls']),3)
        self.assertIs(result['actual_v6_import'],False)
        self.assertIs(result['runtime_import_approved'],False)

    def test_changed_shape_is_observation_not_runtime_permit(self):
        learner='import importlib\nimportlib.util.find_spec("a")\n'
        bridge='from dataclasses import dataclass\n@dataclass(frozen=True, slots=True)\nclass TierCLockedRefitBridge:\n bridge_id: str = "TIER_C_LOCKED_REFIT_BRIDGE_V1"\n version: str = "1.0.0"\n'
        result=inspect_sources(learner,bridge)
        self.assertFalse(result['historical_direct_root_shape_matches'])
        self.assertEqual(result['learner_find_spec_calls'][0]['scope'],'module')


if __name__=='__main__':unittest.main()
