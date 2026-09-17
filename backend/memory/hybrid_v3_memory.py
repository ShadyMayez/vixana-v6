from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .boostables_memory import BoostablesMemory
from .obsidian_memory_bridge import ObsidianMemoryBridge
from .postgres_run_memory import PostgresRunMemory
from .runtime_memory_bus import RuntimeMemoryBus


@dataclass(frozen=True)
class HybridV3MemorySnapshot:
    run_id: str
    runtime_memory: dict[str, Any]
    durable_memory: dict[str, Any]
    obsidian_root: str
    boostable_count: int
    warnings: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class HybridV3Memory:
    def __init__(self, run_id: str, run_dir: Path, *, obsidian_root: Path | None = None) -> None:
        self.run_id = run_id
        self.run_dir = run_dir
        self.runtime_bus = RuntimeMemoryBus(run_id, fallback_dir=run_dir)
        self.durable_memory = PostgresRunMemory(fallback_dir=run_dir)
        self.obsidian = ObsidianMemoryBridge(obsidian_root)
        self.boostables = BoostablesMemory(run_dir / "boostables_memory.json")

    def snapshot(self) -> HybridV3MemorySnapshot:
        runtime = self.runtime_bus.snapshot().to_dict()
        durable = self.durable_memory.snapshot().to_dict()
        warnings = list(runtime.get("warnings", [])) + list(durable.get("warnings", []))
        return HybridV3MemorySnapshot(
            run_id=self.run_id,
            runtime_memory=runtime,
            durable_memory=durable,
            obsidian_root=str(self.obsidian.vault_root),
            boostable_count=len(self.boostables.list()),
            warnings=warnings,
        )

    def write_snapshot(self) -> Path:
        self.run_dir.mkdir(parents=True, exist_ok=True)
        path = self.run_dir / "hybrid_v3_memory_snapshot.json"
        path.write_text(json.dumps(self.snapshot().to_dict(), indent=2, default=str), encoding="utf-8")
        return path

