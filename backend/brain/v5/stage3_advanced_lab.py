"""
Stage 3 — Advanced Lab (5 agents, custom NNs, writes H3).

Receives combined H1+H2 hypothesis from God Supervisor.
Builds custom models: transformers, TabNet, residual MLP.
If still failing: writes H3 → back to Stage 1.
"""
from __future__ import annotations
import logging
from typing import Any
import numpy as np
import pandas as pd
from backend.brain.v4.ollama_brain import OllamaBrain
from backend.brain.v5.base_agent import BaseStageAgent
from backend.brain.v5.god_supervisor import GodSupervisor
from backend.hypothesis.hypothesis import DataHypothesis
from backend.hypothesis.hypothesis_ledger import HypothesisLedger

logger = logging.getLogger(__name__)


def _has_complete_oof_evidence(result: dict[str, Any], df: pd.DataFrame) -> bool:
    """Return whether a candidate covers every development row with OOF data."""
    predictions = result.get("oof_predictions") if isinstance(result, dict) else None
    if not isinstance(predictions, dict) or not predictions:
        return False
    expected_ids = df["_row_id"].tolist() if "_row_id" in df.columns else df.index.tolist()
    observed_ids = {str(row_id) for row_id in predictions}
    return all(str(row_id) in observed_ids for row_id in expected_ids)


# ── Stage 3 Agents ──

class ArchitectAgent(BaseStageAgent):
    """Designs custom neural network architectures for tabular data in Stage 3."""

    def __init__(self, brain: OllamaBrain) -> None:
        super().__init__(brain, agent_name="S3Architect")

    def design(
        self,
        briefing: str,
        search_findings: dict[str, Any],
        target_facts: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        task_type = "unknown"
        n_rows = 0
        n_cols = 0
        n_classes = 0
        if target_facts and isinstance(target_facts, dict):
            task_type = target_facts.get("task_type", "unknown")
            n_rows = target_facts.get("n_rows", 0)
            n_cols = target_facts.get("n_cols", 0)
            n_classes = target_facts.get("n_classes", 0)

        max_classes = 10
        try:
            from backend.agents.custom_tabular_nn import get_tabpfn_max_classes
            max_classes = get_tabpfn_max_classes()
        except Exception:
            pass

        is_tabpfn_eligible = (
            max_classes > 0
            and (task_type == "regression" or (n_classes > 0 and n_classes <= max_classes))
            and (n_rows == 0 or n_rows <= 10000)
            and (n_cols == 0 or n_cols <= 500)
        )

        tabpfn_status = (
            f"FEASIBLE (max {max_classes} classes, current: {n_rows} rows × {n_cols} features)"
            if is_tabpfn_eligible
            else f"INELIGIBLE (requires classification ≤{max_classes} classes, ≤10k rows, ≤500 cols; current: {task_type}, {n_classes} classes, {n_rows}×{n_cols})"
        )

        full_briefing = (
            f"{briefing}\n"
            f"Dataset dimensions: {n_rows} rows × {n_cols} columns\n"
            f"Task type: {task_type}\n"
            f"TabPFN feasibility: {tabpfn_status}\n"
            f"Search findings: {search_findings}"
        )

        res = self.speak_structured(
            briefing=full_briefing,
            my_role=(
                "NN architecture designer for tabular data in Stage 3 Advanced Lab. "
                "You select candidate neural architectures among 'tabpfn', 'ft_transformer', "
                "'tabnet', and 'residual_mlp'. Standard regularization (AdamW weight decay, "
                "LayerNorm, embedding dropout, label smoothing, cosine decay) is enforced deterministically by the trainer backend. "
                "Note: Following this deliberation, Ollama LLM VRAM eviction will automatically trigger to release GPU memory for CUDA PyTorch training."
            ),
            question=(
                "Which neural architectures should Stage 3 train? Select boolean flags for "
                "try_tabpfn, try_ft_transformer, try_tabnet, and try_residual_mlp. "
                "Specify chosen_arch, hpo_priority, and needs_more_data_ratio (augmentation multiplier, e.g. 1)."
            ),
            response_schema={
                "try_tabpfn": "bool",
                "try_ft_transformer": "bool",
                "try_tabnet": "bool",
                "try_residual_mlp": "bool",
                "chosen_arch": "str",
                "hpo_priority": "dict",
                "needs_more_data_ratio": "int",
                "failure_hypothesis": "str",
                "reason": "str",
            },
        )
        if not isinstance(res, dict):
            res = {}

        # 1. Feasibility-gated sanitizer for try_tabpfn
        if is_tabpfn_eligible:
            res["try_tabpfn"] = bool(res.get("try_tabpfn", True))
        else:
            res["try_tabpfn"] = False

        # 2. Conservative fallbacks: ft_transformer & residual_mlp default True, tabnet defaults False
        res["try_ft_transformer"] = bool(res.get("try_ft_transformer", True))
        res["try_residual_mlp"] = bool(res.get("try_residual_mlp", True))
        res["try_tabnet"] = bool(res.get("try_tabnet", False))

        if not isinstance(res.get("chosen_arch"), str):
            res["chosen_arch"] = "ft_transformer"
        if not isinstance(res.get("hpo_priority"), dict):
            res["hpo_priority"] = {}

        # 3. Preserve needs_more_data_ratio for downstream _train_neural
        try:
            res["needs_more_data_ratio"] = max(1, int(res.get("needs_more_data_ratio", 1)))
        except (ValueError, TypeError):
            res["needs_more_data_ratio"] = 1

        if not isinstance(res.get("reason"), str):
            res["reason"] = "Default neural architecture design plan."
        return res

    def revise(self, plan: dict, issues: list) -> dict[str, Any]:
        plan["revised"] = True
        plan["issues_addressed"] = issues
        return plan

class EncoderDecoderAgent(BaseStageAgent):
    def __init__(self, brain: OllamaBrain) -> None:
        super().__init__(brain, agent_name="S3EncoderDecoder")
    def design(self, briefing: str, arch_plan: dict) -> dict[str, Any]:
        return self.speak_structured(
            briefing=f"{briefing}\nArchitecture plan: {arch_plan}",
            my_role="Encoder-decoder designer for tabular data.",
            question="What encoder-decoder configuration should we use?",
            response_schema={"encoder_config": "dict", "decoder_config": "dict", "reason": "str"},
        )

class SearchAgent(BaseStageAgent):
    def __init__(self, brain: OllamaBrain, supervisor: GodSupervisor) -> None:
        super().__init__(brain, agent_name="S3Search")
        self.supervisor = supervisor
    def find_sota(self, briefing: str) -> dict[str, Any]:
        try:
            results = self.supervisor.request_search(
                "state of the art tabular classification neural network", briefing[:200]
            )
            cards = results.get("search_summary_cards", []) if isinstance(results, dict) else []
            status = str(results.get("status", "ok")) if isinstance(results, dict) else "search_failed"
            if status not in {"ok", "success"} or not cards:
                research_decision = {
                    "action": "research_needed",
                    "reason_code": "external_standard",
                    "question": "Which credible primary sources support a safe tabular neural architecture choice for this dataset?",
                    "decision_to_change": "stage3_neural_architecture_and_training_plan",
                    "evidence_refs": [f"stage3_search_status:{status}", "stage3_search_cards:0"],
                    "blocking": True,
                }
            else:
                research_decision = {"action": "continue_local"}
            return {"summary": str(cards[:3]), "pretrained_model": None,
                    "search_results": results, "research_decision": research_decision}
        except Exception as exc:
            logger.warning("[S3Search] Search failed: %s", exc)
            return {
                "summary": "search unavailable",
                "pretrained_model": None,
                "research_decision": {
                    "action": "research_needed",
                    "reason_code": "external_standard",
                    "question": "Which credible primary sources support a safe tabular neural architecture choice for this dataset?",
                    "decision_to_change": "stage3_neural_architecture_and_training_plan",
                    "evidence_refs": ["stage3_search_exception"],
                    "blocking": True,
                },
            }

class NeuralTrainerAgent(BaseStageAgent):
    def __init__(self, brain: OllamaBrain) -> None:
        super().__init__(brain, agent_name="S3Trainer")
    def configure(self, arch_plan: dict, enc_dec_plan: dict) -> dict[str, Any]:
        return {"arch": arch_plan, "enc_dec": enc_dec_plan, "configured": True}

class JudgeAgent(BaseStageAgent):
    """Audits proposed custom neural architectures pre- and post-training in Stage 3."""

    def __init__(self, brain: OllamaBrain) -> None:
        super().__init__(brain, agent_name="S3Judge")

    def pre_audit(self, briefing: str, arch_plan: dict[str, Any]) -> dict[str, Any]:
        res = self.speak_structured(
            briefing=f"{briefing}\nProposed architecture plan: {arch_plan}",
            my_role="Pre-audit judge. Verify the proposed architecture plan is sound before training.",
            question="Is this architecture plan sound? Any issues?",
            response_schema={"approved": "bool", "issues": "list[str]", "reason": "str"},
        )
        if not isinstance(res, dict):
            res = {}

        # 1. Conservative fallback: default approved to False on malformed output
        if not isinstance(res.get("approved"), bool):
            res["approved"] = False
            res["issues"] = ["Pre-audit response could not be parsed — defaulting to unapproved as a conservative fallback."]
            res["reason"] = "Unparseable pre-audit response."
        if not isinstance(res.get("issues"), list):
            res["issues"] = []
        if not isinstance(res.get("reason"), str):
            res["reason"] = "Pre-audit evaluated architecture plan."
        return res

    def audit(
        self,
        best: dict[str, Any],
        df: pd.DataFrame,
        target_col: str,
        target_metric: float = 0.0,
    ) -> dict[str, Any]:
        if not best or not isinstance(best, dict):
            return {"approved": False, "reason": "No valid result dictionary provided."}

        if not _has_complete_oof_evidence(best, df):
            return {
                "approved": False,
                "reason": "Complete development OOF evidence is required for post-training approval.",
            }

        val_score = best.get("val_score")
        val_std = best.get("val_std")
        if not isinstance(val_score, (int, float)) or not np.isfinite(val_score):
            return {"approved": False, "reason": "Observed OOF score is missing or non-finite."}
        if not isinstance(val_std, (int, float)) or not np.isfinite(val_std):
            return {"approved": False, "reason": "Observed OOF uncertainty is missing or non-finite."}

        return {"approved": True, "reason": "Complete development OOF evidence validated."}


def compute_neural_architecture_config(
    n_rows: int,
    n_cols: int,
    arch_type: str,
    hpo_priority: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Computes smooth, joint dataset-size (n_rows x n_cols) scaled neural architecture parameters.
    Respects hpo_priority policy requests from ArchitectAgent while enforcing strict VRAM ceilings.
    """
    n_rows_val = max(1, n_rows)
    n_cols_val = max(1, n_cols)
    hpo = hpo_priority if isinstance(hpo_priority, dict) else {}

    # Continuous joint scale factor based on rows and columns
    scale_factor = float(np.log2(1.0 + n_rows_val / 500.0) * np.log2(1.0 + n_cols_val / 10.0))
    capacity_high = (
        hpo.get("capacity") == "high"
        or hpo.get("d_token") == "high"
        or hpo.get("hidden_size") == "high"
    )

    if arch_type == "ft_transformer":
        raw_d_token = 32.0 * (1.0 + 0.35 * scale_factor)
        if capacity_high:
            raw_d_token *= 1.25
        # Round to nearest multiple of 16 and clamp to [32, 128]
        d_token = int(np.clip(round(raw_d_token / 16.0) * 16, 32, 128))
        return {
            "d_token": d_token,
            "learning_rate": 0.001,
            "max_epochs": 200,
            "patience": 15 if n_rows_val < 500 else 20,
        }

    elif arch_type == "residual_mlp":
        raw_w = 128.0 * (1.0 + 0.45 * scale_factor)
        if capacity_high:
            raw_w *= 1.25
        w = int(np.clip(round(raw_w / 32.0) * 32, 128, 512))
        hidden_layer_sizes = (w, w // 2) if n_rows_val < 500 else (w, w // 2, w // 4)
        return {
            "hidden_layer_sizes": hidden_layer_sizes,
            "learning_rate": 0.0005,
            "max_epochs": 40 if n_rows_val <= 2000 else 200,
            "patience": 8 if n_rows_val <= 2000 else 20,
        }

    else:
        # Standard MLP or fallback architectures
        raw_w = 64.0 * (1.0 + 0.3 * scale_factor)
        if capacity_high:
            raw_w *= 1.25
        w = int(np.clip(round(raw_w / 16.0) * 16, 64, 256))
        hidden_layer_sizes = (w, w // 2) if n_rows_val < 500 else (w, w // 2, w // 4)
        return {
            "hidden_layer_sizes": hidden_layer_sizes,
            "learning_rate": 0.005,
            "max_epochs": 40 if n_rows_val <= 2000 else 200,
            "patience": 8 if n_rows_val <= 2000 else 20,
        }


# ── Stage 3 Orchestrator ──

class Stage3AdvancedLab:
    def __init__(self, brain: OllamaBrain, ledger: HypothesisLedger, supervisor: GodSupervisor, run_dir: str = ".") -> None:
        self.brain = brain
        self.ledger = ledger
        self.supervisor = supervisor
        self.run_dir = run_dir
        self.research_broker = None
        self.agents = {
            "architect": ArchitectAgent(brain),
            "enc_dec": EncoderDecoderAgent(brain),
            "search": SearchAgent(brain, supervisor),
            "trainer": NeuralTrainerAgent(brain),
            "judge": JudgeAgent(brain),
        }

    def configure_research(self, broker: Any) -> None:
        """Receives the common broker; Stage 3 stays local unless it asks a bounded question."""
        self.research_broker = broker

    def run(self, df: pd.DataFrame, target_col: str,
            combined_hypothesis: DataHypothesis, target_metric: float,
            fold_assignments: dict[str, int] = None, n_folds: int = 5,
            task_type: str = None) -> dict[str, Any]:
        target_metric = float(target_metric / 100.0) if target_metric > 1.0 else float(target_metric)
        iteration = combined_hypothesis.iteration
        logger.info("[Stage3] === ADVANCED LAB — Iteration %d ===", iteration)
        briefing = self._build_briefing(combined_hypothesis, df, target_metric)

        if task_type is None:
            task_type = getattr(combined_hypothesis, "task_type", None) or ("binary" if df[target_col].nunique() <= 2 else "regression" if df[target_col].nunique() > 20 else "multiclass")

        target_facts = {
            "task_type": task_type,
            "n_rows": len(df),
            "n_cols": len(df.columns) - 1 if target_col in df.columns else len(df.columns),
            "n_classes": df[target_col].nunique() if task_type != "regression" else 0,
        }

        # Round table
        search_findings = self.agents["search"].find_sota(briefing)
        browser_research = self._maybe_request_research(search_findings, df, target_col, task_type, iteration)
        search_findings["browser_research"] = browser_research
        arch_plan = self.agents["architect"].design(briefing, search_findings, target_facts=target_facts)

        # Note: EncoderDecoderAgent and NeuralTrainerAgent LLM round trips retired in favor of deterministic dataset-size scaling
        enc_dec_plan = {"encoder_config": {}, "decoder_config": {}, "reason": "Deterministic dataset-size scaling active."}
        trainer_config = {"arch": arch_plan, "enc_dec": enc_dec_plan, "configured": True}

        judge_pre = self.agents["judge"].pre_audit(briefing, arch_plan)
        if not judge_pre.get("approved", True):
            arch_plan = self.agents["architect"].revise(arch_plan, judge_pre.get("issues", []))

        # Evict LLM to free GPU VRAM and get device override
        self.device_override = self._evict_ollama_model()

        from backend.agents.custom_tabular_nn import get_tabpfn_max_classes, get_deployable_size, is_target_met_with_confidence
        max_classes = get_tabpfn_max_classes()
        classes_unique = df[target_col].unique()
        if task_type is None:
            task_type = "regression" if df[target_col].nunique() > 20 else "binary" if df[target_col].nunique() == 2 else "multiclass"

        n_rows = len(df)
        if n_rows <= 2000:
            candidates = ["residual_mlp"]
            for arch in ["ft_transformer", "tabnet"]:
                if (arch_plan.get(f"try_{arch}") or arch_plan.get("chosen_arch") == arch) and arch not in candidates:
                    candidates.append(arch)
            if max_classes > 0 and (task_type == "regression" or len(classes_unique) <= max_classes):
                candidates.insert(0, "tabpfn")
        else:
            candidates = ["ft_transformer", "tabnet", "residual_mlp"]
            if max_classes > 0 and (task_type == "regression" or len(classes_unique) <= max_classes):
                candidates.insert(0, "tabpfn")

        # Train custom models (Seed 42 pass)
        results: list[dict[str, Any]] = []
        for arch_type in candidates:
            flag = f"try_{arch_type}"
            if arch_plan.get(flag, True):
                r = self._train_neural(df, target_col, arch_type, arch_plan, target_metric, fold_assignments, n_folds, combined_hypothesis, seed=42, task_type=task_type)
                results.append(r)

        # Cost-optimized seed ensembling: only run seed 43 for the best custom NN from seed 42
        custom_nn_results = [r for r in results if r["model"] in ["ft_transformer", "tabnet", "residual_mlp"] and r["val_score"] > 0]
        if custom_nn_results:
            best_custom = max(custom_nn_results, key=lambda r: r["val_score"])
            best_arch = best_custom["model"]
            logger.info("[Stage3] Seed ensembling: running second seed (43) for best custom architecture: %s", best_arch)

            r_43 = self._train_neural(df, target_col, best_arch, arch_plan, target_metric, fold_assignments, n_folds, combined_hypothesis, seed=43, task_type=task_type)

            if r_43["val_score"] > 0:
                blended_oof = {}
                for r_id in best_custom["oof_predictions"]:
                    val_42 = best_custom["oof_predictions"][r_id]
                    val_43 = r_43["oof_predictions"].get(r_id, val_42)
                    if isinstance(val_42, list):
                        blended_oof[r_id] = [(v1 + v2) / 2.0 for v1, v2 in zip(val_42, val_43)]
                    else:
                        blended_oof[r_id] = (val_42 + val_43) / 2.0

                blended_score = (best_custom["val_score"] + r_43["val_score"]) / 2.0
                blended_std = (best_custom["val_std"] + r_43["val_std"]) / 2.0

                logger.info("[Stage3] Blended score for %s: seed 42: %.4f, seed 43: %.4f -> blended: %.4f",
                            best_arch, best_custom["val_score"], r_43["val_score"], blended_score)

                best_custom["val_score"] = blended_score
                best_custom["val_std"] = blended_std
                best_custom["oof_predictions"] = blended_oof
                best_custom["val_score_seed_42"] = best_custom["val_score"]
                best_custom["val_score_seed_43"] = r_43["val_score"]

        # Only complete, row-covered OOF evidence can nominate a candidate;
        # the judge may still reject that observed evidence.  Neither decision
        # consults target_metric.
        qualified_candidates = [r for r in results if _has_complete_oof_evidence(r, df)]
        best = (
            max(qualified_candidates, key=lambda c: c.get("val_score", 0.0))
            if qualified_candidates
            else (max(results, key=lambda r: r.get("val_score", 0.0)) if results else {"val_score": 0})
        )
        judge_result = self.agents["judge"].audit(best, df, target_col, target_metric=target_metric)
        if judge_result.get("approved", False) and qualified_candidates:
            logger.info(
                "[Stage3] Complete development OOF evidence accepted for downstream review: %s (size=%d bytes)",
                best["model"],
                get_deployable_size(best["pipeline"]),
            )
            return {"status": "DEVELOPMENT_OOF_EVIDENCE", "best": best, "candidates": results, "browser_research": browser_research}
        if not judge_result.get("approved", False):
            best = {"val_score": 0, "model": "none_approved"}

        # Record Stage 3 attempts
        for r in results:
            combined_hypothesis.previous_attempts.append(
                {
                    "iteration": iteration,
                    "model": r["model"],
                    "score": r["val_score"],
                    "failure_mode": "below_target",
                    "branch": "stage3_neural",
                }
            )
        self.ledger._save()

        # Write H3 back to Stage 1
        h3 = self._write_h3(best, results, combined_hypothesis, iteration, arch_plan, search_findings, target_metric=target_metric)
        self.ledger.add(h3)
        return {
            "status": "ESCALATE_TO_S1",
            "hypothesis_for_s1": h3,
            "best": best,
            "candidates": results,
            "browser_research": browser_research,
        }

    def _maybe_request_research(
        self,
        search_findings: dict[str, Any],
        df: pd.DataFrame,
        target_col: str,
        task_type: str,
        iteration: int,
    ) -> dict[str, Any]:
        """Ask the browser only for a concrete Stage 3 architecture decision."""
        if self.research_broker is None:
            return {"status": "skipped", "reason": "research_broker_unconfigured", "hpo_review": {"mode": "not_requested"}}
        decision = search_findings.get("research_decision", {}) if isinstance(search_findings, dict) else {}
        if not isinstance(decision, dict) or decision.get("action") != "research_needed":
            return {"status": "skipped", "reason": "continue_local", "hpo_review": {"mode": "not_requested"}}
        request = self.research_broker.create_request(
            requester_stage="stage3",
            requester_agent="S3Search",
            reason_code=str(decision.get("reason_code", "external_standard")),
            question=str(decision.get("question", "")),
            decision_to_change=str(decision.get("decision_to_change", "stage3_neural_architecture_and_training_plan")),
            evidence_refs=[str(item) for item in decision.get("evidence_refs", []) if str(item)],
            df=df,
            target_col=target_col,
            task_type=task_type,
            blocking=bool(decision.get("blocking", True)),
        )
        brief = self.research_broker.request(request)
        return brief.to_dict()

    def _build_pipeline(
        self,
        estimator: Any,
        hypothesis: DataHypothesis,
        X_df: pd.DataFrame,
    ) -> Any:
        from backend.brain.v5.data_transforms import build_pipeline_steps
        from imblearn.pipeline import Pipeline as ImblearnPipeline

        control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight"}
        numeric_cols = [c for c in X_df.select_dtypes(include="number").columns if c not in control_cols]
        categorical_cols = [c for c in X_df.select_dtypes(exclude="number").columns if c not in control_cols]

        steps = build_pipeline_steps(
            hypothesis.data_instructions,
            numeric_cols=numeric_cols,
            categorical_cols=categorical_cols,
            target_col="",
            n_samples=len(X_df),
        )
        steps.append(("estimator", estimator))
        return ImblearnPipeline(steps)

    def _train_neural(self, df: pd.DataFrame, target_col: str, arch_type: str,
                      arch_plan: dict, target_metric: float,
                      fold_assignments: dict[str, int] = None, n_folds: int = 5,
                      hypothesis: DataHypothesis = None, seed: int = 42,
                      task_type: str = None) -> dict[str, Any]:
        """Train a neural model. Uses custom PyTorch estimators with early stopping."""
        from sklearn.model_selection import cross_val_score, cross_val_predict, StratifiedKFold
        from backend.brain.v5.stage2_model_council import PrecomputedFoldSplitter
        from backend.agents.custom_tabular_nn import (
            VixanaTabularNNClassifier,
            VixanaTabularNNRegressor,
            VixanaTabularTransformerClassifier,
            VixanaTabularTransformerRegressor,
            VixanaTabPFNClassifier,
            VixanaTabPFNRegressor,
        )

        X = df.drop(columns=[target_col])
        y = df[target_col]

        if task_type is None:
            task_type = "binary" if y.nunique() <= 2 else "regression" if y.nunique() > 20 else "multiclass"


        if fold_assignments is not None:
            row_ids_fold = X["_row_id"] if "_row_id" in X.columns else pd.Series([str(i) for i in df.index], index=df.index)
            cv = PrecomputedFoldSplitter(fold_assignments, row_ids_fold, n_folds)
        else:
            n_folds = max(2, min(5, int(y.value_counts().min())))
            cv = StratifiedKFold(n_splits=n_folds, shuffle=True, random_state=42)

        device = getattr(self, "device_override", "auto")
        n_rows_x, n_cols_x = X.shape
        hpo_priority = arch_plan.get("hpo_priority", {}) if isinstance(arch_plan, dict) else {}
        cfg = compute_neural_architecture_config(n_rows_x, n_cols_x, arch_type, hpo_priority=hpo_priority)

        # Map architectures to our custom scikit-learn PyTorch wrappers
        if task_type == "regression":
            if arch_type == "tabpfn":
                model = VixanaTabPFNRegressor(random_state=seed, device=device)
            elif arch_type == "ft_transformer":
                model = VixanaTabularTransformerRegressor(
                    d_token=cfg["d_token"],
                    learning_rate=cfg["learning_rate"],
                    max_epochs=cfg["max_epochs"],
                    patience=cfg["patience"],
                    random_state=seed,
                    device=device,
                )
            else:
                model = VixanaTabularNNRegressor(
                    hidden_layer_sizes=cfg["hidden_layer_sizes"],
                    learning_rate=cfg["learning_rate"],
                    max_epochs=cfg["max_epochs"],
                    patience=cfg["patience"],
                    random_state=seed,
                    device=device,
                )
        else:
            if arch_type == "tabpfn":
                model = VixanaTabPFNClassifier(random_state=seed, device=device)
            elif arch_type == "ft_transformer":
                model = VixanaTabularTransformerClassifier(
                    d_token=cfg["d_token"],
                    learning_rate=cfg["learning_rate"],
                    max_epochs=cfg["max_epochs"],
                    patience=cfg["patience"],
                    random_state=seed,
                    device=device,
                )
            else:
                model = VixanaTabularNNClassifier(
                    hidden_layer_sizes=cfg["hidden_layer_sizes"],
                    learning_rate=cfg["learning_rate"],
                    max_epochs=cfg["max_epochs"],
                    patience=cfg["patience"],
                    random_state=seed,
                    device=device,
                )

        if hypothesis is None:
            hypothesis = DataHypothesis()
        pipeline = self._build_pipeline(model, hypothesis, X)

        import inspect
        sample_weight = X.get("_sample_weight", None)
        fp = {}
        if sample_weight is not None and "sample_weight" in inspect.signature(pipeline.named_steps["estimator"].fit).parameters:
            fp["estimator__sample_weight"] = sample_weight.values

        scoring_metric = "r2" if task_type == "regression" else "accuracy"

        try:
            scores = cross_val_score(pipeline, X, y, cv=cv, scoring=scoring_metric, n_jobs=1, error_score=0.0, params=fp if fp else None)
            val_score = float(scores.mean())
            val_std = float(scores.std())
        except Exception as exc:
            logger.warning("[Stage3] Neural training failed for %s: %s", arch_type, exc)
            val_score = 0.0
            val_std = 0.0

        # Generate OOF predictions
        oof_preds_dict = {}
        try:
            is_class = hasattr(pipeline.named_steps["estimator"], "predict_proba")
            if is_class and val_score > 0:
                oof_preds = cross_val_predict(
                    pipeline,
                    X,
                    y,
                    cv=cv,
                    method="predict_proba",
                    n_jobs=1,
                    params=fp if fp else None,
                )
                row_ids = X["_row_id"].values if "_row_id" in X.columns else df.index.astype(str)
                for i, r_id in enumerate(row_ids):
                    if len(oof_preds.shape) > 1 and oof_preds.shape[1] > 1:
                        oof_preds_dict[r_id] = oof_preds[i].tolist()
                    else:
                        oof_preds_dict[r_id] = float(oof_preds[i])
            elif val_score > 0:
                oof_preds = cross_val_predict(
                    pipeline,
                    X,
                    y,
                    cv=cv,
                    n_jobs=1,
                    params=fp if fp else None,
                )
                row_ids = X["_row_id"].values if "_row_id" in X.columns else df.index.astype(str)
                for i, r_id in enumerate(row_ids):
                    oof_preds_dict[r_id] = float(oof_preds[i])
        except Exception as exc:
            logger.warning("[Stage3] Failed to compute OOF predictions: %s", exc)

        # Fit final pipeline on all training data
        if val_score > 0:
            if sample_weight is not None and "sample_weight" in inspect.signature(pipeline.named_steps["estimator"].fit).parameters:
                pipeline.fit(X, y, estimator__sample_weight=sample_weight.values)
            else:
                pipeline.fit(X, y)

        # Serialize final pipeline to disk immediately
        if val_score > 0:
            try:
                import joblib
                from pathlib import Path
                models_dir = Path(self.run_dir) / "models"
                models_dir.mkdir(parents=True, exist_ok=True)
                model_name_file = f"{arch_type}_seed_{seed}" if seed != 42 else arch_type
                model_path = models_dir / f"candidate_{hypothesis.iteration}_{model_name_file}.joblib"
                joblib.dump(pipeline, model_path)
                logger.info("[Stage3 Neural] Saved final fitted model pipeline to %s", model_path)
            except Exception as exc:
                logger.warning("[Stage3 Neural] Failed to save candidate model to disk: %s", exc)

        logger.info("[Stage3] %s: val_score=%.4f", arch_type, val_score)
        return {"model": arch_type, "val_score": val_score, "val_std": val_std, "oof_predictions": oof_preds_dict, "pipeline": pipeline}

    def _write_h3(self, best: dict, all_results: list, prev_hypo: DataHypothesis,
                   iteration: int, arch_plan: dict, search_findings: dict,
                   target_metric: float = 0.90) -> DataHypothesis:
        best_score = float(best.get("val_score", 0.0))
        all_scores = [r.get("val_score", 0.0) for r in all_results] or [0.0]
        target_val = float(target_metric / 100.0) if target_metric > 1.0 else float(target_metric)
        gap = round(max(0.0, target_val - best_score), 4)

        from backend.brain.v5.plan_schema import PlanSchemaV2
        data_inst = {
            "scaling": "quantile_normal",
            "encoding": "ordinal",
            "polynomial": False,
            "pca_components": 0,
            "add_missingness_indicators": True,
            "balancing": "class_weight",
            "augmentation_multiplier": arch_plan.get("needs_more_data_ratio", 1),
            "add_physics_features": bool(prev_hypo.data_instructions.get("add_physics_features", False)),
            "reason": f"Stage 3 NNs maxed at {max(all_scores):.4f}. Need NN-specific preprocessing.",
        }
        try:
            validated_schema = PlanSchemaV2(**PlanSchemaV2.sanitize_raw_plan(data_inst))
            sanitized_data_inst = validated_schema.model_dump()
        except Exception:
            sanitized_data_inst = data_inst

        return DataHypothesis(
            created_by=f"stage3_iter{iteration}", target_for="stage1",
            iteration=iteration + 1, urgency="critical",
            confidence=float(arch_plan.get("confidence", 0.8)),
            data_summary=prev_hypo.data_summary,
            data_instructions=sanitized_data_inst,
            model_instructions={
                "avoid_all_classical": True, "use_nn_only": True,
                "architecture": arch_plan.get("chosen_arch"),
                "target_value": target_val,
            },
            previous_attempts=self.ledger.all_failures(),
            failure_analysis={
                "nn_ceiling": best_score,
                "gap_to_target": gap,
                "target_gap": gap,
                "suspected_cause": arch_plan.get("failure_hypothesis", "unknown"),
                "search_summary": search_findings.get("summary", ""),
            },
        )

    def _build_briefing(self, hypo: DataHypothesis, df: pd.DataFrame, target_metric: float) -> str:
        return f"""
STAGE 3 BRIEFING — Advanced Lab
=================================
Combined hypothesis: {hypo.summarise()}
Data shape: {df.shape}
Target accuracy: {target_metric}
All previous attempts: {self.ledger.all_failures()[:10]}
"""

    def _evict_ollama_model(self) -> str:
        """Evict all active Ollama LLMs to free VRAM. Returns 'cpu' if poll times out, otherwise 'auto'."""
        import requests
        import time

        try:
            models_to_evict = []
            try:
                ps_res = requests.get("http://127.0.0.1:11434/api/ps", timeout=3)
                if ps_res.status_code == 200:
                    loaded = ps_res.json().get("models", [])
                    models_to_evict = [m.get("name") for m in loaded if m.get("name")]
            except Exception:
                pass

            if not models_to_evict:
                from backend.main import resolve_ollama_model
                models_to_evict = [resolve_ollama_model()]

            for model_name in set(models_to_evict):
                logger.info("[Ollama Eviction] Evicting active LLM model %s from GPU VRAM", model_name)
                try:
                    requests.post(
                        "http://127.0.0.1:11434/api/generate",
                        json={"model": model_name, "prompt": "", "stream": False, "keep_alive": 0},
                        timeout=5,
                    )
                except Exception:
                    pass

            # Poll /api/ps to confirm all are evicted
            start_time = time.time()
            all_evicted = False
            while time.time() - start_time < 5.0:
                try:
                    ps_res = requests.get("http://127.0.0.1:11434/api/ps", timeout=3)
                    if ps_res.status_code == 200 and not ps_res.json().get("models", []):
                        logger.info("[Ollama Eviction] Successfully verified all LLM models evicted from GPU VRAM")
                        all_evicted = True
                        break
                except Exception as e:
                    logger.debug("[Ollama Eviction] Polling error: %s", e)
                time.sleep(0.5)

            # Flush PyTorch CUDA cache & garbage collection
            try:
                import gc
                import torch
                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass

            if not all_evicted:
                logger.warning("[Ollama Eviction] Timeout waiting for model eviction. Proceeding with CPU fallback for custom neural networks to prevent OOM.")
                return "cpu"

            return "auto"
        except Exception as exc:
            logger.warning("[Ollama Eviction] Failed to evict model: %s. Proceeding with default device.", exc)
            return "auto"
