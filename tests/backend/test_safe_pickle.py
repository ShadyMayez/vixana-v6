"""A model file that names code (os.system, eval, by-value functions) is refused before ``joblib.load`` runs it."""

from __future__ import annotations

import os
import pickle
import subprocess
from collections import OrderedDict

import numpy as np
import pytest

from backend.automl.safe_pickle import UnsafeModelFile, check_model_file, problems


class _System:
    def __reduce__(self):
        return (os.system, ("echo should-not-run",))


class _Popen:
    def __reduce__(self):
        return (subprocess.Popen, (["true"],))


class _Eval:
    def __reduce__(self):
        return (eval, ("1+1",))


@pytest.mark.parametrize("payload", [_System(), _Popen(), _Eval()])
@pytest.mark.parametrize("protocol", [2, 4, 5])
def test_code_running_pickles_are_refused(tmp_path, payload, protocol):
    path = tmp_path / "evil.pkl"
    path.write_bytes(pickle.dumps(payload, protocol=protocol))
    assert problems(path)
    with pytest.raises(UnsafeModelFile):
        check_model_file(path)


def test_nested_pickle_is_checked(tmp_path):
    inner = pickle.dumps(_System(), protocol=4)
    path = tmp_path / "outer.pkl"
    path.write_bytes(pickle.dumps({"inner": inner}, protocol=4))
    assert problems(path)


def test_plain_model_parts_pass(tmp_path):
    from sklearn.linear_model import LogisticRegression

    model = LogisticRegression().fit(np.array([[0.0], [1.0], [2.0], [3.0]]), [0, 0, 1, 1])
    path = tmp_path / "ok.pkl"
    path.write_bytes(pickle.dumps({"model": model, "meta": OrderedDict(a=1), "s": slice(1, 2)}, protocol=5))
    assert problems(path) == []
    check_model_file(path)


def test_cli_load_model_refuses_before_loading(tmp_path):
    from vixana_cli.engine import load_model

    marker = tmp_path / "ran"

    class _Touch:
        def __reduce__(self):
            return (os.system, (f"touch {marker}",))

    path = tmp_path / "model.pkl"
    path.write_bytes(pickle.dumps(_Touch()))
    with pytest.raises(UnsafeModelFile):
        load_model(path)
    assert not marker.exists()
