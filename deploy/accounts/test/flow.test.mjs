// End-to-end: start the worker locally (wrangler dev, local D1), sign in on "the website" with the dev sign-in,
// link "the command line" with a one-time code, and check every answer, the token signature and CORS.
//   npm test
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { generateKeyPairSync, verify, createPublicKey } from "node:crypto";
import { mkdtempSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const PORT = 8799;
const API = `http://127.0.0.1:${PORT}`;
const SITE = "http://127.0.0.1:4321";
let server, state, publicKey;

const call = async (path, { method = "GET", token, body, origin } = {}) => {
  const res = await fetch(API + path, {
    method,
    headers: {
      ...(token ? { authorization: `Bearer ${token}` } : {}),
      ...(body ? { "content-type": "application/json" } : {}),
      ...(origin ? { origin } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  return { status: res.status, headers: res.headers, json: await res.json().catch(() => null) };
};

before(async () => {
  const { privateKey, publicKey: pub } = generateKeyPairSync("ed25519");
  publicKey = pub;
  const pkcs8 = privateKey.export({ format: "der", type: "pkcs8" }).toString("base64");
  writeFileSync(join(ROOT, ".dev.vars"), `SIGNING_KEY="${pkcs8}"\nDEV_SIGNIN="1"\n`);
  state = mkdtempSync(join(tmpdir(), "vixana-accounts-"));
  server = spawn("npx", ["wrangler", "dev", "--local", "--port", String(PORT), "--persist-to", state,
    "--var", `SITE_URL:${SITE}`], { cwd: ROOT, stdio: ["ignore", "pipe", "pipe"] });
  let log = "";
  server.stdout.on("data", (d) => (log += d));
  server.stderr.on("data", (d) => (log += d));
  for (let i = 0; i < 120; i++) {
    try {
      if ((await fetch(`${API}/api/health`)).ok) return;
    } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error(`the worker did not start:\n${log}`);
});

after(() => {
  server?.kill("SIGTERM");
  rmSync(join(ROOT, ".dev.vars"), { force: true });
  if (state) rmSync(state, { recursive: true, force: true });
});

test("sign in on the website, then link the command line", async () => {
  const config = await call("/api/config");
  assert.equal(config.json.dev_signin, true);

  // the website signs in
  const web = await call("/api/dev/session", { method: "POST", body: { email: "ada@example.com" } });
  assert.equal(web.status, 200);
  assert.equal(web.json.user.email, "ada@example.com");
  const webToken = web.json.token;
  assert.equal((await call("/api/me", { token: webToken })).json.user.email, "ada@example.com");
  assert.equal((await call("/api/me")).status, 401);

  // the command line asks for a code and waits
  const start = await call("/api/cli/start", { method: "POST", body: { label: "vixana CLI on laptop" } });
  assert.match(start.json.code, /^[B-Z]{4}-[B-Z]{4}$/);
  assert.equal(start.json.verification_url, `${SITE}/login.html?code=${start.json.code}`);
  const secret = start.json.device_secret;
  assert.equal((await call("/api/cli/poll", { method: "POST", body: { device_secret: secret } })).json.status, "pending");

  // the website shows the code and the person allows it
  const info = await call(`/api/cli/code?code=${start.json.code.toLowerCase()}`, { token: webToken });
  assert.equal(info.json.label, "vixana CLI on laptop");
  assert.equal((await call(`/api/cli/code?code=${start.json.code}`)).status, 401);
  const approve = await call("/api/cli/approve", { method: "POST", token: webToken, body: { code: start.json.code } });
  assert.equal(approve.json.status, "approved");

  // the command line gets its tokens, once
  const done = await call("/api/cli/poll", { method: "POST", body: { device_secret: secret } });
  assert.equal(done.json.status, "approved");
  assert.equal(done.json.user.email, "ada@example.com");
  const [v, payload, sig] = done.json.account.token.split(".");
  assert.equal(v, "v1");
  assert.ok(verify(null, Buffer.from(`v1.${payload}`), publicKey, Buffer.from(sig, "base64url")), "account token signature");
  const claims = JSON.parse(Buffer.from(payload, "base64url").toString());
  assert.equal(claims.email, "ada@example.com");
  assert.ok(claims.exp > claims.iat);
  assert.equal((await call("/api/cli/poll", { method: "POST", body: { device_secret: secret } })).status, 404);

  // the account page lists the linked app
  const me = await call("/api/me", { token: webToken });
  assert.equal(me.json.apps.length, 1);
  assert.equal(me.json.apps[0].label, "vixana CLI on laptop");

  // the app renews its account token; a website token cannot
  const refreshed = await call("/api/token/refresh", { method: "POST", token: done.json.app_token });
  assert.equal(refreshed.status, 200);
  assert.equal(refreshed.json.user.email, "ada@example.com");
  assert.equal((await call("/api/token/refresh", { method: "POST", token: webToken })).status, 401);
  assert.equal((await call("/api/me", { token: done.json.app_token })).status, 401);

  // signing out ends that session only
  await call("/api/logout", { method: "POST", token: webToken });
  assert.equal((await call("/api/me", { token: webToken })).status, 401);
  assert.equal((await call("/api/token/refresh", { method: "POST", token: done.json.app_token })).status, 200);
});

test("a denied code tells the command line, and codes cannot be approved twice", async () => {
  const web = (await call("/api/dev/session", { method: "POST", body: { email: "bo@example.com" } })).json.token;
  const start = (await call("/api/cli/start", { method: "POST", body: {} })).json;
  await call("/api/cli/approve", { method: "POST", token: web, body: { code: start.code, allow: false } });
  assert.equal((await call("/api/cli/poll", { method: "POST", body: { device_secret: start.device_secret } })).json.status, "denied");
  assert.equal((await call("/api/cli/approve", { method: "POST", token: web, body: { code: start.code } })).status, 404);
  assert.equal((await call("/api/cli/approve", { method: "POST", token: web, body: { code: "BBBB-BBBB" } })).status, 404);
});

test("Google sign-in rejects a token that is not Google's", async () => {
  const fake = ["eyJhbGciOiJSUzI1NiIsImtpZCI6Im5vIn0", "eyJzdWIiOiIxIn0", "c2ln"].join(".");
  const res = await call("/api/session", { method: "POST", body: { credential: fake } });
  assert.ok([401, 502].includes(res.status), `status ${res.status}`); // 502 only when Google cannot be reached
  assert.equal((await call("/api/session", { method: "POST", body: {} })).status, 400);
});

test("CORS answers the website's origins only", async () => {
  const ok = await call("/api/health", { origin: SITE });
  assert.equal(ok.headers.get("access-control-allow-origin"), SITE);
  const other = await call("/api/health", { origin: "https://evil.example" });
  assert.equal(other.headers.get("access-control-allow-origin"), null);
});
