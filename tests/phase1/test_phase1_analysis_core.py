"""Analysis must separate unusable families from saturation evidence."""
import sys
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'))
from modeling_dataset_phase1_analysis_core import normalize_successes,saturation,candidate_table


class SaturationEvidenceTests(unittest.TestCase):
    def test_nonapplicable_and_timeout_are_not_hard_failures(self):
        rows=[{'family_id':'a','candidate_id':'x','algorithm':'model','status':status,
               'elapsed_seconds':elapsed,'peak_process_tree_rss_bytes':0,
               **({'within_family_rank':1,'normalized_regret':0.0} if status=='COMPLETED' else {})}
              for status,elapsed in [('COMPLETED',1.0),('NOT_APPLICABLE',0.0),
                                     ('TIMEOUT',150.0),('FAILED',2.0)]]
        result=candidate_table(rows,'algorithm')[0]
        self.assertEqual(result['applicable_attempts'],2)
        self.assertEqual(result['censored_timeouts'],1)
        self.assertEqual(result['failure_rate'],.5)

    def test_family_with_no_success_is_reported_but_not_used_as_saturation_denominator(self):
        rows=[
            {'family_id':'usable','candidate_id':'a','algorithm':'model','status':'COMPLETED','original_metric':1.0},
            {'family_id':'usable','candidate_id':'b','algorithm':'model','status':'COMPLETED','original_metric':2.0},
            {'family_id':'unusable','candidate_id':'a','algorithm':'model','status':'FAILED','original_metric':None},
            {'family_id':'unusable','candidate_id':'b','algorithm':'model','status':'FAILED','original_metric':None},
        ]
        normalize_successes(rows,maximize=False)
        report=saturation(rows,'algorithm',repeats=2)['model']
        self.assertEqual(report['evaluable_family_count'],1)
        self.assertEqual(report['excluded_family_ids'],['unusable'])
        self.assertTrue(all(point['family_coverage']==1 for point in report['curve']))


if __name__=='__main__':unittest.main()
