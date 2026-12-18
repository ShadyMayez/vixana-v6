"""Skill packs: a missing Git or a slow download says what to do, not a raw system error."""
from __future__ import annotations

import subprocess

import pytest

from backend.assistant import skill_packs as sp


def test_install_without_git_says_how_to_fix_it(tmp_path, monkeypatch):
    monkeypatch.setattr(sp.shutil, "which", lambda name: None)
    packs = sp.SkillPacks(tmp_path)
    with pytest.raises(sp.PackError) as err:
        packs.install("superpowers")
    assert "Git is not installed" in str(err.value)
    assert not (tmp_path / "skills" / "superpowers").exists()


def test_update_without_git_says_how_to_fix_it(tmp_path, monkeypatch):
    (tmp_path / "skills" / "superpowers" / ".git").mkdir(parents=True)
    monkeypatch.setattr(sp.shutil, "which", lambda name: None)
    with pytest.raises(sp.PackError) as err:
        sp.SkillPacks(tmp_path).update("superpowers")
    assert "Install Git" in str(err.value)


def test_git_vanishing_during_the_job_is_explained():
    job = {"status": "running", "lines": []}
    def boom(*a, **k):
        raise FileNotFoundError(2, "No such file or directory: 'git'")
    orig = sp.subprocess.run
    sp.subprocess.run = boom
    try:
        sp.SkillPacks._git(job, ["git", "clone"], None)
    finally:
        sp.subprocess.run = orig
    assert job["status"] == "error" and "Git is not installed" in job["lines"][0]


def test_a_stuck_download_gets_a_plain_timeout_message():
    job = {"status": "running", "lines": []}
    def slow(*a, **k):
        raise subprocess.TimeoutExpired("git", 600)
    orig = sp.subprocess.run
    sp.subprocess.run = slow
    try:
        sp.SkillPacks._git(job, ["git", "clone"], None)
    finally:
        sp.subprocess.run = orig
    assert job["status"] == "error" and "10 minutes" in job["lines"][0]
