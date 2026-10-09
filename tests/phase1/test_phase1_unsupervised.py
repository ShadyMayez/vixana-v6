"""Unsupervised pilot custody and separate-task contract checks."""
from pathlib import Path
import inspect
import sys
import unittest

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'))
import modeling_dataset_phase1_unsupervised_design as design
import modeling_dataset_phase1_unsupervised_run as execution
from modeling_dataset_phase1 import PHASE0,digest,read


class UnsupervisedDesignTests(unittest.TestCase):
    def test_phase0_seal_and_reserve_are_excluded(self):
        self.assertEqual(digest((PHASE0/'PHASE0_SEAL_MANIFEST.json').read_bytes()),design.SEAL_SHA)
        protected={x['alias_cluster_id'] for x in read(PHASE0/'CONFIRMATORY_50_FAMILY_MANIFEST.json')['families']}
        development=set(read(PHASE0/'DATASET_REGISTRY.json')['development_pool_cluster_ids'])
        for task in design.TRACKS:
            manifest=read(design.BASE/task/'PHASE1_PILOT_FAMILY_MANIFEST.json')
            clusters={x['alias_cluster_id'] for x in manifest['families']}
            self.assertFalse(clusters&protected)
            self.assertTrue(clusters<=development)

    def test_candidate_registries_are_distinct_and_reproducible(self):
        generated=design.candidates()
        all_ids=[]
        for task in design.TRACKS:
            path=design.BASE/task/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json'
            actual=read(path)['candidates']
            self.assertEqual(actual,generated[task])
            self.assertEqual(len(actual),80)
            all_ids.extend(x['candidate_id'] for x in actual)
        self.assertEqual(len(all_ids),len(set(all_ids)))

    def test_metrics_and_k_modes_are_separate(self):
        docs={task:read(design.BASE/task/'PHASE1_PILOT_FAMILY_MANIFEST.json') for task in design.TRACKS}
        metrics=[docs[t]['metric_policy']['authoritative'] for t in design.TRACKS]
        self.assertEqual(len(set(metrics)),3)
        self.assertEqual(docs['clustering']['k_modes']['KNOWN_K_MODE'],'NOT_EVALUATED_NO_USER_SUPPLIED_K')

    def test_feature_worker_cannot_receive_labels(self):
        params=set(inspect.signature(execution.worker).parameters)
        self.assertEqual(params,{'task','candidate','features','numeric','categorical','split_indices','temp_path'})
        self.assertFalse({'y','labels','targets','class_count'}&params)

    def test_data_loader_excludes_target_column(self):
        family=read(design.BASE/'clustering/PHASE1_PILOT_FAMILY_MANIFEST.json')['families'][0]
        features,labels,numeric,categorical=execution.load_feature_only(family)
        self.assertEqual(len(features),len(labels))
        self.assertNotIn(family['target_column'],features.columns)
        self.assertEqual(set(features.columns),set(numeric)|set(categorical))

    def test_uci_duplicate_names_and_mixed_categories(self):
        families={f['dataset_id']:f for f in read(
            design.BASE/'clustering/PHASE1_PILOT_FAMILY_MANIFEST.json')['families']}
        features,labels,numeric,categorical=execution.load_feature_only(families['uci:63'])
        self.assertEqual(len(features.columns),len(set(features.columns)))
        self.assertNotIn(families['uci:63']['target_column'],features.columns)
        self.assertEqual(len(features),len(labels))
        features,_,numeric,categorical=execution.load_feature_only(families['uci:565'])
        train,validation=execution.preprocess(features.iloc[:50],features.iloc[50:60],numeric,categorical)
        self.assertEqual(train.shape[1],validation.shape[1])
        self.assertGreater(train.shape[1],len(numeric))


if __name__=='__main__':unittest.main()
