#!/usr/bin/env python3
"""CLI wrapper entry point for Vixana V6 Final Runtime Qualification Campaigns."""
from __future__ import annotations

import sys
from pathlib import Path

# Ensure repo root is on sys.path
repo_root = Path(__file__).resolve().parents[1]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from backend.automl.v6.final_runtime_qualification_campaign import run_campaign_cli

if __name__ == "__main__":
    run_campaign_cli()
