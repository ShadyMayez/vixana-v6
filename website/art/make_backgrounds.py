"""Blurred, darkened backgrounds for the website's sections, composed from the engravings.

    python3 website/art/make_art.py && python3 website/art/engrave_photos.py && python3 website/art/make_backgrounds.py

Writes website/assets/bg/*.webp (small files: the blur removes detail, so they compress well). Text sits on top of
them, so each is darkened to keep white text above 4.5:1 contrast.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter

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
    from PIL import ImageChops
    canvas.paste(ImageChops.lighter(region, img), (x, y))


def finish(canvas: Image.Image, name: str, blur: float, light: float, width: int = 1600) -> None:
    img = canvas.filter(ImageFilter.GaussianBlur(blur))
    img = ImageEnhance.Brightness(img).enhance(light)
    img = img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)
    OUT.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(OUT / f"{name}.webp", quality=72, method=6)
    print("wrote", name, img.size, (OUT / f"{name}.webp").stat().st_size // 1024, "KB")


def main() -> None:
    # hero: the carved arch with the mark, Antinous and Hadrian either side
    c = Image.new("L", (2400, 1350), 0)
    paste(c, load("hero", 1250), 1200, 60)
    paste(c, load("photo-antinous", 820, mirror=True), 420, 180)
    paste(c, load("photo-hadrian", 760), 1980, 220)
    finish(c, "hero", blur=9, light=0.62, width=2000)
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


if __name__ == "__main__":
    main()
