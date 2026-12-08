# Vixana identity

## The mark

A white V on black. Each arm splits into three tines that merge before the vertex, so many lines become one
point. That is what Vixana does: many models trained, checked against each other, and joined into one answer.
At small sizes the tines close up and the mark reads as a plain, solid V.

- Geometry lives in `build_brand.py`, which also writes the Studio's `Brand.tsx` and the desktop splash's
  wordmark (1024 grid; arms 130 wide; cuts start 58% of the way down each arm).
  Change the script, never the SVGs.
- Clear space: half the mark's width on every side.
- Minimum size: 16 px for the mark, 80 px wide for the wordmark.
- The app icon is the mark at 62% of a full-bleed black square. Platforms add their own corner rounding.

## Wordmark

`VIXANA` in capitals, set in Cormorant Garamond SemiBold (SIL OFL) with +6% tracking. One change makes it
ours: the V is the mark's tine V, as wide as the typeface's V and with arms 1.5 × its stem, so it carries the
same weight as the letters.

It is outlined in the SVGs, so the logo files need no font. The wordmark stands alone: never set the mark next
to it (that reads "V VIXANA"). Use the mark by itself where there is no room for the name (app icon, favicon).
Clear space: half the cap height on every side.

## Files (`logo/`)

| File | Use |
|---|---|
| `mark-white.svg` / `mark-black.svg` | Mark on transparent, for dark or light backgrounds |
| `mark-on-black.svg` | Mark on its black field |
| `app-icon.svg` (+ PNG 32–1024) | Desktop app, favicon, store icons |
| `wordmark-*.svg` (+ PNG 1200) | The name: headers, documents, the README, the desktop splash |

## Colour

Black and white carry the brand. Greys are for interface structure only, never decoration.

| Token | Hex | Role |
|---|---|---|
| ink | `#000000` | brand black, dark-theme canvas |
| paper | `#FFFFFF` | brand white, light-theme canvas, the mark |
| grey 900 | `#141414` | raised surfaces on black |
| grey 700 | `#2A2A2A` | hairlines on black |
| grey 500 | `#6B6B6B` | secondary text |
| grey 300 | `#B4B4B4` | tertiary text on black |

There is no accent colour: emphasis comes from weight, size and inversion (white on black ↔ black on white).
Status colours appear only where they carry meaning (failed run, finished run), muted, never as decoration.

## Type

| Face | Role | Licence |
|---|---|---|
| Cormorant Garamond | The wordmark only (outlined; not loaded by the app) | SIL OFL 1.1 |
| Outfit | Page titles, large figures | SIL OFL 1.1 |
| Instrument Sans | Interface text, tables, forms | SIL OFL 1.1 |
| Geist Mono | Code, notebook cells, file names | SIL OFL 1.1 |

Sentence case everywhere. No all-caps labels, no tracking tricks.

## Voice

Plain and exact. Name things the way the user would ("Train a model", "Your data stays on this computer"),
say what a button does, and when something fails, say what happened and what to do next.
