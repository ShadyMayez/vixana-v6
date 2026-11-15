# Vixana identity

## The mark

A white V on black. Each arm splits into three tines that merge before the vertex, so many lines become one
point. That is what Vixana does: many models trained, checked against each other, and joined into one answer.
At small sizes the tines close up and the mark reads as a plain, solid V.

- Geometry lives in `build_brand.py` (1024 grid; arms 130 wide; cuts start 58% of the way down each arm).
  Change the script, never the SVGs.
- Clear space: half the mark's width on every side.
- Minimum size: 16 px for the mark, 96 px wide for the lockup.
- The app icon is the mark at 62% of a full-bleed black square. Platforms add their own corner rounding.

## Wordmark

`vixana`, lowercase, set in Outfit Regular (SIL OFL) with +1% tracking. It is outlined in the SVGs, so the logo
files need no font. In the lockup:

- The mark is 1.95 × the x-height, so its top meets the ascenders.
- The gap between mark and wordmark is 0.55 × the x-height.

## Files (`logo/`)

| File | Use |
|---|---|
| `mark-white.svg` / `mark-black.svg` | Mark on transparent, for dark or light backgrounds |
| `mark-on-black.svg` | Mark on its black field |
| `app-icon.svg` (+ PNG 32–1024) | Desktop app, favicon, store icons |
| `wordmark-*.svg` | Name only |
| `lockup-*.svg` | Mark and name, horizontal |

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
| Outfit | Wordmark, page titles, large figures | SIL OFL 1.1 |
| Instrument Sans | Interface text, tables, forms | SIL OFL 1.1 |
| Geist Mono | Code, notebook cells, file names | SIL OFL 1.1 |

Sentence case everywhere. No all-caps labels, no tracking tricks.

## Voice

Plain and exact. Name things the way the user would ("Train a model", "Your data stays on this computer"),
say what a button does, and when something fails, say what happened and what to do next.
