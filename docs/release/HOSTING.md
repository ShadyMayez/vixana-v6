# Hosting Vixana for free: Oracle Always Free, Coolify, vixana.is-a.dev

The plan costs nothing:

- **Server:** Oracle Cloud's Always Free tier gives one ARM machine (Ampere A1). In 2026 the free allowance is reported
  as 2 OCPU and 12 GB RAM; it was 4 OCPU and 24 GB before August 2026. It also gives up to 200 GB of disk.
  Oracle asks for a card at sign-up to check identity and does not charge it while you stay on Always Free.
- **Deploys and HTTPS:** [Coolify](https://coolify.io), a self-hosted platform like Heroku, runs on the server. It
  needs 2 CPUs, 2 GB RAM and 30 GB of disk, and works on arm64.
- **Domain:** `vixana.is-a.dev`, free and reviewed by the is-a.dev volunteers. is-a.dev is on the Public Suffix List,
  so Google sign-in accepts it as an authorised domain.

| Address | What |
|---|---|
| `https://vixana.is-a.dev` | The website (`website/`, container from `website/Dockerfile`) |
| `https://app.vixana.is-a.dev` | The Vixana server: Studio and API with Google sign-in (`deploy/server/Dockerfile`) |

Until the domain is granted, Coolify serves both on free `sslip.io` names built from the server's IP address, for
example `http://vixana.203.0.113.7.sslip.io`.

## 1. Oracle account (owner)

1. Sign up at <https://signup.cloud.oracle.com>:
   - choose a home region close to you (it cannot be changed later);
   - give the card for the identity check.
2. Stay on the Always Free tier. Do not upgrade to Pay As You Go.

## 2. The machine

**Compute → Instances → Create instance:**

- **Image:** Canonical Ubuntu 24.04 (aarch64).
- **Shape:** Ampere `VM.Standard.A1.Flex`, 2 OCPU and 12 GB (or whatever the account's Always Free limit shows).
- **Boot volume:** 100 GB.
- **SSH key:** paste the public key `~/.ssh/vixana_oracle.pub`.

The region may report "Out of capacity". Retry later, or try another availability domain.

**Networking → the instance's subnet → Security list → Add ingress rules.** Allow TCP 22, 80 and 443 from
`0.0.0.0/0`. During setup only, also allow TCP 8000 for the Coolify dashboard.

**On the machine:** Oracle's Ubuntu image also blocks ports in iptables. Coolify's installer handles Docker. Open
80 and 443 yourself:

```bash
sudo iptables -I INPUT 6 -p tcp -m multiport --dports 80,443,8000 -j ACCEPT && sudo netfilter-persistent save
```

## 3. Coolify

```bash
curl -fsSL https://cdn.coollabs.io/coolify/install.sh | sudo bash
```

1. Open `http://SERVER-IP:8000` and create the admin account.
2. Add the GitHub repository through Coolify's GitHub App. The repository can stay private.
3. Create two resources from the repository:
   - **Website:** build pack Dockerfile, base directory `/website`, port 80, domain `https://vixana.is-a.dev`.
   - **Server:** build pack Dockerfile, Dockerfile `deploy/server/Dockerfile`, port 8765,
     domain `https://app.vixana.is-a.dev`. Add a persistent volume at `/data`, and add the variables from
     `~/.config/vixana/server.env` with `VIXANA_PUBLIC_URL=https://app.vixana.is-a.dev`.
4. Coolify's proxy (Traefik) gets Let's Encrypt certificates once the domains point at the server.
5. When everything works, close port 8000 again. Coolify can serve its own dashboard on a domain instead.

## 4. The domain (owner)

is-a.dev takes requests only by pull request, from your GitHub account, written by you: their rules reject
generated requests.

1. Fork <https://github.com/is-a-dev/register>.
2. Add `domains/vixana.json`:

   ```json
   {
     "owner": { "username": "ShadyMayez", "email": "YOUR-EMAIL" },
     "records": { "A": ["SERVER-IP"] }
   }
   ```

3. Open the pull request. Fill in the whole template:
   - the website link: the `sslip.io` address from Coolify;
   - the purpose: Vixana is a noncommercial, open AutoML tool for developers.
4. After it is merged, add `domains/app.vixana.json` with the same A record in a second pull request.

## 5. After the domain works

- In Google Cloud (project `vixana-514808`), open **Auth Platform → Clients → Vixana server** and add the redirect URI
  `https://app.vixana.is-a.dev/api/auth/google/callback`.
- On the **Branding** page, add `is-a.dev` as an authorised domain if Google asks for it.
- In `website/site.js`, set `PUBLIC_SITE = "https://vixana.is-a.dev"`. The install commands then show the real
  address even when the page is opened as a file.

## Keep it free

- Oracle may reclaim an Always Free machine that stays idle for 7 days, under about 20% CPU, network and memory.
  A running Vixana server with Coolify is usually above that.
- Snapshots of the boot volume count against the 200 GB of free block storage.
- Outbound mail (port 25) is blocked on the free tier. Vixana sends no mail.
