"""The website's VIXANA statement: Archivo Expanded ExtraBold capitals, every letter cut with the logo's tines.

    python3 website/art/make_statement.py      # needs fonttools (with brotli) and skia-pathops

The logo's V splits each arm into three tines that merge before the point. Here the same cut runs into every
letter: two wedge slits from each free stroke end, following the stroke and closing to a point inside it. V, I, X and
N and A are cut from the top; a slit stops before it would cross into another stroke. The V itself is the logo's tine V
(brand/build_brand.py), drawn to the weight and width of Archivo's V.

Writes website/assets/img/statement.svg and the same path inline in website/index.html, between the markers
<!-- statement: written by website/art/make_statement.py --> and <!-- /statement -->.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pathops
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont

SITE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SITE.parent / "brand"))
from build_brand import _d, _letter, _poly, tine_v  # noqa: E402  (same geometry as the logo)

FONT = SITE / "assets" / "fonts" / "archivo-expanded-800.woff2"
TRACKING = 0.02    # em, as the CSS statement
REST_SCALE = 0.8   # IXANA at 80% of the V's height
GAP = 0.15         # slit width at the stroke end, as a share of the stroke's end
SPLIT = 0.56       # how far into the letter the slits close, as a share of the cap height (the logo: 0.58)
# per letter: how deep the slits go (shallower where strokes meet: X's cross, A's counter)
CUTS = {"I": SPLIT, "X": 0.36, "N": SPLIT, "A": 0.5}


class _Flat(BasePen):
    """Outline to polygons (curves sampled), for measuring stroke ends."""

    def __init__(self):
        super().__init__(None)
        self.polys, self.cur = [], None

    def _moveTo(self, p):
        self.cur = [p]
        self.polys.append(self.cur)

    def _lineTo(self, p):
        self.cur.append(p)

    def _curveToOne(self, a, b, c):
        p0 = self.cur[-1]
        for i in range(1, 9):
            t = i / 8
            self.cur.append(tuple((1 - t) ** 3 * p0[k] + 3 * (1 - t) ** 2 * t * a[k] + 3 * (1 - t) * t * t * b[k]
                                  + t ** 3 * c[k] for k in (0, 1)))

    def _qCurveToOne(self, a, b):
        p0 = self.cur[-1]
        for i in range(1, 9):
            t = i / 8
            self.cur.append(tuple((1 - t) ** 2 * p0[k] + 2 * (1 - t) * t * a[k] + t * t * b[k] for k in (0, 1)))


def runs(polys, y):
    """Inked x-intervals of the outline along the horizontal line y."""
    xs = []
    for poly in polys:
        for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
            if (y1 <= y) != (y2 <= y):
                xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
    xs.sort()
    return list(zip(xs[0::2], xs[1::2]))


def tined(glyph: pathops.Path, cap: float, depth: float) -> pathops.Path:
    """Cut two converging slits into every stroke that ends on the top edge.

    Each slit starts at a third of the stroke end and follows the stroke down, keeping its place across the stroke,
    until ``depth`` or until the stroke meets another (its width jumps), so it never crosses a joint.
    """
    pen = _Flat()
    glyph.draw(pen)
    cuts = pathops.Path()
    for left, right in runs(pen.polys, cap - 1.0):
        width, gap = right - left, GAP * (right - left)
        for f in (1 / 3, 2 / 3):
            x, place, slope, end, span = left + width * f, f, 0.0, (left + width * f, cap), width
            steps = 48
            for i in range(1, steps + 1):
                y = cap - 1.0 - depth * cap * i / steps
                guess = x + slope * (depth * cap / steps)
                here = [r for r in runs(pen.polys, y) if r[0] - 2 <= guess <= r[1] + 2]
                if not here or (here[0][1] - here[0][0]) - span > 0.12 * span:
                    break  # the stroke ends, or meets another (its width jumps); where it splits, follow one side
                lo, hi = here[0]
                span = hi - lo
                if i == 1 or not (lo <= x <= hi):
                    place = min(max((guess - lo) / (hi - lo), 0.2), 0.8)
                nx = lo + (hi - lo) * place
                slope, x, end = nx - x, nx, (nx, y)
            top = left + width * f
            _poly(cuts.getPen(), [end, (top + gap / 2, cap + 20), (top - gap / 2, cap + 20)])
    return pathops.op(glyph, cuts, pathops.PathOp.DIFFERENCE)


def statement(cap_px: float) -> dict:
    """VIXANA, cap height ``cap_px``, baseline at y = cap_px, in px.

    Returns the V and the rest (IXANA) as separate path data, the total width and height, and the V's geometry
    (left edge, width, arm width, slit width), which the hero animation draws its lines into.
    """
    font = TTFont(FONT)
    upm, cap = font["head"].unitsPerEm, font["OS/2"].sCapHeight
    k = cap_px / cap
    track = TRACKING * upm
    # the logo's V at Archivo V's width, its arms as wide as Archivo V's arms at the top
    fv, v_adv = _letter(font, "V")
    pen = _Flat()
    fv.draw(pen)
    (l1, r1), (l2, r2) = runs(pen.polys, cap - 1.0)
    width, arm = r2 - l1, ((r1 - l1) + (r2 - l2)) / 2
    v = tine_v(width, cap, arm, GAP * arm)
    # IXANA a little smaller than the V (owner, 2026-11-17), on the same baseline: the V leads the name
    kr = k * REST_SCALE
    rest = []
    x_px = (v_adv + track) * k
    for ch in "IXANA":
        glyph, adv = _letter(font, ch)
        rest.append(_d(tined(glyph, cap, CUTS[ch]), kr, x_px, cap_px))
        x_px += (adv + track) * kr
    return {"v": _d(v, k, l1 * k, cap_px), "rest": " ".join(rest), "w": x_px - track * kr, "h": cap_px,
            "geom": (l1 * k, width * k, arm * k, GAP * arm * k)}


def main() -> None:
    st = statement(100.0)
    w, h = st["w"], st["h"]
    (SITE / "assets" / "img" / "statement.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.1f} {h:.0f}" fill="#fff">'
        f'<path d="{st["v"]} {st["rest"]}"/></svg>\n')
    geom = " ".join(f"{g:.2f}" for g in st["geom"])
    inline = (f'<!-- statement: written by website/art/make_statement.py -->'
              f'<svg class="statement-word" viewBox="0 0 {w:.1f} {h:.0f}" data-v="{geom}" aria-hidden="true">'
              # a band of light that crosses the name now and then (SVG animation; hidden without motion)
              f'<defs><linearGradient id="sheen" gradientUnits="userSpaceOnUse" x1="-180" y1="0" x2="-40" y2="60">'
              f'<stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" '
              f'stop-opacity=".9"/><stop offset="1" stop-color="#fff" stop-opacity="0"/>'
              f'<animateTransform id="sheen-run" attributeName="gradientTransform" type="translate" from="0 0" '
              f'to="{w + 240:.0f} 0" dur="1.8s" begin="4.4s; sheen-run.end + 7s" fill="freeze"/>'
              f'</linearGradient></defs>'
              f'<g id="word-shape"><path class="word-v" d="{st["v"]}"/><path class="word-rest" d="{st["rest"]}"/></g>'
              f'<use class="word-sheen" href="#word-shape" fill="url(#sheen)"/></svg>'
              f'<!-- /statement -->')
    page = SITE / "index.html"
    text = page.read_text()
    new, n = re.subn(r"<!-- statement: written by website/art/make_statement\.py -->.*?<!-- /statement -->",
                     lambda _: inline, text, flags=re.S)
    if n:
        page.write_text(new)
    print(f"statement {w:.0f} x {h:.0f}, V {geom}; index.html markers replaced: {n}")


if __name__ == "__main__":
    main()
