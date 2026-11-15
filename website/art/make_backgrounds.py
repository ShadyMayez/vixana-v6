"""The website's section backgrounds: white lines on black, each a field drawn as its level lines, in the same hand as
the hero (lines that gather into one point) and the footer (flowing silk).

    python3 website/art/make_backgrounds.py      # needs numpy, pillow (and make_art.py beside it)

Each picture is a scalar field phi(x, y); a line is drawn wherever phi crosses a whole number, one pixel wide whatever
the field's slope, and where lines crowd closer than the eye can split they melt into an even grey instead of moire.

- converge.webp   How a run works: many lines, wide apart on the left, gather into one beam on the right
- dipole.webp     The engines: the field lines between two poles, two sources, one field
- terrain.webp    The results: contour lines of a landscape that rises to the right
- ripples.webp    Install: rings spreading upward from below the three arches
- flow.webp       The footer: flowing silk (make_art's engraving)

Text sits on the left of the sections, so each picture keeps its weight on the right; the page darkens the left side.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

import make_art  # the engraving routine, reused for the footer's flowing lines

OUT = Path(__file__).resolve().parents[1] / "assets" / "bg"
W, H = 2400, 1300


def finish(canvas: Image.Image, name: str, blur: float, light: float, width: int = 1600) -> None:
    img = canvas.filter(ImageFilter.GaussianBlur(blur)) if blur else canvas
    img = ImageEnhance.Brightness(img).enhance(light)
    img = img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)
    OUT.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(OUT / f"{name}.webp", quality=74, method=6)
    print("wrote", name, img.size, (OUT / f"{name}.webp").stat().st_size // 1024, "KB")


def isolines(phi: np.ndarray, tone: np.ndarray, width: float = 1.3, crowd: float = 0.8) -> Image.Image:
    """Lines where phi is a whole number, ``width`` px wide; brightness ``tone`` (0..1); ``crowd`` is how bright
    crowded lines melt (lower keeps a dense beam from glaring behind text)."""
    gy, gx = np.gradient(phi)
    grad = np.hypot(gx, gy) + 1e-9
    dist = np.abs(phi - np.round(phi)) / grad                 # px to the nearest line
    ink = np.clip(width / 2 - dist + 0.5, 0, 1)
    spacing = 1 / grad                                        # px between neighbouring lines
    melt = np.clip((spacing - 2.5) / 3.0, 0, 1)               # 1 where lines are far enough apart to draw
    ink = ink * melt + np.clip(width / spacing, 0, 1) * crowd * (1 - melt)
    return Image.fromarray((np.clip(ink * tone, 0, 1) * 255).astype(np.uint8), mode="L")


def grid():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    return xx, yy


def smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def converge() -> None:
    """Many models, one answer: wide-spaced lines on the left draw together into a beam on the right."""
    xx, yy = grid()
    focus_x, cy = W * 0.86, H * 0.5
    squeeze = 1 - 0.94 * smooth(xx / focus_x) ** 1.4               # 1 on the left, 0.06 at the focus
    wave = 70 * np.sin(xx / 260 + 0.6) * squeeze                  # the lines sway while they are apart
    phi = (yy - cy - wave) / (26 * squeeze)
    # only the lines that start on the left edge, so the right is one beam, not a field of crowded lines
    keep = np.clip(26.5 - np.abs(phi), 0, 1)
    tone = (0.22 + 0.78 * smooth((xx - W * 0.15) / (W * 0.7))) * keep
    finish(isolines(phi, tone, crowd=0.3), "converge", blur=0.8, light=0.95)


def dipole() -> None:
    """Two engines, one pipeline: the field lines between two poles."""
    xx, yy = grid()
    a, b = (W * 0.6, H * 0.52), (W * 0.88, H * 0.48)
    phi = (np.arctan2(yy - a[1], xx - a[0]) - np.arctan2(yy - b[1], xx - b[0])) * 64 / (2 * np.pi)
    ra, rb = np.hypot(xx - a[0], yy - a[1]), np.hypot(xx - b[0], yy - b[1])
    tone = np.clip(np.minimum(ra, rb) / 40, 0, 1) * (0.2 + 0.8 * smooth((xx - W * 0.3) / (W * 0.35)))
    poles = np.exp(-(ra / 26) ** 2) + np.exp(-(rb / 26) ** 2)       # each pole a small point of light
    img = isolines(phi, tone, width=1.2)
    img = Image.fromarray(np.maximum(np.asarray(img), (np.clip(poles, 0, 1) * 255).astype(np.uint8)))
    finish(img, "dipole", blur=0.8, light=0.85)


def terrain() -> None:
    """Results: contour lines of a landscape that rises to the right."""
    xx, yy = grid()
    rng = np.random.default_rng(5)
    height = 1.6 * smooth(xx / W)
    for _ in range(9):                                            # hills, more and higher towards the right
        cx, cy = W * (0.45 + 0.55 * rng.random()), H * rng.random()
        s, hgt = W * (0.06 + 0.1 * rng.random()), 0.5 + 0.9 * rng.random()
        height += hgt * np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * s * s)))
    height += 0.08 * np.sin(xx / 170) * np.sin(yy / 210)
    phi = height * 16
    tone = 0.15 + 0.85 * smooth((xx - W * 0.25) / (W * 0.6))
    finish(isolines(phi, tone, width=1.2), "terrain", blur=0.7, light=0.85)


def ripples() -> None:
    """Install: rings spreading upward from below the arches, like arches themselves."""
    xx, yy = grid()
    r = np.hypot(xx - W * 0.5, (yy - H * 1.15) * 1.08)
    phi = r / 34 + 0.7 * np.sin(np.arctan2(yy - H * 1.15, xx - W * 0.5) * 9) * smooth(r / (H * 1.2))
    tone = 0.25 + 0.75 * smooth(1.2 - r / (H * 1.3))
    finish(isolines(phi, tone, width=1.3), "ripples", blur=0.8, light=1.0)


def flow(name: str, w: int = 2400, h: int = 900) -> None:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    field = (150 * np.sin(xx / 390 + 1.4 * np.sin(yy / 430) + 0.4)
             + 70 * np.sin((xx + 0.6 * yy) / 230)
             + 40 * np.sin(xx / 120 - yy / 300))
    tone = make_art.lit(field / 160, light=(-0.35, -0.85), strength=5.0, ambient=0.08)
    # brightest along a band that crosses the footer, dark at the top edge so it rises out of the page
    band = np.exp(-(((yy - h * 0.62) - 0.18 * (xx - w / 2)) / (h * 0.42)) ** 2)
    tone = tone * (0.25 + 0.75 * band) * np.clip(yy / (h * 0.35), 0, 1)
    img = make_art.engrave(tone, field / 9, pitch=12.0, bend=12.0, gamma=1.1)
    finish(img, name, blur=1.4, light=0.7, width=2000)


def main() -> None:
    converge()
    dipole()
    terrain()
    ripples()
    flow("flow")


if __name__ == "__main__":
    main()
