"""Builds the Vixana logo files from geometry (no drawing software): the mark, the wordmark, the app icon, PNG
exports, and the inline SVG the Studio and the desktop splash use (vixana/src/components/Brand.tsx,
desktop/splash/index.html).

    python3 brand/build_brand.py        # needs fonttools, skia-pathops, cairosvg

The mark: a V whose arms each split into three tines that merge before the vertex. Many models, one answer.
The wordmark: VIXANA in Cormorant Garamond SemiBold (SIL OFL) capitals, with the V replaced by the mark's tine V.
"""

from __future__ import annotations

from pathlib import Path

import cairosvg
import pathops
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
OUT = HERE / "logo"
# static wght=600 instance of CormorantGaramond[wght].ttf (google/fonts, ofl/cormorantgaramond)
FONT = HERE / "fonts" / "CormorantGaramond-600.ttf"

# The mark on a 1024 grid; the V spans x 232..792, y 224..800 (560 x 576).
MARK_W, MARK_H, MARK_ARM, MARK_GAP = 560.0, 576.0, 130.0, 22.0
TINES, SPLIT = 3, 0.58
# The wordmark's V, in font units (1000 per em, cap height 625): as wide as the font's V, arms 1.5 x its stem
# (96), so it carries the same weight as the letters; its point dips below the baseline like the font's N.
WM_V_W, WM_V_ARM, WM_V_GAP, WM_V_DIP, WM_V_SPACE = 670.0, 144.0, 28.0, 10.0, -8.0
WM_TRACKING = 0.06  # em


def _lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _poly(pen, pts) -> None:
    pen.moveTo(pts[0])
    for p in pts[1:]:
        pen.lineTo(p)
    pen.closePath()


def tine_v(width: float, height: float, arm: float, gap: float) -> pathops.Path:
    """The tine V with y pointing up: top edge at y=height, point at y=0, x from 0 to width."""
    tlo, tli, tro, tri, v = (0.0, height), (arm, height), (width, height), (width - arm, height), (width / 2, 0.0)
    dl, dr = (v[0] - tlo[0], v[1] - tlo[1]), (v[0] - tro[0], v[1] - tro[1])
    det = dl[0] * (-dr[1]) - dl[1] * (-dr[0])
    s = ((tri[0] - tli[0]) * (-dr[1]) - (tri[1] - tli[1]) * (-dr[0])) / det
    inner = (tli[0] + s * dl[0], tli[1] + s * dl[1])
    solid, cuts = pathops.Path(), pathops.Path()
    _poly(solid.getPen(), [tlo, tli, inner, tri, tro, v])
    for o, i in ((tlo, tli), (tro, tri)):
        for k in range(1, TINES):
            f = k / TINES
            top = _lerp(o, i, f)
            apex = _lerp(_lerp(o, v, SPLIT), _lerp(i, inner, SPLIT), f)
            _poly(cuts.getPen(), [apex, (top[0] + gap / 2, height + 10), (top[0] - gap / 2, height + 10)])
    return pathops.op(solid, cuts, pathops.PathOp.DIFFERENCE)


def _d(path: pathops.Path, k: float, dx: float, dy: float) -> str:
    """SVG path data, flipping y (font/geometry y-up -> SVG y-down) and scaling by k."""
    pen = SVGPathPen(None, ntos=lambda v: f"{v:.2f}".rstrip("0").rstrip("."))
    path.draw(TransformPen(pen, (k, 0, 0, -k, dx, dy)))
    return pen.getCommands()


def mark_path(scale=1.0, dx=0.0, dy=0.0) -> str:
    """The mark with its top-left at (dx, dy), MARK_W x MARK_H times ``scale``."""
    return _d(tine_v(MARK_W, MARK_H, MARK_ARM, MARK_GAP), scale, dx, dy + MARK_H * scale)


def _letter(font: TTFont, ch: str) -> tuple[pathops.Path, float]:
    """A glyph as one clean outline (overlapping contours merged)."""
    gs = font.getGlyphSet()
    name = font.getBestCmap()[ord(ch)]
    rec = DecomposingRecordingPen(gs)
    gs[name].draw(rec)
    out = pathops.Path()
    rec.replay(out.getPen())
    return pathops.simplify(out), font["hmtx"][name][0]


def wordmark(cap_px: float, dx: float = 0.0, baseline: float = 0.0) -> tuple[str, float]:
    """VIXANA with the tine V, cap height ``cap_px``. Returns (path data, width in px)."""
    font = TTFont(FONT)
    upm, cap = font["head"].unitsPerEm, font["OS/2"].sCapHeight
    k = cap_px / cap
    track = WM_TRACKING * upm
    v = tine_v(WM_V_W, cap + WM_V_DIP, WM_V_ARM, WM_V_GAP)
    parts = [_d(v, k, dx, baseline + WM_V_DIP * k)]
    x = WM_V_W + WM_V_SPACE + track
    for ch in "IXANA":
        glyph, adv = _letter(font, ch)
        parts.append(_d(glyph, k, dx + x * k, baseline))
        x += adv + track
    return " ".join(parts), (x - track) * k


def squircle(x: float, y: float, size: float, n: float = 5.0, steps: int = 360) -> str:
    """A superellipse |x|^n + |y|^n = 1 (the smooth rounded square of app icons), as SVG path data."""
    import math

    r = size / 2
    cx, cy = x + r, y + r
    pts = []
    for i in range(steps):
        t = 2 * math.pi * i / steps
        c, s_ = math.cos(t), math.sin(t)
        pts.append((cx + r * math.copysign(abs(c) ** (2 / n), c), cy + r * math.copysign(abs(s_) ** (2 / n), s_)))
    return "M" + " L".join(f"{px:.2f} {py:.2f}" for px, py in pts) + "Z"


def rounded_icon() -> str:
    """The app icon as desktops show it: a dark rounded square on a transparent canvas (as macOS and most Linux
    themes draw app icons), lit from above, with the tine V. 1024 canvas, 832 body."""
    body, off = 832.0, 96.0
    shape = squircle(off, off, body)
    s = 0.54 * body / MARK_H
    mark = mark_path(s, 512 - MARK_W * s / 2, 512 - MARK_H * s / 2 - 4)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024">'
            '<defs>'
            '<linearGradient id="face" x1="0" y1="0" x2="0" y2="1">'
            '<stop offset="0" stop-color="#262626"/><stop offset="0.55" stop-color="#0b0b0b"/>'
            '<stop offset="1" stop-color="#000"/></linearGradient>'
            '<linearGradient id="rim" x1="0" y1="0" x2="0" y2="1">'
            '<stop offset="0" stop-color="#fff" stop-opacity="0.28"/><stop offset="0.5" stop-color="#fff" '
            'stop-opacity="0.06"/><stop offset="1" stop-color="#fff" stop-opacity="0.12"/></linearGradient>'
            '<linearGradient id="v" x1="0" y1="0" x2="0" y2="1">'
            '<stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#d9d9d9"/></linearGradient>'
            '</defs>'
            f'<path d="{shape}" fill="url(#face)"/>'
            f'<path d="{shape}" fill="none" stroke="url(#rim)" stroke-width="4"/>'
            f'<path d="{mark}" fill="url(#v)"/></svg>\n')


def svg(body: str, w: float, h: float, bg: str | None = None) -> str:
    rect = f'<rect width="{w:.0f}" height="{h:.0f}" fill="{bg}"/>' if bg else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" width="{w:.0f}" '
            f'height="{h:.0f}">{rect}{body}</svg>\n')


def write(name: str, text: str, png_widths=()) -> None:
    (OUT / f"{name}.svg").write_text(text)
    for w in png_widths:
        cairosvg.svg2png(bytestring=text.encode(), write_to=str(OUT / f"{name}-{w}.png"), output_width=w)


def brand_tsx() -> str:
    """Inline SVG components for the Studio, drawn in currentColor so they follow the theme."""
    mark = mark_path()
    cap = 100.0
    word, width = wordmark(cap, 0, cap)
    return f'''// Generated by brand/build_brand.py (do not edit by hand): the Vixana mark and wordmark as inline SVG,
// drawn in currentColor so they follow the theme.

const MARK = "{mark}";
const WORDMARK = "{word}";

export function Mark({{ className, title = "Vixana" }}: {{ className?: string; title?: string }}) {{
  return (
    <svg className={{className}} viewBox="0 0 {MARK_W:.0f} {MARK_H:.0f}" role="img" aria-label={{title}} fill="currentColor">
      <path d={{MARK}} />
    </svg>
  );
}}

/** The name, VIXANA, with the mark's V. Use it alone: never next to the mark. */
export function Wordmark({{ className, title = "Vixana" }}: {{ className?: string; title?: string }}) {{
  return (
    <svg className={{className}} viewBox="0 -4 {width:.1f} {cap + 8:.0f}" role="img" aria-label={{title}} fill="currentColor">
      <path d={{WORDMARK}} />
    </svg>
  );
}}
'''


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("lockup-*"):
        old.unlink()  # the mark and the name are no longer set side by side
    # mark alone, tight box with 1/8 padding
    pad = 72
    w, h = MARK_W + 2 * pad, MARK_H + 2 * pad
    for name, fill, bg in (("mark-white", "#fff", None), ("mark-black", "#000", None),
                           ("mark-on-black", "#fff", "#000")):
        body = f'<path fill="{fill}" d="{mark_path(1, pad, pad)}"/>'
        write(name, svg(body, w, h, bg), (256, 1024) if bg else (512,))
    # app icon: full-bleed black square (for platforms that round the corners themselves); mark at 62% of the side
    s = 0.62 * 1024 / MARK_H
    body = f'<path fill="#fff" d="{mark_path(s, 512 - MARK_W * s / 2, 512 - MARK_H * s / 2 - 6)}"/>'
    write("app-icon", svg(body, 1024, 1024, "#000"), (32, 128, 256, 512, 1024))
    # the same, rounded with a margin, for desktops that show the icon as it is (Linux, Windows; the desktop app)
    write("app-icon-rounded", rounded_icon(), (32, 64, 128, 256, 512, 1024))
    # wordmark: cap height 120, clear space 0.5 cap on every side
    cap = 120.0
    d, ww = wordmark(cap, cap / 2, cap * 1.5)
    W, H = ww + cap, cap * 2
    for name, fill, bg in (("wordmark-white", "#fff", None), ("wordmark-black", "#000", None),
                           ("wordmark-on-black", "#fff", "#000"), ("wordmark-on-white", "#000", "#fff")):
        write(name, svg(f'<path fill="{fill}" d="{d}"/>', W, H, bg), (1200,))
    (REPO / "vixana" / "src" / "components" / "Brand.tsx").write_text(brand_tsx())
    splash = REPO / "desktop" / "splash" / "index.html"
    html = splash.read_text()
    a, b = html.index("<!-- wordmark: written by brand/build_brand.py -->"), html.index("<!-- /wordmark -->")
    inline = (f'<svg class="wordmark" viewBox="0 0 {W:.0f} {H:.0f}" role="img" aria-label="Vixana">'
              f'<path fill="#fff" d="{d}"/></svg>')
    a += len("<!-- wordmark: written by brand/build_brand.py -->")
    splash.write_text(html[:a] + inline + html[b:])
    print("written to", OUT, "and Brand.tsx, the desktop splash")


if __name__ == "__main__":
    main()
