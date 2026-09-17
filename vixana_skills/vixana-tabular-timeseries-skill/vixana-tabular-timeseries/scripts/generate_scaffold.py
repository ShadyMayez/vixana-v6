#!/usr/bin/env python3
"""Generate Vixana backend scaffold files for the tabular time-series skill."""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path


def copy_dir_contents(src: Path, dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.is_file():
            shutil.copy2(item, dst / item.name)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", required=True, help="Path to the Vixana project root")
    args = parser.parse_args()

    skill_root = Path(__file__).resolve().parents[1]
    project = Path(args.project_root).resolve()

    backend = project / "backend"
    prompts_dst = backend / "prompts"
    registries_dst = backend / "registries"
    skills_dst = backend / "skills"

    copy_dir_contents(skill_root / "prompts", prompts_dst)
    copy_dir_contents(skill_root / "registries", registries_dst)
    skills_dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(skill_root / "assets" / "vixana_tabular_timeseries.yaml", skills_dst / "vixana_tabular_timeseries.yaml")

    print("[OK] Vixana tabular time-series scaffold generated")
    print(f"prompts:    {prompts_dst}")
    print(f"registries: {registries_dst}")
    print(f"skill yaml: {skills_dst / 'vixana_tabular_timeseries.yaml'}")


if __name__ == "__main__":
    main()
