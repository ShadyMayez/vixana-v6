"""CLI sign-in (Google mocked): client config, device flow, local and server sign-in, storage, the login gate, REPL."""

from __future__ import annotations

import json
import os
import stat
import time

import pytest

from vixana_cli import account, cli, repl


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("VIXANA_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("VIXANA_NO_KEYRING", "1")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    for k in ("VIXANA_GOOGLE_CLIENT_ID", "VIXANA_GOOGLE_CLIENT_SECRET", "VIXANA_GOOGLE_DEVICE_CLIENT_ID",
              "VIXANA_GOOGLE_DEVICE_CLIENT_SECRET", "VIXANA_SERVER", "VIXANA_REQUIRE_LOGIN", "VIXANA_RELEASE",
              "VIXANA_ACCOUNTS_URL", "VIXANA_ACCOUNTS_PUBLIC_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(account, "ACCOUNTS_URL", "")  # these tests cover the Google flows
    return tmp_path


class Resp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body
        self.ok = status < 400
        self.text = json.dumps(body)

    def json(self):
        return self._body


def fake_claims(aud="desk"):
    return {"iss": "https://accounts.google.com", "aud": aud, "sub": "77", "email": "me@example.com",
            "email_verified": True, "name": "Me"}


def test_client_from_google_download(isolated):
    cfg = isolated / "cfg"
    cfg.mkdir()
    (cfg / "google_client.json").write_text(json.dumps({
        "installed": {"client_id": "desk", "client_secret": "pub"},
        "device": {"client_id": "tv", "client_secret": "tvs"}, "server": "https://v.example.com/"}))
    assert account.desktop_client() == account.Client("desk", "pub")
    assert account.device_client() == account.Client("tv", "tvs")
    assert account.default_server() == "https://v.example.com"


def test_env_client_wins(monkeypatch):
    monkeypatch.setenv("VIXANA_GOOGLE_CLIENT_ID", "envdesk")
    assert account.desktop_client().client_id == "envdesk"


def test_login_without_client_explains():
    with pytest.raises(account.AccountError, match="Desktop app"):
        account.login()
    with pytest.raises(account.AccountError, match="TVs and Limited Input"):
        account.login(device=True)


def test_device_flow_polls_until_token():
    calls = []
    answers = iter([Resp(428, {"error": "authorization_pending"}), Resp(403, {"error": "slow_down"}),
                    Resp(200, {"id_token": "idt"})])

    def post(url, data, timeout):
        calls.append((url, data))
        if url == account.DEVICE_ENDPOINT:
            return Resp(200, {"device_code": "dc", "user_code": "ABC-DEF", "verification_url":
                              "https://www.google.com/device", "interval": 1, "expires_in": 600})
        return next(answers)

    said, slept = [], []
    token = account.device_id_token(account.Client("tv", "s"), say=said.append, post=post, sleep=slept.append)
    assert token == "idt" and "ABC-DEF" in said[0] and slept == [1.0, 1.0, 6.0]
    assert calls[-1][1]["grant_type"] == account.DEVICE_GRANT


def test_device_flow_denied():
    def post(url, data, timeout):
        if url == account.DEVICE_ENDPOINT:
            return Resp(200, {"device_code": "dc", "user_code": "X", "verification_url": "u", "interval": 0})
        return Resp(403, {"error": "access_denied"})

    with pytest.raises(account.AccountError, match="cancelled"):
        account.device_id_token(account.Client("tv"), say=lambda m: None, post=post, sleep=lambda s: None)


def test_local_login_saves_identity_only(monkeypatch, isolated):
    monkeypatch.setenv("VIXANA_GOOGLE_CLIENT_ID", "desk")
    monkeypatch.setattr(account, "browser_id_token", lambda client, **kw: "idt")
    import google.oauth2.id_token as gid
    monkeypatch.setattr(gid, "verify_oauth2_token", lambda *a, **k: fake_claims())
    acct = account.login()
    assert acct["mode"] == "local" and acct["user"]["email"] == "me@example.com"
    path = account.credentials_path()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert "idt" not in path.read_text()
    assert account.load()["user"]["display_name"] == "Me"


def test_local_login_rejects_other_app(monkeypatch):
    monkeypatch.setenv("VIXANA_GOOGLE_CLIENT_ID", "desk")
    monkeypatch.setattr(account, "browser_id_token", lambda client, **kw: "idt")
    import google.oauth2.id_token as gid
    monkeypatch.setattr(gid, "verify_oauth2_token", lambda *a, **k: fake_claims(aud="other"))
    with pytest.raises(account.AccountError, match="wrong issuer or app"):
        account.login()


def test_server_login_and_jobs(monkeypatch):
    monkeypatch.setenv("VIXANA_GOOGLE_CLIENT_ID", "desk")
    monkeypatch.setattr(account, "browser_id_token", lambda client, **kw: "idt")
    import requests
    seen = {}

    def post(url, json=None, timeout=None, headers=None):
        seen[url] = (json, headers)
        if url.endswith("/api/auth/google"):
            return Resp(200, {"token": "vx_srv", "user": {"email": "me@example.com", "display_name": "Me"},
                              "expires_at": time.time() + 3600})
        return Resp(200, {"ok": True})

    def get(url, timeout=None, headers=None):
        assert headers["Authorization"] == "Bearer vx_srv"
        return Resp(200, {"jobs": [{"run_id": "r1", "status": "completed"}]})

    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(requests, "get", get)
    acct = account.login(server="https://v.example.com/")
    assert acct["server"] == "https://v.example.com"
    assert seen["https://v.example.com/api/auth/google"][0] == {"id_token": "idt", "client": "cli"}
    assert account.server_get("/studio/jobs")["jobs"][0]["run_id"] == "r1"
    account.logout()
    assert "https://v.example.com/api/auth/logout" in seen and account.load() is None


def test_expired_session_is_signed_out():
    account.save({"mode": "local", "user": {"email": "a@b"}, "expires_at": time.time() - 1})
    assert account.load() is None


def test_login_gate(monkeypatch, capsys):
    monkeypatch.setenv("VIXANA_REQUIRE_LOGIN", "1")
    assert cli.main(["info", "nothing.vixana"]) == 1
    assert "sign in first" in capsys.readouterr().err
    assert cli.main(["whoami"]) == 1  # allowed without sign-in; says "not signed in"
    account.save({"mode": "local", "user": {"email": "a@b", "display_name": "A"}, "expires_at": time.time() + 99})
    assert cli.main(["whoami"]) == 0


def test_whoami_json(capsys):
    account.save({"mode": "local", "user": {"email": "a@b", "display_name": "A"}, "expires_at": time.time() + 99})
    assert cli.main(["whoami", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["signed_in"] and out["user"]["email"] == "a@b"


def test_repl_dispatch(monkeypatch, tmp_path):
    ran = []
    ui = cli.UI()
    assert repl.handle("/fit train.csv -t y --time 1m", ui, lambda argv: ran.append(argv) or 0)
    assert repl.handle("predict m.vixana new.csv", ui, lambda argv: ran.append(argv) or 0)
    assert ran == [["fit", "train.csv", "-t", "y", "--time", "1m"], ["predict", "m.vixana", "new.csv"]]
    monkeypatch.setenv("VIXANA_ENGINE", "cpu")  # so teardown restores the value from before this test
    assert repl.handle("/engine gpu", ui, lambda a: 0) and os.environ["VIXANA_ENGINE"] == "gpu"
    monkeypatch.chdir(tmp_path)
    assert repl.handle("/cd .", ui, lambda a: 0)
    assert repl.handle("/nonsense", ui, lambda a: 0)
    assert repl.handle("/exit", ui, lambda a: 0) is False


def test_no_command_in_pipe_prints_home(capsys):
    assert cli.main([]) == 0
    assert "login" in capsys.readouterr().err
