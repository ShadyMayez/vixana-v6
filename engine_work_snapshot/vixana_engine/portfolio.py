"""Learned portfolio (``tools/research/portfolio.resolve``), read from the package's own copy of
``docs/research/v5_2_portfolio.json`` (``data/v5_2_portfolio.json``, byte-identical, sha256 d6f7ee45...acb8f2).

One intentional change: the frozen ``resolve`` reads ``REPO / portfolio_file``; this one reads the file of that
*name* from ``data/``, so both the frozen option value (``docs/research/v5_2_portfolio.json``) and the packaged
one (``PORTFOLIO_FILE``) resolve to the packaged copy. The selection logic is verbatim: with ``lodo=False`` the
dataset id is ignored and the ``final`` list is returned. RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
PORTFOLIO_FILE = "v5_2_portfolio.json"


def resolve(portfolio_file: str, did: int | None, lodo: bool) -> tuple[dict, ...]:
    """Runtime list for one dataset: its leave-one-out portfolio on design data, else the final one."""
    doc = json.loads((DATA / Path(portfolio_file).name).read_text())
    names = doc["lodo"].get(str(did)) if lodo and did is not None and str(did) in doc["lodo"] else doc["final"]
    return tuple(doc["items"][n] for n in names)
