"""
Vixana Stage 3B Sandboxed Feature Code Lab (v5.0)
===================================================
Renamed from Stage 4 Code Lab to align stage nomenclature:
  Stage 3A: Neural Tabular Transformers (stage3_advanced_lab.py)
  Stage 3B: Sandboxed Feature Code Lab (stage3b_code_lab.py)

Executes custom pandas/numpy feature synthesis inside RunSandbox under
IN_PROCESS_AST_SANDBOX with read-only feature frame access and 0 network/filesystem permissions.
"""
from __future__ import annotations
import logging
from typing import Any, Dict, List, Tuple
import pandas as pd

from backend.brain.v5.stage4_code_lab import Stage4CodeLab, CodeFeatureGeneratorAgent, CodeValidatorAgent
from backend.brain.v5.code_candidate_schema import CodeFeatureCandidate
from backend.brain.v5.run_sandbox import CapabilityGateway, RunSandbox

logger = logging.getLogger(__name__)


class Stage3BCodeLab(Stage4CodeLab):
    """
    Stage 3B Sandboxed Feature Code Lab.
    Enforces capability gateway checks and generates SandboxReceipt logging.
    """

    def __init__(self, brain: Any, ledger: Any, config: Dict[str, Any] | None = None) -> None:
        super().__init__(brain, ledger, config)

    def run(
        self,
        df: pd.DataFrame,
        target_col: str,
        sandbox: RunSandbox | None = None,
    ) -> Tuple[pd.DataFrame, CodeFeatureCandidate | None]:
        if not CapabilityGateway.check_permission("Stage3BCodeLab", "propose_feature_code"):
            logger.warning("[Stage 3B CodeLab] Capability permission denied for role Stage3BCodeLab.")
            return df, None

        logger.info("[Stage 3B CodeLab] === RUNNING STAGE 3B SANDBOXED FEATURE CODE LAB ===")
        processed_df, best_cand = super().run(df, target_col)

        if sandbox and best_cand:
            sandbox.generate_receipt(
                agent_role="Stage3BCodeLab",
                code_str=best_cand.code_body,
                input_manifest={"target_col": target_col, "n_rows": len(df)},
                exit_status="SUCCESS",
                validation_status="VERIFIED",
            )

        return processed_df, best_cand
