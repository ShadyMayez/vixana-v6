"""
stage4_code_lab.py — Stage 4: Sandboxed Code Escalation Lab & Agents.

Additive code-escalation stage inspired by AIDE, LightAutoDS-Tab, and AutoML-Agent.
Runs an AIDE-style deterministic tree search over candidate feature functions when
Stage 3 budget is exhausted without reaching target performance.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, List, Tuple
import pandas as pd

from backend.brain.v5.base_agent import BaseStageAgent
from backend.brain.v5.code_candidate_schema import CodeFeatureCandidate
from backend.brain.v5.ast_validator import validate_code_ast
from backend.brain.v5.sandbox_executor import execute_candidate_in_sandbox
from backend.brain.v5.stage1_data_council import run_baseline_probe

logger = logging.getLogger(__name__)


class CodeFeatureGeneratorAgent(BaseStageAgent):
    """Proposes novel custom feature generation functions within a locked skeleton."""

    def __init__(self, brain: Any) -> None:
        super().__init__(brain, agent_name="CodeFeatureGenerator")

    def propose_candidate(
        self,
        dataset_summary: dict[str, Any],
        target_col: str,
        tree_history: List[CodeFeatureCandidate],
        parent_node: CodeFeatureCandidate | None = None,
    ) -> dict[str, Any]:
        """Propose a single new feature function candidate body."""
        history_summary = []
        for node in tree_history:
            history_summary.append(
                f"- Candidate '{node.feature_name}' (Status: {node.status}): "
                f"delta={node.baseline_delta or 0.0:+.4f}, code: `{node.code_body[:60]}...`"
            )

        history_str = "\n".join(history_summary) if history_summary else "No prior code candidates attempted."
        parent_code = parent_node.code_body if parent_node and parent_node.code_body else "None (root)"

        return self.speak_structured(
            briefing=(
                f"STAGE 4 CODE ESCALATION LAB — TREE SEARCH NODE PROPOSAL\n"
                f"Target Column: '{target_col}'\n"
                f"Dataset Summary: {json.dumps(dataset_summary)}\n\n"
                f"CANDIDATE TREE HISTORY:\n{history_str}\n\n"
                f"PARENT NODE CODE:\n{parent_code}\n\n"
                "RULES:\n"
                "1. Propose ONE custom pandas/numpy feature calculation function body.\n"
                "2. Function MUST be named 'custom_feature(df)' and take a pandas DataFrame 'df'.\n"
                "3. MUST return a single pandas Series (or 1-column DataFrame) matching df's row count.\n"
                "4. ONLY use pandas (pd), numpy (np), and math. Absolutely NO os, sys, subprocess, open(), eval(), or exec().\n"
                "5. Focus on ratios, interactions, nonlinear domain scalings, or domain-specific binning."
            ),
            my_role=(
                "Senior ML Engineer specializing in feature engineering for tabular data. "
                "You write concise, clean, vectorized pandas code to construct high-signal features."
            ),
            question=(
                "Return a JSON object with fields:\n"
                "- 'feature_name': short descriptive column name (snake_case, e.g. 'ratio_age_income')\n"
                "- 'code_body': complete body of def custom_feature(df):\n"
                "- 'rationale': brief explanation of why this feature is expected to improve CV score"
            ),
            response_schema={
                "feature_name": "str",
                "code_body": "str",
                "rationale": "str",
            },
        )


class CodeValidatorAgent(BaseStageAgent):
    """Audits candidate code AST structure and sandbox results."""

    def __init__(self, brain: Any) -> None:
        super().__init__(brain, agent_name="CodeValidator")


class Stage4CodeLab:
    """
    Orchestrates the AIDE-style tree search over sandboxed code feature candidates.
    Only triggered when stage4_enabled=True and Stage 3 finishes without success.
    """

    def __init__(self, brain: Any, ledger: Any, config: dict[str, Any] | None = None) -> None:
        self.brain = brain
        self.ledger = ledger
        self.config = config or {}
        self.generator = CodeFeatureGeneratorAgent(brain)
        self.validator = CodeValidatorAgent(brain)
        self.node_budget = int(self.config.get("stage4_node_budget", 8))
        self.timeout_sec = float(self.config.get("stage4_timeout_per_node", 5.0))
        self.min_improvement_threshold = 0.003  # Minimum score delta to promote feature

    def _select_next_node_to_expand(self, tree: List[CodeFeatureCandidate]) -> CodeFeatureCandidate:
        """
        AIDE deterministic node selection rule:
        Pick the verified node with the highest baseline execution score.
        If no verified nodes exist yet, expand from root (tree[0]).
        """
        verified = [n for n in tree if n.status == "verified"]
        if not verified:
            return tree[0]
        return max(verified, key=lambda n: n.sandbox_execution_score or -999.0)

    def run(
        self,
        df: pd.DataFrame,
        target_col: str,
    ) -> Tuple[pd.DataFrame, CodeFeatureCandidate | None]:
        """
        Run the sandboxed tree search feature generation loop.

        Returns:
            (processed_df_with_new_feature_if_promoted, best_candidate_or_none)
        """
        logger.info("[Stage4 CodeLab] === STARTING SANDBOXED CODE ESCALATION LAB ===")

        # 1. Establish baseline probe score (root node)
        task_type = (
            "regression"
            if df[target_col].nunique() > 20
            else "binary" if df[target_col].nunique() == 2 else "multiclass"
        )
        base_probe = run_baseline_probe(df, target_col, task_type)
        root_score = float(base_probe.get("baseline_score", 0.0))

        root_node = CodeFeatureCandidate(
            node_id="root_node",
            parent_node_id=None,
            feature_name="baseline",
            code_body="def custom_feature(df):\n    return pd.Series(0, index=df.index)",
            rationale="Baseline initial dataset",
            ast_verified=True,
            sandbox_executed=True,
            sandbox_execution_score=root_score,
            baseline_delta=0.0,
            status="verified",
        )

        tree: List[CodeFeatureCandidate] = [root_node]
        dataset_summary = {
            "n_rows": len(df),
            "n_cols": len(df.columns) - 1,
            "task_type": task_type,
            "baseline_score": root_score,
        }

        # 2. Tree Search Loop
        for iteration in range(1, self.node_budget + 1):
            parent = self._select_next_node_to_expand(tree)
            node_id = f"node_{iteration}"

            logger.info(
                "[Stage4 CodeLab] Iteration %d/%d — Expanding from parent '%s' (score=%.4f)",
                iteration, self.node_budget, parent.node_id, parent.sandbox_execution_score or 0.0
            )

            # A. Propose candidate code
            proposal = self.generator.propose_candidate(
                dataset_summary=dataset_summary,
                target_col=target_col,
                tree_history=tree,
                parent_node=parent,
            )

            raw_name = proposal.get("feature_name", f"custom_feat_{iteration}").strip()
            feature_name = re.sub(r"[^a-zA-Z0-9_]", "_", raw_name).strip("_") or f"custom_feat_{iteration}"
            code_body = proposal.get("code_body", "").strip()
            rationale = proposal.get("rationale", "")

            cand = CodeFeatureCandidate(
                node_id=node_id,
                parent_node_id=parent.node_id,
                feature_name=feature_name,
                code_body=code_body,
                rationale=rationale,
                status="proposed",
            )

            # B. Static AST Whitelist Verification
            ast_ok, ast_reason = validate_code_ast(code_body)
            cand.ast_verified = ast_ok
            if not ast_ok:
                cand.ast_rejection_reason = ast_reason
                cand.status = "ast_rejected"
                logger.warning("[Stage4 CodeLab] Candidate '%s' rejected by AST validator: %s", node_id, ast_reason)
                tree.append(cand)
                continue

            # C. Sandboxed Subprocess Execution
            exec_ok, feat_series, exec_error = execute_candidate_in_sandbox(
                code_body=code_body,
                train_df=df,
                target_col=target_col,
                timeout_sec=self.timeout_sec,
            )

            cand.sandbox_executed = exec_ok
            if not exec_ok or feat_series is None:
                cand.sandbox_error = exec_error
                cand.status = "execution_failed"
                logger.warning("[Stage4 CodeLab] Candidate '%s' failed sandbox execution: %s", node_id, exec_error)
                tree.append(cand)
                continue

            # D. Fast Probe Evaluation on Augmented DataFrame
            df_eval = df.copy()
            clean_feat_name = f"s4_{feature_name}"
            df_eval[clean_feat_name] = feat_series

            new_probe = run_baseline_probe(df_eval, target_col, task_type)
            new_score = float(new_probe.get("baseline_score", 0.0))
            delta = new_score - root_score

            cand.sandbox_execution_score = new_score
            cand.baseline_delta = delta
            cand.status = "verified"

            logger.info(
                "[Stage4 CodeLab] Candidate '%s' (%s) VERIFIED: score=%.4f (delta=%+.4f)",
                node_id, feature_name, new_score, delta
            )
            tree.append(cand)

        # 3. Select best verified candidate
        verified_candidates = [n for n in tree if n.status == "verified" and n.node_id != "root_node"]
        best_candidate: CodeFeatureCandidate | None = None
        if verified_candidates:
            cand_top = max(verified_candidates, key=lambda n: n.sandbox_execution_score or -999.0)
            if cand_top.baseline_delta and cand_top.baseline_delta >= self.min_improvement_threshold:
                best_candidate = cand_top

        # 4. Record DataHypothesis to HypothesisLedger for cross-run memory (Item 6) and HITL triggers (Item 5)
        from backend.hypothesis.hypothesis import DataHypothesis

        promoted = best_candidate is not None
        requires_review = not promoted
        review_reasons = [] if promoted else ["STAGE4_CODE_ESCALATION_EXHAUSTED: Budget reached with no qualifying promoted feature"]

        h4 = DataHypothesis(
            created_by="stage4_code_lab",
            target_for="stage2",
            iteration=1,
            data_summary=dataset_summary,
            data_instructions={
                "source": "code_escalation_lab",
                "promoted_candidate": best_candidate.model_dump() if promoted and best_candidate else None,
                "tree_node_count": len(tree),
                "verified_count": len(verified_candidates),
            },
            requires_review=requires_review,
            requires_review_reasons=review_reasons,
        )
        self.ledger.add(h4)

        if promoted and best_candidate:
            best_candidate.status = "selected"
            logger.info(
                "[Stage4 CodeLab] PROMOTING Best Candidate '%s' (%s) with delta=%+.4f",
                best_candidate.node_id, best_candidate.feature_name, best_candidate.baseline_delta
            )

            # Re-execute in sandbox to get clean feature series for output
            _, final_series, _ = execute_candidate_in_sandbox(
                code_body=best_candidate.code_body,
                train_df=df,
                target_col=target_col,
                timeout_sec=self.timeout_sec,
            )

            df_out = df.copy()
            if final_series is not None:
                feat_col_name = f"code_{best_candidate.feature_name}"
                df_out[feat_col_name] = final_series
                return df_out, best_candidate

        logger.info(
            "[Stage4 CodeLab] Stage 4 completed without promoting a custom code feature. Ledger updated with HITL review trigger."
        )
        return df, None
