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
