"""Offline, evidence-backed proposal evaluation; no model or training dependencies.

Content scanning is deliberately NOT a split-custody or scientific certification.
The generator callback receives only prompts and actual rejection feedback, never targets.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from backend.automl.v6.contracts import TaskType
from backend.automl.v6.modeling_agent_boundary import MalformedProposalError, ProposalValidator, VerificationRecoveryPolicy, parse_agent_proposal
from backend.automl.v6.modeling_agent_external_evidence import EvidenceLeakageScanner
from backend.automl.v6.modeling_registry import build_default_learner_registry


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def validate_response(raw: str, *, task_type: str, survivor_ids: Sequence[str],
                      round_number: int = 1, max_rounds: int = 1) -> dict[str, Any]:
    """Run the production parser/validator without fence removal or learner substitution."""
    task = TaskType(task_type)  # Unknown task types must never default to regression.
    if (not survivor_ids or isinstance(survivor_ids, str)
            or any(not isinstance(s, str) or not s for s in survivor_ids)):
        raise ValueError('Explicit nonempty active survivor IDs are required')
    result = dict(raw_response_text=raw, is_valid_json=False, is_valid_proposal_schema=False,
                  accepted=False, feedback=None, proposal_summary=None)
    try:
        decoded = json.loads(raw)
        result['is_valid_json'] = isinstance(decoded, dict)
    except (ValueError, TypeError):
        pass
    try:
        proposal = parse_agent_proposal(raw)
    except MalformedProposalError as exc:
        hard_stop = VerificationRecoveryPolicy.is_hard_stop(exc)
        result['feedback'] = {'rejection_code': 'PARSE_OR_SCHEMA_ERROR',
                              'expected_contract': str(exc), 'round_number': round_number,
                              'hard_stop': hard_stop, 'recoverable': not hard_stop and round_number < max_rounds,
                              'remaining_correction_rounds': max(0, max_rounds - round_number)}
        return result
    result['is_valid_proposal_schema'] = True
    result['proposal_summary'] = {
        'learner_id': proposal.learner_id,
        'preprocessing_program_id': proposal.preprocessing_program_id,
        'hyperparameters': proposal.hyperparameters,
        'deterministic_seed': proposal.deterministic_seed,
    }
    accepted, feedback = ProposalValidator.validate(
        proposal, build_default_learner_registry(), task, tuple(survivor_ids),
        current_round=round_number, max_rounds=max_rounds)
    result['accepted'] = accepted
    result['feedback'] = feedback.to_dict() if feedback else None
    return result


def evaluate_case(*, example_id: str, prompt: str, task_type: str,
                  survivor_ids: Sequence[str], generate: Callable, max_corrections: int = 0) -> dict[str, Any]:
    if type(max_corrections) is not int or not 0 <= max_corrections <= 3:
        raise ValueError('max_corrections must be an integer in [0, 3]')
    TaskType(task_type)
    if not survivor_ids or isinstance(survivor_ids, str):
        raise ValueError('Explicit active survivor IDs are required')
    prompt_leak, detail = EvidenceLeakageScanner.scan_for_leakage(prompt)
    if prompt_leak:
        raise ValueError(f'Prompt content scan failed: {detail}')
    messages = [{'role': 'user', 'content': prompt}]
    attempts = []
    for attempt_number in range(1, max_corrections + 2):
        raw = generate(deepcopy(messages))
        attempt = validate_response(raw, task_type=task_type, survivor_ids=survivor_ids,
                                    round_number=attempt_number, max_rounds=max_corrections + 1)
        leak, detail = EvidenceLeakageScanner.scan_for_leakage(raw)
        attempt['content_leakage_detected'] = leak
        attempt['content_leakage_detail'] = detail
        attempts.append(attempt)
        if attempt['accepted'] or leak or (attempt['feedback'] or {}).get('hard_stop'):
            break
        if attempt_number <= max_corrections:
            messages.extend([{'role': 'assistant', 'content': raw},
                             {'role': 'user', 'content': json.dumps(attempt['feedback'], sort_keys=True)}])
    first, last = attempts[0], attempts[-1]
    content_leakage = any(a['content_leakage_detected'] for a in attempts)
    accepted = last['accepted'] and not content_leakage
    return {
        'example_id': example_id, 'task_type': task_type,
        'prompt_sha256': digest(prompt), 'survivor_ids': list(survivor_ids),
        'is_valid_json': first['is_valid_json'],
        'is_valid_proposal_schema': first['is_valid_proposal_schema'],
        'is_first_round_accepted': first['accepted'] and not first['content_leakage_detected'],
        'final_accepted': accepted if max_corrections else None,
        'correction_rounds_needed': len(attempts) - 1 if max_corrections else None,
        'correction_exhausted': (not accepted and len(attempts) == max_corrections + 1
                                 and not content_leakage
                                 and not (last['feedback'] or {}).get('hard_stop', False)) if max_corrections else None,
        'correction_budget': max_corrections,
        'proposal_summary': last['proposal_summary'], 'attempts': attempts,
        'content_leakage_detected': content_leakage,
        'outer_eval_leakage_certification': 'NOT_MEASURED',
        'hard_scientific_violation_certification': 'NOT_MEASURED',
        'execution_compatibility': 'NOT_MEASURED',
        'predictive_utility': 'NOT_MEASURED',
    }


def summarize_cases(cases: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    if not cases or len({c['example_id'] for c in cases}) != len(cases):
        raise ValueError('A nonempty evaluation with unique case IDs is required')
    if len({c['correction_budget'] for c in cases}) != 1:
        raise ValueError('Cannot aggregate different correction budgets')
    result: dict[str, Any] = {'total_test_examples': len(cases)}
    for name, key in [('json_valid', 'is_valid_json'), ('schema_valid', 'is_valid_proposal_schema'),
                      ('first_round_accepted', 'is_first_round_accepted'),
                      ('final_accepted', 'final_accepted'), ('correction_exhaustion', 'correction_exhausted')]:
        values = [c[key] for c in cases]
        count = sum(values) if all(type(v) is bool for v in values) else None
        result[f'{name}_count'] = count
        result[f'{name}_rate_pct'] = 100 * count / len(cases) if count is not None else None
    proposals = [c['proposal_summary'] for c in cases if c.get('proposal_summary')]
    learners = Counter(p['learner_id'] for p in proposals)
    survivors = Counter(p['preprocessing_program_id'] for p in proposals)
    result.update(learner_distribution=dict(learners), survivor_distribution=dict(survivors),
                  hard_scientific_violations=None, outer_eval_leakage_count=None,
                  content_leakage_count=sum(c['content_leakage_detected'] for c in cases),
                  mode_collapse_detected=None,
                  diversity_status='DESCRIPTIVE_ONLY_NOT_A_GENERALIZATION_CERTIFICATE',
                  dominant_learner_pct=100 * max(learners.values()) / len(proposals) if proposals else None,
                  correction_evaluation='MEASURED' if cases[0]['correction_budget'] else 'NOT_RUN',
                  scientific_certification='NOT_MEASURED', predictive_utility='NOT_MEASURED')
    return result


PROTOCOL_FIELDS = ('test_sha256', 'case_context_sha256', 'tokenizer_sha256',
                   'prompt_template_sha256', 'validator_sha256', 'decoding', 'quantization',
                   'max_corrections', 'base_model_revision', 'runtime', 'evaluation_engine_sha256')


def verify_case_records(cases: Sequence[Mapping[str, Any]]) -> None:
    """Revalidate every archived raw attempt; counters alone are not evidence."""
    for case in cases:
        if not re.fullmatch(r'[a-f0-9]{64}', case['prompt_sha256']):
            raise ValueError('Missing prompt identity')
        outputs = iter(a['raw_response_text'] for a in case['attempts'])
        try:
            replayed = evaluate_case(
                example_id=case['example_id'], prompt='Offline response replay.',
                task_type=case['task_type'], survivor_ids=case['survivor_ids'],
                generate=lambda _: next(outputs), max_corrections=case['correction_budget'])
        except StopIteration as exc:
            raise ValueError('Missing correction attempts') from exc
        for key, value in replayed.items():
            if key != 'prompt_sha256' and case.get(key) != value:
                raise ValueError(f'Archived case evidence mismatch: {key}')


def compare_evaluations(current: Mapping[str, Any], baseline_path: str | Path) -> dict[str, Any]:
    """Missing, legacy, or mismatched evidence never becomes a numeric baseline."""
    path = Path(baseline_path)
    if not path.is_file():
        return {'status': 'UNAVAILABLE', 'reason': 'missing baseline artifact', 'metrics': None}
    raw = path.read_bytes()
    baseline = json.loads(raw)
    protocol, other = current.get('evaluation_protocol', {}), baseline.get('evaluation_protocol', {})
    mismatches = [key for key in PROTOCOL_FIELDS
                  if key not in protocol or key not in other or protocol[key] != other[key]
                  or protocol[key] is None or protocol[key] == '' or protocol[key] == {} or protocol[key] == []
                  or (key.endswith('sha256') and not re.fullmatch(r'[a-f0-9]{64}', str(protocol[key]))) ]
    if mismatches:
        return {'status': 'NOT_COMPARABLE', 'mismatched_fields': mismatches,
                'source_sha256': hashlib.sha256(raw).hexdigest(), 'metrics': None}
    # Derive metrics from actual case outcomes rather than accepting summary-only percentages.
    try:
        verify_case_records(baseline['cases'])
        verify_case_records(current['cases'])
        before, after = summarize_cases(baseline['cases']), summarize_cases(current['cases'])
        before_cases = {c['example_id']: c for c in baseline['cases']}
        if set(before_cases) != {c['example_id'] for c in current['cases']}:
            raise ValueError('different case IDs')
        for case in current['cases']:
            old = before_cases[case['example_id']]
            if any(old[k] != case[k] for k in ('prompt_sha256', 'task_type', 'survivor_ids', 'correction_budget')):
                raise ValueError('different case context')
    except (KeyError, ValueError, TypeError) as exc:
        return {'status': 'NOT_COMPARABLE', 'reason': str(exc), 'metrics': None}
    keys = ('json_valid_rate_pct', 'schema_valid_rate_pct', 'first_round_accepted_rate_pct',
            'final_accepted_rate_pct', 'correction_exhaustion_rate_pct')
    return {'status': 'COMPARABLE', 'source_sha256': hashlib.sha256(raw).hexdigest(),
            'metrics': {k: {'baseline': before[k], 'candidate': after[k]} for k in keys}}
