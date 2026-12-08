#!/bin/sh
# Publishes website/ to the public GitHub Pages repository (only the site's files; the main repository stays
# private).   sh website/publish-pages.sh [owner/repo]   (default ShadyMayez/vixana-website)
# Set CNAME_DOMAIN=vixana.is-a.dev once is-a.dev has granted the domain, so Pages serves it there.
set -eu
REPO="${1:-ShadyMayez/vixana-website}"
HERE="$(cd "$(dirname "$0")" && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT INT TERM
git clone -q "https://github.com/$REPO.git" "$TMP/site" 2>/dev/null || { mkdir -p "$TMP/site"; git -C "$TMP/site" init -q -b main; }
find "$TMP/site" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
cp -R "$HERE/index.html" "$HERE/privacy.html" "$HERE/terms.html" "$HERE/login.html" "$HERE/account.html" "$HERE/styles.css" "$HERE/site.js" "$HERE/hero.js" "$HERE/account.js" "$HERE/install.sh" "$HERE/install.ps1" "$HERE/assets" "$TMP/site/"
cp "$HERE/../LICENSE.md" "$TMP/site/"
touch "$TMP/site/.nojekyll"
[ -n "${CNAME_DOMAIN:-}" ] && printf '%s\n' "$CNAME_DOMAIN" > "$TMP/site/CNAME"
cat > "$TMP/site/README.md" <<'MD'
# Vixana website

The website of [Vixana](https://vixana.is-a.dev), a local-first AutoML tool: desktop app for Linux and Windows,
and a command line for Linux, macOS and Windows.

This repository holds only the published site. It is generated from the `website/` folder of the main Vixana
repository; edit it there. Sculpture images: The Metropolitan Museum of Art and The Art Institute of Chicago, public
domain (CC0), redrawn as engravings. Fonts: SIL Open Font License (see `assets/fonts`). Everything else:
PolyForm Noncommercial 1.0.0 (`LICENSE.md`).
MD
cd "$TMP/site"
git add -A
if git diff --cached --quiet; then echo "nothing to publish"; exit 0; fi
NAME="$(git -C "$HERE" config user.name || echo vixana)"
EMAIL="$(git -C "$HERE" config user.email || echo vixana@users.noreply.github.com)"
git -c user.name="$NAME" -c user.email="$EMAIL" commit -q -m "Publish the website from the main repository's website/ folder"
git push -q "https://github.com/$REPO.git" HEAD:main
echo "published to https://github.com/$REPO"
