"""On-demand comparison systems: where environments live, what the Studio and the CLI see, install and remove."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from backend.automl.comparison import install, run
from vixana_cli import cli


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("VIXANA_HOME", str(tmp_path))
    monkeypatch.delenv("VIXANA_COMPARATOR_VENVS", raising=False)
    monkeypatch.setattr(run, "REPO_ROOT", tmp_path / "no-repo")  # ignore the developer's artifacts/venvs
    return tmp_path


def _fake_venv(root: Path, system: str) -> Path:
    py = install.python_in(root / run.COMPARATORS[system]["venv"])
    py.parent.mkdir(parents=True)
    py.write_text("")
    return py


def test_every_comparator_has_an_install_spec():
    assert set(install.SPECS) == set(run.COMPARATORS)
    assert all(spec["packages"] and spec["size_gb"] > 0 for spec in install.SPECS.values())


def test_installed_environments_are_found_in_the_user_folder(home):
    assert install.compare_root() == home / "venvs" / "compare"
    assert not any(s["installed"] for s in run.available_systems() if not s["vixana"])
    _fake_venv(install.compare_root(), "flaml270")
    state = {s["system"]: s for s in run.available_systems()}
    assert state["flaml270"]["installed"] and not state["mljar"]["installed"]
    assert state["flaml270"]["size_gb"] == install.SPECS["flaml270"]["size_gb"]
    assert run.interpreter("flaml270").is_file()


def test_install_makes_a_venv_and_marks_it_ready(home, monkeypatch):
    calls = []

    class Done:
        stdout = iter(["Collecting flaml\n", "noise\n", "Successfully installed flaml-2.7.0\n"])
        returncode = 0

        def wait(self):
            return 0

    def fake_run(cmd, check):
        calls.append(cmd)
        if cmd[1:3] == ["-m", "venv"]:
            _fake_venv(install.compare_root(), "flaml270")

    monkeypatch.setattr(install.subprocess, "run", fake_run)
    monkeypatch.setattr(install.subprocess, "Popen", lambda cmd, **kw: calls.append(cmd) or Done())
    said = []
    venv = install.install("flaml270", say=said.append)
    assert (venv / install.READY).exists()
    assert calls[-1][-3:] == install.SPECS["flaml270"]["packages"]
    assert any("Successfully installed" in m for m in said) and not any("noise" in m for m in said)
    assert install.install("flaml270", say=said.append) == venv and said[-1].endswith("already installed")
    assert install.remove("flaml270") and not venv.exists()
    with pytest.raises(ValueError):
        install.install("auto-sklearn")


def test_h2o_says_when_java_is_missing(monkeypatch):
    monkeypatch.setattr(install.shutil, "which", lambda _name: None)
    assert "Java" in install.missing_requirement("h2o")
    assert install.missing_requirement("flaml270") == ""


def test_cli_compare_parser():
    args = cli.build_parser().parse_args(["compare", "run", "d.csv", "-t", "y", "--with", "flaml270,h2o", "--time", "1m"])
    assert (args.handler, args.compare_action, args.with_systems, args.time) == \
        (cli.cmd_compare, "run", "flaml270,h2o", 60.0)
    assert cli.build_parser().parse_args(["compare", "install", "all"]).names == ["all"]
    assert cli.build_parser().parse_args(["compare"]).compare_action is None
    assert run.normalize_systems("h2o, flaml270") == ["h2o", "flaml270"]
    with pytest.raises(ValueError):
        run.normalize_systems("autosklearn")


def test_plain_notebook_renders_estimators_as_code():
    """The results notebook writes fitted models as constructor code with only their non-default settings."""
    from lightgbm import LGBMClassifier
    from sklearn.compose import make_column_selector, make_column_transformer
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline

    from backend.automl.plain_notebook import Unrenderable, render

    imports: set[str] = set()
    code = render(LGBMClassifier(n_estimators=3000, learning_rate=0.05, verbose=-1), imports)
    assert eval(code, {"LGBMClassifier": LGBMClassifier}).get_params() == \
        LGBMClassifier(n_estimators=3000, learning_rate=0.05, verbose=-1).get_params()
    assert "from lightgbm import LGBMClassifier" in imports and "num_leaves" not in code
    pipe = make_pipeline(make_column_transformer((SimpleImputer(strategy="median"),
                                                  make_column_selector(dtype_include="number"))),
                         LogisticRegression(max_iter=2000))
    imports = set()
    code = render(pipe, imports)
    assert "missing_values" not in code and "make_column_selector(dtype_include='number')" in code
    ns: dict = {}
    exec("\n".join(sorted(imports)), ns)
    rebuilt = eval(code, ns)
    assert repr(rebuilt.steps[-1][1]) == "LogisticRegression(max_iter=2000)"
    with pytest.raises(Unrenderable):
        render(lambda x: x, set())
