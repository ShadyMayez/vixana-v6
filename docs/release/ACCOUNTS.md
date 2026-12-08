# Vixana accounts

One Vixana account for the website and the command line, signed in the way Claude Code does it:

1. `vixana login` opens `<website>/login.html?cli=XXXX-XXXX`.
2. You sign in there with Google and press **Allow**.
3. The terminal is now signed in to the same account.

Status (2026-11-15): **live.**

- Supabase project `vixana-accounts` (`atwozbhkjbuvqzdbpgam`, Frankfurt, free plan, in "ShadyMayez's Org").
- The website shows **Sign in**.
- The CLI in this repository uses the account by default. The installed 6.0.0 CLI bundle predates it, so a new CLI
  release is needed to ship it.
- **Not built**: no plans, Pro or payments. The owner deferred those until the domain is granted and commercial use is
  planned. Any paid plan must move off `vixana.is-a.dev` first, because is-a.dev forbids commercial sites.
- **Desktop app**: keeps its own Google sign-in, unchanged.

## Parts

| Part | Where | What it does |
|---|---|---|
| Sign-in | Supabase Auth, Google provider (`deploy/accounts/supabase/config.toml`) | Google sign-in for the website. It uses the "Vixana server" Web client in Google Cloud project `vixana-514808`, whose redirect URIs include `https://atwozbhkjbuvqzdbpgam.supabase.co/auth/v1/callback` |
| Accounts function | `deploy/accounts/supabase/functions/accounts/index.ts` (Edge Function `accounts`) | One-time codes for the command line, app sessions, and Ed25519-signed account tokens |
| Tables | `deploy/accounts/supabase/migrations/` | `cli_codes` and `app_sessions`. Row level security is on, with no policies and no grants: only the function (service role) reads them |
| Website | `website/login.html`, `account.html`, `account.js`; **Sign in** in the top bar | Continue with Google, the Allow / Refuse page for a code, and the account page (name, email, picture, linked command lines, sign out) |
| Command line | `vixana_cli/account.py` (`website_login`, `check_account_token`, `refresh_account`), `vixana_cli/ed25519.py` | `vixana login` through the website (`--google` keeps the direct Google sign-in), `whoami` shows the account, `logout` ends the session on the server |

## The flow

```
vixana login ──POST /api/cli/start──▶ code BCDF-GHJK + device secret; opens <site>/login.html?cli=BCDF-GHJK
browser      ──Continue with Google (Supabase Auth, PKCE)──▶ a Supabase session in the page
browser      ──GET /api/cli/code, POST /api/cli/approve (Allow or Refuse; Supabase access token as Bearer)
vixana login ──POST /api/cli/poll (every 2 s) ──▶ app token (180 days) + account token (14 days, Ed25519-signed)
vixana whoami──POST /api/token/refresh (once a day, when online) ──▶ a fresh account token
vixana logout──POST /api/logout ──▶ the app session is deleted
```

The function's address is `https://atwozbhkjbuvqzdbpgam.supabase.co/functions/v1/accounts`. It is `ACCOUNTS_URL` in
`vixana_cli/account.py` and `VIXANA_ACCOUNTS_URL` to override it. The website reads `SUPABASE_URL` and
`SUPABASE_ANON_KEY` in `website/account.js`. The anon key is public by design: the account tables cannot be reached
with it.

### Security

- **Codes**: 8 letters, with no vowels and no look-alike characters. They last 10 minutes, are used once (the poll that
  deletes the code gets the tokens), and are approved only by someone signed in.
- **The approval page**: it shows the code and the computer's name. It warns the person to allow only a code their own
  terminal shows, which defends against someone sending a victim a link with the sender's own code.
- **App tokens**: random 32 bytes. The server stores only their SHA-256.
- **Website sessions**: Supabase Auth issues them. The function checks each one with Supabase and never accepts an app
  token in its place, or the other way round.
- **The account token**: `v1.<payload>.<signature>`. The CLI checks it offline against `ACCOUNTS_PUBLIC_KEYS` (newest
  first), using the pure-Python RFC 8032 checker in `vixana_cli/ed25519.py`.
  - The private key never enters Git. It is `~/.config/vixana-accounts/signing-key.pkcs8.b64` on the owner's machine
    (mode 0600) and the function's `SIGNING_KEY` secret.
  - The database password is `~/.config/vixana-accounts/db-password`.
- **CORS**: the function answers browsers only from `ALLOWED_ORIGINS` (secret).

### The free plan

Supabase pauses a free project after a week without activity. Sign-in then fails until the project is restored, for
free, in the dashboard (Project, then Restore). A paid plan, or regular use, avoids this.

## Checked

- `cd deploy/accounts && npm test`: the live function from the outside. That covers health, a code and its polling,
  that everything else needs a signed-in person (forged tokens refused), and CORS.
- `python -m pytest tests/test_vixana_website_login.py tests/test_vixana_account.py`: the CLI side against a fake
  server, including forged or mismatched account tokens, refresh, and logout.
- By hand on 2026-11-15, with the real `vixana login`, the live function, and the website in a browser:
  - Google sign-in worked, and the page showed the same code;
  - Allow signed the terminal in, and `whoami` and refresh worked;
  - the account page listed the command line.

## Deploying changes

The Supabase CLI is signed in as the owner (`supabase login`; the token is named `vixana-claude`). Run these from
`deploy/accounts`:

```bash
supabase db push --remote --yes                                     # new migrations
supabase functions deploy accounts --no-verify-jwt --use-api --yes   # the function
GOOGLE_CLIENT_ID=… GOOGLE_CLIENT_SECRET=… supabase config push --yes # sign-in settings (redirect URLs, Google)
supabase secrets set --env-file <file> --yes                         # SIGNING_KEY, SITE_URL, ALLOWED_ORIGINS
```

When the domain changes:

- add it to `additional_redirect_urls` and `site_url` in `supabase/config.toml`, then run `config push`;
- add it to `ALLOWED_ORIGINS` and `SITE_URL` (secrets);
- update `PUBLIC_SITE` in `website/site.js`.

## Rotating the signing key

1. Make a new key pair: `node -e` with `crypto.generateKeyPairSync('ed25519')`, exporting PKCS#8 DER base64 and the
   JWK `x`.
2. Put the new public key first in `ACCOUNTS_PUBLIC_KEYS` and release the CLI.
3. Then `supabase secrets set SIGNING_KEY=…` with the new private key.
4. Remove the old public key one release later.

## Later (not built)

- **Plans, Pro and payments**: researched on 2026-11-15.
  - Lemon Squeezy pays out to Egyptian bank accounts. Polar pays out in Egypt through Stripe Connect.
  - Dodo Payments takes no new sellers from Egypt. Stripe on its own does not accept Egyptian sellers.
  - These need a bought domain (is-a.dev is noncommercial only) and the owner's own store and bank verification.
- **Desktop app**: sign in through the same website flow.
