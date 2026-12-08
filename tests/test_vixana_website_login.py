"""``vixana login`` through the Vixana website: the one-time code, the signed account token, refresh and sign-out.

The accounts server itself is tested in deploy/accounts (npm test); here its answers are faked."""

from __future__ import annotations

import base64
import json
import time

import pytest

from vixana_cli import account, cli, ed25519

crypto = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
API = "https://accounts.test"


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("VIXANA_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("VIXANA_NO_KEYRING", "1")
    monkeypatch.setenv("VIXANA_ACCOUNTS_URL", API)
    monkeypatch.delenv("VIXANA_SERVER", raising=False)
    monkeypatch.delenv("VIXANA_GOOGLE_CLIENT_ID", raising=False)


@pytest.fixture
def key(monkeypatch):
    private = crypto.Ed25519PrivateKey.generate()
    raw = private.public_key().public_bytes_raw()
    monkeypatch.setenv("VIXANA_ACCOUNTS_PUBLIC_KEY", b64(raw))
    return private


def sign(private, claims) -> str:
    payload = b64(json.dumps(claims).encode())
    return f"v1.{payload}.{b64(private.sign(f'v1.{payload}'.encode()))}"


def claims(**kw):
    return {"iss": "vixana-accounts", "sub": "u_1", "email": "ada@example.com", "name": "Ada", "picture": "",
            "iat": int(time.time()), "exp": int(time.time()) + 3600, **kw}


class Resp:
    def __init__(self, status, body):
        self.status_code, self._body, self.ok = status, body, status < 400

    def json(self):
        return self._body


def server(private, polls):
    """A fake accounts server: /api/cli/start, then the given poll answers."""
    calls = []
    answers = iter(polls)

    def post(url, json=None, **_):
        calls.append((url, json))
        if url.endswith("/api/cli/start"):
            return Resp(200, {"code": "BCDF-GHJK", "device_secret": "s3cret", "interval": 2, "expires_in": 600,
                              "verification_url": "https://site.test/login.html?code=BCDF-GHJK"})
        return next(answers)

    return post, calls


def approved(private, **kw):
    return Resp(200, {"status": "approved", "user": {"id": "u_1", "email": "ada@example.com", "name": "Ada"},
                      "app_token": "app-token", "app_token_expires_at": time.time() + 86400,
                      "account": {"token": sign(private, claims(**kw)), "expires_at": time.time() + 3600}})


def test_ed25519_rejects_tampering(key):
    token = sign(key, claims())
    assert account.check_account_token(token)["email"] == "ada@example.com"
    v, payload, sig = token.split(".")
    other = b64(json.dumps(claims(email="eve@example.com")).encode())
    with pytest.raises(account.AccountError, match="not signed by Vixana"):
        account.check_account_token(f"{v}.{other}.{sig}")
    with pytest.raises(account.AccountError):
        account.check_account_token("v2.x.y")
    raw = key.public_key().public_bytes_raw()
    assert ed25519.verify(raw, b"m", key.sign(b"m")) and not ed25519.verify(raw, b"n", key.sign(b"m"))


def test_website_login_waits_for_allow(key):
    post, calls = server(key, [Resp(200, {"status": "pending"}), approved(key)])
    said, slept, opened = [], [], []
    acct = account.website_login(API, say=said.append, post=post, sleep=slept.append,
                                 opener=lambda url: opened.append(url) or True)
    assert opened == ["https://site.test/login.html?code=BCDF-GHJK"]
    assert "BCDF-GHJK" in said[0] and slept == [2.0, 2.0]
    assert calls[0][1]["label"].startswith("Vixana CLI on ")
    assert calls[1] == (f"{API}/api/cli/poll", {"device_secret": "s3cret"})
    assert acct["mode"] == "vixana" and acct["user"]["email"] == "ada@example.com" and acct["token"] == "app-token"


def test_no_browser_prints_the_link(key):
    post, _ = server(key, [approved(key)])
    said = []
    account.website_login(API, open_browser=False, say=said.append, post=post, sleep=lambda s: None,
                          opener=lambda url: pytest.fail("must not open a browser"))
    assert any("https://site.test/login.html?code=BCDF-GHJK" in line for line in said)


def test_denied_and_forged_answers_fail(key):
    post, _ = server(key, [Resp(200, {"status": "denied"})])
    with pytest.raises(account.AccountError, match="refused"):
        account.website_login(API, say=lambda m: None, post=post, sleep=lambda s: None, opener=lambda u: True)
    forger = crypto.Ed25519PrivateKey.generate()
    post, _ = server(key, [approved(forger)])
    with pytest.raises(account.AccountError, match="not signed by Vixana"):
        account.website_login(API, say=lambda m: None, post=post, sleep=lambda s: None, opener=lambda u: True)
    post, _ = server(key, [approved(key, sub="u_2")])
    with pytest.raises(account.AccountError, match="does not match"):
        account.website_login(API, say=lambda m: None, post=post, sleep=lambda s: None, opener=lambda u: True)


def test_login_saves_and_whoami_shows_the_account(key, monkeypatch, capsys):
    post, _ = server(key, [approved(key)])
    real = account.website_login
    monkeypatch.setattr(account, "website_login", lambda api, **kw: real(
        api, say=kw.get("say", print), post=post, sleep=lambda s: None, opener=lambda u: True))
    assert cli.main(["login"]) == 0
    saved = json.loads(account.credentials_path().read_text())
    assert saved["mode"] == "vixana" and saved["token"] == "app-token" and saved["token_store"] == "file"
    capsys.readouterr()
    assert cli.main(["whoami", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["mode"] == "vixana" and out["user"]["email"] == "ada@example.com"


def test_refresh_once_a_day_and_signed_out_on_the_website(key, monkeypatch):
    acct = {"mode": "vixana", "server": API, "token": "app-token", "account_refreshed_at": time.time(),
            "user": {"id": "u_1", "email": "ada@example.com", "display_name": "Ada"}, "expires_at": time.time() + 99}
    assert account.refresh_account(acct) is acct  # refreshed today: no call
    import requests

    fresh = sign(key, claims(name="Ada L."))
    monkeypatch.setattr(requests, "post", lambda url, **kw: Resp(200, {
        "user": {"id": "u_1", "email": "ada@example.com", "name": "Ada L."}, "account": {"token": fresh}}))
    new = account.refresh_account(acct, force=True)
    assert new["account_token"] == fresh and new["user"]["display_name"] == "Ada L."
    monkeypatch.setattr(requests, "post", lambda url, **kw: Resp(401, {"error": "ended"}))
    with pytest.raises(account.AccountError, match="has ended"):
        account.refresh_account(new, force=True)
    assert account.load() is None


def test_google_flag_skips_the_website(key):
    with pytest.raises(account.AccountError, match="no Google Desktop app client"):
        account.login(google=True)


def test_logout_ends_the_session_on_the_accounts_server(monkeypatch):
    account.save({"mode": "vixana", "server": API, "token": "app-token", "expires_at": time.time() + 99,
                  "user": {"id": "u_1", "email": "ada@example.com", "display_name": "Ada"}})
    import requests

    calls = []
    monkeypatch.setattr(requests, "post", lambda url, **kw: calls.append((url, kw["headers"])) or Resp(200, {}))
    assert account.logout()["user"]["email"] == "ada@example.com"
    assert calls == [(f"{API}/api/logout", {"Authorization": "Bearer app-token"})]
    assert account.load() is None
