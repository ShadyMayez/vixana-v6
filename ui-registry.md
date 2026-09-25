# Vixana UI Registry

This registry tracks the visual pattern design systems, classes, colors, and layout tokens used across Vixana UI.

## Baseline — Established 2026-06-27

### Execution Pipeline Architecture switcher
File: `vixana/src/app/pages/WorkspacePage.tsx`

| Property         | Class |
| ---------------- | ----- |
| Container Background | `bg-black/28` |
| Container Border | `border border-white/10` |
| Border radius    | `rounded-2xl` |
| Option Wrapper   | `flex bg-black/35 rounded-2xl border border-white/10 overflow-hidden p-1` |
| Button Base      | `flex-1 py-2 text-xs font-semibold rounded-xl transition-all` |
| Button Active    | `bg-white/10 text-white shadow-sm` |
| Button Inactive  | `text-white/50 hover:text-white/80 hover:bg-white/5` |
| Text secondary   | `text-white/58` |
| Spacing          | `p-4 space-y-3` |

### V4 Process Timeline Phase Cards
File: `vixana/src/app/components/workspace/ReasoningTimeline.tsx`

| Property         | Class |
| ---------------- | ----- |
| Phase Card Bg    | `bg-white/[0.02]` |
| Phase Card Border| `border-white/5` |
| Card Radius      | `rounded-xl` |
| Text primary     | `text-white` |
| Text secondary   | `text-white/70` |
| Text muted       | `text-white/40` |
| Spacing          | `p-4` |
| Phase 1 Badge    | `bg-purple-500/10 text-purple-300 border-purple-500/20` |
| Phase 2 Badge    | `bg-blue-500/10 text-blue-300 border-blue-500/20` |
| Phase 3 Badge    | `bg-amber-500/10 text-amber-300 border-amber-500/20` |
| Phase 4 Badge    | `bg-emerald-500/10 text-emerald-300 border-emerald-500/20` |

**Pattern notes:**
- Dark modes use high-opacity/blur backing transparent fills (e.g. `bg-black/28`) with soft border accents (`border-white/10`).
- Interactive elements default to micro-transitions with hover states (`transition-all`, `hover:bg-white/5`).
- Historical note: this segmented switcher belonged to the older mixed V3/V4 workspace. Gate 5 uses a server-described native select instead; the UI may display capability state but never decides admission.

## Workspace Rebuild — 2026-07-05

### Vixana Monochrome Desktop Shell

File: `vixana/src/app/layouts/WorkspaceShell.tsx`
Last updated: 2026-07-30

| Property         | Class |
| ---------------- | ----- |
| Background       | `bg-[#0b0b0c]`, `bg-[#101011]`, `bg-white/[0.035]` |
| Border           | `border-white/[0.09]`, `border-white/[0.1]` |
| Border radius    | `rounded-lg`, `rounded-xl` |
| Text — primary   | `text-white`, `text-white/78` |
| Text — secondary | `text-white/68`, `text-white/55`, `text-white/42` |
| Spacing          | `p-3`, `px-4`, `gap-2`, `space-y-1` |
| Hover state      | `hover:bg-white/[0.06]`, `hover:bg-white/[0.16]` |
| Shadow           | none |
| Accent usage     | none — `grayscale` is applied at the shell boundary |

**Pattern notes:**
- Vixana desktop uses a grayscale-only hierarchy: near-black application canvas, charcoal panels, white type, and low-contrast white dividers.
- The persistent left dashboard owns current accuracy, queued work, active work, hypothesis, and sessions. It should remain dense, readable, and no more decorative than the command surface.
- Status needs text and an icon or position cue; color alone is never used. Keep all interactive targets at least 36px tall and preserve the white `focus-visible` outline.
- The single `vixana-titlebar` is Electron's draggable window chrome. Every link, menu, and control inside it must use `vixana-no-drag`; window controls are 40px targets connected through the context-isolated preload bridge.

### Workspace Cockpit

File: `vixana/src/app/pages/WorkspacePage.tsx`
Last updated: 2026-09-17

| Property         | Class |
| ---------------- | ----- |
| Background       | `bg-white/[0.04]`, `bg-black/24`, `bg-black/25`, `bg-black/22` |
| Border           | `border-white/10`, `border-dashed border-white/12` |
| Border radius    | `rounded-[2rem]`, `rounded-[1.8rem]`, `rounded-[1.4rem]`, `rounded-[1.2rem]` |
| Text — primary   | `text-white`, `text-white/84`, `text-white/78` |
| Text — secondary | `text-white/60`, `text-white/52`, `text-white/44`, `text-white/34` |
| Spacing          | `p-5`, `p-6`, `px-6 py-6`, `gap-6`, `space-y-4` |
| Hover state      | `hover:bg-white/[0.1]`, `hover:border-white/24`, `hover:brightness-105` |
| Shadow           | `shadow-[0_30px_80px_rgba(0,0,0,0.28)]`, `shadow-[0_24px_60px_rgba(0,0,0,0.18)]` |
| Accent usage     | `bg-[linear-gradient(135deg,rgba(242,188,119,0.12),rgba(97,193,255,0.08)_42%,rgba(255,255,255,0.03))]` and `bg-[linear-gradient(135deg,#f2bc77,#61c1ff)]` |

**Pattern notes:**
- Primary workflow cards should feel editorial and deliberate: big heading, short guidance copy, then one decisive action.
- Warm amber plus cool cyan is now the main accent language for Vixana’s command surfaces.
- Advanced evidence belongs in secondary cards, not in the primary launch path.
- Runtime mode uses the existing compact card and native dark select. Options come from the descriptive capabilities endpoint, unavailable modes remain visible but disabled, and server admission remains authoritative.
- Architecture identity is preserved literally in stored sessions. Unknown future identities may be displayed but must not be coerced to V4/V5 for visual compatibility.
- V6 refusal copy explicitly promises no fallback. A refusal returns the workspace to idle and must not be rendered as a failed admitted run.
- Run Pulse score cards name metric identity and provenance explicitly: `Development winner accuracy` is the selected primary winner's secondary raw accuracy, while the supporting line names the manifest-locked primary OOF metric (for example, `balanced accuracy`). Never present an unlabeled percentage or alias the primary score to accuracy.

### V4 Summary Panel

File: `vixana/src/app/components/workspace/RunSummaryPanel.tsx`
Last updated: 2026-07-09

| Property         | Class |
| ---------------- | ----- |
| Background       | `bg-black/28`, `bg-white/[0.04]`, `bg-black/22` |
| Border           | `border-white/10`, contextual tone borders from `toneClasses(...)` |
| Border radius    | `rounded-[1.35rem]`, `rounded-[1.6rem]`, `rounded-[1.2rem]`, `rounded-[1.1rem]` |
| Text — primary   | `text-white`, `text-2xl font-semibold`, `text-lg font-semibold` |
| Text — secondary | `text-white/56`, `text-white/46`, `text-white/35` |
| Spacing          | `p-4`, `p-5`, `gap-4`, `space-y-4` |
| Hover state      | `hover:bg-white/[0.1]` on export action |
| Shadow           | none |
| Accent usage     | amber warning callouts and state-tone pills for run status |

**Pattern notes:**
- V4 result surfaces should prioritize intake, queue, verdict, and export instead of inheriting the older Brain V2 proof-wall layout.
- Keep the summary dense but scannable: three top metrics, then two concise evidence blocks.
- Recovery evidence should use compact bordered trays (`rounded-[1.2rem] border border-white/10 bg-black/22`) with status chips for promising vs weak branches instead of raw JSON walls.
- Positive branch signals use emerald pills, weak branch signals use amber pills, and per-branch proof stays in low-contrast nested cards (`bg-white/[0.03]`).
- V4 score evidence uses two labels: `Trusted Keeper` for the promoted conservative model and `Best Seen` for the highest validation score observed.

### V6 Migration Evidence Panel

File: `vixana/src/app/components/workspace/RunSummaryPanel.tsx`
Last updated: 2026-09-17

| Property         | Class |
| ---------------- | ----- |
| Background       | `bg-black/28`, `bg-white/[0.04]`, `bg-black/22` |
| Border           | `border-white/10`, contextual tone borders from `toneClasses(...)` |
| Border radius    | `rounded-[1.35rem]`, `rounded-[1.6rem]`, `rounded-[1.2rem]` |
| Text — primary   | `text-white`, `text-2xl font-semibold`, `text-lg font-semibold` |
| Text — secondary | `text-white/56`, `text-white/45`, `text-white/35` |
| Spacing          | `p-4`, `p-5`, `gap-3`, `space-y-4` |
| Accent usage     | state-tone card only; migration evidence stays monochrome |

**Pattern notes:**
- V6 production-route evidence is a separate view, never a reskinned V5 model summary.
- The top row exposes architecture agreement, evidence scope, and lifecycle state. The second card identifies admission, adapter, evaluation scope, and agent path.
- Scripted V6 results must visibly say that they are engineering evidence only and not deployable. Do not add model scores or quality claims until real fitting and scientific evaluation are separately authorized.

### DataDrop Intake Panel

File: `frontend/src/components/DataDrop.jsx`
Last updated: 2026-07-26

| Property         | Class / Style |
| ---------------- | ------------- |
| Container Background | `drop-panel` (dark glass pane) |
| Optional Dropzone Border | `border: 1px dashed var(--border-color, #333)` |
| Border radius    | `borderRadius: 6px` |
| Text — primary   | `drop-title`, `font-size: 0.85rem` |
| Text — secondary | `drop-subtitle`, `color: var(--accent-color, #4ea8de)` |
| Spacing          | `display: grid`, `gridTemplateColumns: 1fr 1fr`, `gap: 1rem` |
| Primary Button   | `primary-button` |

**Pattern notes:**
- Optional upload slots for dataset descriptions (.docx/.pdf) and prior notebooks (.ipynb) use a side-by-side 2-column grid layout with dashed borders.
- Active attached state surfaces filename text in theme accent color (`#4ea8de`).
