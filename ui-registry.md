# Vixana UI Registry

This registry tracks the visual patterns, tokens and layout rules of Vixana Studio (`vixana/`). The previous
workspace UI, the `frontend/` scaffold and the Electron shell were removed on 2026-11-03; their entries are in Git
history.

## Baseline — Vixana Studio, established 2026-11-03

All tokens live on `:root` in `vixana/src/styles.css`. The Studio is dark only (`color-scheme: dark`); the
embedded JupyterLab uses its own "JupyterLab Dark" theme (set by `backend/studio_api.py`).

### Tokens

| Token | Value | Use |
|---|---|---|
| `--bg` | `#0e1520` | page background, inputs |
| `--bar` | `#0a1018` | top bar, logs |
| `--pane` | `#121b28` | navigation pane |
| `--surface` / `--surface-2` | `#182334` / `#1f2c40` | panels / table headers, active nav |
| `--border` | `#2a3a52` | every 1px border |
| `--text` / `--muted` / `--faint` | `#e6edf6` / `#93a3b8` / `#66768c` | text levels |
| `--accent` | `#4aa8ff` | links, primary buttons, focus, active tab |
| `--jupyter` / `--automl` | `#e8742a` / `#8b5cf6` | application identity colours |
| `--ok` / `--warn` / `--bad` | `#3fb97a` / `#e8b13a` / `#ef5d5d` | status |
| `--radius` | `6px` | panels, inputs (buttons are pills) |

### Shell
File: `vixana/src/components/Shell.tsx`

| Part | Rule |
|---|---|
| Top bar | 44px, `--bar`, brand mark + "Vixana Studio", breadcrumbs, `Research` warn badge, bell, user menu |
| Navigation pane | 232px (60px collapsed), Applications card (3-column tile grid) then workflow links with 17px icons |
| Active nav link | `--surface-2` background plus a 3px inset `--accent` bar on the left |
| Content | `.page`: 22px 26px padding, max 1280px; `.page.full` for JupyterLab (no padding) |
| Phone (≤720px) | nav hidden behind the menu button (fixed 240px drawer), page padding 16px, page head wraps |

### Building blocks
File: `vixana/src/styles.css`

| Pattern | Class | Rule |
|---|---|---|
| Page title | `.page-head` | h1 24px/600 + muted subtitle; actions right-aligned |
| Panel | `.panel` | `--surface`, 1px border, 16px padding; `.flush` for tables |
| Tabs | `.tabs` / `.tab.active` | underline tabs, 2px accent bottom border |
| Buttons | `.btn`, `.btn.primary`, `.btn.danger` | pill, 7px 14px; primary is accent fill with dark ink |
| Status | `.badge.ok/.run/.bad/.warn` + `.dot` | tinted pill with a dot; labels from `statusLabel()` |
| Tables | `.table` | 13px, header on `--surface-2`, numbers right-aligned and tabular |
| Stat tile | `.stat` | uppercase 12px label, 22px value |
| Choice card | `.choice.selected` | radio option card with accent border when selected |
| Wizard | `.wizard` + `.steps` | 230px step list, numbered circles turn `--ok` when done |
| Home app cards | `.app-card .art.jupyter/.automl` | 128px gradient art with a 54px line icon |

### Pages
Files: `vixana/src/pages/*`

- Home: Overview / Getting started tabs; two app cards; "Prebuilt and automated solutions"; "Workflows and tasks" in three columns.
- AutoML job: Overview, Model leaderboard (weight bars, top-weight badge, skipped list), Metrics, Outputs (key file cards + all files), Predict, Job profile (Gate 5 admission).
- JupyterLab: space table (Run space) when stopped; full-bleed iframe with a slim status bar when running.
