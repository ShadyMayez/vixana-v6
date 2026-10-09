"""Corpus preparation tests use synthetic proposals only; no empirical claims or fits."""
from copy import deepcopy
import json

import pytest

from backend.automl.v6.modeling_corpus_preflight import audit_records, sample_training_for_review
from backend.automl.v6.modeling_evaluation_evidence import validate_response


def record():
    target = json.dumps({'proposal_id': 'p', 'learner_id': 'catboost',
                         'preprocessing_program_id': 'active', 'hyperparameters': {'depth': 6}})
    return {'example_id': 'one', 'dataset_family': 'family', 'split': 'train',
            'task_type': 'BINARY', 'prompt': 'Choose a model.', 'target': target,
            'active_survivor_ids': ['active'],
            'provenance': {'source': 'synthetic-test-only', 'source_run_id': 'run', 'configuration_sha256': 'a' * 64}}


def test_preflight_is_not_empirical_or_training_certification():
    result = audit_records([record()], family_splits={'family': 'train'})
    assert result['preflight_status'] == 'PASS'
    assert result['READY_FOR_1K_CORPUS_HUMAN_REVIEW'] == 'NO'
    assert result['MAIN_FINE_TUNING_STARTED'] == 'NO'
    assert len(result['missing_learners']) == 4
    assert result['pending_certifications']


@pytest.mark.parametrize('change,match', [
    ({'split': 'held_out'}, 'custody'),
    ({'active_survivor_ids': ['missing']}, 'Target rejected'),
    ({'prompt': 'outer_eval score: 0.99'}, 'leakage'),
    ({'task_type': 'UNKNOWN'}, 'UNKNOWN'),
])
def test_invalid_admission_rejected(change, match):
    row = record(); row.update(change)
    with pytest.raises(ValueError, match=match):
        audit_records([row], family_splits={'family': 'train'})


def test_seed_and_proposal_id_changes_do_not_create_new_configurations():
    row = record(); duplicate = deepcopy(row); duplicate['example_id'] = 'two'
    target = json.loads(duplicate['target']); target.update(proposal_id='another', deterministic_seed=123)
    duplicate['target'] = json.dumps(target)
    result = audit_records([row, duplicate], family_splits={'family': 'train'})
    assert result['preflight_status'] == 'FAIL' and result['normalized_duplicate_count'] == 1
    assert result['distinct_configurations_by_learner'] == {'catboost': 1}


def correction_record():
    row = record(); invalid = json.loads(row['target']); invalid['hyperparameters']['depth'] = 999
    raw = json.dumps(invalid)
    feedback = validate_response(raw, task_type='BINARY', survivor_ids=['active'], max_rounds=2)['feedback']
    row['correction'] = {'invalid_response': raw, 'expected_rejection_code': feedback['rejection_code'], 'feedback': feedback}
    return row


def test_correction_feedback_must_reproduce_exactly():
    row = correction_record()
    assert audit_records([row], family_splits={'family': 'train'})['correction_count'] == 1
    row['correction']['feedback']['expected_contract'] = 'invented'
    with pytest.raises(ValueError, match='feedback does not reproduce'):
        audit_records([row], family_splits={'family': 'train'})


def test_valid_original_cannot_be_claimed_as_rejection():
    row = correction_record(); row['correction']['invalid_response'] = row['target']
    with pytest.raises(ValueError, match='genuine recoverable rejection'):
        audit_records([row], family_splits={'family': 'train'})


def test_heldout_cannot_generate_correction_training():
    row = correction_record(); row['split'] = 'held_out'
    with pytest.raises(ValueError, match='Held-out families'):
        audit_records([row], family_splits={'family': 'held_out'})


def test_full_training_only_sample_is_reproducible_and_isolated():
    rows = []
    for i in range(510):
        row = record(); row['example_id'] = str(i); rows.append(row)
    sealed = record(); sealed.update(example_id='sealed', split='held_out')
    rows.append(sealed)
    sampled = sample_training_for_review(rows)
    assert len(sampled) == 500 and all(r['split'] == 'train' for r in sampled)
    assert sampled == sample_training_for_review(list(reversed(rows)))
    assert all('provenance' in r and 'target' in r and 'prompt' in r for r in sampled)
    sampled[0]['provenance']['source'] = 'mutated'
    assert all(r['provenance']['source'] == 'synthetic-test-only' for r in rows)
    with pytest.raises(ValueError, match='Insufficient'):
        sample_training_for_review([sealed] * 500)


def test_correction_rendering_includes_original_and_real_feedback():
    from backend.automl.v6.modeling_corpus_preflight import training_messages
    row = correction_record()
    messages = training_messages(row)
    assert [m['role'] for m in messages] == ['user', 'assistant', 'user', 'assistant']
    assert messages[1]['content'] == row['correction']['invalid_response']
    assert json.loads(messages[2]['content']) == row['correction']['feedback']
    assert messages[3]['content'] == row['target']


def test_token_census_counts_complete_correction_and_never_truncates():
    from backend.automl.v6.modeling_corpus_preflight import token_census
    class FakeTokenizer:
        def apply_chat_template(self, messages, **kwargs):
            assert kwargs['tokenize']
            return list(range(len(''.join(m['content'] for m in messages))))
    row = correction_record()
    result = token_census([row], tokenizer=FakeTokenizer(), context_limit=10)
    assert result['over_context_limit_count'] == 1
    assert result['total_tokens'] > len(row['prompt']) + len(row['target'])
    assert not result['truncation_applied']
    assert result['tokenizer_identity_certification'] == 'REQUIRED_SEPARATELY'


def test_real_correction_is_not_deduplicated_against_its_initial_proposal():
    original = record()
    corrected = correction_record(); corrected['example_id'] = 'correction'
    result = audit_records([original, corrected], family_splits={'family': 'train'})
    assert result['preflight_status'] == 'PASS'
    assert result['normalized_duplicate_count'] == 0


def test_tokenizer_structured_return_counts_input_ids_not_dictionary_keys():
    from backend.automl.v6.modeling_corpus_preflight import token_census
    class StructuredTokenizer:
        def apply_chat_template(self, messages, **kwargs):
            n = 40 if messages[-1]['role'] == 'assistant' else 25
            return {'input_ids': list(range(n)), 'attention_mask': [1] * n}
    result = token_census([record()], tokenizer=StructuredTokenizer(), context_limit=30)
    assert result['total_tokens'] == 40
    assert result['records'][0]['target_tokens'] == 15
    assert result['over_context_limit_count'] == 1
