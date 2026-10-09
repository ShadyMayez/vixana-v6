"""Focused checks for the Phase-1-only schema view and pre-fit DR guard."""
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'))
from modeling_dataset_phase1 import PHASE1,read
from modeling_dataset_phase1_compatibility import (supervised_feature_view,
    supervised_applicability,unsupervised_applicability)


class Phase1RemediationTests(unittest.TestCase):
    def test_verbose_categories_keep_identity_without_touching_targets(self):
        families={f['dataset_id']:f for f in read(PHASE1/'supervised/PHASE1_PILOT_FAMILY_MANIFEST.json')['families']}
        for dataset_id in ('openml:46918','openml:46960'):
            family=families[dataset_id];raw=read(ROOT/family['local_data_path'])
            before=list(raw['targets']);view,audit=supervised_feature_view(raw,dataset_id)
            field=audit['fields'][0]['field']
            self.assertEqual(raw['targets'],before)
            self.assertEqual(view['targets'],before)
            self.assertEqual(len(set(raw['data'][field])),len(set(view['data'][field])))
            self.assertEqual(supervised_feature_view(raw,dataset_id)[1],audit)
            self.assertEqual(audit['fields'][0]['view_inferred_type'],'CATEGORICAL')

    def test_fixed_supervised_view_is_applicable(self):
        family=next(f for f in read(PHASE1/'supervised/PHASE1_PILOT_FAMILY_MANIFEST.json')['families']
                    if f['dataset_id']=='openml:46918')
        raw=read(ROOT/family['local_data_path'])
        candidate=next(c for c in read(PHASE1/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json')['candidates']
                       if family['task_type'] in c['applicable_tasks'] and c['preprocessing_program_id']=='surv_standard_ordinal')
        self.assertEqual(supervised_applicability(family,candidate,raw)[0],'APPLICABLE')

    def test_svd_arpack_equality_excluded_but_randomized_equality_allowed(self):
        family={'rows':100,'numeric_feature_count':4,'categorical_feature_count':0}
        profile={'rows':100,'numeric_columns':['a','b','c','d'],'categorical_columns':[]}
        arpack={'algorithm':'TruncatedSVD','hyperparameters':{'n_components':4,'algorithm':'arpack'}}
        randomized={'algorithm':'TruncatedSVD','hyperparameters':{'n_components':4,'algorithm':'randomized'}}
        self.assertEqual(unsupervised_applicability('dimensionality_reduction',family,arpack,profile)[0],'NOT_APPLICABLE')
        self.assertEqual(unsupervised_applicability('dimensionality_reduction',family,randomized,profile)[0],'APPLICABLE')


if __name__=='__main__':unittest.main()
