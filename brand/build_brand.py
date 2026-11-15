"""Builds the Vixana logo files from geometry (no drawing software): the mark, the wordmark outlined from Outfit
Regular (SIL OFL), lockups, the app icon, and PNG exports.

    python3 brand/build_brand.py

The mark: a V whose arms each split into three tines that merge before the vertex. Many models, one answer.
"""

from __future__ import annotations

from pathlib import Path

import cairosvg
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
OUT = HERE / "logo"
FONT = HERE / "fonts" / "Outfit-400.ttf"

# Mark geometry on a 1024 grid; the V spans x 232..792, y 224..800.
TOP, BOT, OUTER, ARM, CX = 224.0, 800.0, 232.0, 130.0, 512.0
TINES, SPLIT, GAP = 3, 0.58, 22.0


def _lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def mark_polygons() -> tuple[list, list]:
    """(solid V outline, list of cut wedges). The wedges are drawn in the background colour or used as a mask."""
    tlo, tli = (OUTER, TOP), (OUTER + ARM, TOP)
    tro, tri = (1024 - OUTER, TOP), (1024 - OUTER - ARM, TOP)
    v = (CX, BOT)
    dl, dr = (v[0] - tlo[0], v[1] - tlo[1]), (v[0] - tro[0], v[1] - tro[1])
    det = dl[0] * (-dr[1]) - dl[1] * (-dr[0])
    s = ((tri[0] - tli[0]) * (-dr[1]) - (tri[1] - tli[1]) * (-dr[0])) / det
    inner = (tli[0] + s * dl[0], tli[1] + s * dl[1])
    solid = [tlo, tli, inner, tri, tro, v]
    cuts = []
    for o, i in ((tlo, tli), (tro, tri)):
        for k in range(1, TINES):
            f = k / TINES
            top = _lerp(o, i, f)
            apex = _lerp(_lerp(o, v, SPLIT), _lerp(i, inner, SPLIT), f)
            cuts.append([apex, (top[0] - GAP / 2, TOP - 1), (top[0] + GAP / 2, TOP - 1)])
    return solid, cuts


def _pts(poly) -> str:
    return " ".join(f"{x:.2f},{y:.2f}" for x, y in poly)


def mark_path(scale=1.0, dx=0.0, dy=0.0) -> str:
    """The mark as one even-odd path (solid V minus the cuts), so it works on any background."""
    solid, cuts = mark_polygons()
    def sub(poly):
        return "M" + " L".join(f"{x * scale + dx:.2f},{y * scale + dy:.2f}" for x, y in poly) + " Z"
    return " ".join([sub(solid)] + [sub(c) for c in cuts])


def wordmark_path(text="vixana", size=1.0, dx=0.0, dy=0.0, tracking=0.02):
    """Outlines ``text`` in Outfit Regular. Returns (path d, width, cap/x-height info) in output units."""
    font = TTFont(FONT)
    gs, cmap, hmtx = font.getGlyphSet(), font.getBestCmap(), font["hmtx"]
    upm = font["head"].unitsPerEm
    k = size / upm
    pen = SVGPathPen(gs)
    x = 0.0
    for ch in text:
        name = cmap[ord(ch)]
        gs[name].draw(TransformPen(pen, (k, 0, 0, -k, dx + x, dy)))
        x += hmtx[name][0] * k + tracking * size
    x -= tracking * size
    xh = font["OS/2"].sxHeight * k
    return pen.getCommands(), x, xh


def svg(body: str, w: float, h: float, bg: str | None = None) -> str:
    rect = f'<rect width="{w:.0f}" height="{h:.0f}" fill="{bg}"/>' if bg else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" width="{w:.0f}" '
            f'height="{h:.0f}">{rect}{body}</svg>\n')


def write(name: str, text: str, png_widths=()) -> None:
    (OUT / f"{name}.svg").write_text(text)
    for w in png_widths:
        cairosvg.svg2png(bytestring=text.encode(), write_to=str(OUT / f"{name}-{w}.png"), output_width=w)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    # mark alone, tight box (x 232..792, y 224..800 -> 560 x 576), with 1/8 padding
    pad = 72
    w, h = 560 + 2 * pad, 576 + 2 * pad
    for name, fill, bg in (("mark-white", "#fff", None), ("mark-black", "#000", None),
                           ("mark-on-black", "#fff", "#000")):
        body = f'<path fill="{fill}" fill-rule="evenodd" d="{mark_path(1, pad - 232, pad - 224)}"/>'
        write(name, svg(body, w, h, bg), (256, 1024) if bg else (512,))
    # app icon: full-bleed black square (platforms round the corners themselves); mark at 62% of the side
    s = 0.62 * 1024 / 576
    dx, dy = 512 - 512 * s, 512 - 512 * s - 6
    body = f'<path fill="#fff" fill-rule="evenodd" d="{mark_path(s, dx, dy)}"/>'
    write("app-icon", svg(body, 1024, 1024, "#000"), (32, 128, 256, 512, 1024))
    # wordmark: x-height matched to 0.62 of the mark height in lockups
    d, ww, xh = wordmark_path(size=200, dx=0, dy=0, tracking=0.01)
    wm_h = 200 * 0.95
    for name, fill, bg in (("wordmark-white", "#fff", None), ("wordmark-black", "#000", None)):
        body = f'<path fill="{fill}" transform="translate(24,{wm_h - 30:.1f})" d="{d}"/>'
        write(name, svg(body, ww + 48, wm_h + 20, bg), (800,))
    # horizontal lockup: mark height = 1.95 x-height (the mark's top meets the ascenders); gap = 0.55 x-height
    mh = 1.95 * xh
    ms = mh / 576
    gap = 0.55 * xh
    mark = f'<path fill="{{c}}" fill-rule="evenodd" d="{mark_path(ms, 40 - 232 * ms, 40 - 224 * ms)}"/>'
    word = f'<path fill="{{c}}" transform="translate({40 + 560 * ms + gap:.1f},{40 + mh:.1f})" d="{d}"/>'
    lw, lh = 40 + 560 * ms + gap + ww + 40, mh + 80
    for name, c, bg in (("lockup-white", "#fff", None), ("lockup-black", "#000", None),
                        ("lockup-on-black", "#fff", "#000"), ("lockup-on-white", "#000", "#fff")):
        write(name, svg(mark.format(c=c) + word.format(c=c), lw, lh, bg), (1200,))
    print("written to", OUT)


if __name__ == "__main__":
    main()
