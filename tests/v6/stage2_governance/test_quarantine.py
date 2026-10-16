import os
import pytest
from backend.automl.v6.stage2_governance.common import GovernanceError
from backend.automl.v6.stage2_governance.quarantine import read_synthetic_decoy


@pytest.mark.parametrize('path', ['../escape','/absolute','%2e%2e/escape','%252e%252e/escape',
                                  'foundation_5_10b/file','decoy_foundation_5_10b_data/file',
                                  'FOUNDATION_5_10B/file','a\\b','a//b'])
def test_lexical_denial_precedes_every_open(tmp_path, monkeypatch, path):
    def forbidden(*args, **kwargs):
        raise AssertionError('No filesystem open is allowed after lexical rejection')
    monkeypatch.setattr(os, 'open', forbidden)
    with pytest.raises(GovernanceError, match='QUARANTINE_PATH_ACCESS_REJECTED'):
        read_synthetic_decoy(str(tmp_path), path)


def test_decoy_symlink_escape_and_positive_control(tmp_path):
    scratch = tmp_path / 'scratch'; scratch.mkdir()
    decoy = tmp_path / 'decoy'; decoy.mkdir()
    (decoy / 'x').write_bytes(b'synthetic decoy')
    (scratch / 'escape').symlink_to(decoy, target_is_directory=True)
    (scratch / 'leaf').symlink_to(decoy / 'x')
    for relative in ('escape/x','leaf'):
        with pytest.raises(GovernanceError, match='QUARANTINE_PATH_ACCESS_REJECTED'):
            read_synthetic_decoy(str(scratch), relative)
    (scratch / 'ok.csv').write_bytes(b'x,y\n1,0\n')
    assert read_synthetic_decoy(str(scratch), 'ok.csv') == b'x,y\n1,0\n'


def test_root_ancestor_symlink_is_not_dereferenced(tmp_path):
    root = tmp_path/'root'; root.mkdir(); (root/'sub').mkdir()
    (tmp_path/'alias').symlink_to(root, target_is_directory=True)
    with pytest.raises(GovernanceError):
        read_synthetic_decoy(str(tmp_path/'alias'/'sub'), 'file')


def test_fifo_is_rejected_without_blocking(tmp_path):
    os.mkfifo(tmp_path/'pipe')
    with pytest.raises(GovernanceError):
        read_synthetic_decoy(str(tmp_path), 'pipe')
