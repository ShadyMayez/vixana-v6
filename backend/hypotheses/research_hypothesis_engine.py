"""Research Hypothesis Engine for Evidence-Driven ML Experimentation.

Formulates, ranks, and tracks scientific hypotheses based on DatasetPersonality evidence,
directing frugal, information-gated model search instead of naive linear search.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
from typing import Any, Dict, List, Optional, Tuple

from backend.hypotheses.dataset_personality import DatasetPersonality


logger = logging.getLogger(__name__)


@dataclass
class ResearchHypothesis:
    """A scientific hypothesis proposing a specific modeling or representation action."""
    id: str
    title: str
    hypothesis_type: str
    rationale: str
    expected_gain: float  # Expected relative CV improvement
    estimated_cost_seconds: float
    recommended_model_families: Tuple[str, ...]
    recommended_preprocessing: Tuple[str, ...]
    status: str = "proposed"  # "proposed", "executed", "validated", "rejected"
    actual_gain: Optional[float] = None

    @property
    def eig_cost_ratio(self) -> float:
        """Expected Information Gain per unit of compute cost."""
        return self.expected_gain / max(self.estimated_cost_seconds, 1.0)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "hypothesis_type": self.hypothesis_type,
            "rationale": self.rationale,
            "expected_gain": round(self.expected_gain, 4),
            "estimated_cost_seconds": round(self.estimated_cost_seconds, 2),
            "eig_cost_ratio": round(self.eig_cost_ratio, 6),
            "recommended_model_families": list(self.recommended_model_families),
            "recommended_preprocessing": list(self.recommended_preprocessing),
            "status": self.status,
            "actual_gain": round(self.actual_gain, 4) if self.actual_gain is not None else None,
        }


class ResearchHypothesisEngine:
    """Ranks and manages hypotheses derived from empirical dataset personality evidence."""

    def __init__(self, personality: DatasetPersonality):
        self.personality = personality
        self.hypotheses: List[ResearchHypothesis] = []
        self.executed_hypotheses: List[ResearchHypothesis] = []
        self._generate_initial_hypotheses()

    def _generate_initial_hypotheses(self) -> None:
        """Derive hypotheses from dataset personality evidence."""
        p = self.personality

        # 1. H_Anchor / H_Linear: Low non-linearity gap or small sample size
        if p.non_linearity_gap <= 0.02 or p.n_samples < 500:
            self.hypotheses.append(
                ResearchHypothesis(
                    id="H_Linear",
                    title="Linear Boundary Sufficiency Hypothesis",
                    hypothesis_type="linear_simplification",
                    rationale=(
                        f"Linear anchor ({p.linear_anchor_score:.4f}) is competitive with tree anchor ({p.tree_anchor_score:.4f}). "
                        f"Non-linearity gap is small ({p.non_linearity_gap:.4f}). Complex tree models risk overfitting."
                    ),
                    expected_gain=0.03,
                    estimated_cost_seconds=5.0,
                    recommended_model_families=("LogisticRegression", "Ridge", "LinearSVC"),
                    recommended_preprocessing=("StandardScaler", "OneHotEncoder"),
                )
            )

        # 2. H_Categorical: Dataset has categorical columns
        if p.num_categorical_cols > 0:
            gain = 0.04 if p.max_cardinality > 20 else 0.02
            self.hypotheses.append(
                ResearchHypothesis(
                    id="H_Categorical",
                    title="Categorical Representation Bottleneck Hypothesis",
                    hypothesis_type="categorical_encoding",
                    rationale=(
                        f"Dataset has {p.num_categorical_cols} categorical features with max cardinality {p.max_cardinality}. "
                        "Target encoding or native GBDT categorical handling will expand representation."
                    ),
                    expected_gain=gain,
                    estimated_cost_seconds=15.0,
                    recommended_model_families=("CatBoost", "LightGBM"),
                    recommended_preprocessing=("TargetEncoder", "CatBoostEncoder"),
                )
            )

        # 3. H_Imbalance: Class imbalance detected
        if p.imbalance_ratio >= 2.0 and p.task_type == "binary":
            self.hypotheses.append(
                ResearchHypothesis(
                    id="H_Imbalance",
                    title="Class Imbalance & Threshold Misalignment Hypothesis",
                    hypothesis_type="threshold_calibration",
                    rationale=(
                        f"High class imbalance ratio ({p.imbalance_ratio:.2f}:1). "
                        "Optimizing classification threshold and probability calibration will improve ROC-AUC / Log-Loss."
                    ),
                    expected_gain=0.035,
                    estimated_cost_seconds=10.0,
                    recommended_model_families=("LightGBM", "LogisticRegression"),
                    recommended_preprocessing=("CalibratedClassifierCV", "ThresholdOptimizer"),
                )
            )

        # 4. H_NonLinear: Strong tree vs linear gap
        if p.non_linearity_gap > 0.02 or p.n_samples >= 1000:
            self.hypotheses.append(
                ResearchHypothesis(
                    id="H_NonLinear",
                    title="Non-Linear Interaction & Ensemble Hypothesis",
                    hypothesis_type="non_linear_boosting",
                    rationale=(
                        f"Non-linearity gap ({p.non_linearity_gap:.4f}) indicates complex feature interactions. "
                        "Gradient Boosted Decision Trees (GBDT) will capture non-linear decision boundaries."
                    ),
                    expected_gain=0.05,
                    estimated_cost_seconds=30.0,
                    recommended_model_families=("LightGBM", "CatBoost", "XGBoost", "RandomForest"),
                    recommended_preprocessing=("RobustScaler", "Imputer"),
                )
            )

        # 5. H_Neural: High dimension / tabular complexity
        if p.n_features > 30 or p.n_p_ratio < 20:
            self.hypotheses.append(
                ResearchHypothesis(
                    id="H_Neural",
                    title="Deep Tabular Representation & Transformer Hypothesis",
                    hypothesis_type="neural_representation",
                    rationale=(
                        f"Dataset has high feature density or complexity (p={p.n_features}, n/p={p.n_p_ratio:.1f}). "
                        "Neural embeddings / TabPFN representation learning will extract cross-feature embeddings."
                    ),
                    expected_gain=0.04,
                    estimated_cost_seconds=45.0,
                    recommended_model_families=("VixanaTabularNNClassifier", "TabPFN"),
                    recommended_preprocessing=("QuantileTransformer", "StandardScaler"),
                )
            )

        # Rank hypotheses by Expected Information Gain per Cost
        self.hypotheses.sort(key=lambda h: h.eig_cost_ratio, reverse=True)

    def select_next_hypothesis(self) -> Optional[ResearchHypothesis]:
        """Select the highest EIG hypothesis that has not been executed yet."""
        for h in self.hypotheses:
            if h.status == "proposed":
                return h
        return None

    def update_hypothesis_result(self, hypothesis_id: str, actual_gain: float) -> None:
        """Update belief state based on actual empirical validation gain."""
        for h in self.hypotheses:
            if h.id == hypothesis_id:
                h.actual_gain = actual_gain
                h.status = "validated" if actual_gain > 0.005 else "rejected"
                self.executed_hypotheses.append(h)
                logger.info("Hypothesis %s updated: status=%s, actual_gain=%.4f",
                            h.id, h.status, actual_gain)
                break
