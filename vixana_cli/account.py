"""``vixana login`` / ``logout`` / ``whoami``: sign in from the terminal.

**Your Vixana account** (the default once the accounts server is set up: ``VIXANA_ACCOUNTS_URL``, ``"accounts"`` in
``google_client.json``, or ``ACCOUNTS_URL`` below): like Claude Code, the CLI asks the accounts server for a one-time
code and opens ``<website>/login.html?code=…``; you sign in on the website (with Google) and press Allow; the CLI
then receives an app token (kept like any session token, below) and an account token signed by the server, which it
checks offline against ``ACCOUNTS_PUBLIC_KEYS``. Without a browser here, open the printed link on any device.

**Google directly** (``--google``, and the default until the accounts server exists), two ways to reach Google, both
standard OAuth for installed apps:

- **browser** (default): ``google-auth-oauthlib``'s ``InstalledAppFlow`` (Apache-2.0) opens the system browser and
  catches Google's answer on a temporary ``127.0.0.1`` port; PKCE protects the code. Needs the "Desktop app" client.
- **device** (``--device``, for SSH sessions and machines without a browser): Google shows a short code to enter at
  google.com/device on any phone or computer. Needs the "TVs and Limited Input devices" client.

Where the sign-in goes:

- **this computer** (default): the CLI checks the Google ID token itself (signature, issuer, audience, verified
  email) and keeps only who you are (no Google tokens) for ``VIXANA_SESSION_DAYS`` (default 30).
- **a Vixana server** (``--server https://…``): the CLI sends the ID token to the server, which answers with its own
  session token; ``vixana jobs`` then lists that server's jobs.

Client IDs come from ``VIXANA_GOOGLE_CLIENT_ID`` / ``_SECRET`` (desktop), ``VIXANA_GOOGLE_DEVICE_CLIENT_ID`` /
``_SECRET`` (device), or ``google_client.json`` in the config folder (``~/.config/vixana``; ``%APPDATA%\\Vixana`` on
Windows), which can also be the JSON file Google Cloud Console downloads. Google treats a desktop app's "secret" as
public (it ships inside every installed copy); PKCE is what protects the sign-in.

The session is kept in the OS keychain when one is available (``keyring``), otherwise in ``credentials.json`` in the
config folder with permissions 0600.
"""

from __future__ import annotations

import base64
import json
import os
import platform
import time
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

SCOPES = ["openid", "https://www.googleapis.com/auth/userinfo.email",
          "https://www.googleapis.com/auth/userinfo.profile"]
DEVICE_ENDPOINT = "https://oauth2.googleapis.com/device/code"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
KEYRING_SERVICE = "vixana"
ISSUERS = ("accounts.google.com", "https://accounts.google.com")


# The Vixana accounts server (deploy/accounts) and the public keys of the keys it signs account tokens with (Ed25519,
# base64url; newest first, so a new key can be added before the old one is retired).
ACCOUNTS_URL = "https://atwozbhkjbuvqzdbpgam.supabase.co/functions/v1/accounts"
ACCOUNTS_PUBLIC_KEYS = ("n0vNZMJMSTPOtdW7qO30vXZGoA6jODd7YbiAG4VzZPo",)
ACCOUNT_REFRESH_AFTER = 86_400  # renew the account token once a day when online


class AccountError(Exception):
    """A short, user-facing sign-in error."""


# ---------------------------------------------------------------------------------------------- locations
def config_dir() -> Path:
    if os.environ.get("VIXANA_CONFIG_DIR"):
        return Path(os.environ["VIXANA_CONFIG_DIR"])
    if os.name == "nt" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "Vixana"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "vixana"


def credentials_path() -> Path:
    return config_dir() / "credentials.json"


# ----------------------------------------------------------------------------------------------- clients
@dataclass(frozen=True)
class Client:
    client_id: str
    client_secret: str = ""


def _client_file() -> dict[str, Any]:
    path = config_dir() / "google_client.json"
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise AccountError(f"cannot read {path}: {exc}") from None
    if "installed" in raw:  # the file Google Cloud Console downloads for a Desktop app client
        raw = {"desktop": raw["installed"], **{k: v for k, v in raw.items() if k != "installed"}}
    return raw


def desktop_client() -> Client | None:
    if os.environ.get("VIXANA_GOOGLE_CLIENT_ID"):
        return Client(os.environ["VIXANA_GOOGLE_CLIENT_ID"], os.environ.get("VIXANA_GOOGLE_CLIENT_SECRET", ""))
    d = _client_file().get("desktop") or {}
    return Client(d["client_id"], d.get("client_secret", "")) if d.get("client_id") else None


def device_client() -> Client | None:
    if os.environ.get("VIXANA_GOOGLE_DEVICE_CLIENT_ID"):
        return Client(os.environ["VIXANA_GOOGLE_DEVICE_CLIENT_ID"],
                      os.environ.get("VIXANA_GOOGLE_DEVICE_CLIENT_SECRET", ""))
    d = _client_file().get("device") or {}
    return Client(d["client_id"], d.get("client_secret", "")) if d.get("client_id") else None


def default_server() -> str:
    return (os.environ.get("VIXANA_SERVER") or _client_file().get("server") or "").rstrip("/")


# ------------------------------------------------------------------------------------------ Google flows
def browser_id_token(client: Client, *, open_browser: bool = True, say: Callable[[str], None] = print) -> str:
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ModuleNotFoundError:
        raise AccountError("missing Python package 'google-auth-oauthlib' (pip install google-auth-oauthlib)") from None
    config = {"installed": {"client_id": client.client_id, "client_secret": client.client_secret,
                            "auth_uri": "https://accounts.google.com/o/oauth2/auth", "token_uri": TOKEN_ENDPOINT,
                            "redirect_uris": ["http://127.0.0.1"]}}
    flow = InstalledAppFlow.from_client_config(config, scopes=SCOPES, autogenerate_code_verifier=True)
    try:
        creds = flow.run_local_server(host="127.0.0.1", port=0, open_browser=open_browser,
                                      authorization_prompt_message="Sign in with Google in your browser:\n{url}\n",
                                      success_message="Signed in to Vixana. You can close this tab.",
                                      prompt="select_account", timeout_seconds=300)
    except Exception as exc:  # noqa: BLE001 - oauthlib raises many types; the message is enough
        raise AccountError(f"Google sign-in did not finish: {exc}") from None
    token = getattr(creds, "id_token", None)
    if not token:
        raise AccountError("Google returned no ID token")
    return token


def device_id_token(client: Client, *, say: Callable[[str], None] = print,
                    post: Callable[..., Any] | None = None, sleep: Callable[[float], None] = time.sleep) -> str:
    import requests

    post = post or requests.post
    start = post(DEVICE_ENDPOINT, data={"client_id": client.client_id, "scope": "openid email profile"}, timeout=15)
    body = start.json()
    if not start.ok:
        raise AccountError(f"Google refused the device sign-in: {body.get('error_description') or body.get('error')}")
    url = body.get("verification_url") or body.get("verification_uri")
    say(f"On any phone or computer, open {url} and enter the code:  {body['user_code']}")
    interval = float(body.get("interval", 5))
    deadline = time.monotonic() + float(body.get("expires_in", 900))
    while time.monotonic() < deadline:
        sleep(interval)
        poll = post(TOKEN_ENDPOINT, timeout=15, data={"client_id": client.client_id,
                                                      "client_secret": client.client_secret,
                                                      "device_code": body["device_code"], "grant_type": DEVICE_GRANT})
        got = poll.json()
        if poll.ok and got.get("id_token"):
            return got["id_token"]
        error = got.get("error")
        if error == "authorization_pending":
            continue
        if error == "slow_down":
            interval += 5
            continue
        if error == "access_denied":
            raise AccountError("sign-in was cancelled")
        raise AccountError(f"Google device sign-in failed: {got.get('error_description') or error}")
    raise AccountError("the code expired before sign-in finished; run vixana login --device again")


def verify_locally(id_token: str, audiences: tuple[str, ...]) -> dict[str, Any]:
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token as google_id_token

    try:
        claims = google_id_token.verify_oauth2_token(id_token, google_requests.Request(), audience=None,
                                                     clock_skew_in_seconds=10)
    except ValueError as exc:
        raise AccountError(f"Google token rejected: {exc}") from None
    if claims.get("iss") not in ISSUERS or claims.get("aud") not in audiences:
        raise AccountError("Google token rejected: wrong issuer or app")
    if not claims.get("email") or not claims.get("email_verified"):
        raise AccountError("this Google account has no verified email address")
    return {"id": f"google:{claims['sub']}", "email": claims["email"],
            "display_name": claims.get("name") or claims["email"], "picture": claims.get("picture", ""),
            "provider": "google"}


# ----------------------------------------------------------------------------------------------- storage
def _keyring() -> Any | None:
    if os.environ.get("VIXANA_NO_KEYRING") == "1":
        return None
    try:
        import keyring
        from keyring.backends import fail

        if isinstance(keyring.get_keyring(), fail.Keyring):
            return None
        return keyring
    except Exception:  # noqa: BLE001 - no keychain on this machine
        return None


def save(account: dict[str, Any]) -> None:
    account = dict(account)
    token = account.pop("token", None)
    kr = _keyring()
    if token and kr is not None:
        try:
            kr.set_password(KEYRING_SERVICE, account["user"]["email"], token)
            account["token_store"] = "keyring"
        except Exception:  # noqa: BLE001
            account["token"], account["token_store"] = token, "file"
    elif token:
        account["token"], account["token_store"] = token, "file"
    path = credentials_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(account, fh, indent=1)
    os.replace(tmp, path)


def load() -> dict[str, Any] | None:
    """The current account, or None when signed out or expired."""
    path = credentials_path()
    if not path.exists():
        return None
    try:
        account = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if float(account.get("expires_at", 0)) < time.time():
        return None
    if account.get("token_store") == "keyring":
        kr = _keyring()
        account["token"] = kr.get_password(KEYRING_SERVICE, account["user"]["email"]) if kr else None
    return account


def clear() -> dict[str, Any] | None:
    account = load()
    path = credentials_path()
    if account and account.get("token_store") == "keyring":
        kr = _keyring()
        if kr:
            try:
                kr.delete_password(KEYRING_SERVICE, account["user"]["email"])
            except Exception:  # noqa: BLE001
                pass
    if path.exists():
        path.unlink()
    return account


def session_days() -> int:
    return int(os.environ.get("VIXANA_SESSION_DAYS", "30"))


# -------------------------------------------------------------------------------------------- operations
def login(*, server: str = "", device: bool = False, open_browser: bool = True, google: bool = False,
          say: Callable[[str], None] = print) -> dict[str, Any]:
    if not server and not google and accounts_url():
        account = website_login(accounts_url(), open_browser=open_browser and not device, say=say)
        save(account)
        return account
    client = device_client() if device else desktop_client()
    if client is None:
        kind = "TVs and Limited Input devices" if device else "Desktop app"
        var = "VIXANA_GOOGLE_DEVICE_CLIENT_ID" if device else "VIXANA_GOOGLE_CLIENT_ID"
        raise AccountError(f"no Google {kind} client is set up: set {var} or add it to "
                           f"{config_dir() / 'google_client.json'} (docs/release/SETUP_GOOGLE_SIGNIN.md)")
    token = device_id_token(client, say=say) if device else browser_id_token(client, open_browser=open_browser,
                                                                              say=say)
    if server:
        account = server_exchange(server, token)
    else:
        audiences = tuple(c.client_id for c in (desktop_client(), device_client()) if c)
        account = {"mode": "local", "user": verify_locally(token, audiences),
                   "expires_at": time.time() + session_days() * 86400}
    save(account)
    return account


def server_exchange(server: str, id_token: str) -> dict[str, Any]:
    import requests

    server = server.rstrip("/")
    try:
        resp = requests.post(f"{server}/api/auth/google", json={"id_token": id_token, "client": "cli"}, timeout=20)
    except requests.RequestException as exc:
        raise AccountError(f"cannot reach {server}: {exc.__class__.__name__}") from None
    if not resp.ok:
        try:
            detail = resp.json().get("detail")
        except ValueError:
            detail = resp.text[:200]
        raise AccountError(f"{server} refused the sign-in: {detail}")
    body = resp.json()
    return {"mode": "server", "server": server, "user": body["user"], "token": body["token"],
            "expires_at": body["expires_at"]}


# ------------------------------------------------------------------------- the Vixana account (website)
def accounts_url() -> str:
    return (os.environ.get("VIXANA_ACCOUNTS_URL") or _client_file().get("accounts") or ACCOUNTS_URL).rstrip("/")


def _b64url(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _public_keys() -> tuple[str, ...]:
    extra = os.environ.get("VIXANA_ACCOUNTS_PUBLIC_KEY")  # a test server's key
    return ((extra,) if extra else ()) + ACCOUNTS_PUBLIC_KEYS


def check_account_token(token: str) -> dict[str, Any]:
    """The claims of an account token, after checking it was signed by the Vixana accounts server."""
    from . import ed25519

    parts = token.split(".")
    if len(parts) != 3 or parts[0] != "v1":
        raise AccountError("the account token is not one Vixana understands")
    try:
        message, signature = f"v1.{parts[1]}".encode(), _b64url(parts[2])
        signed = any(ed25519.verify(_b64url(key), message, signature) for key in _public_keys())
        claims = json.loads(_b64url(parts[1]))
    except (ValueError, TypeError):
        raise AccountError("the account token is damaged") from None
    if not signed or claims.get("iss") != "vixana-accounts":
        raise AccountError("the account token is not signed by Vixana")
    return claims


def _app_label() -> str:
    return f"Vixana CLI on {platform.node() or 'this computer'}"[:120]


def website_login(api: str, *, open_browser: bool = True, say: Callable[[str], None] = print,
                  post: Callable[..., Any] | None = None, sleep: Callable[[float], None] = time.sleep,
                  opener: Callable[[str], Any] = webbrowser.open) -> dict[str, Any]:
    """Sign in on the website and link this CLI to that account (a one-time code the person allows there)."""
    if post is None:
        import requests

        def post(url: str, **kw: Any) -> Any:
            return requests.post(url, timeout=20, **kw)

    def answer(path: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            resp = post(f"{api}{path}", json=payload)
        except Exception as exc:  # noqa: BLE001 - requests raises many types; the class name is enough
            raise AccountError(f"cannot reach {api}: {exc.__class__.__name__}") from None
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if resp.status_code >= 400:
            raise AccountError(body.get("error") or f"{api} answered {resp.status_code}")
        return body

    start = answer("/api/cli/start", {"label": _app_label()})
    url, code = start["verification_url"], start["code"]
    say(f"Your code: {code}  (check that the website shows the same one)")
    if open_browser and opener(url):
        say(f"Opened {url} in your browser. Sign in there and press Allow.")
    else:
        say(f"Open this link on any device, sign in and press Allow:\n{url}")
    deadline = time.time() + float(start.get("expires_in", 600))
    while time.time() < deadline:
        sleep(float(start.get("interval", 2)))
        got = answer("/api/cli/poll", {"device_secret": start["device_secret"]})
        status = got.get("status")
        if status == "pending":
            continue
        if status == "denied":
            raise AccountError("the sign-in was refused on the website")
        if status == "expired":
            break
        if status == "approved":
            claims = check_account_token(got["account"]["token"])
            user = got["user"]
            if claims.get("sub") != user["id"]:
                raise AccountError("the account token does not match the account")
            return {"mode": "vixana", "server": api,
                    "user": {"id": user["id"], "email": user["email"], "display_name": user.get("name") or user["email"],
                             "picture": user.get("picture", ""), "provider": "vixana"},
                    "token": got["app_token"], "account_token": got["account"]["token"],
                    "account_refreshed_at": time.time(), "expires_at": got["app_token_expires_at"]}
        raise AccountError(f"unexpected answer from {api}: {status!r}")
    raise AccountError("the code expired before sign-in finished; run vixana login again")


def refresh_account(account: dict[str, Any], *, force: bool = False) -> dict[str, Any]:
    """Renew the account token (once a day; quietly keeps the old one when the server cannot be reached)."""
    if account.get("mode") != "vixana" or not account.get("token"):
        return account
    if not force and time.time() - float(account.get("account_refreshed_at", 0)) < ACCOUNT_REFRESH_AFTER:
        return account
    import requests

    try:
        resp = requests.post(f"{account['server']}/api/token/refresh", timeout=10,
                             headers={"Authorization": f"Bearer {account['token']}"})
    except requests.RequestException:
        return account
    if resp.status_code == 401:
        clear()
        raise AccountError("your Vixana sign-in has ended (signed out on the website?); run vixana login")
    if not resp.ok:
        return account
    body = resp.json()
    check_account_token(body["account"]["token"])
    account = {**account, "account_token": body["account"]["token"], "account_refreshed_at": time.time(),
               "user": {**account["user"], "email": body["user"]["email"],
                        "display_name": body["user"].get("name") or body["user"]["email"],
                        "picture": body["user"].get("picture", "")}}
    save(account)
    return account


def logout() -> dict[str, Any] | None:
    account = load()
    if account and account.get("mode") in ("server", "vixana") and account.get("token"):
        import requests

        try:
            path = "/api/logout" if account["mode"] == "vixana" else "/api/auth/logout"
            requests.post(f"{account['server']}{path}", timeout=10,
                          headers={"Authorization": f"Bearer {account['token']}"})
        except requests.RequestException:
            pass  # the local copy is removed anyway
    return clear() or account


def server_get(path: str) -> Any:
    """GET ``{server}/api{path}`` with the session token of a server sign-in."""
    import requests

    account = load()
    if not account or account.get("mode") != "server":
        raise AccountError("not signed in to a Vixana server; run vixana login --server https://…")
    resp = requests.get(f"{account['server']}/api{path}", timeout=30,
                        headers={"Authorization": f"Bearer {account.get('token') or ''}"})
    if resp.status_code == 401:
        raise AccountError("the server session ended; run vixana login --server again")
    if not resp.ok:
        raise AccountError(f"{account['server']} answered {resp.status_code}")
    return resp.json()


def login_required() -> bool:
    """Release builds ask for a sign-in before training or predicting; a checkout does not, unless asked to."""
    raw = os.environ.get("VIXANA_REQUIRE_LOGIN")
    if raw is not None:
        return raw == "1"
    from .release import release_mode

    return release_mode()
