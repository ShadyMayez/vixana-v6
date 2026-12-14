"""Sign-in: Google ID-token check, sessions, the API guard, dev sign-in and the browser flow (Google mocked)."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import auth
from backend.auth import google as g
from backend.auth import router as r

CLIENT = "desktop-client.apps.googleusercontent.com"
WEB = "web-client.apps.googleusercontent.com"


def claims(**kw):
    base = {"iss": "https://accounts.google.com", "aud": CLIENT, "sub": "1234", "email": "owner@example.com",
            "email_verified": True, "name": "Owner", "picture": "https://example.com/p.png"}
    base.update(kw)
    return base


@pytest.fixture
def make_client(tmp_path, monkeypatch):
    def make(mode="google", **env):
        for key in list(__import__("os").environ):
            if key.startswith(("VIXANA_GOOGLE", "VIXANA_ALLOWED", "VIXANA_ADMIN", "VIXANA_PUBLIC")):
                monkeypatch.delenv(key, raising=False)
        monkeypatch.setenv("VIXANA_AUTH_MODE", mode)
        monkeypatch.setenv("VIXANA_AUTH_DB", str(tmp_path / "auth.sqlite3"))
        monkeypatch.setenv("VIXANA_GOOGLE_CLIENT_IDS", CLIENT)
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        auth.reset()
        app = FastAPI()
        auth.install(app)

        @app.get("/health")
        def health():
            return {"ok": True}

        @app.get("/secret")
        def secret():
            return {"secret": 42}

        return TestClient(app)

    yield make
    auth.reset()


@pytest.fixture
def google_says(monkeypatch):
    box = {"claims": claims()}

    def fake_verify(token, request, audience=None, clock_skew_in_seconds=0):
        if token != "good":
            raise ValueError("bad signature")
        return box["claims"]

    import google.oauth2.id_token as mod
    monkeypatch.setattr(mod, "verify_oauth2_token", fake_verify)
    return box


def test_off_mode_lets_everything_through(make_client):
    c = make_client("off")
    assert c.get("/secret").json() == {"secret": 42}
    assert c.get("/auth/me").json()["user"]["id"] == "local"


def test_google_mode_blocks_without_session(make_client):
    c = make_client()
    assert c.get("/health").status_code == 200
    assert c.get("/auth/config").json()["mode"] == "google"
    resp = c.get("/secret")
    assert resp.status_code == 401 and resp.json()["signin"] is True


def test_google_token_gives_session(make_client, google_says):
    c = make_client(VIXANA_ADMIN_EMAILS="owner@example.com")
    resp = c.post("/auth/google", json={"id_token": "good", "client": "cli"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["token"].startswith("vx_") and body["user"]["email"] == "owner@example.com"
    assert body["user"]["is_admin"] is True
    h = {"Authorization": f"Bearer {body['token']}"}
    assert c.get("/secret", headers=h).json() == {"secret": 42}
    assert c.get("/auth/me", headers=h).json()["user"]["display_name"] == "Owner"
    assert len(c.get("/auth/users", headers=h).json()) == 1
    # the same Google account signs in again: same user, new session
    again = c.post("/auth/google", json={"id_token": "good"}).json()
    assert again["user"]["id"] == body["user"]["id"] and again["token"] != body["token"]
    c.post("/auth/logout", headers=h)
    assert c.get("/secret", headers=h).status_code == 401


@pytest.mark.parametrize("bad,detail", [
    ({"aud": "someone-else"}, "different app"),
    ({"iss": "evil.example"}, "wrong issuer"),
    ({"email_verified": False}, "no verified email"),
])
def test_bad_claims_rejected(make_client, google_says, bad, detail):
    c = make_client()
    google_says["claims"] = claims(**bad)
    resp = c.post("/auth/google", json={"id_token": "good"})
    assert resp.status_code == 401 and detail in resp.json()["detail"]


def test_bad_signature_rejected(make_client, google_says):
    resp = make_client().post("/auth/google", json={"id_token": "forged"})
    assert resp.status_code == 401 and "rejected" in resp.json()["detail"]


def test_allow_list(make_client, google_says):
    c = make_client(VIXANA_ALLOWED_DOMAINS="company.com")
    assert c.post("/auth/google", json={"id_token": "good"}).status_code == 401
    google_says["claims"] = claims(email="a@company.com", sub="9")
    assert c.post("/auth/google", json={"id_token": "good"}).status_code == 200
    assert c.get("/auth/users", headers={"Authorization": "Bearer x"}).status_code == 401


def test_non_admin_cannot_list_users(make_client, google_says):
    c = make_client()
    tok = c.post("/auth/google", json={"id_token": "good"}).json()["token"]
    assert c.get("/auth/users", headers={"Authorization": f"Bearer {tok}"}).status_code == 403


def test_dev_signin_only_in_dev_mode(make_client):
    assert make_client("google").post("/auth/dev", json={}).status_code == 404
    c = make_client("dev")
    resp = c.post("/auth/dev", json={"email": "tester@local"})
    assert resp.status_code == 200
    assert c.get("/secret").status_code == 200  # cookie set by the dev sign-in


def test_cookie_session_from_studio(make_client, google_says):
    c = make_client()
    assert c.post("/auth/google", json={"id_token": "good", "client": "studio"}).status_code == 200
    assert c.get("/secret").status_code == 200


def test_browser_flow(make_client, google_says, monkeypatch):
    c = make_client(VIXANA_GOOGLE_WEB_CLIENT_ID=WEB, VIXANA_GOOGLE_WEB_CLIENT_SECRET="s3cret",
                    VIXANA_PUBLIC_URL="https://vixana.example.com")
    start = c.get("/auth/google/start", params={"return_to": "/automl"}, follow_redirects=False)
    assert start.status_code == 303
    q = parse_qs(urlparse(start.headers["location"]).query)
    assert q["client_id"] == [WEB] and q["code_challenge_method"] == ["S256"]
    assert q["redirect_uri"] == ["https://vixana.example.com/api/auth/google/callback"]
    google_says["claims"] = claims(aud=WEB)
    seen = {}

    def fake_exchange(cfg, code, verifier):
        seen.update(code=code, verifier=verifier)
        return "good"

    monkeypatch.setattr(r, "exchange_code", fake_exchange)
    cb = c.get("/auth/google/callback", params={"state": q["state"][0], "code": "abc"}, follow_redirects=False)
    assert cb.status_code == 303 and cb.headers["location"] == "/automl"
    assert "vixana_session" in cb.headers["set-cookie"] and "Secure" in cb.headers["set-cookie"]
    assert seen["code"] == "abc" and len(seen["verifier"]) >= 43
    # a state is single-use
    again = c.get("/auth/google/callback", params={"state": q["state"][0], "code": "abc"}, follow_redirects=False)
    assert again.headers["location"].startswith("/login?error=")


def test_open_redirect_blocked(make_client):
    c = make_client(VIXANA_GOOGLE_WEB_CLIENT_ID=WEB, VIXANA_GOOGLE_WEB_CLIENT_SECRET="s",
                    VIXANA_PUBLIC_URL="https://v.example.com")
    c.get("/auth/google/start", params={"return_to": "//evil.example"}, follow_redirects=False)
    row = r.store()._db
    with row() as db:
        assert db.execute("SELECT return_to FROM oauth_states").fetchone()[0] == "/"


def test_tokens_stored_hashed(make_client, google_says):
    c = make_client()
    tok = c.post("/auth/google", json={"id_token": "good"}).json()["token"]
    raw = (r.store().path).read_bytes()
    assert tok.encode() not in raw


def test_pkce_pair_matches_rfc7636():
    import base64
    import hashlib
    v, ch = g.pkce_pair()
    assert 43 <= len(v) <= 128
    assert ch == base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()
