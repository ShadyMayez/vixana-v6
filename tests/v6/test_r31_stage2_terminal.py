"""Run real offline classifiers on synthetic observations; no host collection."""
from dataclasses import replace
import unittest

from tools.release_engineering.stage2_terminal import (
    AttemptIdentity, CancellationExpectation, TerminalRefused, TerminalWindow, classify_terminal_evidence,
)
from tools.release_engineering.stage2_evidence import EvidenceRefused, verify_fold_evidence
from .test_r30_stage2_evidence import synthetic_bundle


def terminal_case(shortened=False):
    identity = AttemptIdentity(**synthetic_bundle()['expected'].binding())
    window = TerminalWindow(10, 200_000_000_010 if shortened else 10, 210_000_000_010)
    record = dict(identity.binding(), schema_version='vixana.offline.terminal/1', kind='terminal',
                  result='success', exit_code=0, worker_oom=0, aggregate_oom=0, descendants=0,
                  armed_ns=window.armed_ns, observed_ns=window.armed_ns+1,
                  deadline_ns=window.effective_deadline_ns)
    return dict(expected=identity, window=window, terminal=record)


def with_cancellation(case):
    expected = CancellationExpectation('d'*32, '5'*64, case['window'].armed_ns)
    case['expected_cancellation'] = expected
    case['cancellation'] = dict(case['expected'].binding(), nonce=expected.nonce,
        cancel_request_sha256=expected.cancel_request_sha256, requested_ns=expected.requested_ns,
        schema_version='vixana.offline.cancellation/1',kind='cancellation',status='REQUEST_RECORDED')
    return case


class TerminalTests(unittest.TestCase):
    def test_terminal_module_imports_no_engine_in_fresh_process(self):
        import subprocess
        import sys
        code = '''
import importlib.abc, sys
class Guard(importlib.abc.MetaPathFinder):
 def find_spec(self, fullname, path=None, target=None):
  if fullname.startswith('backend.automl.v6'): raise RuntimeError(fullname)
sys.meta_path.insert(0, Guard())
from tools.release_engineering.stage2_terminal import TerminalWindow
if TerminalWindow(10, 200000000010, 210000000010).effective_deadline_ns != 210000000010:
 raise RuntimeError('bad effective deadline')
if any(x.startswith('backend.automl.v6') for x in sys.modules): raise RuntimeError('engine import')
'''
        result = subprocess.run([sys.executable] + (['-O'] if sys.flags.optimize else []) + ['-c', code],
                                text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_complete_shortened_and_full_window_success(self):
        for shortened in (False,True):
            with self.subTest(shortened=shortened):
                case=terminal_case(shortened);result=classify_terminal_evidence(**case)
                self.assertEqual(result['outcome'],'SUCCESS_TERMINAL_CONSISTENT')
                self.assertEqual(result['shortened_deadline'],shortened)
                for key in ('authenticated','execution_authorized','science_accepted','retry_authorized'):
                    self.assertIs(result[key],False)

    def test_independent_window_strict_types_and_run_envelope(self):
        case=terminal_case()['window']
        for changes in ({'run_started_ns':False},{'armed_ns':0},{'armed_ns':9},
                        {'armed_ns':210_000_000_010},{'run_deadline_ns':210_000_000_011},
                        {'run_started_ns':'10'},{'armed_ns':2**54}):
            with self.subTest(changes=changes),self.assertRaises(TerminalRefused):replace(case,**changes)

    def test_every_identity_field_is_bound_in_terminal(self):
        for key,value in terminal_case()['expected'].binding().items():
            case=terminal_case();case['terminal'][key]=True if type(value) is int else 'other'
            with self.subTest(key=key),self.assertRaises(TerminalRefused):classify_terminal_evidence(**case)

    def test_incomplete_counters_never_success_but_positive_oom_survives(self):
        for key in ('exit_code','worker_oom','aggregate_oom','descendants'):
            case=terminal_case();case['terminal'][key]=None
            with self.subTest(key=key):
                self.assertEqual(classify_terminal_evidence(**case)['outcome'],'UNCERTAIN_INCOMPLETE_NO_RETRY')
                case['terminal']['aggregate_oom']=1
                self.assertEqual(classify_terminal_evidence(**case)['outcome'],'AGGREGATE_OOM_NO_RETRY')

    def test_malformed_counter_types_are_refused(self):
        for key in ('exit_code','worker_oom','aggregate_oom','descendants'):
            for value in (True,-1,'0',[],{},float('nan'),2**54):
                case=terminal_case();case['terminal'][key]=value
                with self.subTest(key=key,value=value),self.assertRaises(TerminalRefused):classify_terminal_evidence(**case)

    def test_missing_extra_and_unknown_record_fields_refused(self):
        for key in tuple(terminal_case()['terminal']):
            case=terminal_case();del case['terminal'][key]
            with self.subTest(key=key),self.assertRaises(TerminalRefused):classify_terminal_evidence(**case)
        for changes in ({'extra':1},{'schema_version':'unknown'},{'kind':'response'},
                        {'result':'COMPLETED'},{'result':[]},{'observed_ns':True},
                        {'deadline_ns':True},{'armed_ns':11},{'deadline_ns':11}):
            case=terminal_case();case['terminal'].update(changes)
            with self.subTest(changes=changes),self.assertRaises(TerminalRefused):classify_terminal_evidence(**case)

    def test_oom_precedence_and_exit_failure(self):
        for changes,outcome in (
            ({'aggregate_oom':1,'worker_oom':1},'AGGREGATE_OOM_NO_RETRY'),
            ({'worker_oom':1},'WORKER_OOM_NO_RETRY'),
            ({'result':'oom-kill','worker_oom':None},'WORKER_OOM_NO_RETRY'),
            ({'exit_code':1},'FAILED_OR_CONFLICTED_NO_RETRY'),
            ({'result':'exit-code','exit_code':2},'FAILED_OR_CONFLICTED_NO_RETRY'),
            ({'result':'signal','exit_code':9},'FAILED_OR_CONFLICTED_NO_RETRY'),
            ({'descendants':1},'FAILED_OR_CONFLICTED_NO_RETRY'),
            ({'result':'unknown'},'UNCERTAIN_INCOMPLETE_NO_RETRY')):
            case=terminal_case();case['terminal'].update(changes)
            with self.subTest(changes=changes):self.assertEqual(classify_terminal_evidence(**case)['outcome'],outcome)

    def test_deadline_boundary_and_contradictory_early_timeout(self):
        case=terminal_case(True);deadline=case['window'].effective_deadline_ns
        for when,result,outcome in ((deadline,'success','SUCCESS_TERMINAL_CONSISTENT'),
                (deadline+1,'success','DEADLINE_EXCEEDED_NO_RETRY'),
                (deadline+1,'timeout','DEADLINE_EXCEEDED_NO_RETRY'),
                (deadline-1,'timeout','FAILED_OR_CONFLICTED_NO_RETRY')):
            case['terminal'].update(observed_ns=when,result=result)
            with self.subTest(when=when,result=result):self.assertEqual(classify_terminal_evidence(**case)['outcome'],outcome)

    def test_cancellation_request_is_not_cancelled_outcome(self):
        case=with_cancellation(terminal_case())
        self.assertEqual(classify_terminal_evidence(**case)['outcome'],'SUCCESS_TERMINAL_CONSISTENT')
        case['terminal']['result']='cancelled'
        self.assertEqual(classify_terminal_evidence(**case)['outcome'],'CANCELLED_REPORTED_NO_RETRY')
        case['terminal']['descendants']=1
        self.assertEqual(classify_terminal_evidence(**case)['outcome'],'FAILED_OR_CONFLICTED_NO_RETRY')
        case['terminal']['descendants']=None
        self.assertEqual(classify_terminal_evidence(**case)['outcome'],'UNCERTAIN_INCOMPLETE_NO_RETRY')

    def test_cancellation_requires_independent_bound_receipt(self):
        case=terminal_case();case['terminal']['result']='cancelled'
        with self.assertRaises(TerminalRefused):classify_terminal_evidence(**case)
        for drop in ('cancellation','expected_cancellation'):
            case=with_cancellation(terminal_case());del case[drop]
            with self.subTest(drop=drop),self.assertRaises(TerminalRefused):classify_terminal_evidence(**case)
        for key,value in with_cancellation(terminal_case())['cancellation'].items():
            case=with_cancellation(terminal_case());case['cancellation'][key]=True if type(value) is int else 'different'
            with self.subTest(key=key),self.assertRaises(TerminalRefused):classify_terminal_evidence(**case)

    def test_cancellation_time_cannot_predate_arm_or_follow_observation(self):
        for requested in (1,100):
            case=with_cancellation(terminal_case())
            case['expected_cancellation']=replace(case['expected_cancellation'],requested_ns=requested)
            case['cancellation']['requested_ns']=requested
            with self.subTest(requested=requested),self.assertRaises(TerminalRefused):classify_terminal_evidence(**case)

    def test_bad_independent_inputs_refused(self):
        for key in ('expected','window'):
            case=terminal_case();case[key]={}
            with self.subTest(key=key),self.assertRaises(TerminalRefused):classify_terminal_evidence(**case)
        for changes in ({'run_id':'0'*32},{'launch_id':[]},{'fold_idx':False},{'task':'unknown'},
                        {'source_sha256':'bad'},{'candidate_id':'../bad'}):
            with self.subTest(changes=changes),self.assertRaises(TerminalRefused):replace(terminal_case()['expected'],**changes)
        for changes in ({'nonce':[]},{'cancel_request_sha256':'bad'},{'requested_ns':True}):
            with self.subTest(changes=changes),self.assertRaises(TerminalRefused):replace(with_cancellation(terminal_case())['expected_cancellation'],**changes)


class ShortenedPredictionTests(unittest.TestCase):
    def test_independent_window_connects_to_real_r29_prediction_validation(self):
        bundle=synthetic_bundle();window=terminal_case(True)['window']
        bundle['records'][1].update(armed_ns=window.armed_ns,observed_ns=window.armed_ns+1,deadline_ns=window.effective_deadline_ns)
        # Historical R30 call stays strict; a caller must explicitly supply the
        # new independently pinned run/fold window to admit a shortened window.
        with self.assertRaises(EvidenceRefused):verify_fold_evidence(**bundle)
        self.assertEqual(verify_fold_evidence(**bundle,deadline_window=window)['status'],'OFFLINE_CONSISTENT_UNAUTHENTICATED')
        for key,value in (('armed_ns',window.armed_ns-1),('deadline_ns',window.fold_deadline_ns),
                          ('observed_ns',window.effective_deadline_ns+1)):
            original=bundle['records'][1][key];bundle['records'][1][key]=value
            with self.subTest(key=key),self.assertRaises(EvidenceRefused):verify_fold_evidence(**bundle,deadline_window=window)
            bundle['records'][1][key]=original
        with self.assertRaises(EvidenceRefused):verify_fold_evidence(**bundle,deadline_window={})
