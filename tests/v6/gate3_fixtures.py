from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from backend.automl.v6.authorization import ExecutionAuthorization
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import EvaluationScope
from backend.automl.v6.gate3_engine import Gate3ScriptedRequest
from backend.automl.v6.lineage import RowSetIdentity
from backend.automl.v6.policies import MultiplicityMethod, PolicySet
from backend.automl.v6.preregistration import (
    CandidateCommitment,
    ComparisonDesignCommitment,
    EffectiveSampleSizeSource,
    EffectDirection,
    EvaluationPreregistration,
    HypothesisCommitment,
    MdePlan,
    MdeStatus,
    OrderedRowIdentity,
    PartitionCommitment,
    PromotionSelectionRule,
    RefitPolicyCommitment,
    RefitRecoveryPolicy,
    SampleCountSource,
    SampleUnit,
)
from backend.automl.v6.protected_evaluation import (
    ComparisonEvidence,
    FrozenArtifactDescriptor,
    ScriptedRefitOutcome,
    ScriptedRefitStatus,
    TerminalEvidence,
)
from backend.automl.v6.receipts import ProtectedReceiptStore
from backend.automl.v6.selection import FrozenShortlist
from tests.v6.gate2_fixtures import binary_task


def digest(label: str) -> str:
    return canonical_digest({"gate3": label})


@dataclass(frozen=True, slots=True)
class Gate3Fixture:
    request: Gate3ScriptedRequest
    authorization: ExecutionAuthorization
    preregistration: EvaluationPreregistration
    shortlist: FrozenShortlist
    evidence: tuple[ComparisonEvidence, ...]
    prefit_artifacts: tuple[FrozenArtifactDescriptor, ...]
    refit_artifact: FrozenArtifactDescriptor


def artifact(
    candidate_id: str,
    recipe_digest: str,
    rows: RowSetIdentity,
    *,
    label: str,
) -> FrozenArtifactDescriptor:
    member_id = f"member_{candidate_id}"
    return FrozenArtifactDescriptor(
        artifact_id=f"artifact_{label}_{candidate_id}",
        candidate_id=candidate_id,
        recipe_digest=recipe_digest,
        learner_artifact_digests=(digest(f"{label}-{candidate_id}-learner"),),
        preprocessing_state_digests=(digest(f"{label}-{candidate_id}-preprocessing"),),
        ensemble_weights=((member_id, 1.0),),
        calibration_state_digest=digest(f"{label}-{candidate_id}-calibration"),
        feature_schema_digest=digest("binary-feature-schema"),
        class_order=("no", "yes"),
        permitted_training_rows=rows,
        fit_lineage_digests=(digest(f"{label}-{candidate_id}-lineage"),),
        configuration_digest=digest(f"{label}-{candidate_id}-configuration"),
    )


def make_gate3_fixture(
    output_root: Path,
    *,
    challenger_count: int = 1,
    recovery_policy: RefitRecoveryPolicy = RefitRecoveryPolicy.RETAIN_PREFIT_ARTIFACT,
) -> Gate3Fixture:
    if challenger_count not in {1, 2, 3}:
        raise ValueError("test fixture supports one to three challengers")
    run_id = f"run_v6_gate3_{challenger_count}_challengers"
    task = binary_task()
    policies = PolicySet()
    dataset_digest = digest("dataset")
    search_rows = RowSetIdentity.from_rows(("s1", "s2", "s3", "s4"))
    promotion_rows = RowSetIdentity.from_rows(("p1", "p2", "p3"))
    terminal_rows = RowSetIdentity.from_rows(("t1", "t2", "t3"))
    search_order = OrderedRowIdentity(("s3", "s1", "s4", "s2"))
    promotion_order = OrderedRowIdentity(("p2", "p1", "p3"))
    terminal_order = OrderedRowIdentity(("t1", "t3", "t2"))
    candidate_ids = ("incumbent",) + tuple(
        f"challenger_{index}" for index in range(1, challenger_count + 1)
    )
    recipes = {candidate_id: digest(f"{candidate_id}-recipe") for candidate_id in candidate_ids}
    search_evidence = {
        candidate_id: digest(f"{candidate_id}-search-evidence")
        for candidate_id in candidate_ids
    }
    prefit_artifacts = tuple(
        artifact(
            candidate_id,
            recipes[candidate_id],
            search_rows,
            label="prefit",
        )
        for candidate_id in candidate_ids
    )
    shortlist = FrozenShortlist(
        shortlist_id="shortlist_gate3_committed",
        candidate_ids=candidate_ids,
        evidence_digests=tuple(search_evidence[candidate_id] for candidate_id in candidate_ids),
        policy_digest=policies.shortlist.digest,
        metric_digest=task.metric.digest,
        evaluation_scope=EvaluationScope.SEARCH,
        rejected=(),
    )
    candidates = tuple(
        CandidateCommitment(
            candidate_id=candidate_id,
            recipe_digest=recipes[candidate_id],
            search_evidence_digest=search_evidence[candidate_id],
            promotion_artifact_digest=prefit_artifacts[index].digest,
            recovery_artifact_digest=prefit_artifacts[index].digest,
            incumbent=candidate_id == "incumbent",
        )
        for index, candidate_id in enumerate(candidate_ids)
    )
    hypotheses = tuple(
        HypothesisCommitment(
            comparison_id=f"comparison_{candidate_id}_vs_incumbent",
            challenger_id=candidate_id,
            incumbent_id="incumbent",
            effect_direction=EffectDirection.FAVOR_LOWER,
        )
        for candidate_id in candidate_ids[1:]
    )
    comparison_assumptions = (
        "paired externally-produced holdout comparison",
        "row independence declared by the evaluator",
    )
    preregistration = EvaluationPreregistration(
        preregistration_id=f"prereg_v6_gate3_{challenger_count}",
        run_id=run_id,
        task_digest=task.digest,
        dataset_digest=dataset_digest,
        policy_identities=policies.manifest_entries(),
        metric_digest=task.metric.digest,
        shortlist_digest=shortlist.digest,
        candidates=candidates,
        hypotheses=hypotheses,
        comparison_method_id="external_paired_bootstrap_v1",
        comparison_config_digest=digest("paired-bootstrap-config"),
        comparison_assumptions=comparison_assumptions,
        comparison_design=ComparisonDesignCommitment(
            sample_unit=SampleUnit.ROW_PAIRED,
            observed_sample_count=len(promotion_rows.row_ids),
            sample_count_source=SampleCountSource.PROTECTED_ROW_MEMBERSHIP,
            require_effective_sample_size=False,
            expected_effective_sample_size=None,
            effective_sample_size_source=EffectiveSampleSizeSource.NOT_APPLICABLE,
        ),
        multiplicity_method=MultiplicityMethod.HOLM,
        alpha=0.05,
        power_target=0.80,
        confidence_level=0.95,
        selection_rule=PromotionSelectionRule.BEST_SUPPORTED_EFFECT,
        mde_plan=MdePlan(
            status=MdeStatus.UNAVAILABLE,
            estimate=None,
            variance_source=None,
            assumptions=(),
            unavailable_reason="No preregistration-time variance estimate was available",
        ),
        refit_policy=RefitPolicyCommitment(
            release_search_and_promotion=True,
            permit_terminal_training=False,
            recovery_policy=recovery_policy,
        ),
        partitions=(
            PartitionCommitment(
                "search",
                EvaluationScope.SEARCH,
                dataset_digest,
                search_rows,
                search_order,
            ),
            PartitionCommitment(
                "promotion",
                EvaluationScope.PROMOTION,
                dataset_digest,
                promotion_rows,
                promotion_order,
            ),
            PartitionCommitment(
                "terminal",
                EvaluationScope.TERMINAL,
                dataset_digest,
                terminal_rows,
                terminal_order,
            ),
        ),
    )
    evidence = tuple(
        ComparisonEvidence(
            comparison_id=hypothesis.comparison_id,
            challenger_id=hypothesis.challenger_id,
            incumbent_id=hypothesis.incumbent_id,
            promotion_partition_digest=preregistration.partition(
                EvaluationScope.PROMOTION
            ).digest,
            promotion_row_set_digest=promotion_rows.digest,
            promotion_ordered_row_digest=promotion_order.digest,
            incumbent_artifact_digest=next(
                candidate.promotion_artifact_digest
                for candidate in candidates
                if candidate.candidate_id == hypothesis.incumbent_id
            ),
            challenger_artifact_digest=next(
                candidate.promotion_artifact_digest
                for candidate in candidates
                if candidate.candidate_id == hypothesis.challenger_id
            ),
            metric_digest=task.metric.digest,
            effect_direction=hypothesis.effect_direction,
            effect_estimate=-0.10 * index,
            uncertainty_kind="external_standard_error",
            uncertainty_value=0.02,
            ci_lower=-0.14 * index,
            ci_upper=-0.06 * index,
            confidence_level=0.95,
            raw_p_value=0.01 * index,
            comparison_design_digest=preregistration.comparison_design.digest,
            sample_unit=preregistration.comparison_design.sample_unit,
            observed_sample_count=len(promotion_rows.row_ids),
            effective_sample_size=None,
            effective_sample_size_source=EffectiveSampleSizeSource.NOT_APPLICABLE,
            method_id=preregistration.comparison_method_id,
            method_config_digest=preregistration.comparison_config_digest,
            assumptions=comparison_assumptions,
            source_evidence_digests=(digest(f"promotion-source-{index}"),),
        )
        for index, hypothesis in enumerate(hypotheses, start=1)
    )
    selected_id = candidate_ids[-1]
    permitted_refit_rows = RowSetIdentity.from_rows(
        (*search_rows.row_ids, *promotion_rows.row_ids)
    )
    refit_artifact = artifact(
        selected_id,
        recipes[selected_id],
        permitted_refit_rows,
        label="locked-refit",
    )
    outcome = ScriptedRefitOutcome(
        status=ScriptedRefitStatus.COMPLETED,
        candidate_id=selected_id,
        recipe_digest=recipes[selected_id],
        training_rows=permitted_refit_rows,
        artifact=refit_artifact,
        reason_code="SCRIPTED_REFIT_COMPLETED",
    )
    terminal_evidence = TerminalEvidence(
        artifact_digest=refit_artifact.digest,
        terminal_partition_digest=preregistration.partition(EvaluationScope.TERMINAL).digest,
        terminal_row_set_digest=terminal_rows.digest,
        terminal_ordered_row_digest=terminal_order.digest,
        metric_digest=task.metric.digest,
        prediction_block_digest=digest("terminal-prediction-block"),
        reported_score=0.42,
    )
    request = Gate3ScriptedRequest(
        run_id=run_id,
        preregistration=preregistration,
        shortlist=shortlist,
        promotion_evidence=evidence,
        refit_outcome=outcome,
        recovery_artifact=None,
        terminal_evidence=terminal_evidence,
        output_root=str(output_root),
        code_identity="gate3-scripted-static-tests",
    )
    authorization = ExecutionAuthorization.implementation_only(
        authorization_id=f"auth_v6_gate3_{challenger_count}",
        declared_run_id=run_id,
        scope_digest=request.scope_digest,
    )
    return Gate3Fixture(
        request=request,
        authorization=authorization,
        preregistration=preregistration,
        shortlist=shortlist,
        evidence=evidence,
        prefit_artifacts=prefit_artifacts,
        refit_artifact=refit_artifact,
    )


def receipt_store(output_root: Path, fixture: Gate3Fixture) -> ProtectedReceiptStore:
    return ProtectedReceiptStore(
        output_root / fixture.request.run_id,
        run_id=fixture.request.run_id,
    )
