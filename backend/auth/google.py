"""Google sign-in, using Google's own open-source client library (``google-auth``, Apache-2.0).

- ``verify_id_token``: checks an ID token's signature (Google's published keys), issuer, expiry and audience
  (one of the configured client IDs) and that the email is verified. Desktop and CLI clients sign in with Google
  themselves (loopback + PKCE, or the device flow) and send the ID token here.
- ``authorization_url`` / ``exchange_code``: the browser flow for a hosted server (authorization code + PKCE with
  the "Web application" client).
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from typing import Any
from urllib.parse import urlencode

import requests

from .config import AuthConfig

AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
ISSUERS = ("accounts.google.com", "https://accounts.google.com")
SCOPES = "openid email profile"


class SignInError(Exception):
    """Shown to the user as is; never carries a token."""


def verify_id_token(token: str, cfg: AuthConfig) -> dict[str, Any]:
    if not cfg.google_ready:
        raise SignInError("Google sign-in is not configured on this server (no client ID).")
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token as google_id_token

    try:
        claims = google_id_token.verify_oauth2_token(token, google_requests.Request(), audience=None,
                                                     clock_skew_in_seconds=10)
    except ValueError as exc:
        raise SignInError(f"Google token rejected: {exc}") from None
    if claims.get("iss") not in ISSUERS:
        raise SignInError("Google token rejected: wrong issuer.")
    if claims.get("aud") not in cfg.accepted_audiences():
        raise SignInError("Google token rejected: it was issued for a different app.")
    return check_claims(claims, cfg)


def check_claims(claims: dict[str, Any], cfg: AuthConfig) -> dict[str, Any]:
    email = str(claims.get("email") or "")
    if not email or not claims.get("email_verified"):
        raise SignInError("This Google account has no verified email address.")
    if not cfg.email_allowed(email):
        raise SignInError(f"{email} is not allowed to sign in to this Vixana server.")
    return {"subject": str(claims["sub"]), "email": email, "display_name": str(claims.get("name") or email),
            "picture": str(claims.get("picture") or "")}


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def redirect_uri(cfg: AuthConfig) -> str:
    return f"{cfg.public_url}/api/auth/google/callback"


def authorization_url(cfg: AuthConfig, state: str, challenge: str) -> str:
    query = {"client_id": cfg.web_client_id, "redirect_uri": redirect_uri(cfg), "response_type": "code",
             "scope": SCOPES, "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
             "prompt": "select_account"}
    return f"{AUTH_ENDPOINT}?{urlencode(query)}"


def exchange_code(cfg: AuthConfig, code: str, verifier: str) -> str:
    response = requests.post(TOKEN_ENDPOINT, timeout=15, data={
        "client_id": cfg.web_client_id, "client_secret": cfg.web_client_secret, "code": code,
        "code_verifier": verifier, "grant_type": "authorization_code", "redirect_uri": redirect_uri(cfg)})
    if not response.ok:
        raise SignInError("Google did not accept the sign-in code. Please try again.")
    token = response.json().get("id_token")
    if not token:
        raise SignInError("Google returned no ID token.")
    return token
