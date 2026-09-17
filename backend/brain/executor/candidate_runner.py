"""Candidate training helpers for Brain V2 executor.

This module is intentionally thin in this stabilizer patch. The public runner
class gives the executor a stable place to move training code into without
changing BranchExecutor.execute_plan callers.
"""

from __future__ import annotations

from typing import Any, Callable


class CandidateRunner:
    def __init__(self, train_fn: Callable[..., dict[str, Any] | None]) -> None:
        self._train_fn = train_fn

    def train(self, *args: Any, **kwargs: Any) -> dict[str, Any] | None:
        return self._train_fn(*args, **kwargs)
