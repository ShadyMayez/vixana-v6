"""The VIXANA logo (FIGlet "ANSI Shadow") with a cyan -> violet gradient, and its plain one-line fallback."""

from __future__ import annotations

import os
import shutil
import sys
from typing import Mapping, TextIO

LOGO = """\
██╗   ██╗██╗██╗  ██╗ █████╗ ███╗   ██╗ █████╗
██║   ██║██║╚██╗██╔╝██╔══██╗████╗  ██║██╔══██╗
██║   ██║██║ ╚███╔╝ ███████║██╔██╗ ██║███████║
╚██╗ ██╔╝██║ ██╔██╗ ██╔══██║██║╚██╗██║██╔══██║
 ╚████╔╝ ██║██╔╝ ██╗██║  ██║██║ ╚████║██║  ██║
  ╚═══╝  ╚═╝╚═╝  ╚═╝╚═╝  ╚═╝╚═╝  ╚═══╝╚═╝  ╚═╝"""
START = (0x00, 0xD4, 0xFF)  # cyan  #00d4ff
END = (0x7A, 0x5C, 0xFF)    # violet #7a5cff
MIN_WIDTH = 50
FOOTER = "research build — RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED"
TAGLINE = "local-first AutoML · your data never leaves this machine"


def use_logo(width: int | None = None, streams: tuple[TextIO, ...] | None = None,
             env: Mapping[str, str] | None = None) -> bool:
    """The big logo only on a colour TTY at least ``MIN_WIDTH`` columns wide; otherwise the one-line fallback."""
    env = os.environ if env is None else env
    if "NO_COLOR" in env:
        return False
    for stream in (sys.stdout, sys.stderr) if streams is None else streams:
        try:
            if not stream.isatty():
                return False
        except (AttributeError, ValueError):
            return False
    width = shutil.get_terminal_size((80, 24)).columns if width is None else width
    return width >= MIN_WIDTH


def gradient_color(i: int, n: int) -> str:
    t = 0.0 if n <= 1 else i / (n - 1)
    r, g, b = (round(a + (z - a) * t) for a, z in zip(START, END))
    return f"#{r:02x}{g:02x}{b:02x}"


def render(fancy: bool):
    """A rich ``Text``: the gradient logo, or ``VIXANA`` on one line."""
    from rich.text import Text

    if not fancy:
        return Text("VIXANA", style="bold")
    lines = LOGO.splitlines()
    width = max(len(line) for line in lines)
    text = Text()
    for k, line in enumerate(lines):
        for i, ch in enumerate(line):
            text.append(ch, style=gradient_color(i, width) if ch != " " else None)
        if k < len(lines) - 1:
            text.append("\n")
    return text
