"""The VIXANA logo (FIGlet "ANSI Shadow") in the brand's monochrome (the terminal's own foreground, so it reads on
dark and light themes; the box-drawing shadow is dimmed), and its plain one-line fallback."""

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
SHADOW = set("╗╔╝╚═║")  # the FIGlet shadow strokes, dimmed under the solid blocks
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


def render(fancy: bool):
    """A rich ``Text``: the monochrome logo, or ``VIXANA`` on one line."""
    from rich.text import Text

    if not fancy:
        return Text("VIXANA", style="bold")
    text = Text()
    for line in LOGO.splitlines():
        for ch in line:
            text.append(ch, style="dim" if ch in SHADOW else ("bold" if ch != " " else None))
        text.append("\n")
    text.rstrip()
    return text
