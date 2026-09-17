"""Subprocess entrypoint for the isolated Browser Use dependency environment."""
from __future__ import annotations

import json
import os

from backend.brain.v5.browser_use_research_provider import BrowserResearchConfig, BrowserUseResearchProvider


def main() -> int:
    payload = json.loads(__import__("sys").stdin.read() or "{}")
    os.environ.pop("VIXANA_BROWSER_USE_PYTHON", None)
    provider = BrowserUseResearchProvider(BrowserResearchConfig.from_env())
    result = provider.research(str(payload.get("query", "")), artifact_dir=payload.get("artifact_dir"))
    __import__("sys").stdout.write(json.dumps(result, default=str) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
