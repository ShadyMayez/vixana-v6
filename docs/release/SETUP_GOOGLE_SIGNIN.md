# Set up Google sign-in

Vixana uses Google accounts to sign in on the desktop app, the CLI and a Vixana server. Google needs to know
the app first: you create OAuth clients once in Google Cloud Console (about 5 minutes) and give their IDs to
Vixana. Until then, the desktop app and `VIXANA_AUTH_MODE=dev` servers offer a **local test sign-in** that works
only on the same computer.

## 1. Project and consent screen

1. Open <https://console.cloud.google.com/> and create a project (for example `vixana`).
2. **APIs & Services → OAuth consent screen** (Google Auth Platform → Branding):
   - App name `Vixana`, your support email, your developer contact email.
   - Audience: **External**. While it is in *Testing*, only the test users you add can sign in (up to 100).
     Add your own Google account as a test user. To let anyone sign in, choose **Publish app**. The app asks only
     for `openid`, `email` and `profile`, which are not sensitive scopes, so Google does not need to review it.
   - Scopes (Data access): `openid`, `.../auth/userinfo.email`, `.../auth/userinfo.profile`.

## 2. Clients

**APIs & Services → Credentials → Create credentials → OAuth client ID**, once for each kind you need:

| Client type | Used by | What Vixana needs |
|---|---|---|
| **Desktop app** | desktop app, `vixana login` | client ID and client secret |
| **TVs and Limited Input devices** | `vixana login --device` (SSH, no browser) | client ID and client secret |
| **Web application** | a Vixana server (browser sign-in) | client ID and client secret; **Authorized redirect URI** `https://YOUR-SERVER/api/auth/google/callback` |

Google treats the "secret" of a Desktop or TV client as public, because it ships inside every installed copy.
PKCE and the loopback redirect protect the sign-in. Keep the **Web application** secret private.

## 3. Give the IDs to Vixana

**Desktop app and CLI on your computer.** Download the Desktop client's JSON from Google (the ⬇ icon) and save
it as:

- Linux: `~/.config/vixana/google_client.json`
- Windows: `%APPDATA%\Vixana\google_client.json`

To use the device flow too, add a `"device"` entry next to the downloaded `"installed"` entry:

```json
{
  "installed": {"client_id": "....apps.googleusercontent.com", "client_secret": "..."},
  "device": {"client_id": "....apps.googleusercontent.com", "client_secret": "..."},
  "server": "https://vixana.example.com"
}
```

`server` is optional. With it, `vixana login` signs in to that server instead of this computer.
Environment variables override the file: `VIXANA_GOOGLE_CLIENT_ID`/`_SECRET`, `VIXANA_GOOGLE_DEVICE_CLIENT_ID`/`_SECRET`
and `VIXANA_SERVER`.

**Installers built by CI.** Set the repository secrets `GOOGLE_DESKTOP_CLIENT_ID` and
`GOOGLE_DESKTOP_CLIENT_SECRET`. The desktop workflow then puts the client into the installers, so users need no
file.

**Server.** In `deploy/server/.env`, set:

- `VIXANA_GOOGLE_WEB_CLIENT_ID` and `VIXANA_GOOGLE_WEB_CLIENT_SECRET`.
- `VIXANA_PUBLIC_URL`.
- `VIXANA_GOOGLE_CLIENT_IDS`: the Desktop and TV client IDs, so the desktop app and CLI can sign in to the server.
- `VIXANA_ALLOWED_EMAILS` and/or `VIXANA_ALLOWED_DOMAINS`.

## 4. Check

```bash
vixana login            # browser opens; pick your Google account
vixana whoami
vixana login --device   # code to enter at google.com/device
```

In the desktop app, click **Sign in with Google**. On a server, open `https://YOUR-SERVER/` and click **Sign in with Google**.

## What is stored

- **Server and desktop app:** users (Google subject, email, name, picture) and sessions in `auth.sqlite3`.
  Session tokens are stored only as SHA-256 hashes. No Google access or refresh token is kept.
- **CLI:** who you are, the session end date, and the server session token (if any). The token goes in the OS
  keychain when there is one, otherwise in `credentials.json` (mode 0600).

## What is set up for Vixana (2026-11-15)

- **Google Cloud project:** `Vixana` (ID `vixana-514808`), owned by the Vixana Google account.
- **Consent screen:** app name Vixana, audience External, status **Testing**. The only test user is the owner's
  account. Add people under **Audience → Test users** (up to 100), or choose **Publish app** to let anyone sign in.
- **Clients:**

  | Name in Console | Type | Used by |
  |---|---|---|
  | Vixana desktop and CLI | Desktop | desktop app, `vixana login` |
  | Vixana CLI device sign-in | TVs and Limited Input | `vixana login --device` |
  | Vixana server | Web application | a Vixana server; redirect URI `http://localhost:8765/api/auth/google/callback` |

  For a real server, add `https://YOUR-SERVER/api/auth/google/callback` to the **Vixana server** client and set
  `VIXANA_PUBLIC_URL` to match.
- **Where the IDs are** (none of them in Git):
  - this computer: `~/.config/vixana/google_client.json` (Desktop and device clients) and
    `~/.config/vixana/server.env` (a copy of the server settings);
  - the server: `deploy/server/.env` (Web client, accepted client IDs, allowed account);
  - GitHub: repository secrets `GOOGLE_DESKTOP_CLIENT_ID` and `GOOGLE_DESKTOP_CLIENT_SECRET`, which the desktop
    workflow puts into the installers.
- **Checked on 2026-11-15** with the owner's account: `vixana login` (this computer), Studio sign-in on a local
  server in `google` mode (unsigned API calls get 401), and `vixana login --server http://localhost:8765` followed
  by `vixana jobs`.
