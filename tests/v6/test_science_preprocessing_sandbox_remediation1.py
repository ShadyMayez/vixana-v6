"""Pure safety checks for the no-fit, fixed-case preprocessing sandbox."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from scripts.successor_preparation.science_preprocessing_sandbox_remediation1 import launcher, snapshot


def test_mount_command_contains_only_staged_project_sources(tmp_path: Path) -> None:
    for name in ('source', 'runtime', 'system_lib64'):
        (tmp_path / name).mkdir()
    command = launcher._bwrap_command(tmp_path, '--preflight')
    origins = [command[index + 1] for index, value in enumerate(command) if value == '--ro-bind']
    assert str(snapshot.REPO) not in origins
    assert '/srv/vixana/backend/.venv312' not in origins
    assert '/usr/lib64' not in origins
    assert origins == [
        '/usr/bin/python3.12', str(tmp_path / 'system_lib64'),
        '/sys/fs/cgroup', str(tmp_path / 'source'), str(tmp_path / 'runtime'),
    ]
    assert '--unshare-net' in command
    assert '--unshare-pid' in command


def test_case_interface_is_closed_to_the_five_fixed_ids(tmp_path: Path) -> None:
    for name in ('source', 'runtime', 'system_lib64'):
        (tmp_path / name).mkdir()
    for case in launcher.CASES:
        command = launcher._bwrap_command(tmp_path, '--case', case)
        assert command[-2:] == ['--case', case]
    with pytest.raises(ValueError):
        launcher._bwrap_command(tmp_path, '--case', 'caller_selected_dataset')
    with pytest.raises(ValueError):
        launcher._bwrap_command(tmp_path, '--preflight', 'standard')


def test_pinned_native_source_rejects_unreviewed_bytes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    changed = dict(snapshot.REVIEWED_SOURCE_SHA256)
    changed['backend/automl/v6/preprocessing_executor.py'] = '0' * 64
    monkeypatch.setattr(snapshot, 'REVIEWED_SOURCE_SHA256', changed)
    with pytest.raises(RuntimeError, match='Reviewed source identity changed'):
        snapshot.build_snapshot(tmp_path)


def test_campaign_without_explicit_step_cannot_stage_or_fit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, 'argv', ['launcher', '--campaign'])
    with pytest.raises(SystemExit) as exc:
        launcher.main()
    assert exc.value.code == 2
