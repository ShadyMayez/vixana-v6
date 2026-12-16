# Releasing Vixana (desktop installers and the website)

How a release reaches people, checked on 2026-12-16 from the repositories themselves.

## How it works today

| Piece | Where | Detail |
|---|---|---|
| Source | `ShadyMayez/vixana-v6` (public) | The `desktop` workflow (`.github/workflows/desktop.yml`) runs on a `v*` tag, builds the installers (AppImage, deb, rpm, msi, setup.exe) and attaches them to a **draft** release of that repository. A draft is not public. |
| Downloads | `ShadyMayez/vixana-website` releases | The site's buttons point to `…/vixana-website/releases/latest/download/Vixana_<version>_…`. The installers are published there by hand (upload the draft's files to a release with the same tag). |
| Website | `ShadyMayez/vixana-website` (GitHub Pages, domain vixana.online) | `sh website/publish-pages.sh` copies `website/` to that repository's `main`; Pages serves it. |
| Version | 18 places | `python3 scripts/release_version.py --check` lists them; `--set X.Y.Z` writes them all (local edits only). |

## State on 2026-12-16

- The site and the download release both say **6.5.0**; the installers there were built on 2026-12-14 at 23:15 UTC.
- Four commits came after (23:30 UTC and later): the Studio neural sphere, the unified AI workspace, single-instance focus and tray quit,
  the live wave monitor. **They are in no published installer.** Re-uploading files to the existing `v6.5.0` release would change
  files people may already have; a new version is the right way.
- The same release tag exists as a draft in `vixana-v6`, so the next tag will produce another draft there.

## Release steps (for version X.Y.Z, after the changes are committed to `main`)

1. **Gate** (all must pass; the backend tests that need the research environment are not part of it):
   ```bash
   python3 scripts/release_version.py --check
   cd vixana && npx tsc --noEmit && npx vitest run && npm run build && cd ..
   python3 -m pytest tests/backend/test_agent_core.py tests/backend/test_agent_projects.py tests/backend/test_studio_overhaul.py \
     tests/backend/test_assistant.py tests/backend/test_vscode.py tests/backend/test_notebooks.py tests/backend/test_automations.py \
     tests/backend/test_release_version.py -q
   ```
2. **Version:** `python3 scripts/release_version.py --set X.Y.Z`, then `--check`. Add the release notes to `docs/release/README.md`
   (a section `## X.Y.Z`, replacing "(not released yet)" on the current one). Commit.
3. **Tag and build:** `git tag vX.Y.Z && git push origin main vX.Y.Z`. The `desktop` workflow builds on Linux and Windows and
   smoke-tests the Windows installer; it attaches the installers to a draft release in `vixana-v6`. Wait for it to finish green.
4. **Publish the downloads:** download the five files from that draft and create the release `vX.Y.Z` in
   `ShadyMayez/vixana-website` with them (title `Vixana X.Y.Z`, mark it **Latest**). Open the three download links of the website
   in a private window and check that each file downloads (the AppImage is about 145 MB).
5. **Publish the site:** `sh website/publish-pages.sh`. Check `https://vixana.online` shows the new version, the buttons download the
   new files, and `curl -fsSL https://vixana.online/install.sh | head` shows the new default version.
6. **Afterwards:** install the AppImage or the deb on a clean user, start it, sign in, open Home, AI and Code.

Steps 3 to 5 are outward-facing (a tag, public release files, the live site) and hard to take back: do them deliberately, one at a time.

## Known gaps

- The installers are not code-signed (Windows SmartScreen asks to confirm; the site says so).
- The skill-pack installer needs `git` on the user's computer; without it the pack shows an error and nothing is installed.
- A macOS desktop build is not produced (the site offers the command line for macOS).
