// Vixana accounts: one account for the website and the command line, the way Claude Code signs in.
//
//   website   Sign in with Google  ─▶ POST /api/session        Google's ID token checked here; a session token back
//             (account page)       ─▶ GET  /api/me             who is signed in
//   vixana login (CLI)             ─▶ POST /api/cli/start      a one-time code; the CLI opens <site>/login.html?code=…
//             (signed in on the site, the person presses Allow) POST /api/cli/approve
//             the CLI waits        ─▶ POST /api/cli/poll       an app token (to renew) and a signed account token
//             later                ─▶ POST /api/token/refresh  a fresh account token
//
// The account token is "v1.<payload>.<signature>", signed with Ed25519, so the CLI can check offline who is signed
// in. There are no plans or payments here yet.
//
// Tables are created on first use (CREATE TABLE IF NOT EXISTS), so a fresh D1 database needs no migration step.

export interface Env {
  DB: D1Database;
  SITE_URL: string;
  ALLOWED_ORIGINS: string;
  GOOGLE_CLIENT_IDS: string;
  SIGNING_KEY: string; // Ed25519 private key, PKCS#8 DER, base64
  DEV_SIGNIN?: string; // "1" only on a local dev server: POST /api/dev/session signs in without Google
}

const DAY = 86_400;
const WEB_SESSION_DAYS = 30;
const APP_SESSION_DAYS = 180;
const ACCOUNT_TOKEN_DAYS = 14;
const CODE_MINUTES = 10;
const CODE_ALPHABET = "BCDFGHJKLMNPQRSTVWXZ"; // no vowels (no words), no 0/O or 1/I
const GOOGLE_ISSUERS = ["accounts.google.com", "https://accounts.google.com"];

const SCHEMA = [
  `CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, google_sub TEXT UNIQUE, email TEXT NOT NULL,
     name TEXT NOT NULL, picture TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL, last_seen INTEGER NOT NULL)`,
  `CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, kind TEXT NOT NULL,
     label TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL)`,
  `CREATE INDEX IF NOT EXISTS sessions_user ON sessions (user_id)`,
  `CREATE TABLE IF NOT EXISTS cli_codes (code TEXT PRIMARY KEY, secret_hash TEXT NOT NULL UNIQUE,
     status TEXT NOT NULL, user_id TEXT, label TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL,
     expires_at INTEGER NOT NULL)`,
];

type User = { id: string; email: string; name: string; picture: string };

class HttpError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

// ------------------------------------------------------------------------------------------------ helpers
const now = () => Math.floor(Date.now() / 1000);
const enc = new TextEncoder();

function b64url(bytes: ArrayBuffer | Uint8Array): string {
  const arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  let s = "";
  for (const b of arr) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function fromB64url(text: string): Uint8Array {
  const s = atob(text.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((text.length + 3) % 4));
  return Uint8Array.from(s, (c) => c.charCodeAt(0));
}

function randomToken(bytes = 32): string {
  return b64url(crypto.getRandomValues(new Uint8Array(bytes)));
}

async function sha256(text: string): Promise<string> {
  return b64url(await crypto.subtle.digest("SHA-256", enc.encode(text)));
}

function userCode(): string {
  const pick = crypto.getRandomValues(new Uint8Array(8));
  const chars = Array.from(pick, (b) => CODE_ALPHABET[b % CODE_ALPHABET.length]);
  return `${chars.slice(0, 4).join("")}-${chars.slice(4).join("")}`;
}

function json(body: unknown, status = 200, headers: HeadersInit = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...headers },
  });
}

async function body<T>(request: Request): Promise<T> {
  try {
    return (await request.json()) as T;
  } catch {
    throw new HttpError(400, "the request body is not JSON");
  }
}

function cors(request: Request, env: Env): Record<string, string> {
  const origin = request.headers.get("origin") ?? "";
  const allowed = env.ALLOWED_ORIGINS.split(",").map((o) => o.trim()).filter(Boolean);
  if (!allowed.includes(origin)) return {};
  return {
    "access-control-allow-origin": origin,
    "access-control-allow-methods": "GET, POST, OPTIONS",
    "access-control-allow-headers": "authorization, content-type",
    "access-control-max-age": "86400",
    vary: "origin",
  };
}

// ------------------------------------------------------------------------------------------------ database
let schemaReady = false;

async function db(env: Env): Promise<D1Database> {
  if (!schemaReady) {
    await env.DB.batch(SCHEMA.map((sql) => env.DB.prepare(sql)));
    schemaReady = true;
  }
  return env.DB;
}

async function upsertUser(env: Env, sub: string, email: string, name: string, picture: string): Promise<User> {
  const d = await db(env);
  const t = now();
  const found = await d.prepare("SELECT id FROM users WHERE google_sub = ?").bind(sub).first<{ id: string }>();
  const id = found?.id ?? `u_${randomToken(12)}`;
  if (found) {
    await d.prepare("UPDATE users SET email = ?, name = ?, picture = ?, last_seen = ? WHERE id = ?")
      .bind(email, name, picture, t, id).run();
  } else {
    await d.prepare("INSERT INTO users (id, google_sub, email, name, picture, created_at, last_seen) VALUES (?, ?, ?, ?, ?, ?, ?)")
      .bind(id, sub, email, name, picture, t, t).run();
  }
  return { id, email, name, picture };
}

async function newSession(env: Env, userId: string, kind: "web" | "app", label = ""): Promise<{ token: string; expires_at: number }> {
  const token = randomToken();
  const expires = now() + (kind === "web" ? WEB_SESSION_DAYS : APP_SESSION_DAYS) * DAY;
  await (await db(env)).prepare("INSERT INTO sessions (token_hash, user_id, kind, label, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?)")
    .bind(await sha256(token), userId, kind, label.slice(0, 120), now(), expires).run();
  return { token, expires_at: expires };
}

async function sessionUser(env: Env, token: string, kind?: "web" | "app"): Promise<{ user: User; hash: string }> {
  if (!token) throw new HttpError(401, "not signed in");
  const hash = await sha256(token);
  const row = await (await db(env))
    .prepare(`SELECT u.id, u.email, u.name, u.picture, s.kind, s.expires_at FROM sessions s JOIN users u ON u.id = s.user_id
              WHERE s.token_hash = ?`)
    .bind(hash).first<User & { kind: string; expires_at: number }>();
  if (!row || row.expires_at < now() || (kind && row.kind !== kind)) throw new HttpError(401, "the session has ended; sign in again");
  return { user: { id: row.id, email: row.email, name: row.name, picture: row.picture }, hash };
}

function bearer(request: Request): string {
  const h = request.headers.get("authorization") ?? "";
  return h.startsWith("Bearer ") ? h.slice(7).trim() : "";
}

// ------------------------------------------------------------------------------------------- Google sign-in
let jwks: { keys: JsonWebKey[]; until: number } | null = null;

async function googleKeys(): Promise<JsonWebKey[]> {
  if (jwks && jwks.until > Date.now()) return jwks.keys;
  const res = await fetch("https://www.googleapis.com/oauth2/v3/certs");
  if (!res.ok) throw new HttpError(502, "cannot reach Google to check the sign-in");
  const maxAge = Number(/max-age=(\d+)/.exec(res.headers.get("cache-control") ?? "")?.[1] ?? 3600);
  jwks = { keys: ((await res.json()) as { keys: JsonWebKey[] }).keys, until: Date.now() + maxAge * 1000 };
  return jwks.keys;
}

async function verifyGoogle(env: Env, idToken: string): Promise<{ sub: string; email: string; name: string; picture: string }> {
  const parts = idToken.split(".");
  if (parts.length !== 3) throw new HttpError(400, "not a Google ID token");
  const header = JSON.parse(new TextDecoder().decode(fromB64url(parts[0]))) as { kid?: string; alg?: string };
  const claims = JSON.parse(new TextDecoder().decode(fromB64url(parts[1]))) as Record<string, unknown>;
  if (header.alg !== "RS256") throw new HttpError(401, "Google token rejected: unexpected algorithm");
  const jwk = (await googleKeys()).find((k) => (k as { kid?: string }).kid === header.kid);
  if (!jwk) throw new HttpError(401, "Google token rejected: unknown key");
  const key = await crypto.subtle.importKey("jwk", jwk, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
  const ok = await crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, fromB64url(parts[2]), enc.encode(`${parts[0]}.${parts[1]}`));
  if (!ok) throw new HttpError(401, "Google token rejected: bad signature");
  const audiences = env.GOOGLE_CLIENT_IDS.split(",").map((a) => a.trim()).filter(Boolean);
  if (!GOOGLE_ISSUERS.includes(String(claims.iss)) || !audiences.includes(String(claims.aud))) {
    throw new HttpError(401, "Google token rejected: wrong issuer or app");
  }
  if (Number(claims.exp) < now() - 60) throw new HttpError(401, "Google token rejected: expired");
  if (!claims.email || claims.email_verified !== true) throw new HttpError(401, "this Google account has no verified email address");
  return {
    sub: String(claims.sub),
    email: String(claims.email),
    name: String(claims.name ?? claims.email),
    picture: String(claims.picture ?? ""),
  };
}

// ---------------------------------------------------------------------------------------- account tokens
let signingKey: CryptoKey | null = null;

async function accountToken(env: Env, user: User): Promise<{ token: string; expires_at: number }> {
  if (!env.SIGNING_KEY) throw new HttpError(500, "the server has no signing key");
  signingKey ??= await crypto.subtle.importKey("pkcs8", fromB64url(env.SIGNING_KEY.replace(/\s/g, "")),
    { name: "Ed25519" }, false, ["sign"]);
  const iat = now();
  const exp = iat + ACCOUNT_TOKEN_DAYS * DAY;
  const payload = b64url(enc.encode(JSON.stringify({
    iss: "vixana-accounts", sub: user.id, email: user.email, name: user.name, picture: user.picture, iat, exp,
  })));
  const signed = `v1.${payload}`;
  const sig = await crypto.subtle.sign({ name: "Ed25519" }, signingKey, enc.encode(signed));
  return { token: `${signed}.${b64url(sig)}`, expires_at: exp };
}

// ------------------------------------------------------------------------------------------------ routes
async function route(request: Request, env: Env): Promise<Response> {
  const url = new URL(request.url);
  const path = url.pathname.replace(/\/+$/, "");
  const method = request.method;

  if (method === "GET" && path === "/api/health") return json({ ok: true });

  if (method === "GET" && path === "/api/config") {
    return json({
      google_client_id: env.GOOGLE_CLIENT_IDS.split(",")[0]?.trim() ?? "",
      dev_signin: env.DEV_SIGNIN === "1",
      site_url: env.SITE_URL,
    });
  }

  // the website: Google sign-in, then a session token kept by the page
  if (method === "POST" && path === "/api/session") {
    const { credential } = await body<{ credential?: string }>(request);
    if (!credential) throw new HttpError(400, "missing the Google credential");
    const g = await verifyGoogle(env, credential);
    const user = await upsertUser(env, g.sub, g.email, g.name, g.picture);
    return json({ user, ...(await newSession(env, user.id, "web")) });
  }

  if (method === "POST" && path === "/api/dev/session") {
    if (env.DEV_SIGNIN !== "1") throw new HttpError(404, "not found");
    const { email } = await body<{ email?: string }>(request);
    if (!email || !/^[^@\s]+@[^@\s]+$/.test(email)) throw new HttpError(400, "give an email address");
    const user = await upsertUser(env, `dev:${email}`, email, email.split("@")[0], "");
    return json({ user, ...(await newSession(env, user.id, "web")) });
  }

  if (method === "GET" && path === "/api/me") {
    const { user } = await sessionUser(env, bearer(request), "web");
    const apps = await (await db(env))
      .prepare("SELECT label, created_at, expires_at FROM sessions WHERE user_id = ? AND kind = 'app' AND expires_at > ? ORDER BY created_at DESC")
      .bind(user.id, now()).all<{ label: string; created_at: number; expires_at: number }>();
    return json({ user, apps: apps.results });
  }

  if (method === "POST" && path === "/api/logout") {
    const token = bearer(request);
    if (token) await (await db(env)).prepare("DELETE FROM sessions WHERE token_hash = ?").bind(await sha256(token)).run();
    return json({ ok: true });
  }

  // the command line: a one-time code, approved on the website
  if (method === "POST" && path === "/api/cli/start") {
    const { label } = await body<{ label?: string }>(request).catch(() => ({ label: "" }));
    const secret = randomToken();
    const d = await db(env);
    let code = userCode();
    for (let i = 0; i < 3; i++) {
      try {
        await d.prepare("INSERT INTO cli_codes (code, secret_hash, status, label, created_at, expires_at) VALUES (?, ?, 'pending', ?, ?, ?)")
          .bind(code, await sha256(secret), String(label ?? "").slice(0, 120), now(), now() + CODE_MINUTES * 60).run();
        break;
      } catch (exc) {
        if (i === 2) throw exc;
        code = userCode(); // the rare clash with a live code
      }
    }
    return json({
      code, device_secret: secret, interval: 2, expires_in: CODE_MINUTES * 60,
      verification_url: `${env.SITE_URL}/login.html?code=${code}`,
    });
  }

  if (method === "GET" && path === "/api/cli/code") {
    await sessionUser(env, bearer(request), "web");
    const code = (url.searchParams.get("code") ?? "").toUpperCase();
    const row = await (await db(env)).prepare("SELECT status, label, expires_at FROM cli_codes WHERE code = ?")
      .bind(code).first<{ status: string; label: string; expires_at: number }>();
    if (!row || row.expires_at < now()) throw new HttpError(404, "this code is not valid any more; run vixana login again");
    return json({ code, status: row.status, label: row.label });
  }

  if (method === "POST" && path === "/api/cli/approve") {
    const { user } = await sessionUser(env, bearer(request), "web");
    const { code, allow } = await body<{ code?: string; allow?: boolean }>(request);
    const res = await (await db(env))
      .prepare("UPDATE cli_codes SET status = ?, user_id = ? WHERE code = ? AND status = 'pending' AND expires_at > ?")
      .bind(allow === false ? "denied" : "approved", user.id, String(code ?? "").toUpperCase(), now()).run();
    if (!res.meta.changes) throw new HttpError(404, "this code is not valid any more; run vixana login again");
    return json({ ok: true, status: allow === false ? "denied" : "approved" });
  }

  if (method === "POST" && path === "/api/cli/poll") {
    const { device_secret } = await body<{ device_secret?: string }>(request);
    const d = await db(env);
    const row = await d.prepare("SELECT code, status, user_id, label, expires_at FROM cli_codes WHERE secret_hash = ?")
      .bind(await sha256(String(device_secret ?? ""))).first<{ code: string; status: string; user_id: string | null; label: string; expires_at: number }>();
    if (!row) throw new HttpError(404, "unknown sign-in request");
    if (row.status === "denied") {
      await d.prepare("DELETE FROM cli_codes WHERE code = ?").bind(row.code).run();
      return json({ status: "denied" });
    }
    if (row.expires_at < now()) return json({ status: "expired" });
    if (row.status !== "approved" || !row.user_id) return json({ status: "pending" });
    await d.prepare("DELETE FROM cli_codes WHERE code = ?").bind(row.code).run(); // one use
    const user = await d.prepare("SELECT id, email, name, picture FROM users WHERE id = ?").bind(row.user_id).first<User>();
    if (!user) throw new HttpError(404, "the account is gone");
    const app = await newSession(env, user.id, "app", row.label);
    return json({ status: "approved", user, app_token: app.token, app_token_expires_at: app.expires_at,
      account: await accountToken(env, user) });
  }

  if (method === "POST" && path === "/api/token/refresh") {
    const { user } = await sessionUser(env, bearer(request), "app");
    return json({ user, account: await accountToken(env, user) });
  }

  throw new HttpError(404, "not found");
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const headers = cors(request, env);
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers });
    try {
      const res = await route(request, env);
      for (const [k, v] of Object.entries(headers)) res.headers.set(k, v);
      return res;
    } catch (exc) {
      const status = exc instanceof HttpError ? exc.status : 500;
      const message = exc instanceof HttpError ? exc.message : "something went wrong on the server";
      if (!(exc instanceof HttpError)) console.error(exc);
      return json({ error: message }, status, headers);
    }
  },
} satisfies ExportedHandler<Env>;
