# Hosting Vixana for free

What runs today, with no server and no card:

| What | Where | How |
|---|---|---|
| Website | <https://shadymayez.github.io/vixana-website/>, later `https://vixana.is-a.dev` | GitHub Pages from the public repository `ShadyMayez/vixana-website` |
| Desktop installers (Windows, Linux) | Releases of `ShadyMayez/vixana-website` | Copied from the desktop workflow's draft release |
| Command-line install | `install.sh` / `install.ps1` on the website | Download `vixana-cli-<version>.tar.gz` / `.zip` from the same release |

The main repository stays private. The public repository holds only:

- the site, which `website/publish-pages.sh` copies from `website/`;
- the release files.

The desktop app and the command line train on the user's own computer, so the product needs no server.

## Publish the website

```bash
sh website/publish-pages.sh                                    # copies website/ to ShadyMayez/vixana-website
CNAME_DOMAIN=vixana.is-a.dev sh website/publish-pages.sh       # once is-a.dev has granted the domain
```

## Publish a release

1. Tag the main repository (`v6.0.1`, for example). The `desktop` workflow then:
   - builds the installers;
   - checks them on Windows;
   - attaches them to a draft release in the main repository.
2. Build the command-line bundle from the same commit:

   ```bash
   FILES="backend vixana_cli bin LICENSE.md deploy/server/requirements-server.txt docs/release/v6.0.0_freeze.json \
     docs/research/{amlb_unseen_options,core_v5_7_freeze,core_v5_7_1_freeze,core_v5_7_1_final_freeze,v5_2_portfolio,vs_autogluon_v2_options,core_g1_final_freeze}.json"
   git archive --format=tar.gz --prefix=vixana-X.Y.Z/ -o vixana-cli-X.Y.Z.tar.gz HEAD $FILES
   git archive --format=zip    --prefix=vixana-X.Y.Z/ -o vixana-cli-X.Y.Z.zip    HEAD $FILES
   ```

3. Download the draft's installers, write `SHA256SUMS.txt`, and create the release on `ShadyMayez/vixana-website`
   with all of them (`gh release create vX.Y.Z -R ShadyMayez/vixana-website …`).
4. Update the version in three places:
   - `website/site.js`: `DOWNLOADS`, the direct Windows link;
   - `install.sh`: `VERSION`;
   - `install.ps1`: `$version`.

   Then republish the site.

A command-line-only release (6.0.1, 2026-11-15) skips step 1:
- it carries the previous installers again, checked against their old checksums;
- the "latest" release keeps the website's download links working;
- only `install.sh` and `install.ps1` change version.

## The domain: vixana.is-a.dev (owner)

is-a.dev takes requests only by pull request from your own GitHub account. Its rules reject requests written by AI.

1. Fork <https://github.com/is-a-dev/register>.
2. Add `domains/vixana.json`:

   ```json
   {
     "owner": { "username": "ShadyMayez", "email": "YOUR-EMAIL" },
     "records": { "CNAME": "shadymayez.github.io" }
   }
   ```

3. Open the pull request. Fill in their whole template:
   - give `https://shadymayez.github.io/vixana-website/` as the website link;
   - describe the purpose in your own words.
4. After the merge, run `CNAME_DOMAIN=vixana.is-a.dev sh website/publish-pages.sh`.
5. In the repository's Pages settings, tick **Enforce HTTPS** once GitHub has issued the certificate.

## Google sign-in for everyone

Done on 2026-11-15: in project `vixana-514808`, the sign-in app is **In production**. Branding lists:

- home page `https://shadymayez.github.io/vixana-website/`;
- `privacy.html` and `terms.html`;
- the authorised domain `shadymayez.github.io`.

Any Google account can sign in. The app asks only for `openid`, `email` and `profile`, which are not sensitive, so it
needs no Google review and has no user cap. Uploading a logo would require brand verification, so there is none.
When the site moves to `vixana.is-a.dev`, add that domain and update the three links.

## A server later (optional)

The Studio as a shared server (`deploy/server`, `docker compose up`) needs a machine. We tried two free options:

- Oracle Always Free: the card check failed.
- Azure for Students: did not work out.

When a machine is available:

1. Install [Coolify](https://coolify.io) or plain Docker and Caddy.
2. Point `app.vixana.is-a.dev` at the machine with a second is-a.dev pull request.
3. In the Google client "Vixana server", add the redirect `https://app.vixana.is-a.dev/api/auth/google/callback`.

`website/Dockerfile` serves the website from such a machine too.
