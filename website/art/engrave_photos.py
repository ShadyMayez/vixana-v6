"""Turns public-domain museum photographs of Roman sculpture into the site's line engravings.

    python3 website/art/engrave_photos.py      # needs numpy, pillow, scipy; writes website/assets/art/photo-*.png

Each photo is downloaded once (to website/art/.sources/, not in Git) from the museum's open-access image service, the
sculpture is cut out of its studio backdrop, and the result is drawn as white horizontal lines on black whose width
follows the marble's light and which bend over its relief, like an engraver's burin. All sources are public domain
(CC0); see SOURCES below and the site's footer credit.
"""

from __future__ import annotations

import urllib.request
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageOps
from scipy import ndimage

HERE = Path(__file__).resolve().parent
CACHE = HERE / ".sources"
OUT = HERE.parent / "assets" / "art"
AGENT = "vixana-website-build"

# name: (url, museum credit, output width, line pitch, crop box as fractions (l, t, r, b) or None)
SOURCES = {
    "hadrian": ("https://www.artic.edu/iiif/2/4ba54d83-416b-92bf-6098-89ffec76a496/full/843,/0/default.jpg",
                "Portrait Head of Emperor Hadrian, 130-138. The Art Institute of Chicago, CC0", 900, 6.0,
                (0.0, 0.0, 1.0, 0.9)),
    "antinous": ("https://www.artic.edu/iiif/2/b3c824b5-b972-ad4d-11c1-61334741129e/full/843,/0/default.jpg",
                 "Portrait Head of Antinous, about 130-138. The Art Institute of Chicago, CC0", 900, 6.0, None),
    "relief": ("https://images.metmuseum.org/CRDImages/gr/original/DP310512.jpg",
               "Marble sarcophagus fragment, mid-2nd century CE. The Metropolitan Museum of Art, CC0", 1500, 3.6,
               (0.0, 0.0, 1.0, 0.93)),
    "warrior": ("https://www.artic.edu/iiif/2/9e4f8394-4072-5915-2eea-e55132035165/full/843,/0/default.jpg",
                "Relief of a Falling Warrior, 2nd century. The Art Institute of Chicago, CC0", 1400, 5.0, None),
    "bust-man": ("https://images.metmuseum.org/CRDImages/gr/original/DP335892.jpg",
                 "Marble portrait bust of a man, mid-3rd century CE. The Metropolitan Museum of Art, CC0", 900, 5.5,
                 (0.0, 0.0, 1.0, 0.86)),
    "bust-severus": ("https://images.metmuseum.org/CRDImages/gr/original/DP345023.jpg",
                     "Marble portrait bust of Severus Alexander, ca. 230-235 CE. The Metropolitan Museum of Art, CC0",
                     900, 5.5, (0.0, 0.0, 1.0, 0.86)),
    "column": ("https://images.metmuseum.org/CRDImages/gr/original/DP-14287-095.jpg",
               "Marble column with base and capital, ca. 117-138 CE. The Metropolitan Museum of Art, CC0", 420, 4.0,
               None),
}


def fetch(name: str, url: str) -> Image.Image:
    CACHE.mkdir(exist_ok=True)
    path = CACHE / f"{name}.jpg"
    if not path.exists():
        req = urllib.request.Request(url, headers={"User-Agent": AGENT, "AIC-User-Agent": AGENT})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
        Image.open(BytesIO(data)).verify()
        path.write_bytes(data)
    return Image.open(path).convert("RGB")


# How far lines bend over the relief, in line pitches (busy reliefs read better with flatter lines).
BEND = {"relief": 0.7, "warrior": 1.1}

# Sources whose cast shadow is as far from the backdrop as the stone is: keep only the warm (marble) pixels.
WARM_ONLY = {"warrior"}


def cut_out(rgb: np.ndarray, warm_only: bool = False) -> np.ndarray:
    """Sculpture mask (0..1): pixels that differ from the backdrop, estimated from the image border."""
    h, w, _ = rgb.shape
    # the backdrop is a soft vertical gradient (studio sweep): model it per row from the side borders
    edges = np.concatenate([rgb[:, :12], rgb[:, -12:]], axis=1)                       # (h, 24, 3)
    side = ndimage.uniform_filter1d(np.median(edges, axis=1), size=max(9, h // 30), axis=0)
    dist = np.linalg.norm(rgb - side[:, None, :], axis=2)
    noise = np.percentile(np.linalg.norm(edges - side[:, None, :], axis=2), 95)    # how much the backdrop varies
    chroma = rgb.max(axis=2) - rgb.min(axis=2)                                       # marble is warm, the sweep grey
    if warm_only:
        mask = (chroma > 18) & (dist > 10)
    else:
        mask = (dist > max(18.0, noise * 1.8)) | ((chroma > 16) & (dist > 10))
    mask = ndimage.binary_opening(mask, iterations=2)
    lab, n = ndimage.label(mask)
    if n:
        sizes = ndimage.sum(mask, lab, range(1, n + 1))
        keep = sizes >= max(sizes.max() * 0.08, 400)
        mask = np.isin(lab, np.flatnonzero(keep) + 1)
    mask = ndimage.binary_closing(mask, iterations=6)
    mask = ndimage.binary_fill_holes(mask)
    soft = ndimage.gaussian_filter(mask.astype(float), 2.0)
    return np.clip(soft * 1.4 - 0.2, 0, 1)


def engrave(gray: np.ndarray, mask: np.ndarray, pitch: float, bend: float) -> Image.Image:
    h, w = gray.shape
    relief = ndimage.gaussian_filter(gray, 3.0)
    y = np.arange(h)[:, None] + bend * (relief - 0.5)
    pos = y / pitch
    frac = np.abs(pos - np.floor(pos) - 0.5)
    tone = np.clip(gray, 0, 1) * mask
    width = 0.5 * tone ** 1.15
    ink = np.clip((width - frac) * pitch + 0.5, 0, 1) * np.clip(tone / 0.04, 0, 1)
    return Image.fromarray((ink * 255).astype(np.uint8), mode="L")


def render(name: str) -> Path:
    url, _credit, out_w, pitch, crop = SOURCES[name]
    img = fetch(name, url)
    if crop:
        W, H = img.size
        img = img.crop((int(crop[0] * W), int(crop[1] * H), int(crop[2] * W), int(crop[3] * H)))
    img = img.resize((out_w, round(img.height * out_w / img.width)), Image.LANCZOS)
    rgb = np.asarray(img, dtype=np.float64)
    mask = cut_out(rgb, warm_only=name in WARM_ONLY)
    gray = np.asarray(ImageOps.autocontrast(img.convert("L"), cutoff=1), dtype=np.float64) / 255.0
    gray = np.clip((gray - 0.08) / 0.86, 0, 1) ** 0.9                               # lift the marble, keep shadow
    local = gray - ndimage.gaussian_filter(gray, 18) * 0.35                        # a little local contrast
    gray = np.clip(local / max(local.max(), 1e-6), 0, 1)
    out = engrave(gray, mask, pitch, bend=pitch * BEND.get(name, 1.6))
    path = OUT / f"photo-{name}.png"
    out.save(path, optimize=True)
    return path


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name in SOURCES:
        print("wrote", render(name).relative_to(HERE.parents[1]))


if __name__ == "__main__":
    main()
