from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.runtime_paths import load_operational_paths  # noqa: E402


OBSIDIAN_VIXANA_MEMORY = load_operational_paths(repo_root=ROOT).obsidian_vault / "Memory" / "Vixana-Agent-Memory.md"


def _safe_relative(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def _iter_generated_targets() -> list[Path]:
    targets = [
        ROOT / "backend" / "outputs",
        ROOT / "backend" / "mlruns",
        ROOT / "mlruns",
        ROOT / ".pytest_cache",
        ROOT / "vixana" / "dist",
        ROOT / "frontend" / "dist",
        ROOT / "backend" / "data" / "memory.db",
        ROOT / "backend" / "data" / "model_registry.db",
    ]
    targets.extend(ROOT.rglob("__pycache__"))
    return list(dict.fromkeys(targets))


def _path_size(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file() or path.is_symlink():
        return path.stat().st_size
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def _delete_path(path: Path) -> str:
    if not path.exists():
        return "missing"
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
        return "deleted_directory"
    path.unlink()
    return "deleted_file"


def build_report(apply: bool) -> dict[str, Any]:
    deleted: list[dict[str, Any]] = []
    preserved: list[str] = [
        "source code",
        "skills",
        "knowledge_base",
        ".agents",
        "memory.md",
        "package manifests",
        "non-generated CSV datasets",
    ]
    for target in _iter_generated_targets():
        size = _path_size(target)
        status = "would_delete" if not apply else _delete_path(target)
        deleted.append(
            {
                "path": _safe_relative(target),
                "exists_before": target.exists() or size > 0,
                "bytes_before": size,
                "status": status,
            }
        )

    obsidian_status = "missing"
    obsidian_bytes = _path_size(OBSIDIAN_VIXANA_MEMORY)
    if OBSIDIAN_VIXANA_MEMORY.exists():
        obsidian_status = "would_clear" if not apply else "cleared_file"
        if apply:
            OBSIDIAN_VIXANA_MEMORY.write_text(
                "# Vixana Agent Memory\n\nFresh start applied. Old Vixana model/run memories were cleared.\n",
                encoding="utf-8",
            )
    deleted.append(
        {
            "path": str(OBSIDIAN_VIXANA_MEMORY),
            "exists_before": obsidian_bytes > 0,
            "bytes_before": obsidian_bytes,
            "status": obsidian_status,
        }
    )
    return {
        "mode": "apply" if apply else "dry_run",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "deleted_count": len([item for item in deleted if item["status"] not in {"missing"}]),
        "targets": deleted,
        "preserved": preserved,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Reset generated Vixana training artifacts and Vixana-only memories.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="List generated targets without deleting.")
    mode.add_argument("--apply", action="store_true", help="Delete generated targets and clear Vixana Obsidian model memory.")
    args = parser.parse_args()
    report = build_report(apply=bool(args.apply))
    report_path = ROOT / "fresh_start_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"report_path": str(report_path), "mode": report["mode"], "deleted_count": report["deleted_count"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
