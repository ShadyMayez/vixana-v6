# Vixana accounts

One Vixana account for the website and the command line, signed in the way Claude Code does it.

1. `vixana login` opens `<website>/login.html?code=XXXX-XXXX`.
2. You sign in there with Google and press **Allow**.
3. The terminal is now signed in to the same account.

Status (2026-11-15):

- **Built and tested locally**: sign-in only.
- **Not live yet**: the accounts server is not deployed. The website hides **Sign in** until it is (see
  [Go live](#go-live)).
- **Not built**: no plans, Pro or payments. The owner deferred those until the domain is granted and commercial use is
  planned. Any paid plan must move off `vixana.is-a.dev` first, because is-a.dev forbids commercial sites.
- **Desktop app**: keeps its own Google sign-in, unchanged.

## Parts

| Part | Where | What it does |
|---|---|---|
| Accounts server | `deploy/accounts/` (Cloudflare Worker + D1, free tier) | Checks Google sign-ins, keeps users and sessions, issues one-time codes for the command line, and signs account tokens |
| Website | `website/login.html`, `account.html`, `account.js`; **Sign in** in the top bar | Google button, the Allow / Refuse page for a code, and the account page (name, email, linked command lines, sign out) |
| Command line | `vixana_cli/account.py` (`website_login`, `check_account_token`, `refresh_account`), `vixana_cli/ed25519.py` | `vixana login` through the website; `--google` keeps the old direct Google sign-in; `whoami` shows the account |

## The flow

```
vixana login ──POST /api/cli/start──▶ code BCDF-GHJK + device secret; opens <site>/login.html?code=BCDF-GHJK
browser      ──Google button──▶ POST /api/session (Google ID token checked) ──▶ website session token
browser      ──GET /api/cli/code, POST /api/cli/approve (Allow or Refuse)
vixana login ──POST /api/cli/poll (every 2 s) ──▶ app token (180 days) + account token (14 days, Ed25519-signed)
vixana whoami──POST /api/token/refresh (once a day, when online) ──▶ a fresh account token
```

### Security

- **Codes**: 8 letters, with no vowels and no look-alike characters. They last 10 minutes, are used once, and are
  approved only by someone signed in.
- **The approval page**: it shows the code and the computer's name. It warns the person to allow only a code their own
  terminal shows, which is the usual defence against someone sending a victim a link with the sender's own code.
- **Tokens on the server**: tokens are random 32 bytes. The server stores only their SHA-256.
- **Session kinds**: website sessions and app sessions are separate kinds, and neither works in place of the other.
- **The account token**: `v1.<payload>.<signature>`, signed with Ed25519. The CLI checks it offline against
  `ACCOUNTS_PUBLIC_KEYS` (newest first), using the pure-Python RFC 8032 checker in `vixana_cli/ed25519.py`, so no
  crypto package is needed.
  - The private key never enters Git. It is `~/.config/vixana-accounts/signing-key.pkcs8.b64` on the owner's machine
    (mode 0600) and the `SIGNING_KEY` secret of the Worker.
- **CORS**: the API answers browsers only from `ALLOWED_ORIGINS`.

## Tests

```bash
cd deploy/accounts && npm install && npm test
python -m pytest tests/test_vixana_website_login.py tests/test_vixana_account.py
```

- **`npm test`**: starts the Worker locally (local D1) and runs the whole flow: sign-in, code, Allow, poll, signature,
  refresh, sign-out, Refuse, a fake Google token, and CORS.
- **The Python tests**: cover the CLI side with a fake server, including forged and mismatched tokens.

On 2026-11-15 the whole path was also run by hand: the real `vixana login`, the local Worker, and the website in a
browser.

## Go live

Owner steps are marked (owner). The rest Claude can do once they are done.

1. (owner) Create a free Cloudflare account (email only, no card).
2. In `deploy/accounts`, run `npx wrangler login`. It opens Cloudflare in the browser, where the owner approves it.
3. Create the database:
   - run `npx wrangler d1 create vixana-accounts`;
   - put the printed `database_id` in `wrangler.toml`.
4. Set the signing key:

   ```bash
   npx wrangler secret put SIGNING_KEY < ~/.config/vixana-accounts/signing-key.pkcs8.b64
   ```

5. Google Cloud, project `vixana-514808`:
   - give a **Web application** OAuth client these authorised JavaScript origins: `https://shadymayez.github.io`,
     `http://localhost:4321`, and later the bought domain;
   - put its client ID in `GOOGLE_CLIENT_IDS` in `wrangler.toml`.
6. Deploy:
   - run `npx wrangler deploy`;
   - note the URL it prints: `https://vixana-accounts.<account>.workers.dev`.
7. Point the website and the CLI at the server:
   - put that URL in `ACCOUNTS_API` in `website/account.js` and in `ACCOUNTS_URL` in `vixana_cli/account.py`;
   - republish the site (`sh website/publish-pages.sh`);
   - publish a new CLI bundle (the installed 6.0.0 does not have `vixana login` through the website).

## Rotating the signing key

1. Make a new key pair (the commands in this doc's history, or `node -e` with `crypto.generateKeyPairSync('ed25519')`).
2. Put the new public key first in `ACCOUNTS_PUBLIC_KEYS` and release the CLI.
3. Then `wrangler secret put SIGNING_KEY` with the new private key.
4. Remove the old public key one release later.

## Later (not built)

- **Plans, Pro and payments**: researched on 2026-11-15.
  - Lemon Squeezy pays out to Egyptian bank accounts. Polar pays out in Egypt through Stripe Connect.
  - Dodo Payments takes no new sellers from Egypt. Stripe on its own does not accept Egyptian sellers.
  - These need a bought domain (is-a.dev is noncommercial only) and the owner's own store and bank verification.
- **Desktop app**: sign in through the same website flow.
