# Vixana website

A static site: `index.html`, `styles.css`, `site.js`, the two install scripts and `assets/`. No build step.

```bash
python3 -m http.server 4321 --directory website     # http://localhost:4321
```

## What is on it

- The hero: a carved Roman arch with the Vixana mark, and the wordmark on its threshold.
- **Download:** an arcade of three arches.
  - Linux and Windows link to the latest GitHub release.
  - Terminal shows the install command for Linux and macOS (`install.sh`) and for Windows (`install.ps1`).
- **How a run works:** five frieze panels (screen, validate, stack, select, calibrate).
- The two engines, the registered result vs AutoGluon (worded as in the paper), and questions.

## Install commands

`site.js` builds the commands from the address the site is served from, so they work locally
(`curl -fsSL http://localhost:4321/install.sh | sh`) and on the real domain without edits.

Opened as a file instead of served, the commands show `PUBLIC_SITE` in `site.js`. That is a placeholder:
`https://vixana.example`. Set it to the real domain when there is one.

The scripts download the source from GitHub (branch `main`, or `VIXANA_REF`). That works once the repository is
public. Until then, run them with `VIXANA_SOURCE=/path/to/checkout`. Each script lists its settings at the top.

The desktop workflow tests the scripts:

- `install.sh` on Ubuntu and macOS;
- `install.ps1` on Windows.

## Artwork

Two scripts draw every picture as a white line engraving on black.

- `art/make_art.py` draws the arch with the mark and the five step panels from geometry.
- `art/engrave_photos.py` redraws public-domain museum photographs of Roman sculpture:
  - The Art Institute of Chicago: Hadrian, Antinous, the falling-warrior relief;
  - The Metropolitan Museum of Art: two portrait busts, a column, a sarcophagus relief.

  Both collections are CC0. The script downloads each photo once into `art/.sources/` (not in Git), cuts the
  sculpture out of its studio backdrop, and engraves it. The footer credits the museums.

```bash
python3 website/art/make_art.py && python3 website/art/engrave_photos.py
```

The product shot (`assets/img/studio.webp`) is a screenshot of the Studio.

## Design

The look takes its mood from classical engraving: pure black and white, with no accent colour.

| Face | Use |
|---|---|
| Cormorant Garamond | Carved headings (the wordmark's face) |
| Instrument Sans | Reading text |
| Geist Mono | Commands only |

All fonts are self-hosted under the SIL OFL.

The direction was studied from hermes-ai.net/desktop with REA (`rea inspect-web-page`). No code, image or text
was taken from it.

## Deploy

Any static host works: GitHub Pages, Cloudflare Pages, Netlify, or the Caddy in `deploy/server`. Serve
`install.sh` as `text/plain`.
