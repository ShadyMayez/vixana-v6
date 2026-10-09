"""Interrupted-run recovery must preserve custody and explicit quarantine."""
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from scripts.resume_foundation_5_10b import checkpoint_matches, finished_jobs


def checkpoint():
    descriptor = {'dataset_id': '12', 'dataset_sha256': 'source-hash'}
    receipt = {'dataset_id': '12', 'dataset_sha256': 'source-hash',
               'descriptor': descriptor, 'acquisition_manifest_sha256': 'manifest',
               'all_evaluations': [{'candidate_digest': 'a'}, {'candidate_digest': 'b'}]}
    candidates = [SimpleNamespace(candidate_digest='b'), SimpleNamespace(candidate_digest='a')]
    return receipt, candidates, descriptor


def test_checkpoint_accepts_ranked_order_without_refitting():
    receipt, candidates, descriptor = checkpoint()
    assert checkpoint_matches(receipt, candidates, descriptor, 'manifest')


@pytest.mark.parametrize('field,value', [
    ('dataset_id', 'other'), ('dataset_sha256', 'changed'),
    ('acquisition_manifest_sha256', 'changed'), ('descriptor', {}),
    ('all_evaluations', [{'candidate_digest': 'a'}, {'candidate_digest': 'a'}]),
])
def test_checkpoint_rejects_stale_or_wrong_membership(field, value):
    receipt, candidates, descriptor = checkpoint()
    receipt = deepcopy(receipt)
    receipt[field] = value
    assert not checkpoint_matches(receipt, candidates, descriptor, 'manifest')


def test_finished_jobs_retains_timeout_and_requires_success_receipt(tmp_path):
    (tmp_path / 'logs').mkdir()
    (tmp_path / 'evaluations').mkdir()
    successful = {'dataset_id': '12', 'exit_code': 0, 'log': str(tmp_path / 'logs/12.log')}
    timeout = {'dataset_id': '13', 'exit_code': 'TIMEOUT', 'log': 'unused'}
    (tmp_path / 'logs/12.log').write_text('DATASET_COMPLETE 12\n')
    (tmp_path / 'logs/evaluation.log').write_text(
        f'DATASET_FINISHED 1 2 {successful}\nDATASET_FINISHED 2 2 {timeout}\n')
    with pytest.raises(ValueError, match='Missing completed'):
        finished_jobs(tmp_path)
    (tmp_path / 'evaluations/12.json').write_text(json.dumps({'saved': True}))
    assert finished_jobs(tmp_path) == {'12': successful, '13': timeout}


def test_unexpected_old_failure_cannot_be_relabelled_as_resume(tmp_path):
    (tmp_path / 'logs').mkdir()
    event = {'dataset_id': '12', 'exit_code': 1, 'log': 'unused'}
    (tmp_path / 'logs/evaluation.log').write_text(f'DATASET_FINISHED 1 1 {event}\n')
    with pytest.raises(ValueError, match='Unexpected previous worker failure'):
        finished_jobs(tmp_path)
