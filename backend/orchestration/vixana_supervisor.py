from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from backend.agents.ml_evolution_agent import MLEvolutionAgent
from backend.agents.ml_meta_review_agent import MLMetaReviewAgent
from backend.agents.ml_proximity_agent import MLProximityAgent
from backend.agents.ml_ranking_tournament_agent import MLRankingTournamentAgent
from backend.agents.ml_reflection_agent import MLReflectionAgent
from backend.hypotheses import HypothesisStore, MLHypothesis, normalize_hypotheses


EvaluateFn = Callable[[MLHypothesis, str], dict[str, Any]]
StatusUpdateFn = Callable[..., None]


class VixanaSupervisor:
    def __init__(
        self,
        *,
        orchestrator: Any,
        model_availability_guard: Any,
        store: HypothesisStore,
        reflection_agent: MLReflectionAgent | None = None,
        ranking_agent: MLRankingTournamentAgent | None = None,
        proximity_agent: MLProximityAgent | None = None,
        evolution_agent: MLEvolutionAgent | None = None,
        meta_review_agent: MLMetaReviewAgent | None = None,
        max_cycles: int = 2,
        hypothesis_limit: int = 12,
    ) -> None:
        self.orchestrator = orchestrator
        self.model_availability_guard = model_availability_guard
        self.store = store
        self.reflection_agent = reflection_agent or MLReflectionAgent()
        self.ranking_agent = ranking_agent or MLRankingTournamentAgent()
        self.proximity_agent = proximity_agent or MLProximityAgent()
        self.evolution_agent = evolution_agent or MLEvolutionAgent()
        self.meta_review_agent = meta_review_agent or MLMetaReviewAgent()
        self.max_cycles = max_cycles
        self.hypothesis_limit = hypothesis_limit

    def run(
        self,
        *,
        run_id: str,
        run_dir: str,
        profile: dict[str, Any],
        sherlock_deduction: dict[str, Any],
        matched_skills: list[dict[str, Any]],
        similar_runs: list[dict[str, Any]],
        search_synthesis: dict[str, Any],
        plateau_events: list[dict[str, Any]],
        time_series_profile: dict[str, Any],
        clue_ledger: list[dict[str, Any]],
        kb_experiments: list[dict[str, Any]],
        target_score: float,
        forced_hypotheses: list[dict[str, Any]] | None,
        evaluate: EvaluateFn,
        status_update: StatusUpdateFn | None = None,
        stop_requested: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        trace: list[dict[str, Any]] = []
        if status_update is not None:
            status_update(stage="hypothesis_generation")
        protected_seed_candidates = [
            item
            for item in (forced_hypotheses or [])
            if self._is_protected_candidate(item)
        ]
        generated = self.orchestrator.generate(
            profile,
            matched_skills,
            similar_runs,
            sherlock_deduction=sherlock_deduction,
            search_recommendations=search_synthesis,
            plateau_escapes=plateau_events,
            time_series_profile=time_series_profile,
            active_swarm_stage="supervisor",
            current_clue=clue_ledger[-1] if clue_ledger else None,
            clue_ledger=clue_ledger,
            kb_experiments=kb_experiments,
        )
        seed_candidates = (forced_hypotheses or []) + generated
        seed_count = max(8, min(self.hypothesis_limit, 10))
        seed_candidates = self._reserve_protected_candidates(seed_candidates[:seed_count], protected_seed_candidates, seed_count)
        hypotheses = normalize_hypotheses(seed_candidates, cycle_index=0, source="generated")
        hypotheses = hypotheses[: self.hypothesis_limit]
        trace.append({"stage": "generation", "count": len(hypotheses), "hypothesis_limit": self.hypothesis_limit})

        availability_report = self.model_availability_guard.inspect(
            [hypothesis.to_runtime_candidate() for hypothesis in hypotheses],
            profile["task_type"],
        )
        available_models = availability_report["available_models"]
        if status_update is not None:
            status_update(stage="reflection")
        reviewed_hypotheses, reviews = self.reflection_agent.review(
            hypotheses,
            profile=profile,
            sherlock_deduction=sherlock_deduction,
            available_models=available_models,
        )
        self.store.record_hypotheses(run_id, profile, "reflection", reviewed_hypotheses)
        review_path = self.store.write_run_artifact(run_dir, "reflection_reviews.json", {"reviews": reviews})

        proximity = self.proximity_agent.analyze(reviewed_hypotheses)
        runnable = [hypothesis for hypothesis in proximity["deduplicated"] if hypothesis.status != "rejected"]
        protected_hypotheses = [hypothesis for hypothesis in reviewed_hypotheses if self._is_protected_hypothesis(hypothesis)]
        runnable = self._append_missing_protected(runnable, protected_hypotheses)
        if status_update is not None:
            status_update(stage="fast_tournament")
        for hypothesis in runnable:
            result = evaluate(hypothesis, "fast")
            hypothesis.scores["fast_score"] = float(result.get("score", 0.0) or 0.0)
            hypothesis.runtime_metadata["fast_evaluation"] = {key: value for key, value in result.items() if key != "model"}
            hypothesis.status = "fast_evaluated"
        fast_rank = self.ranking_agent.rank(runnable, phase="fast", score_key="fast_score") if runnable else {
            "leaderboard": [],
            "matches": [],
            "debate_summaries": [],
            "ranking_confidence": 0.0,
        }
        self.store.record_hypotheses(run_id, profile, "fast_tournament", runnable)
        self.store.record_tournament_matches(run_id, 0, "fast", fast_rank.get("matches", []))
        fast_path = self.store.write_run_artifact(
            run_dir,
            "fast_tournament.json",
            {
                **fast_rank,
                "clusters": proximity["clusters"],
                "duplicate_ids": proximity["duplicate_ids"],
            },
        )
        trace.append({"stage": "fast_tournament", "count": len(runnable), "confidence": fast_rank.get("ranking_confidence", 0.0)})

        leaderboard_ids = [item["hypothesis_id"] for item in fast_rank.get("leaderboard", [])]
        ranked_map = {hypothesis.hypothesis_id: hypothesis for hypothesis in runnable}
        fast_ranked = [ranked_map[hypothesis_id] for hypothesis_id in leaderboard_ids if hypothesis_id in ranked_map]
        finalists = fast_ranked[:4]
        finalists = self._reserve_protected_hypotheses(finalists, protected_hypotheses, limit=4)
        diversity_pick = self.proximity_agent.pick_diversity_candidate(fast_ranked, excluded_ids={item.hypothesis_id for item in finalists})
        parent_pool = finalists + ([diversity_pick] if diversity_pick and diversity_pick.hypothesis_id not in {item.hypothesis_id for item in finalists} else [])

        meta_feedback = self.meta_review_agent.review(
            cycle_index=0,
            target_score=target_score,
            leaderboard=fast_rank.get("leaderboard", []),
            hypotheses=reviewed_hypotheses,
            reviews=reviews,
            clue_ledger=clue_ledger,
        )
        self.store.record_meta_feedback(run_id, 0, "fast_cycle", meta_feedback)
        meta_path = self.store.write_run_artifact(run_dir, "meta_review.json", meta_feedback)

        evolved: list[MLHypothesis] = []
        if self.max_cycles > 1 and len(hypotheses) < self.hypothesis_limit and parent_pool:
            remaining = max(0, self.hypothesis_limit - len(hypotheses))
            evolved = self.evolution_agent.evolve(
                parent_pool,
                cycle_index=1,
                meta_feedback=meta_feedback,
                limit=min(4, remaining),
            )
            reviewed_children, child_reviews = self.reflection_agent.review(
                evolved,
                profile=profile,
                sherlock_deduction=sherlock_deduction,
                available_models=available_models,
            )
            reviews.extend(child_reviews)
            evolved = [hypothesis for hypothesis in reviewed_children if hypothesis.status != "rejected"]
            hypotheses.extend(evolved)
            self.store.record_hypotheses(run_id, profile, "evolution", reviewed_children)
            self.store.write_run_artifact(run_dir, "reflection_reviews.json", {"reviews": reviews})
            trace.append({"stage": "evolution", "count": len(evolved)})

        deep_candidates = self._append_missing_protected(finalists + evolved, protected_hypotheses)
        seen_ids: set[str] = set()
        unique_deep_candidates: list[MLHypothesis] = []
        for hypothesis in deep_candidates:
            if hypothesis.hypothesis_id in seen_ids:
                continue
            seen_ids.add(hypothesis.hypothesis_id)
            unique_deep_candidates.append(hypothesis)
        if status_update is not None:
            status_update(stage="deep_tournament")
        completed_deep_candidates: list[MLHypothesis] = []
        interruption_reason = ""
        for hypothesis in unique_deep_candidates:
            if stop_requested is not None and stop_requested():
                interruption_reason = "stop_requested"
                break
            try:
                result = evaluate(hypothesis, "deep")
            except Exception as exc:
                interruption_reason = interruption_reason or f"candidate_failed:{hypothesis.hypothesis_id}"
                hypothesis.runtime_metadata["deep_evaluation_error"] = str(exc)
                continue
            hypothesis.scores["deep_score"] = float(result.get("score", 0.0) or 0.0)
            hypothesis.scores["best_params"] = dict(result.get("params", {}))
            hypothesis.runtime_metadata["deep_evaluation"] = {key: value for key, value in result.items() if key != "model"}
            hypothesis.status = "deep_evaluated"
            completed_deep_candidates.append(hypothesis)
            if len(completed_deep_candidates) >= 2:
                partial_rank = self.ranking_agent.rank(completed_deep_candidates, phase="deep", score_key="deep_score")
                self.store.write_run_artifact(
                    run_dir,
                    "deep_tournament.json",
                    {
                        **partial_rank,
                        "partial": True,
                        "completed_count": len(completed_deep_candidates),
                        "requested_count": len(unique_deep_candidates),
                        "interruption_reason": interruption_reason,
                    },
                )
        deep_rank = self.ranking_agent.rank(completed_deep_candidates, phase="deep", score_key="deep_score") if completed_deep_candidates else {
            "leaderboard": [],
            "matches": [],
            "debate_summaries": [],
            "ranking_confidence": 0.0,
        }
        self.store.record_hypotheses(run_id, profile, "deep_tournament", completed_deep_candidates)
        self.store.record_tournament_matches(run_id, 1, "deep", deep_rank.get("matches", []))
        final_partial = bool(interruption_reason) or len(completed_deep_candidates) < len(unique_deep_candidates)
        deep_path = self.store.write_run_artifact(
            run_dir,
            "deep_tournament.json",
            {
                **deep_rank,
                "partial": final_partial,
                "completed_count": len(completed_deep_candidates),
                "requested_count": len(unique_deep_candidates),
                "interruption_reason": interruption_reason,
            },
        )
        all_hypotheses_path = self.store.write_run_artifact(
            run_dir,
            "hypotheses_v2.json",
            {"hypotheses": [hypothesis.model_dump(mode="json") for hypothesis in hypotheses]},
        )
        supervisor_trace_path = self.store.write_run_artifact(run_dir, "supervisor_trace.json", {"trace": trace, "availability_report": availability_report})

        winner_id = deep_rank.get("leaderboard", [{}])[0].get("hypothesis_id") if deep_rank.get("leaderboard") else None
        candidates_by_id = {hypothesis.hypothesis_id: hypothesis for hypothesis in hypotheses}
        winner = candidates_by_id.get(winner_id) or (completed_deep_candidates[0] if completed_deep_candidates else None)
        return {
            "winner": winner,
            "hypotheses": hypotheses,
            "reviews": reviews,
            "availability_report": availability_report,
            "artifacts": {
                "reflection_reviews_path": review_path,
                "fast_tournament_path": fast_path,
                "deep_tournament_path": deep_path,
                "meta_review_path": meta_path,
                "hypotheses_v2_path": all_hypotheses_path,
                "supervisor_trace_path": supervisor_trace_path,
            },
            "fast_rank": fast_rank,
            "deep_rank": deep_rank,
            "meta_feedback": meta_feedback,
        }

    def _is_protected_candidate(self, candidate: dict[str, Any]) -> bool:
        return bool(candidate.get("force_neural") or candidate.get("must_train") or candidate.get("protected_candidate"))

    def _is_protected_hypothesis(self, hypothesis: MLHypothesis) -> bool:
        return bool(hypothesis.force_neural or hypothesis.must_train or hypothesis.protected_candidate)

    def _reserve_protected_candidates(
        self,
        selected: list[dict[str, Any]],
        protected: list[dict[str, Any]],
        limit: int,
    ) -> list[dict[str, Any]]:
        if not protected:
            return selected
        result = list(selected)
        for candidate in protected:
            if any(item.get("model") == candidate.get("model") and self._is_protected_candidate(item) for item in result):
                continue
            if len(result) >= limit and result:
                replace_at = next((idx for idx in range(len(result) - 1, -1, -1) if not self._is_protected_candidate(result[idx])), len(result) - 1)
                result[replace_at] = candidate
            else:
                result.append(candidate)
        return result[:limit]

    def _append_missing_protected(
        self,
        selected: list[MLHypothesis],
        protected: list[MLHypothesis],
    ) -> list[MLHypothesis]:
        result = list(selected)
        seen = {item.hypothesis_id for item in result}
        for hypothesis in protected:
            if hypothesis.hypothesis_id not in seen and hypothesis.status != "rejected":
                result.append(hypothesis)
                seen.add(hypothesis.hypothesis_id)
        return result

    def _reserve_protected_hypotheses(
        self,
        selected: list[MLHypothesis],
        protected: list[MLHypothesis],
        *,
        limit: int,
    ) -> list[MLHypothesis]:
        result = list(selected)
        for hypothesis in protected:
            if hypothesis.status == "rejected" or any(item.hypothesis_id == hypothesis.hypothesis_id for item in result):
                continue
            if len(result) >= limit and result:
                replace_at = next((idx for idx in range(len(result) - 1, -1, -1) if not self._is_protected_hypothesis(result[idx])), len(result) - 1)
                result[replace_at] = hypothesis
            else:
                result.append(hypothesis)
        return result[:limit]
