"""The ``vixana`` terminal tool: duration parsing, table I/O, banner fallback, argparse wiring, and one tiny
fit -> predict -> evaluate -> info round trip through ``bin/vixana`` (200 rows, 20 s budget, 1 thread)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from vixana_cli import banner, cli, data

REPO = Path(__file__).resolve().parents[1]
LAUNCHER = REPO / "bin" / "vixana"


# ---------------------------------------------------------------- durations
@pytest.mark.parametrize("text, seconds", [
    ("300", 300.0), ("90s", 90.0), ("5m", 300.0), ("1.5h", 5400.0), ("1h30m", 5400.0), (" 2M ", 120.0),
    ("1h0m5s", 3605.0), ("0.5", 0.5),
])
def test_parse_duration_accepts(text, seconds):
    assert data.parse_duration(text) == seconds


@pytest.mark.parametrize("text", ["", "5q", "m", "-5", "0", "0m", "5 m", "1h-", "h1", "1.5.2s", "abc"])
def test_parse_duration_rejects(text):
    with pytest.raises(ValueError, match="invalid time"):
        data.parse_duration(text)


def test_format_duration():
    assert data.format_duration(None) == "no limit"
    assert data.format_duration(12.34) == "12.3s"
    assert data.format_duration(300) == "5m00s"
    assert data.format_duration(5400) == "1h30m00s"


# ---------------------------------------------------------------- tables
def _frame() -> pd.DataFrame:
    return pd.DataFrame({"a": [1.5, 2.0, None], "b": ["x", "y", "z"], "y": [0, 1, 0]})


@pytest.mark.parametrize("name", ["t.csv", "t.tsv", "t.txt", "t.parquet", "t.pq", "t.feather", "t.json", "t.jsonl",
                                  "t.xlsx"])
def test_write_then_read_round_trip(tmp_path, name):
    path = data.write_table(_frame(), tmp_path / name)
    back = data.read_table(path)
    assert list(back.columns) == ["a", "b", "y"]
    assert back["b"].tolist() == ["x", "y", "z"]
    assert back["y"].tolist() == [0, 1, 0]
    assert pd.isna(back["a"].iloc[2]) and back["a"].iloc[0] == 1.5


@pytest.mark.parametrize("sep", [";", "\t", ","])
def test_csv_separator_is_sniffed(tmp_path, sep):
    path = tmp_path / "t.csv"
    path.write_text(sep.join(["a", "b", "y"]) + "\n" + sep.join(["1.5", "x", "0"]) + "\n" + sep.join(["2", "y", "1"]) + "\n")
    df = data.read_table(path)
    assert list(df.columns) == ["a", "b", "y"] and df.shape == (2, 3)


def test_read_errors_are_data_errors(tmp_path):
    with pytest.raises(data.DataError, match="not found"):
        data.read_table(tmp_path / "missing.csv")
    (tmp_path / "t.xyz").write_text("a\n1\n")
    with pytest.raises(data.DataError, match="unsupported file type"):
        data.read_table(tmp_path / "t.xyz")
    with pytest.raises(data.DataError, match="unsupported output type"):
        data.write_table(_frame(), tmp_path / "out.xyz")


# ---------------------------------------------------------------- banner
class _Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_banner_fallbacks():
    tty = (_Tty(), _Tty())
    assert banner.use_logo(width=100, streams=tty, env={}) is True
    assert banner.use_logo(width=49, streams=tty, env={}) is False                      # narrow terminal
    assert banner.use_logo(width=100, streams=tty, env={"NO_COLOR": "1"}) is False      # NO_COLOR
    assert banner.use_logo(width=100, streams=(_Tty(), io.StringIO()), env={}) is False  # stderr not a TTY
    assert banner.use_logo(width=100, streams=(io.StringIO(), _Tty()), env={}) is False  # stdout not a TTY


def test_banner_render_monochrome():
    assert banner.render(False).plain == "VIXANA"
    logo = banner.render(True)
    assert logo.plain == banner.LOGO
    assert {str(span.style) for span in logo.spans} <= {"bold", "dim"}  # no hard-coded colours
    assert banner.LOGO.splitlines()[0] == "██╗   ██╗██╗██╗  ██╗ █████╗ ███╗   ██╗ █████╗"


# ---------------------------------------------------------------- argparse wiring
def test_parser_defaults_and_options():
    args = cli.build_parser().parse_args(["fit", "train.csv", "-t", "y"])
    assert (args.data, args.target, args.time, args.task, args.seed, args.threads, args.output, args.json) == \
        ("train.csv", "y", 300.0, "auto", 42, None, None, False)
    args = cli.build_parser().parse_args(
        ["fit", "d.parquet", "--target", "c", "--time", "1h30m", "--task", "regression", "--threads", "2", "-o",
         "m.vixana", "--json", "--debug"])
    assert (args.time, args.task, args.threads, args.output, args.json, args.debug) == \
        (5400.0, "regression", 2, "m.vixana", True, True)
    args = cli.build_parser().parse_args(["--debug", "predict", "m.vixana", "d.csv", "--proba", "-o", "p.csv"])
    assert (args.model, args.data, args.proba, args.output, args.debug) == ("m.vixana", "d.csv", True, "p.csv", True)
    assert cli.build_parser().parse_args(["info", "m.vixana", "--json"]).handler is cli.cmd_info


@pytest.mark.parametrize("argv", [["fit", "x.csv"], ["fit", "x.csv", "-t", "y", "--time", "5q"],
                                  ["fit", "x.csv", "-t", "y", "--threads", "0"], ["predict", "m.vixana"],
                                  ["bogus"], ["fit", "x.csv", "-t", "y", "--task", "ranking"]])
def test_usage_errors_exit_2(argv, capsys):
    assert cli.main(argv) == 2


def test_home_version_and_errors(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main([]) == 0
    err = capsys.readouterr().err
    assert "VIXANA" in err and "production build" in err and "fit" in err
    assert cli.main(["version", "--json"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["execution_class"] == "PRODUCTION" and info["vixana"]
    assert cli.main(["fit", "missing.csv", "-t", "y", "--json"]) == 1
    captured = capsys.readouterr()
    assert "file not found" in captured.err and json.loads(captured.out) == {"error": "file not found: missing.csv"}
    data.write_table(_frame(), tmp_path / "t.csv")
    assert cli.main(["fit", "t.csv", "-t", "why"]) == 1
    assert "column 'why' is not in the data" in capsys.readouterr().err
    assert cli.main(["info", "nope.vixana"]) == 1


def test_light_commands_do_not_import_the_engine():
    code = ("import sys; from vixana_cli.cli import main; main(['version']); main([]);"
            "print('pandas' in sys.modules, 'backend.automl.vixana_core_v5_7' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, check=True).stdout
    assert out.strip().splitlines()[-1] == "False False"


# ---------------------------------------------------------------- end to end
def _vixana(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "NO_COLOR": "1"}
    return subprocess.run([str(LAUNCHER), *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=300)


def test_fit_predict_evaluate_info_round_trip(tmp_path):
    from sklearn.datasets import load_breast_cancer

    frame = load_breast_cancer(as_frame=True).frame.sample(300, random_state=0).reset_index(drop=True)
    frame.iloc[:200].to_csv(tmp_path / "train.csv", index=False)
    frame.iloc[200:].to_csv(tmp_path / "test.csv", sep=";", index=False)  # the target column is ignored by predict

    fit = _vixana("fit", "train.csv", "-t", "target", "--time", "20s", "--threads", "1", "--json", cwd=tmp_path)
    assert fit.returncode == 0, fit.stderr
    result = json.loads(fit.stdout)  # stdout is only JSON; the UI went to stderr
    assert result["model_path"] == "train.vixana" and (tmp_path / "train.vixana").is_file()
    _assert_clean(tmp_path / "train.vixana")
    assert result["task_type"] == "BINARY" and result["metric_id"] == "roc_auc" and result["rows"] == 200
    assert result["engine"] == "cpu" and result["summary"]["system"] == "Vixana Core V5.7.1"
    assert 0.5 < result["oof_metrics"]["roc_auc"] <= 1.0
    assert any(r["status"] == "COMPLETED" for r in result["leaderboard"])
    assert "PRODUCTION" in result["summary"]["execution_class"]

    again = _vixana("fit", "train.csv", "-t", "target", "--time", "20s", cwd=tmp_path)
    assert again.returncode == 1 and "--force" in again.stderr

    pred = _vixana("predict", "train.vixana", "test.csv", "--proba", cwd=tmp_path)
    assert pred.returncode == 0, pred.stderr
    out = pd.read_csv(tmp_path / "test.predictions.csv")
    assert list(out.columns) == ["prediction", "p_1", "p_0"] and len(out) == 100
    assert set(out["prediction"]) <= {0, 1}
    assert ((out["p_0"] + out["p_1"]) - 1).abs().max() < 1e-6

    evaluate = _vixana("evaluate", "train.vixana", "test.csv", "--json", cwd=tmp_path)
    assert evaluate.returncode == 0, evaluate.stderr
    metrics = json.loads(evaluate.stdout)["metrics"]
    assert metrics["rows_scored"] == 100 and 0.5 < metrics["roc_auc"] <= 1.0

    info = _vixana("info", "train.vixana", cwd=tmp_path)
    assert info.returncode == 0, info.stderr
    assert "Leaderboard" in info.stderr and "roc_auc" in info.stderr and "production build" in info.stderr
    info_json = json.loads(_vixana("info", "train.vixana", "--json", cwd=tmp_path).stdout)
    assert info_json["cli"]["rows"] == 200 and info_json["summary"]["system"] == "Vixana Core V5.7.1"
    assert info_json["engine"] == "cpu" and info_json["cli"]["engine_name"] == "Vixana Core V5.7.1"

    no_target = _vixana("evaluate", "train.vixana", "test.predictions.csv", cwd=tmp_path)
    assert no_target.returncode == 1 and "no target column" in no_target.stderr


# ---------------------------------------------------------------- release mode
def test_release_mode_hides_internals(tmp_path, monkeypatch, capsys):
    from vixana_cli import release

    monkeypatch.setenv("VIXANA_RELEASE", "1")
    monkeypatch.chdir(tmp_path)
    root = str(REPO)
    assert release.scrub(f"Checkpoint not found at '{root}/artifacts/x.ckpt'") == "Checkpoint not found at '<internal>'"
    assert release.scrub("bad file /data/my train.csv") == "bad file /data/my train.csv"  # user paths stay
    assert "--debug" not in _help(capsys)

    assert cli.main(["doctor", "--json"]) in (0, 1)
    out = capsys.readouterr().out
    assert root not in out and sys.executable not in out and "backend.automl" not in out
    checks = {c["check"]: c["detail"] for c in json.loads(out)["checks"]}
    assert checks["freeze"] == "consistent" and checks["tabicl checkpoint"].split()[0] in ("present", "missing")

    assert cli.main(["predict", "nope.vixana", "x.csv", "--debug"]) == 1
    err = capsys.readouterr().err
    assert "Traceback" not in err and "--debug" not in err
    monkeypatch.setattr(cli, "cmd_version", lambda args, ui: (_ for _ in ()).throw(RuntimeError(f"boom in {root}/x.py")))
    assert cli.main(["--debug", "--version"]) == 1
    err = capsys.readouterr().err
    assert "Traceback" not in err and root not in err and "<internal>" in err


def _help(capsys) -> str:
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["fit", "--help"])
    return capsys.readouterr().out


# ---------------------------------------------------------------- packaging
def _packaging(name: str):
    import importlib.util

    spec = importlib.util.spec_from_file_location(f"packaging_{name}", REPO / "packaging" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_runtime_data_keeps_only_what_the_engine_reads(tmp_path):
    runtime = _packaging("runtime_data")
    paths = runtime.write(tmp_path)
    runtime.check(tmp_path)
    assert runtime.engine_view(tmp_path) == runtime.engine_view(REPO)
    for path in paths:
        text = path.read_text()
        assert ".py" not in text and "autogluon" not in text.lower() and "sha256" not in text


def test_check_release_flags_repo_code_and_paths(tmp_path):
    check = _packaging("check_release")
    clean = tmp_path / "clean"
    (clean / "vixana").mkdir(parents=True)
    (clean / "vixana" / "vixana").write_bytes(b"\x7fELF" + b"backend.automl.v6.research_core_v5_7" + bytes(100))
    _packaging("runtime_data").write(clean / "vixana")
    (clean / "vixana" / "thirdparty.py").write_text("x = 1\n")
    assert check.main(["--dist", str(clean)]) == 0

    for name, content in [
        ("backend/automl/v6/research_core_v5_7.py", b"x = 1\n"),
        ("lib/backend/automl/v6/__pycache__/app_core_v5_7.cpython-312.pyc", b"\x00"),
        ("helper.py", b"# RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED\n"),
        ("lib/libengine.so", str(REPO).encode() + b"/backend"),
        ("lib/libother.so", b"\x00compiled from backend/automl/v6/research_core_v5_5_1.py\x00"),
    ]:
        bad = tmp_path / f"bad{abs(hash(name))}"
        (bad / name).parent.mkdir(parents=True)
        (bad / name).write_bytes(content)
        assert check.main(["--dist", str(bad)]) == 1, name


# ---------------------------------------------------------------- model files carry no engine code
def _audit_unpickle(path: Path) -> dict:
    """Load a pickle with every by-value constructor wrapped (the audit unpickler): code objects, functions and
    classes that cloudpickle rebuilt from bytecode, plus every global imported by name."""
    import pickle
    import types

    found = {"code": [], "functions": [], "classes": [], "globals": set()}

    def code_type(*args, **kw):
        co = types.CodeType(*args, **kw)
        found["code"].append(getattr(co, "co_qualname", co.co_name))
        return co

    class Audit(pickle.Unpickler):
        def find_class(self, module, name):
            found["globals"].add((module, name))
            obj = super().find_class(module, name)
            if name == "_builtin_type":
                return lambda n, _f=obj: code_type if n == "CodeType" else _f(n)
            if name == "_make_function":
                return lambda *a, _f=obj, **k: (found["functions"].append(a[2]), _f(*a, **k))[1]
            if name in ("_make_skeleton_class", "_make_skeleton_enum"):
                return lambda *a, _f=obj, **k: (found["classes"].append(a[1]), _f(*a, **k))[1]
            return obj

    with open(path, "rb") as handle:
        found["object"] = Audit(handle).load()
    return found


def _assert_clean(path: Path) -> dict:
    from vixana_cli import model_io

    audit = _audit_unpickle(path)
    assert audit["code"] == [] and audit["functions"] == [] and audit["classes"] == [], audit
    assert model_io.audit_file(path, roots=[str(REPO), str(REPO.resolve()), str(Path.home())]) == []
    raw = path.read_bytes()
    assert str(REPO).encode() not in raw and str(Path.home()).encode() not in raw
    return audit


@pytest.mark.parametrize("module", ["research_core_v5_5_1", "research_core_v5_7"])
def test_engine_local_objects_are_saved_by_name(tmp_path, module):
    import importlib
    import time

    import joblib
    import numpy as np
    import xgboost as xgb

    from vixana_cli import model_io

    V = importlib.import_module(f"backend.automl.v6.{module}")
    rs = np.random.RandomState(0)
    X = pd.DataFrame(rs.randn(80, 4), columns=list("abcd"))
    y = (X.a + X.b > 0).astype(int).to_numpy()

    # TabM network (local class Net) behind the RealMLP preprocessing (local clip lambda)
    tabm = V._TorchMLP(V._robust_pre("BINARY"), False, "log_loss", 2, 0, 1, 3, width=16, style="tabm", members=2,
                       batch=32)
    tabm.fit(X, y, time.perf_counter() + 30, False)
    before = tabm.predict_proba(X)
    model_io.save_object(tabm, tmp_path / "tabm.pkl")
    audit = _assert_clean(tmp_path / "tabm.pkl")
    assert {("vixana_cli.model_io", "rebuild_tabm"), ("vixana_cli.model_io", "rebuild_robust_clip")} <= audit["globals"]
    np.testing.assert_array_equal(before, joblib.load(tmp_path / "tabm.pkl").predict_proba(X))

    # XGBoost with the engine's wall-cap callback (local class _Cap)
    est = xgb.XGBClassifier(n_estimators=5, n_jobs=1)
    V._fit3("xgboost", est, X, y, 0, False, time.perf_counter() + 30)
    assert type(est.get_params()["callbacks"][0]).__qualname__ == "_fit3.<locals>._Cap"
    before = V._pred3("xgboost", est, X, False, 2)
    model_io.save_object(est, tmp_path / "xgb.pkl")
    back = _assert_clean(tmp_path / "xgb.pkl")["object"]
    assert type(back.get_params()["callbacks"][0]).__name__ == "NoOpCallback"
    np.testing.assert_array_equal(before, V._pred3("xgboost", back, X, False, 2))


def test_unknown_code_by_value_is_refused(tmp_path):
    import cloudpickle

    from vixana_cli import model_io

    k = 3
    with pytest.raises(model_io.UnsafeModelError, match="by value"):
        model_io.save_object({"f": lambda z: z * k}, tmp_path / "bad.vixana")
    assert list(tmp_path.iterdir()) == []  # nothing written, no temp file left
    (tmp_path / "plain.pkl").write_bytes(cloudpickle.dumps({"f": lambda z: z * k, "p": f"{REPO}/x"}))
    problems = model_io.audit_file(tmp_path / "plain.pkl", roots=[str(REPO)])
    assert any("code by value" in p for p in problems) and any("internal path" in p for p in problems)
    audit = _audit_unpickle(tmp_path / "plain.pkl")  # the audit unpickler sees what a by-value file carries
    assert audit["code"] == ["test_unknown_code_by_value_is_refused.<locals>.<lambda>"] and audit["functions"]


def test_strip_paths_touches_reporting_strings_only():
    from types import SimpleNamespace

    from vixana_cli import model_io

    note = f"icl ValueError: Checkpoint not found at '{REPO}/artifacts/models/tabicl/x.ckpt'"
    model = SimpleNamespace(fit_report=SimpleNamespace(), prep_report={"text": ["/data/notes"]}, route="v5_7_1:x",
                            categories={"col": ["/srv/a.csv"]}, class_order=["/a/b", "c"], prep=None)
    model.fit_report = {"notes": [note, "screen order: knn, linear"], "best": ("x", f"{Path.home()}/y")}
    model_io.strip_paths(model)
    assert model.fit_report["notes"] == ["icl ValueError: Checkpoint not found at '<path>'", "screen order: knn, linear"]
    assert model.fit_report["best"] == ("x", "<path>") and model.prep_report == {"text": ["<path>"]}
    assert model.categories == {"col": ["/srv/a.csv"]} and model.class_order == ["/a/b", "c"]  # data untouched


@pytest.mark.parametrize("task, budget", [("binary", 20), ("multiclass", 20), ("regression", 30)])
def test_saved_models_are_clean_and_predict_identically(tmp_path, monkeypatch, task, budget):
    import numpy as np
    from sklearn import datasets

    from vixana_cli import engine

    monkeypatch.chdir(tmp_path)  # catboost writes catboost_info into the working folder
    frame = {"binary": lambda: datasets.load_breast_cancer(as_frame=True).frame.sample(250, random_state=0),
             "multiclass": lambda: datasets.load_iris(as_frame=True).frame.sample(150, random_state=0),
             "regression": lambda: datasets.load_diabetes(as_frame=True).frame.iloc[:250]}[task]().reset_index(drop=True)
    train, test = frame.iloc[:-50].reset_index(drop=True), frame.iloc[-50:].reset_index(drop=True)
    model = engine.fit("cpu", train, "target", task=None, budget_s=budget, seed=42, threads=1, progress=lambda _m: None)
    assert engine.model_engine(model) == "cpu"
    raw = (lambda m, df: m.predict(df)) if model.task_type == "REGRESSION" else (lambda m, df: m.predict_proba(df))
    before, labels = raw(model, test.copy()), model.predict(test.copy())
    path = engine.save_model(model, tmp_path / f"{task}.vixana")
    _assert_clean(path)
    back = engine.load_model(path)
    np.testing.assert_array_equal(before, raw(back, test.copy()))
    np.testing.assert_array_equal(labels, back.predict(test.copy()))
    summary = json.dumps(cli.jsonable(back.summary()))
    assert str(REPO) not in summary and str(Path.home()) not in summary


# ---------------------------------------------------------------- engines and the TabICL checkpoint
def test_engine_option_and_version(tmp_path, monkeypatch, capsys):
    from vixana_cli import engine

    monkeypatch.chdir(tmp_path)
    assert cli.build_parser().parse_args(["fit", "d.csv", "-t", "y"]).engine == "cpu"
    assert cli.build_parser().parse_args(["fit", "d.csv", "-t", "y", "--engine", "gpu"]).engine == "gpu"
    assert cli.main(["fit", "d.csv", "-t", "y", "--engine", "tpu"]) == 2
    data.write_table(_frame(), tmp_path / "d.csv")
    monkeypatch.setattr(engine, "gpu_available", lambda refresh=False: (False, "no GPU on this test machine"))
    assert cli.main(["fit", "d.csv", "-t", "y", "--engine", "gpu"]) == 1
    assert "gpu engine (Vixana G-final) cannot run: no GPU on this test machine" in capsys.readouterr().err
    assert engine.shared().get_engine("gpu").SYSTEM_NAME == "Vixana G-final"
    assert engine.shared().get_engine("cpu").SYSTEM_NAME == "Vixana Core V5.7.1"
    assert cli.main(["version", "--json"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["engines"] == {"cpu": "Vixana Core V5.7.1", "gpu": "Vixana G-final"} and info["default_engine"] == "cpu"
    with pytest.raises(engine.EngineUnavailable, match="unknown engine"):
        engine.require("tpu")


def test_tabicl_constants_match_the_freeze_record():
    from vixana_cli import engine

    record = json.loads((REPO / "docs/research/core_v5_7_freeze.json").read_text())["pretrained_model"]
    assert (engine.TABICL_FILE, engine.TABICL_SHA256) == (record["file"], record["sha256"])
    from backend.automl.v6 import research_core_v5_5_1 as V551
    assert V551.ICL_CHECKPOINT == engine.TABICL_FILE


def test_tabicl_checkpoint_resolution_outside_the_checkout(tmp_path, monkeypatch):
    from backend.automl.v6 import research_core_v5_5_1 as V551
    from vixana_cli import engine

    engine.reset_tabicl()  # an earlier test may have bound the checkpoint; start from the core's own lookup
    original = V551._icl_model_path
    default = Path(original())
    fake = tmp_path / "ckpt" / engine.TABICL_FILE
    fake.parent.mkdir()
    fake.write_bytes(b"not the frozen checkpoint")
    monkeypatch.setenv("VIXANA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("VIXANA_TABICL_CHECKPOINT", str(fake.parent))  # a folder works too
    engine.reset_tabicl()
    try:
        plain = engine.tabicl_checkpoint()
        assert plain["path"] == fake and plain["source"] == "VIXANA_TABICL_CHECKPOINT"
        assert engine.bind_tabicl() == fake and V551._icl_model_path() == str(fake)  # the frozen core follows
        verified = engine.tabicl_checkpoint(verify=True)
        assert str(fake) in verified["rejected"] and verified["path"] != fake  # wrong sha256 never counts
        engine.reset_tabicl()
        assert engine.bind_tabicl(verify=True) == verified["path"]
        expected = original() if verified["path"] is None else str(verified["path"])
        assert V551._icl_model_path() == expected
        assert str(tmp_path / "home" / "models" / "tabicl" / engine.TABICL_FILE) in plain["tried"]
    finally:
        engine.reset_tabicl()
    assert V551._icl_model_path is original and Path(V551._icl_model_path()) == default


@pytest.mark.skipif(not os.environ.get("VIXANA_TEST_TABICL"), reason="set VIXANA_TEST_TABICL to a real checkpoint")
def test_real_tabicl_checkpoint_verifies(monkeypatch):
    from vixana_cli import engine

    monkeypatch.setenv("VIXANA_TABICL_CHECKPOINT", os.environ["VIXANA_TEST_TABICL"])
    engine.reset_tabicl()
    try:
        found = engine.tabicl_checkpoint(verify=True)
        assert found["source"] == "VIXANA_TABICL_CHECKPOINT" and found["verified"]
    finally:
        engine.reset_tabicl()


# ---------------------------------------------------------------- GPU (G-final) model files, without a GPU
def _gpu_handle(model_bytes: bytes):
    from backend.automl import gpu_engine

    attributes = {"target_col": "y", "task_type": "BINARY", "metric_id": "roc_auc", "class_order": ["0", "1"],
                  "positive_class": "1", "feature_names": {"a": "a", "b": "b"}, "route": "g1:classification:v5_5_1",
                  "oof_metrics": {"roc_auc": 0.9}, "prep_report": {"text": []}, "prep_seconds": 0.1,
                  "fit_seconds": 5.0, "budget_seconds": 30.0, "seed": 42, "threads": 1}
    summary = {"system": "Vixana G-final", "engine": "gpu", "route": attributes["route"], "task_type": "BINARY",
               "metric_id": "roc_auc", "budget_seconds": 30.0, "threads": 1, "seed": 42,
               "icl_checkpoint_available": True, "oof_metrics": {"roc_auc": 0.9},
               "notes": [f"kumo checkpoint at {REPO}/artifacts/models/kumo"], "prep_report": {"text": []}}
    leaderboard = [{"model": "kumo", "status": "COMPLETED", "cv_score": 0.9, "ensemble_weight": 1.0,
                    "final_mode": "bag", "cv_repeats": 1, "seconds": 1.0, "note": ""}]
    return gpu_engine.GpuModelHandle({"attributes": attributes, "summary": summary, "leaderboard": leaderboard},
                                     model_bytes)


def test_gpu_handle_info_strip_and_nested_audit(tmp_path, monkeypatch, capsys):
    import cloudpickle
    import joblib

    from vixana_cli import model_io

    k = 2
    handle = _gpu_handle(cloudpickle.dumps({"f": lambda z: z * k}))  # inner model with code by value
    joblib.dump(handle, tmp_path / "plain.vixana")
    problems = model_io.audit_file(tmp_path / "plain.vixana", roots=[str(REPO)])
    assert any("code by value" in p for p in problems)  # found inside the inner pickle
    assert any("internal path" in p for p in problems)

    model_io.strip_paths(handle)
    assert handle.meta["summary"]["notes"] == ["kumo checkpoint at <path>"]

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("VIXANA_GPU_PYTHON", str(tmp_path / "no-gpu-env" / "python"))
    assert cli.main(["info", "plain.vixana", "--json"]) == 1  # code by value: refused before it is loaded
    assert "VIXANA_TRUST_MODEL_FILES" in capsys.readouterr().err
    monkeypatch.setenv("VIXANA_TRUST_MODEL_FILES", "1")
    assert cli.main(["info", "plain.vixana", "--json"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["engine"] == "gpu" and info["summary"]["system"] == "Vixana G-final"
    data.write_table(pd.DataFrame({"a": [1.0], "b": [2.0]}), tmp_path / "x.csv")
    assert cli.main(["predict", "plain.vixana", "x.csv"]) == 1
    assert "trained with the gpu engine" in capsys.readouterr().err


@pytest.mark.skipif(not os.environ.get("VIXANA_TEST_GPU_PYTHON"), reason="set VIXANA_TEST_GPU_PYTHON to the GPU venv")
def test_gpu_inner_model_is_resaved_without_code(tmp_path, monkeypatch):
    """The GPU worker writes the inner model with plain cloudpickle; saving re-pickles it in the GPU venv (no GPU
    needed): a TabM model stored by value comes back by name, with identical predictions."""
    import time

    import cloudpickle
    import joblib
    import numpy as np

    from backend.automl.v6 import research_core_v5_5_1 as V
    from vixana_cli import engine, model_io

    monkeypatch.setenv("VIXANA_GPU_PYTHON", os.environ["VIXANA_TEST_GPU_PYTHON"])
    rs = np.random.RandomState(0)
    X = pd.DataFrame(rs.randn(80, 4), columns=list("abcd"))
    y = (X.a + X.b > 0).astype(int).to_numpy()
    tabm = V._TorchMLP(V._robust_pre("BINARY"), False, "log_loss", 2, 0, 1, 3, width=16, style="tabm", members=2,
                       batch=32)
    tabm.fit(X, y, time.perf_counter() + 30, False)
    before = tabm.predict_proba(X)
    handle = _gpu_handle(cloudpickle.dumps(tabm))
    old_key = handle.key
    path = engine.save_model(handle, tmp_path / "gpu.vixana")
    _assert_clean(path)
    back = joblib.load(path)
    assert back.key != old_key and model_io.audit_file(path) == []
    inner = tmp_path / "inner.pkl"
    inner.write_bytes(back.model_bytes)
    _assert_clean(inner)
    np.testing.assert_array_equal(before, joblib.load(inner).predict_proba(X))


# ------------------------------------------------- a data file given where a model is expected
def test_a_data_file_in_the_model_slot_says_what_to_do(tmp_path, capsys):
    data_file = tmp_path / "rows.csv"
    data_file.write_text("a,b\n1,2\n")
    assert cli.main(["info", str(data_file)]) == 1
    err = capsys.readouterr().err
    assert "is a data file, not a Vixana model" in err and "vixana fit rows.csv --target COLUMN" in err


def test_a_missing_model_points_to_fit(tmp_path, capsys):
    assert cli.main(["info", str(tmp_path / "none.vixana")]) == 1
    assert "vixana fit DATA --target COLUMN" in capsys.readouterr().err
