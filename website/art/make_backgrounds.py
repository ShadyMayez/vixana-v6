"""Blurred, darkened backgrounds for the website's sections, composed from the engravings.

    python3 website/art/make_art.py && python3 website/art/engrave_photos.py && python3 website/art/make_backgrounds.py

(make_art draws the hero's gate again here, with the mark placed higher.)

Writes website/assets/bg/*.webp (small files: the blur removes detail, so they compress well). Text sits on top of
them, so each is darkened to keep white text above 4.5:1 contrast.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageChops, ImageEnhance, ImageFilter

import make_art

ART = Path(__file__).resolve().parents[1] / "assets" / "art"
OUT = Path(__file__).resolve().parents[1] / "assets" / "bg"


def load(name: str, height: int, mirror: bool = False) -> Image.Image:
    img = Image.open(ART / f"{name}.png").convert("L")
    img = img.resize((round(img.width * height / img.height), height), Image.LANCZOS)
    return img.transpose(Image.FLIP_LEFT_RIGHT) if mirror else img


def paste(canvas: Image.Image, img: Image.Image, cx: float, top: float) -> None:
    """Lighten-paste (the engravings are white on black), centred at cx."""
    x, y = round(cx - img.width / 2), round(top)
    region = canvas.crop((x, y, x + img.width, y + img.height))
    canvas.paste(ImageChops.lighter(region, img), (x, y))


def finish(canvas: Image.Image, name: str, blur: float, light: float, width: int = 1600) -> None:
    img = canvas.filter(ImageFilter.GaussianBlur(blur))
    img = ImageEnhance.Brightness(img).enhance(light)
    img = img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)
    OUT.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(OUT / f"{name}.webp", quality=72, method=6)
    print("wrote", name, img.size, (OUT / f"{name}.webp").stat().st_size // 1024, "KB")


def main() -> None:
    # hero, two layers the page blends (lighten): the gate, large and only a little soft, its crown at the top and
    # the mark high in the opening, behind the statement; and the two heads, small, far out at the edges, softer
    gate = make_art.hero(mark_cy=190 + 330).crop((236, 40, 1364, 1240))
    finish(gate, "gate", blur=4.5, light=0.66, width=1400)
    c = Image.new("L", (2400, 1350), 0)
    paste(c, load("photo-antinous", 580, mirror=True), 205, 320)
    paste(c, load("photo-hadrian", 540), 2195, 345)
    finish(c, "heads", blur=8, light=0.5, width=2000)
    # the run: a sarcophagus relief, many figures carrying one body
    c = Image.new("L", (2200, 1300), 0)
    paste(c, load("photo-relief", 1200), 1100, 50)
    finish(c, "relief", blur=10, light=0.42)
    # the engines: two portrait busts
    c = Image.new("L", (2200, 1200), 0)
    paste(c, load("photo-bust-man", 1050), 620, 100)
    paste(c, load("photo-bust-severus", 1000), 1600, 150)
    finish(c, "busts", blur=11, light=0.40)
    # the results: the falling warrior
    c = Image.new("L", (2200, 1300), 0)
    paste(c, load("photo-warrior", 1100), 1300, 100)
    finish(c, "warrior", blur=10, light=0.40)
    # the downloads: a colonnade
    c = Image.new("L", (2400, 1200), 0)
    for i, x in enumerate((220, 700, 1700, 2180)):
        paste(c, load("photo-column", 1150), x, 30)
    finish(c, "columns", blur=8, light=0.45)
    # the footer: no sculpture, only white lines flowing like drawn silk, in the same engraved hand
    flow("flow")


def flow(name: str, w: int = 2400, h: int = 900) -> None:
    import numpy as np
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


if __name__ == "__main__":
    main()
