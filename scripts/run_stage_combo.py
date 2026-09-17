#!/usr/bin/env python3
"""
Composable Stage-Testing Framework Runner.

Usage:
  python3 scripts/run_stage_combo.py --stages 1,2 --tier B --version v1
  python3 scripts/run_stage_combo.py --stages 3,4 --tier A

Enforces boundary contracts, validates fixture availability, prints explicit
single-line header, and executes targeted stage combinations cleanly in seconds.
"""

import sys
import os
import argparse
from pathlib import Path
import pytest


def validate_combination_contracts(stages: list[int], tier: str, version: str, fixtures_dir: Path) -> bool:
    """Validate that required boundary input fixtures exist before attempting execution."""
    min_stage = min(stages)
    if min_stage > 1:
        needed_input = min_stage - 1
        if needed_input == 1:
            req_file = fixtures_dir / f"stage1_output_{version}.parquet"
        elif needed_input == 2:
            req_file = fixtures_dir / f"stage2_output_{version}.pkl"
        elif needed_input == 3:
            req_file = fixtures_dir / f"stage3_output_{version}.pkl"
        else:
            req_file = None

        if req_file and not req_file.exists():
            print(f"[ERROR] Invalid Stage Combination: Cannot run Stage {min_stage} without boundary fixture {req_file.name}")
            print(f"[REMEDY] Generate version {version} fixtures first: python3 tests/fixtures/generate_fixtures.py --version {version}")
            return False
    return True


def main():
    parser = argparse.ArgumentParser(description="Run composable V5 pipeline stage combinations.")
    parser.add_argument("--stages", type=str, default="1,2", help="Comma-separated stage numbers to run (e.g. 1,2 or 3,4)")
    parser.add_argument("--tier", type=str, default="B", choices=["A", "B", "C"], help="Testing tier (A=Synthetic ms, B=Small Real Subset s, C=Full Real LLM)")
    parser.add_argument("--version", type=str, default="v1", help="Boundary fixture version string (default: v1)")

    args = parser.parse_args()

    try:
        stage_nums = [int(s.strip()) for s in args.stages.split(",") if s.strip()]
    except ValueError:
        print(f"[ERROR] Invalid --stages argument: '{args.stages}'. Must be comma-separated integers.")
        sys.exit(1)

    root_dir = Path(__file__).resolve().parent
    fixtures_dir = root_dir / "tests" / "fixtures" / "stage_boundaries"

    # Validate boundary contracts
    if not validate_combination_contracts(stage_nums, args.tier, args.version, fixtures_dir):
        sys.exit(1)

    # 1. Print explicit single-line header
    n_rows = 50 if args.tier == "A" else 200 if args.tier == "B" else "FULL"
    header = f"TIER={args.tier} STAGES={stage_nums} FIXTURE_VERSION={args.version} DATA_ROWS={n_rows}"
    print("=" * 80)
    print(header)
    print("=" * 80)

    # 2. Build pytest markers filter
    stage_markers = " or ".join([f"stage{s}" for s in stage_nums])
    marker_expr = f"({stage_markers}) and tier_{args.tier.lower()}"

    pytest_args = [
        "-v",
        f"-m={marker_expr}",
        "tests/backend/test_stage_combination_framework.py"
    ]

    ret = pytest.main(pytest_args)
    sys.exit(ret)


if __name__ == "__main__":
    main()
