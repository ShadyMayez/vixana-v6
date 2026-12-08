#!/usr/bin/env python3
"""Write the runtime copies of the frozen JSON records that the release build embeds.

The repository records also hold research notes, source hashes keyed by source paths, competitor settings and
development evidence. The engine (``backend/automl/vixana_core_v5_7.py``) reads only:
- ``amlb_unseen_options.json``  [vixana_core_v5_7][core_v5_7]
- ``core_v5_7_freeze.json``     [config][core_v5_7]
- ``core_v5_7_1_freeze.json``   [options]
- ``v5_2_portfolio.json``       [final] and [items][name] for each final name
so the copies keep exactly those values (verbatim) and nothing else. ``--check`` verifies that the copies give the
engine the same routes, small-data guard and portfolio as the originals.

    python3 packaging/runtime_data.py OUT_DIR          # writes OUT_DIR/docs/research/*.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
RESEARCH = Path("docs/research")
OPTIONS_KEY = "vixana_core_v5_7"


def _load(root: Path, name: str) -> dict[str, Any]:
    return json.loads((root / RESEARCH / name).read_text(encoding="utf-8"))


def runtime_records(root: Path = REPO_ROOT) -> dict[str, dict[str, Any]]:
    options = _load(root, "amlb_unseen_options.json")
    freeze = _load(root, "core_v5_7_freeze.json")
    freeze_1 = _load(root, "core_v5_7_1_freeze.json")
    portfolio = _load(root, "v5_2_portfolio.json")
    final = list(portfolio["final"])
    return {
        "amlb_unseen_options.json": {OPTIONS_KEY: {"core_v5_7": options[OPTIONS_KEY]["core_v5_7"]}},
        "core_v5_7_freeze.json": {"config": {"core_v5_7": freeze["config"]["core_v5_7"]}},
        "core_v5_7_1_freeze.json": {"options": freeze_1["options"]},
        "v5_2_portfolio.json": {"final": final, "items": {n: portfolio["items"][n] for n in final}},
    }


def engine_view(root: Path) -> dict[str, Any]:
    """What the engine reads from a ``docs/research`` folder under ``root``."""
    options = _load(root, "amlb_unseen_options.json")[OPTIONS_KEY]["core_v5_7"]
    portfolio = _load(root, "v5_2_portfolio.json")
    return {
        "routes": options,
        "frozen": _load(root, "core_v5_7_freeze.json")["config"]["core_v5_7"],
        "guard": _load(root, "core_v5_7_1_freeze.json")["options"],
        "portfolio": [portfolio["items"][n] for n in portfolio["final"]],
    }


def write(out: Path, root: Path = REPO_ROOT) -> list[Path]:
    folder = out / RESEARCH
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, doc in runtime_records(root).items():
        path = folder / name
        path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        paths.append(path)
    return paths


def check(out: Path, root: Path = REPO_ROOT) -> None:
    if engine_view(out) != engine_view(root):
        raise SystemExit("runtime_data: the runtime copies differ from the frozen records")
    view = engine_view(out)
    if view["routes"] != view["frozen"] or view["guard"]["core_v5_7"] != view["routes"]:
        raise SystemExit("runtime_data: the frozen records disagree with each other")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path, help="folder to write docs/research/*.json into")
    args = parser.parse_args(argv)
    for path in write(args.out):
        print(path)
    check(args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
