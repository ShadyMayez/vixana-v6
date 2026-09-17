#!/usr/bin/env python3
"""The call site that keeps `v6_arms_frozen` from reading as dead code.

⛔ THIS FILE EXISTS BECAUSE A MODULE WITH NO CALLER GETS DELETED. `v6_arms_frozen`
is the only executable path back to the configuration that produced
`docs/v6/v6_finalists.json`, whose protected entitlement is spent and cannot be
regenerated. Nothing imports it in normal work, so without this check a later
reader tidying unused modules would remove exactly the artifact that keeps the
V-6 record auditable. That is the 0as pattern, and a docstring alone does not
close it — a claim needs a site that exercises it.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v6/v6_frozen_snapshot_check.py
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

FROZEN = REPO / "backend/brain/v5/v6_arms_frozen.py"
LIVE = REPO / "backend/brain/v5/v6_arms.py"

ok: list[str] = []
bad: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")

# ── S-A — the snapshot exists and imports ───────────────────────────────
try:
    frozen = importlib.import_module("backend.brain.v5.v6_arms_frozen")
    P("S-A the frozen snapshot exists and imports")
except Exception as exc:  # noqa: BLE001
    frozen = None
    F("S-A SNAPSHOT MISSING OR BROKEN",
      f"{type(exc).__name__}: {exc}. The V-6 record then has no executable provenance.")

# ── S-B — it preserves the wall-clock configuration V-6 actually ran ────
if frozen is None:
    F("S-B NOT EXERCISED", "no snapshot")
else:
    text = FROZEN.read_text(encoding="utf-8")
    if '"time_budget": 60' not in text:
        F("S-B SNAPSHOT NO LONGER MATCHES THE V-6 RUN",
          "the wall-clock bound that produced the frozen finalists is absent. The snapshot has "
          "been edited; it is only useful while it is byte-faithful to what ran.")
    else:
        P("S-B the snapshot preserves the wall-clock configuration that produced the record")

# ── S-C — HEAD has genuinely diverged, and says so ─────────────────────
#
# If HEAD and the snapshot were identical, the snapshot would be redundant and the
# determinism fix would not have happened. Divergence is the point; an undocumented
# divergence is the danger.
live = LIVE.read_text(encoding="utf-8")
if '"time_budget": -1' not in live:
    F("S-C HEAD IS NOT THE DETERMINISTIC CONFIGURATION",
      "the live module no longer carries the iteration bound; either the fix was reverted or "
      "the two files have drifted back together without a record")
elif "v6_arms_frozen" not in live:
    F("S-C HEAD DOES NOT POINT AT THE SNAPSHOT",
      "a reader of the live module cannot discover that a frozen counterpart exists")
else:
    P("S-C HEAD is deterministic and names the snapshot that reproduces the record")

print("=" * 78)
print("V-6 FROZEN SNAPSHOT — the record keeps an executable provenance")
print("=" * 78)
for line in ok:
    print(f"  [passed] {line}")
for line in bad:
    print(f"  [FAILED] {line}")
print("-" * 78)
print(f"  {len(ok)+len(bad)} checks - {len(ok)} PASSED, {len(bad)} FAILED")
print("=" * 78)
sys.exit(0 if not bad else 1)
