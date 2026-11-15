// Checks the deployed accounts function from the outside: what anyone can do (start a code, poll it), what needs a
// signed-in person (everything else), and CORS. Allowing a code needs a real Google sign-in, so that part is checked
// by hand (docs/release/ACCOUNTS.md, "Checked").
//   ACCOUNTS_API=https://<project>.supabase.co/functions/v1/accounts npm test
import { test } from "node:test";
import assert from "node:assert/strict";

const API = (process.env.ACCOUNTS_API ?? "https://atwozbhkjbuvqzdbpgam.supabase.co/functions/v1/accounts").replace(/\/$/, "");
const SITE = "https://shadymayez.github.io";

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

test("the function is up", async () => {
  assert.deepEqual((await call("/api/health")).json, { ok: true });
});

test("a command line gets a code and waits for it", async () => {
  const start = await call("/api/cli/start", { method: "POST", body: { label: "flow test" } });
  assert.equal(start.status, 200);
  assert.match(start.json.code, /^[B-Z]{4}-[B-Z]{4}$/);
  assert.match(start.json.verification_url, new RegExp(`/login\\.html\\?cli=${start.json.code}$`));
  assert.equal(start.json.expires_in, 600);
  const poll = await call("/api/cli/poll", { method: "POST", body: { device_secret: start.json.device_secret } });
  assert.equal(poll.json.status, "pending");
  assert.equal((await call("/api/cli/poll", { method: "POST", body: { device_secret: "nope" } })).status, 404);
});

test("only a signed-in person can see or allow a code, or read an account", async () => {
  const { code } = (await call("/api/cli/start", { method: "POST", body: {} })).json;
  assert.equal((await call(`/api/cli/code?code=${code}`)).status, 401);
  assert.equal((await call("/api/cli/approve", { method: "POST", body: { code } })).status, 401);
  assert.equal((await call("/api/cli/approve", { method: "POST", token: "forged", body: { code } })).status, 401);
  assert.equal((await call("/api/me", { token: "forged" })).status, 401);
  assert.equal((await call("/api/token/refresh", { method: "POST", token: "forged" })).status, 401);
});

test("CORS answers the website's origins only", async () => {
  const ok = await call("/api/health", { origin: SITE });
  assert.equal(ok.headers.get("access-control-allow-origin"), SITE);
  const other = await call("/api/health", { origin: "https://evil.example" });
  assert.equal(other.headers.get("access-control-allow-origin"), null);
});
