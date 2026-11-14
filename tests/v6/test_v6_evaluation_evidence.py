"""Offline regressions: no model loading, corpus construction, or training."""
import json
from pathlib import Path

import pytest


def test_report_survivor_table_matches_archived_raw_responses():
    archive = Path('artifacts/llm_finetune/foundation_5_9/held_out_evaluation.json')
    if not archive.exists():
        pytest.skip('Optional historical evaluation archive is not installed')
    cases = json.loads(archive.read_text())['cases']
    for report in (Path('docs/architecture/V6_MODELING_FOUNDATION_5_9_REPORT.md'),
                   Path('docs/legacy/root-material/foundation-reports/V6_MODELING_FOUNDATION_5_9_REPORT.md')):
        text = report.read_text()
        for case in cases:
            row = next(line for line in text.splitlines()
                       if line.startswith('| ') and f"`{case['example_id']}`" in line)
            survivor = json.loads(case['raw_response_text'])['preprocessing_program_id']
            assert f'`{survivor}`' in row

from backend.automl.v6.modeling_evaluation_evidence import (
    PROTOCOL_FIELDS, compare_evaluations, digest, evaluate_case, summarize_cases, validate_response,
)
from backend.automl.v6.evaluate_finetuned_adapter_5_9 import run_standalone_reload_and_eval


def proposal(**changes):
    return json.dumps(dict(proposal_id='p', learner_id='catboost', preprocessing_program_id='active',
                           hyperparameters={'iterations': 100, 'depth': 6}, **changes))


def case(responses, budget=0):
    calls = []
    outputs = iter(responses)
    def generate(messages):
        calls.append(messages)
        return next(outputs)
    result = evaluate_case(example_id='one', prompt='Choose a model.', task_type='BINARY',
                           survivor_ids=['active'], generate=generate, max_corrections=budget)
    return result, calls


def test_strict_json_does_not_strip_markdown():
    result = validate_response('```json\n' + proposal() + '\n```', task_type='BINARY', survivor_ids=['active'])
    assert not result['accepted'] and not result['is_valid_json']


def test_context_survivor_rejection_and_unknown_task():
    result = validate_response(proposal(), task_type='BINARY', survivor_ids=['different'])
    assert result['feedback']['rejection_code'] == 'UNKNOWN_PREPROCESSING_PROGRAM'
    with pytest.raises(ValueError):
        validate_response(proposal(), task_type='typo', survivor_ids=['active'])


def test_correction_loop_uses_real_feedback_without_target():
    bad = json.loads(proposal()); bad['hyperparameters']['depth'] = 999
    result, calls = case([json.dumps(bad), proposal()], budget=2)
    assert not result['is_first_round_accepted'] and result['final_accepted']
    assert result['correction_rounds_needed'] == 1
    assert len(calls) == 2
    feedback = json.loads(calls[1][-1]['content'])
    assert feedback['rejection_code'] == 'PARAMETER_ABOVE_MAX'
    assert feedback == result['attempts'][0]['feedback']
    assert not result['correction_exhausted']


def test_exhaustion_requires_consuming_correction_budget():
    result, calls = case(['bad', 'bad', 'bad'], budget=2)
    assert len(calls) == 3 and result['correction_exhausted']
    assert result['correction_rounds_needed'] == 2 and not result['final_accepted']


def test_no_loop_no_recovery_or_scientific_claims():
    result, calls = case([proposal()])
    summary = summarize_cases([result])
    assert len(calls) == 1 and summary['first_round_accepted_rate_pct'] == 100
    for key in ('final_accepted_rate_pct', 'correction_exhaustion_rate_pct',
                'hard_scientific_violations', 'outer_eval_leakage_count', 'mode_collapse_detected'):
        assert summary[key] is None
    assert summary['survivor_distribution'] == {'active': 1}


def test_generation_exception_is_not_swallowed():
    def generate(_):
        raise RuntimeError('backend failure')
    with pytest.raises(RuntimeError, match='backend failure'):
        evaluate_case(example_id='x', prompt='Choose.', task_type='BINARY', survivor_ids=['active'], generate=generate)


def test_content_leakage_stops_instead_of_repairing():
    bad = json.loads(proposal()); bad['outer_eval'] = {'score': .9}
    result, calls = case([json.dumps(bad)], budget=2)
    assert len(calls) == 1 and result['content_leakage_detected']
    assert not result['final_accepted'] and not result['correction_exhausted']


def test_unsafe_live_evaluator_defaults_fail_before_gpu_load():
    with pytest.raises(ValueError, match='historical artifacts are frozen'):
        run_standalone_reload_and_eval()
    with pytest.raises(ValueError, match='outside all frozen inputs'):
        run_standalone_reload_and_eval(output_dir='artifacts/llm_finetune/foundation_5_9/new', case_context_path='missing')


def test_missing_and_legacy_baselines_do_not_invent_metrics(tmp_path):
    path = tmp_path / 'baseline.json'
    assert compare_evaluations({}, path)['metrics'] is None
    path.write_text(json.dumps({'validator_accepted_rate_pct': 0.0}))
    assert compare_evaluations({}, path)['status'] == 'NOT_COMPARABLE'


def test_matched_comparison_recomputes_case_metrics(tmp_path):
    result, _ = case([proposal()])
    protocol = {k: ('a' * 64 if k.endswith('sha256') else 'same') for k in PROTOCOL_FIELDS}
    current = {'evaluation_protocol': protocol, 'cases': [result]}
    baseline = dict(current, first_round_accepted_rate_pct=0)
    path = tmp_path / 'baseline.json'; path.write_text(json.dumps(baseline))
    comparison = compare_evaluations(current, path)
    assert comparison['status'] == 'COMPARABLE'
    assert comparison['metrics']['first_round_accepted_rate_pct']['baseline'] == 100
    baseline['cases'][0]['prompt_sha256'] = 'different'
    path.write_text(json.dumps(baseline))
    # Keep candidate independent of mutated baseline objects.
    current['cases'] = [case([proposal()])[0]]
    assert compare_evaluations(current, path)['status'] == 'NOT_COMPARABLE'


def test_missing_or_duplicate_cases_cannot_pass():
    with pytest.raises(ValueError):
        summarize_cases([])
    result, _ = case([proposal()])
    with pytest.raises(ValueError):
        summarize_cases([result, result])


def test_empty_protocol_values_cannot_make_comparison_valid(tmp_path):
    result, _ = case([proposal()])
    data = {'evaluation_protocol': {k: None for k in PROTOCOL_FIELDS}, 'cases': [result]}
    path = tmp_path / 'baseline.json'; path.write_text(json.dumps(data))
    assert compare_evaluations(data, path)['status'] == 'NOT_COMPARABLE'


def test_baseline_case_flags_cannot_override_invalid_raw_output(tmp_path):
    import copy
    result, _ = case([proposal()])
    current = {'evaluation_protocol': {k: ('a' * 64 if k.endswith('sha256') else 'same') for k in PROTOCOL_FIELDS},
               'cases': [result]}
    baseline = copy.deepcopy(current)
    baseline['cases'][0]['attempts'][0]['raw_response_text'] = 'not JSON'
    path = tmp_path / 'baseline.json'; path.write_text(json.dumps(baseline))
    assert compare_evaluations(current, path)['status'] == 'NOT_COMPARABLE'
