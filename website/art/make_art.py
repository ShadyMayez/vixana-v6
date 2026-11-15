"""Draws the website's artwork as line engravings: a height field is lit like carved stone, then rendered as
horizontal lines whose width follows the light and which bend over the relief (the way banknote engravers cut).
White lines on black, so it sits on the page with no box.

    python3 website/art/make_art.py      # needs numpy, pillow, cairosvg; writes website/assets/art/*.png

Pictures (all generated here, nothing traced):
- hero.png      a Roman arch with the Vixana mark carved inside it
- frieze-1..5   the five steps of a Vixana run: screen, validate, stack, select, calibrate
"""

from __future__ import annotations

from pathlib import Path

import cairosvg
import numpy as np
from PIL import Image, ImageFilter

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = REPO / "website" / "assets" / "art"
RNG = np.random.default_rng(7)


def blur(a: np.ndarray, r: float) -> np.ndarray:
    img = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r))
    return np.asarray(img, dtype=np.float64) / 255.0


def lit(height: np.ndarray, light=(-0.55, -0.7), strength=6.0, ambient=0.18) -> np.ndarray:
    """Lambert-ish light on a height field, 0..1."""
    gy, gx = np.gradient(height)
    nx, ny = -gx * strength, -gy * strength
    norm = np.sqrt(nx ** 2 + ny ** 2 + 1)
    lx, ly = light
    lz = np.sqrt(max(0.0, 1 - lx * lx - ly * ly))
    shade = (nx * lx + ny * ly + lz) / norm
    return np.clip(ambient + (1 - ambient) * shade, 0, 1)


def engrave(tone: np.ndarray, height: np.ndarray, pitch=7.0, bend=10.0, gamma=1.25) -> Image.Image:
    """Horizontal engraving lines: width ~ tone, displaced vertically by the height field."""
    h, w = tone.shape
    y = np.arange(h)[:, None] + bend * height
    pos = y / pitch
    frac = np.abs(pos - np.floor(pos) - 0.5)          # 0 at line centre, 0.5 between lines
    width = 0.5 * np.clip(tone, 0, 1) ** gamma         # half-width as a share of the pitch
    ink = np.clip((width - frac) * pitch + 0.5, 0, 1)  # one pixel of anti-aliasing
    ink *= np.clip(tone / 0.03, 0, 1)                  # no hairlines where there is nothing to draw
    return Image.fromarray((ink * 255).astype(np.uint8), mode="L")


def mark_mask(size: int) -> np.ndarray:
    svg = (REPO / "brand" / "logo" / "mark-white.svg").read_text()
    png = cairosvg.svg2png(bytestring=svg.encode(), output_width=size)
    from io import BytesIO
    img = Image.open(BytesIO(png)).convert("RGBA")
    return np.asarray(img, dtype=np.float64)[..., 3] / 255.0


def place(canvas: np.ndarray, patch: np.ndarray, cx: int, cy: int) -> None:
    ph, pw = patch.shape
    y0, x0 = cy - ph // 2, cx - pw // 2
    canvas[y0:y0 + ph, x0:x0 + pw] = np.maximum(canvas[y0:y0 + ph, x0:x0 + pw], patch)


def arch_shape(h: int, w: int, cx: float, top: float, half: float, bottom: float, yy, xx) -> np.ndarray:
    """Inside of a round arch: a half disc on top of a rectangle."""
    spring = top + half
    disc = (xx - cx) ** 2 + (yy - spring) ** 2 <= half ** 2
    rect = (np.abs(xx - cx) <= half) & (yy >= spring) & (yy <= bottom)
    return (disc & (yy <= spring)) | rect


def hero(w=1600, h=1240, mark_cy=190 + 400 + 175) -> Image.Image:
    """The arch with the mark; ``mark_cy`` is the mark's centre (by default it stands on the floor of the opening)."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    cx = w / 2
    outer = arch_shape(h, w, cx, 70, 520, h, yy, xx)
    inner = arch_shape(h, w, cx, 190, 400, h, yy, xx)
    ring = outer & ~inner
    # voussoirs: radial joints across the ring, and the keystone a little proud
    spring = 70 + 520
    ang = np.arctan2(yy - spring, xx - cx)
    k = (ang + np.pi) / np.pi * 13                     # 13 voussoirs over the half circle
    joints = np.abs(k - np.round(k)) < 0.045
    stone = ring.astype(float) * 0.55 - (ring & joints & (yy < spring)) * 0.45
    # piers below the springing line: courses of ashlar
    pier = ring & (yy >= spring)
    courses = (np.mod(yy - spring, 64) < 5) & pier
    stone -= courses * 0.35
    height = blur(stone, 3.0)
    # the mark, carved in relief inside the arch, standing on the floor of the opening
    m = mark_mask(520)
    mark = np.zeros((h, w))
    place(mark, m, int(cx), mark_cy)
    relief = blur(mark, 6.0) * 0.9 + mark * 0.1
    height = height + relief
    tone = lit(height, strength=9.0)
    tone = np.where(ring | (mark > 0.02) | (blur(mark, 10) > 0.02), tone, 0.0)
    # the dark opening keeps a faint texture so it reads as depth, not a hole
    depth = inner & (mark < 0.02)
    tone = np.where(depth, 0.06 + 0.05 * (1 - (yy - 190) / h), tone)
    # fade the piers into the page at the bottom
    fade = np.clip((h - yy) / 260, 0, 1)
    return engrave(tone * fade, height, pitch=7.5, bend=14.0)


def panel(kind: int, s=720) -> Image.Image:
    yy, xx = np.mgrid[0:s, 0:s].astype(np.float64)
    u, v = xx / s, yy / s
    hgt = np.zeros((s, s))
    if kind == 1:  # screen: a field of candidate columns of different heights; a few stand tall
        n = 15
        for i in range(n):
            x0 = (i + 0.5) / n
            top = 0.88 - RNG.uniform(0.1, 0.55) if i not in (4, 9, 12) else 0.12
            col = np.clip(1 - np.abs(u - x0) / (0.36 / n), 0, 1) ** 0.5 * (v > top) * (v < 0.92)
            hgt = np.maximum(hgt, col * (0.6 if i not in (4, 9, 12) else 1.0))
    elif kind == 2:  # validate: eight tablets, the data cut into folds; one set aside
        for i in range(8):
            y0 = 0.1 + i * 0.1
            off = 0.09 if i == 5 else 0.0
            slab = (np.abs(v - (y0 + 0.04)) < 0.036) & (u > 0.14 + off) & (u < 0.86 + off)
            hgt = np.maximum(hgt, slab * (1.0 if i == 5 else 0.62))
    elif kind == 3:  # stack: models on models, a stepped base carrying a second level
        for i, (wid, y0) in enumerate(((0.8, 0.78), (0.64, 0.64), (0.48, 0.5), (0.32, 0.36), (0.16, 0.22))):
            hgt = np.maximum(hgt, ((np.abs(u - 0.5) < wid / 2) & (v > y0) & (v < y0 + 0.13)) * (0.45 + 0.13 * i))
    elif kind == 4:  # select: many lines converge into one point (the mark's idea)
        ang = np.linspace(-0.62, 0.62, 13)
        px, py = 0.5, 0.86
        for a in ang:
            dx, dy = np.sin(a), -np.cos(a)
            t = (u - px) * dx + (v - py) * dy
            d = np.abs((u - px) * dy - (v - py) * dx)
            line = np.clip(1 - d / 0.012, 0, 1) * (t > 0) * (t < 0.78)
            hgt = np.maximum(hgt, line * (0.55 + 0.45 * (abs(a) < 0.12)))
        hgt = np.maximum(hgt, np.clip(1 - np.hypot(u - px, v - py) / 0.045, 0, 1))
    elif kind == 5:  # calibrate: a beam balanced on a column, two pans level
        beam = (np.abs(v - 0.3) < 0.018) & (np.abs(u - 0.5) < 0.38)
        post = (np.abs(u - 0.5) < 0.025) & (v > 0.3) & (v < 0.84)
        base = (np.abs(u - 0.5) < 0.16) & (v > 0.82) & (v < 0.88)
        hgt = np.maximum.reduce([beam * 0.9, post * 0.8, base * 0.7])
        for px in (0.16, 0.84):
            chain = (np.abs(u - px) < 0.006) & (v > 0.3) & (v < 0.52)
            pan = ((u - px) ** 2 / 0.11 ** 2 + (v - 0.54) ** 2 / 0.035 ** 2 <= 1) & (v > 0.52)
            hgt = np.maximum.reduce([hgt, chain * 0.7, pan * 0.85])
        hgt = np.maximum(hgt, np.clip(1 - np.hypot(u - 0.5, v - 0.3) / 0.03, 0, 1))
    height = blur(hgt, 4.0)
    tone = lit(height, strength=14.0)
    tone = np.where(blur(hgt, 2.0) > 0.03, tone, 0.035)
    vignette = np.clip(1.25 - 1.1 * np.hypot(u - 0.5, v - 0.5), 0, 1)
    return engrave(tone * vignette, height, pitch=6.0, bend=9.0)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    hero().save(OUT / "hero.png", optimize=True)
    for k in range(1, 6):
        panel(k).save(OUT / f"frieze-{k}.png", optimize=True)
    print("written to", OUT)


if __name__ == "__main__":
    main()
