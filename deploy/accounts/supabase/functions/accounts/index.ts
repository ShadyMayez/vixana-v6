// Vixana accounts (Supabase Edge Function "accounts"): link the command line to the account you use on the website,
// the way Claude Code signs in.
//
//   website        Supabase Auth (Google) in the browser; its access token is the Bearer for the calls below
//                  GET  /api/me              who is signed in, and the command lines linked to the account
//   vixana login   POST /api/cli/start       a one-time code; the CLI opens <site>/login.html?cli=<code>
//   website        GET  /api/cli/code        what is asking (shown before Allow)
//                  POST /api/cli/approve     Allow or Refuse
//   vixana login   POST /api/cli/poll        once allowed: an app token (to renew) and a signed account token
//   vixana         POST /api/token/refresh   a fresh account token (app token as Bearer)
//                  POST /api/logout          end this command line's session (app token as Bearer)
//
// The account token is "v1.<payload>.<signature>", Ed25519-signed with SIGNING_KEY, so the CLI checks offline who is
// signed in. There are no plans or payments here.
//
// Secrets: SIGNING_KEY (Ed25519 private key, PKCS#8 DER, base64), SITE_URL, ALLOWED_ORIGINS (comma-separated).
// Supabase provides SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.

import { createClient, type User as AuthUser } from "npm:@supabase/supabase-js@2.45.4";

const DAY = 86_400;
const APP_SESSION_DAYS = 180;
const ACCOUNT_TOKEN_DAYS = 14;
const CODE_MINUTES = 10;
const CODE_ALPHABET = "BCDFGHJKLMNPQRSTVWXZ"; // no vowels (no words), no 0/O or 1/I

const env = (name: string) => Deno.env.get(name) ?? "";
const admin = createClient(env("SUPABASE_URL"), env("SUPABASE_SERVICE_ROLE_KEY"), {
  auth: { persistSession: false, autoRefreshToken: false },
});

type User = { id: string; email: string; name: string; picture: string };

class HttpError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

// ------------------------------------------------------------------------------------------------ helpers
const enc = new TextEncoder();
const now = () => Math.floor(Date.now() / 1000);
const iso = (seconds: number) => new Date(seconds * 1000).toISOString();

function b64url(bytes: ArrayBuffer | Uint8Array): string {
  const arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  let s = "";
  for (const b of arr) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function fromB64(text: string): Uint8Array {
  const s = atob(text.replace(/-/g, "+").replace(/_/g, "/").replace(/\s/g, ""));
  return Uint8Array.from(s, (c) => c.charCodeAt(0));
}

const randomToken = (bytes = 32) => b64url(crypto.getRandomValues(new Uint8Array(bytes)));

async function sha256(text: string): Promise<string> {
  return b64url(await crypto.subtle.digest("SHA-256", enc.encode(text)));
}

function userCode(): string {
  const chars = Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => CODE_ALPHABET[b % CODE_ALPHABET.length]);
  return `${chars.slice(0, 4).join("")}-${chars.slice(4).join("")}`;
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

async function body<T>(request: Request): Promise<T> {
  try {
    return (await request.json()) as T;
  } catch {
    return {} as T;
  }
}

function cors(request: Request): Record<string, string> {
  const origin = request.headers.get("origin") ?? "";
  const allowed = env("ALLOWED_ORIGINS").split(",").map((o) => o.trim()).filter(Boolean);
  if (!allowed.includes(origin)) return {};
  return {
    "access-control-allow-origin": origin,
    "access-control-allow-methods": "GET, POST, OPTIONS",
    "access-control-allow-headers": "authorization, content-type, apikey, x-client-info",
    "access-control-max-age": "86400",
    vary: "origin",
  };
}

function bearer(request: Request): string {
  const h = request.headers.get("authorization") ?? "";
  return h.startsWith("Bearer ") ? h.slice(7).trim() : "";
}

function fail(error: { message: string } | null): void {
  if (error) {
    console.error(error);
    throw new HttpError(500, "the accounts database did not answer");
  }
}

function asUser(u: AuthUser): User {
  const meta = (u.user_metadata ?? {}) as Record<string, string>;
  const email = u.email ?? "";
  return { id: u.id, email, name: meta.full_name || meta.name || email.split("@")[0], picture: meta.avatar_url || meta.picture || "" };
}

// the website's Supabase session
async function webUser(request: Request): Promise<User> {
  const token = bearer(request);
  if (!token) throw new HttpError(401, "not signed in");
  const { data, error } = await admin.auth.getUser(token);
  if (error || !data.user) throw new HttpError(401, "the session has ended; sign in again");
  return asUser(data.user);
}

// a command line's app session
async function appUser(request: Request): Promise<{ user: User; hash: string }> {
  const token = bearer(request);
  if (!token) throw new HttpError(401, "not signed in");
  const hash = await sha256(token);
  const { data, error } = await admin.from("app_sessions").select("user_id, expires_at").eq("token_hash", hash).maybeSingle();
  fail(error);
  if (!data || Date.parse(data.expires_at) < Date.now()) throw new HttpError(401, "the session has ended; run vixana login");
  const got = await admin.auth.admin.getUserById(data.user_id);
  if (got.error || !got.data.user) throw new HttpError(401, "the account is gone");
  return { user: asUser(got.data.user), hash };
}

// ---------------------------------------------------------------------------------------- account tokens
let signingKey: CryptoKey | null = null;

async function accountToken(user: User): Promise<{ token: string; expires_at: number }> {
  if (!env("SIGNING_KEY")) throw new HttpError(500, "the server has no signing key");
  signingKey ??= await crypto.subtle.importKey("pkcs8", fromB64(env("SIGNING_KEY")), { name: "Ed25519" }, false, ["sign"]);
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
async function route(request: Request): Promise<Response> {
  const url = new URL(request.url);
  const path = url.pathname.replace(/^.*?\/accounts(?=\/|$)/, "").replace(/\/+$/, "");
  const method = request.method;

  if (method === "GET" && path === "/api/health") return json({ ok: true });

  if (method === "GET" && path === "/api/me") {
    const user = await webUser(request);
    const { data, error } = await admin.from("app_sessions").select("label, created_at, expires_at")
      .eq("user_id", user.id).gt("expires_at", iso(now())).order("created_at", { ascending: false });
    fail(error);
    const apps = (data ?? []).map((a) => ({ label: a.label, created_at: Math.floor(Date.parse(a.created_at) / 1000) }));
    return json({ user, apps });
  }

  if (method === "POST" && path === "/api/cli/start") {
    const { label } = await body<{ label?: string }>(request);
    const secret = randomToken();
    const secretHash = await sha256(secret);
    for (let attempt = 0; attempt < 3; attempt++) {
      const code = userCode();
      const { error } = await admin.from("cli_codes").insert({
        code, secret_hash: secretHash, status: "pending", label: String(label ?? "").slice(0, 120),
        expires_at: iso(now() + CODE_MINUTES * 60),
      });
      if (error?.code === "23505") continue; // the rare clash with a live code
      fail(error);
      const site = env("SITE_URL").replace(/\/$/, "");
      return json({
        code, device_secret: secret, interval: 2, expires_in: CODE_MINUTES * 60,
        verification_url: `${site}/login.html?cli=${code}`,
      });
    }
    throw new HttpError(503, "could not make a code; try again");
  }

  if (method === "GET" && path === "/api/cli/code") {
    await webUser(request);
    const code = (url.searchParams.get("code") ?? "").toUpperCase();
    const { data, error } = await admin.from("cli_codes").select("status, label, expires_at").eq("code", code).maybeSingle();
    fail(error);
    if (!data || Date.parse(data.expires_at) < Date.now()) throw new HttpError(404, "this code is not valid any more; run vixana login again");
    return json({ code, status: data.status, label: data.label });
  }

  if (method === "POST" && path === "/api/cli/approve") {
    const user = await webUser(request);
    const { code, allow } = await body<{ code?: string; allow?: boolean }>(request);
    const status = allow === false ? "denied" : "approved";
    const { data, error } = await admin.from("cli_codes").update({ status, user_id: user.id })
      .eq("code", String(code ?? "").toUpperCase()).eq("status", "pending").gt("expires_at", iso(now())).select("code");
    fail(error);
    if (!data?.length) throw new HttpError(404, "this code is not valid any more; run vixana login again");
    return json({ ok: true, status });
  }

  if (method === "POST" && path === "/api/cli/poll") {
    const { device_secret } = await body<{ device_secret?: string }>(request);
    const { data: row, error } = await admin.from("cli_codes").select("code, status, user_id, label, expires_at")
      .eq("secret_hash", await sha256(String(device_secret ?? ""))).maybeSingle();
    fail(error);
    if (!row) throw new HttpError(404, "unknown sign-in request");
    if (row.status === "denied") {
      await admin.from("cli_codes").delete().eq("code", row.code);
      return json({ status: "denied" });
    }
    if (Date.parse(row.expires_at) < Date.now()) return json({ status: "expired" });
    if (row.status !== "approved" || !row.user_id) return json({ status: "pending" });
    // claim the code: only the request that deletes it gets the tokens
    const claimed = await admin.from("cli_codes").delete().eq("code", row.code).eq("status", "approved").select("code");
    fail(claimed.error);
    if (!claimed.data?.length) throw new HttpError(404, "unknown sign-in request");
    const got = await admin.auth.admin.getUserById(row.user_id);
    if (got.error || !got.data.user) throw new HttpError(404, "the account is gone");
    const user = asUser(got.data.user);
    const appToken = randomToken();
    const appExpires = now() + APP_SESSION_DAYS * DAY;
    const saved = await admin.from("app_sessions").insert({
      token_hash: await sha256(appToken), user_id: user.id, label: row.label, expires_at: iso(appExpires),
    });
    fail(saved.error);
    return json({ status: "approved", user, app_token: appToken, app_token_expires_at: appExpires, account: await accountToken(user) });
  }

  if (method === "POST" && path === "/api/token/refresh") {
    const { user } = await appUser(request);
    return json({ user, account: await accountToken(user) });
  }

  if (method === "POST" && path === "/api/logout") {
    const token = bearer(request);
    if (token) await admin.from("app_sessions").delete().eq("token_hash", await sha256(token));
    return json({ ok: true });
  }

  throw new HttpError(404, "not found");
}

Deno.serve(async (request: Request): Promise<Response> => {
  const headers = cors(request);
  if (request.method === "OPTIONS") return new Response(null, { status: 204, headers });
  let res: Response;
  try {
    res = await route(request);
  } catch (exc) {
    const known = exc instanceof HttpError;
    if (!known) console.error(exc);
    res = json({ error: known ? exc.message : "something went wrong on the server" }, known ? exc.status : 500);
  }
  for (const [k, v] of Object.entries(headers)) res.headers.set(k, v);
  return res;
});
