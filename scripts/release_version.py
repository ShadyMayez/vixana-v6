#!/usr/bin/env python3
"""Check (and set) the version of a Vixana release in every file that carries it.

    python3 scripts/release_version.py --check            # all files agree? (exit 1 if not)
    python3 scripts/release_version.py --set 6.6.0        # write the new version everywhere (local edits only)

It only edits files in this checkout. It never commits, tags, pushes or publishes: see ``docs/release/RELEASING.md``.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import os

ROOT = Path(os.environ.get("VIXANA_RELEASE_ROOT") or Path(__file__).resolve().parents[1])  # the override is for the tests
V = r"(\d+\.\d+\.\d+)"
# (file, pattern with one group holding the version; the group is what is replaced)
PLACES: list[tuple[str, str]] = [
    ("desktop/package.json", r'"version": "' + V + '"'),
    ("desktop/src-tauri/tauri.conf.json", r'"version": "' + V + '"'),
    ("desktop/src-tauri/Cargo.toml", r'(?m)^version = "' + V + '"'),
    ("desktop/src-tauri/Cargo.lock", r'name = "vixana-desktop"\nversion = "' + V + '"'),
    ("vixana_cli/__init__.py", r'__version__ = "' + V + '"'),
    ("website/install.sh", r"VIXANA_VERSION:-" + V),
    ("website/install.sh", r"\(default: " + V + r"\)"),
    ("website/install.ps1", r'\$env:VIXANA_VERSION } else { "' + V + '"'),
    ("website/install.ps1", r"VIXANA_VERSION \(default " + V + r"\)"),
    ("website/site.js", r"Vixana_" + V + r"_x64-setup\.exe"),
    ("website/site.js", r"Vixana_" + V + r"_amd64\.AppImage"),
    ("website/index.html", r"Vixana_" + V + r"_x64_en-US\.msi"),
    ("website/index.html", r"Vixana_" + V + r"_amd64\.AppImage"),
    ("website/index.html", r"Vixana_" + V + r"_amd64\.deb"),
    ("website/index.html", r"Vixana-" + V + r"-1\.x86_64\.rpm"),
    ("website/index.html", r"Current version: <strong>" + V + "</strong>"),
    ("website/index.html", r"releases/tag/v" + V),
    (".github/workflows/desktop.yml", r"Runs on a version tag \(v" + V + r"\)"),
]


def scan() -> list[tuple[str, str, str]]:
    """(file, pattern, version found) for every place; version is '' where the place is missing."""
    out = []
    for rel, pattern in PLACES:
        path = ROOT / rel
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        found = re.findall(pattern, text)
        out.extend((rel, pattern, v) for v in found) if found else out.append((rel, pattern, ""))
    return out


def check() -> int:
    rows = scan()
    versions = {v for _, _, v in rows if v}
    missing = [(f, p) for f, p, v in rows if not v]
    for f, p in missing:
        print(f"MISSING  {f}: nothing matches {p[:60]}")
    if len(versions) > 1:
        for f, _, v in rows:
            print(f"{v or '?':8} {f}")
    print(f"versions found: {', '.join(sorted(versions)) or 'none'}")
    return 0 if len(versions) == 1 and not missing else 1


def set_version(new: str) -> int:
    if not re.fullmatch(V, new):
        print("give a version like 6.6.0")
        return 2
    changed = 0
    for rel, pattern in PLACES:
        path = ROOT / rel
        if not path.is_file():
            print(f"skipped {rel}: no such file")
            continue
        text = path.read_text(encoding="utf-8")
        updated = re.sub(pattern, lambda m: m.group(0).replace(m.group(1), new), text)
        if updated != text:
            path.write_text(updated, encoding="utf-8")
            changed += 1
    # the website's cache-busting suffixes (styles.css?v=6.5.0-1 and the like) follow the version
    index = ROOT / "website" / "index.html"
    text = index.read_text(encoding="utf-8")
    bumped = re.sub(r"(\?v=)\d+\.\d+\.\d+(-\d+)?", lambda m: f"{m.group(1)}{new}{m.group(2) or ''}", text)
    if bumped != text:
        index.write_text(bumped, encoding="utf-8")
    print(f"set {new} in {changed} file(s); run --check, then see docs/release/RELEASING.md")
    return check()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--set", metavar="X.Y.Z")
    args = ap.parse_args()
    return check() if args.check else set_version(args.set)


if __name__ == "__main__":
    sys.exit(main())
