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

Every picture is drawn from code as white lines on black. Nothing is traced or downloaded.

- `hero.js`: the hero, live on a canvas. Lines flow in from every side and gather into the V; then the name
  completes. Visitors who ask for less motion see the finished picture, still.
- `art/make_statement.py`: VIXANA in Archivo Expanded with the logo's tines cut into every letter. It writes
  `assets/img/statement.svg` and the inline copy in `index.html`.
- `art/make_backgrounds.py`: the section backgrounds, each a field drawn as its level lines:
  - lines gathering into one beam (how a run works);
  - field lines between two poles (the engines);
  - contour lines of a landscape (the results);
  - rings rising from below (install);
  - flowing silk (the footer).
- `art/make_art.py`: the engraving routine those backgrounds use.

```bash
python3 website/art/make_statement.py && python3 website/art/make_backgrounds.py
```

The product shot (`assets/img/studio.webp`) is a screenshot of the Studio.

## Design

Pure black and white, with no accent colour.

| Face | Use |
|---|---|
| Archivo Expanded | The name and section titles |
| Courier Prime | Labels, buttons and commands |
| Cormorant Garamond | The softer lines: tagline, subtitles, questions |
| Instrument Sans | Reading text |

All fonts are self-hosted under the SIL OFL.

The first layout was studied from hermes-ai.net/desktop with REA (`rea inspect-web-page`). No code, image or text
was taken from it.

## Deploy

Any static host works: GitHub Pages, Cloudflare Pages, Netlify, or the Caddy in `deploy/server`. Serve
`install.sh` as `text/plain`.
