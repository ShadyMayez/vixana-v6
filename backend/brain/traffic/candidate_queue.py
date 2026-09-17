from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any


@dataclass
class CandidateBatch:
    candidates: list[dict[str, Any]]
    skipped_duplicates: list[dict[str, Any]] = field(default_factory=list)
    total_candidates: int = 0
    remaining_estimate: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidates": list(self.candidates),
            "skipped_duplicates": list(self.skipped_duplicates),
            "total_candidates": int(self.total_candidates),
            "remaining_estimate": int(self.remaining_estimate),
        }


class CandidateScheduler:
    """Builds a deduped Stage 2 traffic queue from a Brain V2 branch plan."""

    def build_queue(
        self,
        plan: dict[str, Any],
        *,
        already_trained_signatures: set[str] | list[str] | None = None,
        contract_version: str | int = "1",
    ) -> CandidateBatch:
        trained = {str(item) for item in (already_trained_signatures or [])}
        raw_steps = [*list(plan.get("steps", []) or []), *self._hypothesis_steps(plan)]
        candidates: list[dict[str, Any]] = []
        duplicates: list[dict[str, Any]] = []
        seen: set[str] = set()

        for index, step in enumerate(raw_steps):
            if str(step.get("action", "")) not in {"train_family", "force_neural_fallback"} and not step.get("force_neural"):
                continue
            candidate = self._candidate_from_step(step, index=index, contract_version=contract_version)
            signature = candidate["candidate_signature"]
            if signature in seen or signature in trained:
                duplicates.append({**candidate, "skip_reason": "duplicate_candidate_signature"})
                continue
            seen.add(signature)
            candidates.append(candidate)

        return CandidateBatch(
            candidates=candidates,
            skipped_duplicates=duplicates,
            total_candidates=len(candidates) + len(duplicates),
            remaining_estimate=len(candidates),
        )

    def next_batch(
        self,
        plan: dict[str, Any],
        history: dict[str, Any] | None = None,
        budget: dict[str, Any] | None = None,
    ) -> CandidateBatch:
        history = history or {}
        budget = budget or {}
        contract_version = history.get("contract_version", "1")
        batch = self.build_queue(
            plan,
            already_trained_signatures=history.get("already_trained_signatures", []),
            contract_version=contract_version,
        )
        limit = int(budget.get("candidate_limit", 0) or 0)
        if limit > 0:
            selected = batch.candidates[:limit]
            batch.remaining_estimate = max(0, len(batch.candidates) - len(selected))
            batch.candidates = selected
        return batch

    def signature_registry(self, batch: CandidateBatch) -> dict[str, Any]:
        return {
            "candidate_count": len(batch.candidates),
            "duplicate_count": len(batch.skipped_duplicates),
            "signatures": [
                {
                    "candidate_id": candidate.get("candidate_id", ""),
                    "signature": candidate.get("candidate_signature", ""),
                    "model_name": candidate.get("model_name", ""),
                    "feature_source": candidate.get("feature_source", ""),
                    "contract_version": candidate.get("contract_version", ""),
                }
                for candidate in batch.candidates
            ],
            "duplicates": batch.skipped_duplicates,
        }

    def _hypothesis_steps(self, plan: dict[str, Any]) -> list[dict[str, Any]]:
        steps: list[dict[str, Any]] = []
        for hypothesis in list(plan.get("executable_hypotheses", []) or []):
            if not isinstance(hypothesis, dict):
                continue
            steps.append(
                {
                    "action": "force_neural_fallback" if hypothesis.get("force_neural") else "train_family",
                    "model_name": hypothesis.get("model_name", ""),
                    "model_family": hypothesis.get("model_family", ""),
                    "source": hypothesis.get("source", "executable_hypothesis"),
                    "feature_strategy": hypothesis.get("feature_strategy", ""),
                    "hpo_space": hypothesis.get("hpo_space", {}),
                    "force_neural": bool(hypothesis.get("force_neural", False)),
                    "protected_candidate": bool(hypothesis.get("protected_candidate", False)),
                    "executable_hypothesis_id": hypothesis.get("id", ""),
                    "tool_name": hypothesis.get("tool_name", ""),
                }
            )
        return steps

    def _candidate_from_step(self, step: dict[str, Any], *, index: int, contract_version: str | int) -> dict[str, Any]:
        model_name = str(step.get("model_name") or step.get("model_family") or step.get("family") or "auto")
        feature_source = str(step.get("source") or step.get("branch") or step.get("feature_strategy") or "tabular")
        hpo_space = step.get("hpo_space", {}) or step.get("hyperparams", {}) or {}
        signature_payload = {
            "model_family": model_name,
            "feature_source": feature_source,
            "hpo_space": hpo_space,
            "contract_version": str(contract_version),
            "force_neural": bool(step.get("force_neural", False)),
        }
        signature = hashlib.sha256(json.dumps(signature_payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:24]
        return {
            "candidate_id": str(step.get("step_id") or step.get("executable_hypothesis_id") or f"candidate_{index + 1}"),
            "model_name": model_name,
            "model_family": model_name,
            "feature_source": feature_source,
            "hpo_space": hpo_space,
            "contract_version": str(contract_version),
            "candidate_signature": signature,
            "force_neural": bool(step.get("force_neural", False)),
            "protected_candidate": bool(step.get("protected_candidate", False)),
            "source_step": {
                "action": step.get("action", ""),
                "branch": step.get("branch", ""),
                "tool_name": step.get("tool_name", ""),
            },
        }

