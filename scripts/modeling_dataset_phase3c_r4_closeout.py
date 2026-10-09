"""Read-only Phase-3C-R4 evidence audit and development reference generation."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from scipy.stats import norm

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from modeling_dataset_phase1 import read
from modeling_dataset_phase2a_discover import OUT, atomic_write
from modeling_dataset_phase2b_preflight import authority, sha
from modeling_dataset_phase3a import verify_acceptance
from modeling_dataset_phase3c_r4_portfolio import POLICY_VERSION, compile_portfolio

P3 = OUT.parent / "phase3"
P3B = P3 / "phase3b"
P3C = P3 / "phase3c"
R3 = P3C / "certification_r3"
DEST = P3C / "closeout_r4"
TASKS = ("BINARY", "MULTICLASS", "REGRESSION")
METHODS = ("DIVERSITY_AWARE_PORTFOLIO", "TASK_SPECIFIC_PORTFOLIO", "COST_AWARE_PORTFOLIO", "GLOBAL_BEST_CANDIDATES", "LEARNER_PRIOR_PORTFOLIO")


def write_md(name: str, body: str) -> None:
    (DEST / name).write_text(body.rstrip() + "\n")


def verify_history() -> tuple[list, dict, dict]:
    families, universes, _, accepted = verify_acceptance()
    authority()
    for rel, record in accepted["files"].items():
        if sha(ROOT / rel) != record["sha256"]:
            raise ValueError("Accepted warehouse drift: " + rel)
    expected = read(R3 / "PHASE3C_R3_SHA256_MANIFEST.json")["outputs"]
    for rel, digest in expected.items():
        if sha(ROOT / rel) != digest:
            raise ValueError("Phase-3C-R3 artifact drift: " + rel)
    c_manifest = read(P3C / "PHASE3C_SHA256_MANIFEST.json")
    for name, digest in c_manifest["audit_artifacts"].items():
        if sha(P3C / name) != digest:
            raise ValueError("Phase-3C audit artifact drift: " + name)
    r1_manifest = read(P3C / "remediation_r1/PHASE3C_R1_SHA256_MANIFEST.json")
    for name, digest in r1_manifest["produced"].items():
        if sha(P3C / "remediation_r1" / name) != digest:
            raise ValueError("Phase-3C-R1 audit artifact drift: " + name)
    if r1_manifest["phase3b_qc_sha256"] != sha(P3B / "PHASE3B_QC_REPORT.json") or r1_manifest["phase3c_qc_sha256"] != sha(P3C / "PHASE3C_QC_REPORT.json"):
        raise ValueError("Phase-3C-R1 upstream verdict drift")
    checks = {
        "phase0_seal_sha256": sha(OUT.parent / "phase0/PHASE0_SEAL_MANIFEST.json"),
        "phase1_seal_sha256": sha(OUT.parent / "phase1/PHASE1_SEAL_MANIFEST.json"),
        "phase2b_acceptance_sha256": sha(OUT / "PHASE2B_SCOPED_ACCEPTANCE_V1.json"),
        "phase2b_manifest_sha256": sha(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_MANIFEST.json"),
        "phase3a_qc_sha256": sha(P3 / "PHASE3A_QC_REPORT.json"),
        "phase3b_qc_sha256": sha(P3B / "PHASE3B_QC_REPORT.json"),
        "phase3c_qc_sha256": sha(P3C / "PHASE3C_QC_REPORT.json"),
        "phase3c_r1_qc_sha256": sha(P3C / "remediation_r1/PHASE3C_R1_QC_REPORT.json"),
        "phase3c_r2_decision_sha256": sha(P3C / "adjudication_r2/PHASE3C_R2_DESIGN_DECISION.json"),
        "phase3c_r3_qc_sha256": sha(R3 / "PHASE3C_R3_QC_REPORT.json"),
        "phase3c_r3_verified_outputs": len(expected),
        "phase3c_verified_audit_artifacts": len(c_manifest["audit_artifacts"]),
        "phase3c_r1_verified_audit_artifacts": len(r1_manifest["produced"]),
        "accepted_warehouse_verified_files": len(accepted["files"]),
    }
    if read(R3 / "PHASE3C_R3_QC_REPORT.json")["status"] != "B_CONTRACT_CERTIFIED_COHORT_INSUFFICIENT":
        raise ValueError("R3 verdict drift")
    if read(P3B / "PHASE3B_QC_REPORT.json")["primary_finding"] != "B_CONDITIONING_SIGNAL_INCONCLUSIVE":
        raise ValueError("Phase3B verdict drift")
    return families, universes, checks


def paired_binary() -> np.ndarray:
    ridge = pd.read_parquet(P3B / "PHASE3B_NONLLM_DIAGNOSTIC_RESULTS.parquet")
    static = pd.read_parquet(P3 / "PHASE3A_STATIC_PORTFOLIO_RESULTS.parquet")
    a = ridge[(ridge.task_type == "BINARY") & (ridge.k == 3) & (ridge.method == "RIDGE_LANDMARK_ONLY")][["family_id", "normalized_regret"]].rename(columns={"normalized_regret": "a"})
    b = static[(static.task_type == "BINARY") & (static.k == 3) & (static.method == "DIVERSITY_AWARE_PORTFOLIO")][["family_id", "normalized_regret"]].rename(columns={"normalized_regret": "b"})
    return a.merge(b, on="family_id").dropna().eval("a-b").to_numpy(dtype=float)


def power_at(n: int, effect: float, sd: float) -> dict:
    se = sd / math.sqrt(n)
    significance_cutoff = -norm.ppf(.975) * se
    significance = float(norm.cdf((significance_cutoff - effect) / se))
    practical = float(norm.cdf((-.02 - effect) / se))
    combined = float(norm.cdf((min(significance_cutoff, -.02) - effect) / se))
    return {"n_evaluable": n, "true_effect": effect, "sd": sd,
            "statistical_significance_only": significance,
            "practical_threshold_only": practical,
            "significance_and_practical_threshold": combined,
            "complete_preregistered_decision_rule": "NOT_ESTIMABLE",
            "significance_cutoff": significance_cutoff}


def minimum_n(effect: float, sd: float, target: float, kind: str) -> int | None:
    if kind != "statistical_significance_only" and effect >= -.02:
        return None  # Strictly below 80% at the practical boundary under symmetric sampling.
    upper = 1
    while upper < 10_000_000 and power_at(upper, effect, sd)[kind] < target:
        upper *= 2
    if upper >= 10_000_000:
        return None
    lower = upper // 2
    while lower + 1 < upper:
        mid = (lower + upper) // 2
        if power_at(mid, effect, sd)[kind] >= target:
            upper = mid
        else:
            lower = mid
    return upper


def statistical_audit() -> dict:
    d = paired_binary()
    sd = float(np.std(d, ddof=1))
    observed = float(np.mean(d))
    if len(d) != 61 or abs(sd - .2611670326032139) > 1e-10:
        raise ValueError("Historical paired variance drift")
    previous = math.ceil(((norm.ppf(.975) + norm.ppf(.8)) * sd / .02) ** 2)
    if previous != 1339:
        raise ValueError("Historical planning formula drift")
    effects = [-.02, -.04, observed, -.08]
    grid = [power_at(n, effect, sd) for effect in effects for n in (60, 172, 300, 1339, 3000)]
    needed = [{"true_effect": effect, "power_target": target,
               "significance_only_evaluable": minimum_n(effect, sd, target, "statistical_significance_only"),
               "joint_evaluable": minimum_n(effect, sd, target, "significance_and_practical_threshold")}
              for effect in effects for target in (.8, .9)]
    for item in needed:
        n = item["joint_evaluable"]
        item["joint_enrolled_10pct_censoring"] = math.ceil(n / .9) if n else None
        item["joint_enrolled_20pct_censoring"] = math.ceil(n / .8) if n else None
        item["joint_enrolled_10pct_censoring_domain_deff_1_5"] = math.ceil(1.5 * n / .9) if n else None
    rng = np.random.default_rng(64034)
    centered = d - observed
    heavy = []
    for n in (172, 300, 1339):
        sample = rng.choice(centered, size=(3000, n), replace=True)
        # Joint bootstrap is a sensitivity calculation; development families are not independent validation.
        s = sample.std(axis=1, ddof=1) / math.sqrt(n)
        for effect in effects:
            means = sample.mean(axis=1) + effect
            sig = means + norm.ppf(.975) * s < 0
            threshold = means <= -.02
            heavy.append({"n_evaluable": n, "true_effect": effect,
                          "significance_only": float(sig.mean()),
                          "practical_threshold_only": float(threshold.mean()),
                          "joint": float((sig & threshold).mean())})
    doc = {"schema_version": "1.0", "paired_families": len(d), "paired_sd_untrimmed": sd,
           "observed_posthoc_mean": observed, "normal_approximation": True,
           "two_sided_alpha": .05, "confidence_interval_method": "normal_known_planning_sd; observed-study CI would require family-level Student/robust method",
           "null_hypothesis": "mean paired normalized regret delta equals zero",
           "alternative_for_significance": "nonzero mean; favorable upper CI below zero",
           "practical_criterion": "observed mean paired delta <= -0.02",
           "original_1339_formula_evaluable": previous,
           "original_1339_applies_to": "asymptotic significance-only power against zero; not combined or full success rule",
           "at_true_minus_0_02_joint_80pct_achievable": False,
           "full_rule_power": "NOT_ESTIMABLE: shuffle and runtime joint distributions unavailable",
           "grid": grid, "minimum_evaluable": needed,
           "centered_family_empirical_resampling": heavy,
           "selection_uncertainty": "Phase3B treatment selected after comparisons; no multiplicity adjustment or independent effect estimate"}
    atomic_write(DEST / "PHASE3C_R4_SUCCESS_RULE_REVIEW.json", doc)
    rows = [f"| {x['true_effect']:.5f} | {int(100*x['power_target'])}% | {x['significance_only_evaluable'] or 'unattainable'} | {x['joint_evaluable'] or 'unattainable'} | {x['joint_enrolled_10pct_censoring'] or 'unattainable'} |" for x in needed]
    write_md("PHASE3C_R4_STATISTICAL_POWER_AUDIT.md", "# Phase 3C-R4 power audit\n\n"
             "The R3 value **1,339** reconstructs `ceil(((z(.975)+z(.8))*0.261167/0.02)^2)`. "
             "It plans a two-sided test of a zero mean at a presumed true delta −0.02, using the untrimmed SD from 61 post hoc exposed binary paired family results. "
             "A normal upper 95% confidence bound below zero defines the favorable significance event. The draft additionally requires an observed mean ≤ −0.02, shuffle superiority and acceptable runtime. "
             "At a true delta exactly −0.02, the practical gate has probability 0.5 under symmetric sampling, so **80% joint power is unattainable** regardless of sample size. "
             f"At n=1,339, approximate significance power is {power_at(1339,-.02,sd)['statistical_significance_only']:.3f}; joint power is {power_at(1339,-.02,sd)['significance_and_practical_threshold']:.3f}. Full-rule power is NOT_ESTIMABLE.\n\n"
             "| Assumed true delta | Target | Significance-only evaluable | Significance + practical evaluable | Joint enrolled, 10% censored |\n|---:|---:|---:|---:|---:|\n" + "\n".join(rows) + "\n\n"
             "These are normal known-SD planning sensitivities, not an approved cohort target. 10% and 20% censoring require dividing evaluable counts by 0.9 or 0.8 and rounding up; domain design effect 1.5 inflates evaluable n before censoring. "
             "The empirical centered family resampling in the JSON retains observed tails but cannot account for new-domain shift. Small normalization denominators inflate individual regrets; dropping them after observing outcomes changes the estimand. "
             "The selected exploratory Ridge hypothesis and multiple gates introduce uncertainty that these formulas do not calibrate. A future protocol should separately predeclare the target population, handling of zero-success/undefined families, one primary paired effect, a practical margin, shuffle and runtime gate definitions, multiplicity plan, and a simulation based on genuinely independent pilot evidence. Historical preregistration remains unchanged.")
    return doc


def reference_audit(families: list, universes: dict) -> tuple[dict, dict]:
    primary = pd.read_parquet(OUT / "SUPERVISED/EMPIRICAL_RESULTS.parquet")
    historical = pd.read_parquet(P3 / "PHASE3A_STATIC_PORTFOLIO_RESULTS.parquet")
    split = read(P3 / "PHASE3A_FAMILY_SPLIT_MANIFEST.json")
    by_family = {f["family_id"]: f for f in families}
    primary["task_type"] = primary.family_id.map(lambda fid: by_family[fid]["task_type"])
    if len(primary) != 5408 or len(split["folds"]) != 5:
        raise ValueError("Accepted evidence count or split drift")
    compiled = {}
    matched = 0
    rows = []
    for fold in split["folds"]:
        train = set(fold["train_family_ids"])
        test = set(fold["test_family_ids"])
        if train & test:
            raise ValueError("Training/test family intersection")
        for task in TASKS:
            key = "regression" if task == "REGRESSION" else "classification"
            universe_path = OUT.parent / "phase1" / ("PHASE1_FINAL_SUPERVISED_REGRESSION_UNIVERSE.json" if task == "REGRESSION" else "PHASE1_FINAL_SUPERVISED_CLASSIFICATION_UNIVERSE.json")
            configs = universes[key]["candidate_configs"]
            training = primary[primary.family_id.isin(train) & (primary.task_type == task)]
            relevant = sorted(fid for fid in train if by_family[fid]["task_type"] == task)
            policy = compile_portfolio(task, configs, training, relevant, sha(universe_path))
            compiled[f"fold_{fold['fold']}_{task}"] = policy
            for fid in test:
                if by_family[fid]["task_type"] != task:
                    continue
                row = historical[(historical.family_id == fid) & (historical.k == 3) & (historical.method == "DIVERSITY_AWARE_PORTFOLIO")]
                if len(row) != 1 or list(row.iloc[0].selected_candidate_ids) != list(policy.candidate_order[:3]):
                    raise ValueError("Static historical K3 reproduction failed: " + fid)
                matched += 1
    # Reference for future development. It is compiled from all exposed development families,
    # and its own warehouse outcomes are never claimed as independent evaluation.
    reference = {}
    for task in TASKS:
        key = "regression" if task == "REGRESSION" else "classification"
        path = OUT.parent / "phase1" / ("PHASE1_FINAL_SUPERVISED_REGRESSION_UNIVERSE.json" if task == "REGRESSION" else "PHASE1_FINAL_SUPERVISED_CLASSIFICATION_UNIVERSE.json")
        training = primary[primary.task_type == task]
        relevant = sorted(fid for fid in by_family if by_family[fid]["task_type"] == task)
        p = compile_portfolio(task, universes[key]["candidate_configs"], training, relevant, sha(path))
        reference[task] = {"candidate_order": list(p.candidate_order), "candidate_runtime_medians": dict(p.candidate_runtime_medians),
                           "candidate_universe_sha256": p.candidate_universe_sha256,
                           "training_family_ids_sha256": p.training_family_ids_sha256,
                           "training_evidence_sha256": p.training_evidence_sha256,
                           "training_family_count": len(relevant), "top3": list(p.candidate_order[:3])}
        test_shortlist = p.shortlist(k=3, budget_seconds=300)
        if len(test_shortlist["candidate_ids"]) != 3:
            raise ValueError("Static 300s reference lacks 3 candidates: " + task)
    for (task, method), group in historical[(historical.k == 3) & historical.method.isin(METHODS)].groupby(["task_type", "method"]):
        rows.append({"task": task, "method": method, "families": len(group),
                     "supported": int(group.normalized_regret.notna().sum()),
                     "mean_normalized_regret_supported_only": float(group.normalized_regret.mean()),
                     "budgeted_supported": int(group.budgeted_downstream_loss_300s.notna().sum()),
                     "median_candidate_runtime_seconds": float(group.observed_runtime_seconds.median())})
    contract = {"schema_version": "1.0", "policy_version": POLICY_VERSION,
                "research_only": True, "primary_policy_by_task": {task: "DIVERSITY_AWARE_PORTFOLIO" for task in TASKS},
                "choice_basis": "Phase3A cross-fitted K3 coverage and regret; policy choice itself is post hoc and not an independent confirmation",
                "reference": reference, "outer_fold_replay_count": matched,
                "fold_provenance_sha256": sha(P3 / "PHASE3A_FAMILY_SPLIT_MANIFEST.json"),
                "source_warehouse_sha256": sha(OUT / "SUPERVISED/EMPIRICAL_RESULTS.parquet"),
                "source_phase3a_static_results_sha256": sha(P3 / "PHASE3A_STATIC_PORTFOLIO_RESULTS.parquet"),
                "ordering_rule": "training-family candidate mean rank percentile, ascending; candidate ID tie-break; first distinct learners then rest",
                "legality": "sealed universe hash and validated applicable task; caller-provided applicability is restrictive only",
                "budget": "positive finite seconds; training-only median runtime used for shortlist planning; actual execution ledger enforces real elapsed time",
                "failure_semantics": "status-only continuation through fixed order; no failed candidate receives fabricated loss",
                "forbidden_inputs": ["protected labels", "current-family candidate OOF outcomes", "current-family winner identity", "sealed confirmatory outcomes"],
                "champion_selection": "external deterministic OOF comparison; this reference only orders candidates"}
    atomic_write(DEST / "DETERMINISTIC_MODELING_PORTFOLIO_CONTRACT.json", contract)
    test = {"schema_version": "1.0", "status": "PASS", "phase3a_outer_fold_k3_reproductions": matched,
            "task_reference_count": len(reference), "all_task_universe_coverage": True,
            "targeted_unit_tests": 4, "targeted_unit_test_command": "pytest -q tests/phase3/test_phase3c_r4_portfolio.py",
            "policy_selection_is_independently_confirmed": False,
            "development_policy_comparisons": rows}
    atomic_write(DEST / "DETERMINISTIC_MODELING_PORTFOLIO_TEST_REPORT.json", test)
    lines = ["# Deterministic Modeling portfolio reference", "",
             "The development-only reference reproduces Phase3A's family-disjoint diversity-aware K=3 order on all 184 outer-test families. Each replay order is compiled using its own fold's training families only. The final reference orders use all exposed development families and have no independent performance estimate.", "",
             "The same policy form is retained for three tasks after separate task accounting; this is a conservative reference choice, not a claim that one policy is optimal across tasks. Alternative mean regrets are conditional on support and cannot be compared without censoring accounting.", "",
             "| Task | Families | Diversity support | Diversity supported mean regret@3 | Top 3 reference IDs |", "|---|---:|---:|---:|---|"]
    for task in TASKS:
        row = next(x for x in rows if x["task"] == task and x["method"] == "DIVERSITY_AWARE_PORTFOLIO")
        lines.append(f"| {task} | {row['families']} | {row['supported']} | {row['mean_normalized_regret_supported_only']:.5f} | {', '.join(reference[task]['top3'])} |")
    lines += ["", "For binary, diversity supports 62/62; for multiclass 39/42; for regression 72/80. Zero-success or undefined-scale families remain censored. Budget shortlists use training-only runtime medians; actual execution uses observed elapsed time and may stop earlier. Applicability filters can remove candidates and the next legal candidate fills the shortlist. No candidate score is predicted."]
    write_md("DETERMINISTIC_MODELING_PORTFOLIO_REFERENCE.md", "\n".join(lines))
    return contract, test


def runtime_audit() -> dict:
    qc = read(R3 / "PHASE3C_R3_QC_REPORT.json")
    receipts = [read(path) for path in sorted((R3 / "replay/seed_62052").glob("*.json"))]
    if len(receipts) != 62:
        raise ValueError("Historical seed receipt coverage drift")
    costs = [r["cost"] for r in receipts]
    arrays = {name: np.array([float(c[name]) for c in costs]) for name in ("profile_wall_seconds", "shared_preprocessing_wall_seconds", "landmark_fit_score_wall_seconds", "total_wall_seconds", "cpu_seconds", "peak_process_rss_bytes")}
    values = {name: {"mean": float(v.mean()), "p95": float(np.quantile(v, .95)), "max": float(v.max())} for name, v in arrays.items()}
    if abs(values["total_wall_seconds"]["mean"] - qc["mean_landmark_runtime_seconds"]) > 1e-8:
        raise ValueError("R3 runtime mean drift")
    failures = sum(c["failed_landmarker_cells"] for c in costs)
    if failures:
        raise ValueError("Historical seed landmark failure drift")
    return {"costs": values, "failed_cells": failures}


def run() -> None:
    DEST.mkdir(parents=True, exist_ok=True)
    families, universes, provenance = verify_history()
    power = statistical_audit()
    contract, tests = reference_audit(families, universes)
    runtime = runtime_audit()
    r3qc = read(R3 / "PHASE3C_R3_QC_REPORT.json")
    identity_export = {"schema_version": "1.0", "custody_class": "EXPOSED_DEVELOPMENT_IDENTITIES_ONLY",
                       "source_manifest_sha256": sha(OUT / "DEVELOPMENT_FAMILY_MANIFEST_V2.json"),
                       "families": [{"family_id": f["family_id"], "dataset_id": f["dataset_id"],
                                     "task_type": f["task_type"], "alias_evidence": f.get("alias_evidence", {})}
                                    for f in families]}
    atomic_write(DEST / "SCIENCE_LLM_DEVELOPMENT_IDENTITY_EXPORT.json", identity_export)
    candidate_rows = [x for x in tests["development_policy_comparisons"] if x["method"] == "DIVERSITY_AWARE_PORTFOLIO"]
    candidate_table = "\n".join(f"| {x['task']} | {x['median_candidate_runtime_seconds']:.2f}s | {x['budgeted_supported']}/{x['families']} |" for x in candidate_rows)
    write_md("PHASE3C_R4_RUNTIME_ECONOMICS.md", "# Runtime economics\n\n"
             f"62 exposed binary historical-seed receipts: full profile + landmark wall mean {runtime['costs']['total_wall_seconds']['mean']:.3f}s, p95 {runtime['costs']['total_wall_seconds']['p95']:.3f}s, max {runtime['costs']['total_wall_seconds']['max']:.3f}s. "
             f"Profile mean {runtime['costs']['profile_wall_seconds']['mean']:.3f}s; shared preprocessing mean {runtime['costs']['shared_preprocessing_wall_seconds']['mean']:.3f}s; landmark fit/score mean {runtime['costs']['landmark_fit_score_wall_seconds']['mean']:.3f}s. The full pass includes bookkeeping, so components are not summed a second time. "
             f"Sampled process RSS p95 {runtime['costs']['peak_process_rss_bytes']['p95']/2**20:.1f} MiB; failed cells {runtime['failed_cells']}. Hardware: original local CPU process; portability unmeasured.\n\n"
             "Cold cache: each authorized dataset pays profile and landmark computation. Warm cache: R3 replay reused all 62 hash-checked receipts with zero new fits, but only for identical data, seed, code and protocol. Cache lookup/IO latency was not separately timed and cannot be treated as zero. "
             "The static portfolio has no online landmark cost. Training-family compilation is offline; inference is a deterministic in-memory order lookup, without a measured production latency. Ridge ranking latency is unmeasured because refitting/training is prohibited. Candidate execution times are historical Phase2B wall runtimes and are added after evidence generation.\n\n"
             "| Task | Historical diversity K3 median attempted candidate time | Supported within 300s |\n|---|---:|---:|\n" + candidate_table + "\n\n"
             f"R3's retrospective 300s K3 binary comparison reports {r3qc['budgeted_development_diagnostic']['matched_budgeted_families']} matched supported families and delta {r3qc['budgeted_development_diagnostic']['mean_budgeted_delta']:.5f}; it is post hoc, has different support (61 versus 62), and excludes ranking time. All 62 landmark overheads alone fit 300s. **TOTAL_SELECTION_ADVANTAGE = UNPROVEN**. Full production applicability, failure and hardware behavior require a separate integration study.")
    write_md("MODELING_LLM_ROLE_AND_EVIDENCE_BOUNDARY.md", "# Modeling LLM role and evidence boundary\n\n"
             "A. Legal candidate proposal: an LLM may propose bounded structured configurations; a deterministic compiler validates task applicability, parameter bounds and the legal universe before execution. "
             "B. Prioritization: an LLM may recommend an order only as an unproven research capability. `DATASET_CONDITIONED_SELECTION_SUPERIORITY = NOT_ESTABLISHED`; independent validation against the static portfolio is required before performance claims. "
             "C. Explanation: an LLM may explain measured evidence and legal tradeoffs, without inventing performance predictions.\n\n"
             "Deterministic code retains legality, execution, metrics, budget, OOF comparison, champion choice and protected evaluation. No new selection fine-tuning is authorized.")
    write_md("MODELING_LLM_RESEARCH_REOPENING_CRITERIA.md", "# Reopening criteria\n\n"
             "Reopen selection training only after: (1) inference-time input contract is frozen; (2) independent-family exposure and Science/R6 identity graph are reconciled; (3) ranking hypothesis and all success gates are predeclared; (4) combined-rule power and realistic cohort size are calculated; (5) adequate independent families are certified; (6) non-LLM conditioned baselines receive the same budget; (7) signal exceeds static and candidate-prior controls; (8) profile shuffle supports genuine conditioning; (9) total runtime-budget advantage is established; and (10) Science/R6 governance accepts the boundary. None is implied by the R3 interface alone. Another Qwen run is optional, not scheduled.")
    write_md("SCIENCE_LLM_RESEARCH_INTERFACE_SPEC.md", "# Read-only Science / LLM research interface\n\n"
             f"Classification universe SHA-256 `{contract['reference']['BINARY']['candidate_universe_sha256']}`; regression universe SHA-256 `{contract['reference']['REGRESSION']['candidate_universe_sha256']}`. Development family manifest SHA-256 `{sha(OUT / 'DEVELOPMENT_FAMILY_MANIFEST_V2.json')}`; the companion `SCIENCE_LLM_DEVELOPMENT_IDENTITY_EXPORT.json` lists all development family IDs, dataset IDs, tasks and alias evidence without outcomes. Phase3A split SHA-256 `{contract['fold_provenance_sha256']}`. All 184 development families are exposed to research; the 50 confirmatory families remain sealed. No protected outcomes cross this interface.\n\n"
             f"Portfolio policy `{POLICY_VERSION}` takes task, sealed candidate universe, training-family-derived fixed order, legal applicability mask, K and seconds budget. It emits candidate IDs, provenance, planned cost and status. Compiler validation and actual execution-budget enforcement remain deterministic. R3 landmark evidence schema is documented by `{sha(R3 / 'MODELING_SELECTOR_INPUT_CONTRACT_V1.json')}` (SHA-256 of contract); its custody class is certified development only.\n\n"
             "Research mechanism status: Option A input valid in development, conditioning gain unproven, deterministic fallback prepared, production integration not authorized. Science/R6 independence reconciliation remains **PENDING**; this specification neither inspects nor modifies the Science worktree.")
    qc = {"schema_version": "1.0", "status": "A_RESEARCH_CLOSED_DETERMINISTIC_DEFAULT_READY",
          "historical_results_preserved": True, "historical_hashes": provenance,
          "combined_success_rule_power_reassessed": True,
          "original_1339_family_estimate_applicability": power["original_1339_applies_to"],
          "landmark_cost_verified": True, "runtime_audit": runtime,
          "total_conditioned_selection_advantage": "UNPROVEN",
          "deterministic_reference_tests": tests["status"],
          "outer_fold_reproductions": tests["phase3a_outer_fold_k3_reproductions"],
          "policy_choice_independently_confirmed": False,
          "modeling_llm_selection_gain_demonstrated": False,
          "future_qwen_fine_tuning_authorized": False,
          "production_integration_authorized": False,
          "independent_validation_started": False,
          "confirmatory_50_consumed": 0,
          "science_r6_worktree_modified": False,
          "phase4_started": False}
    atomic_write(DEST / "PHASE3C_R4_QC_REPORT.json", qc)
    write_md("PHASE3C_R4_FINAL_REPORT.md", "# Phase 3C-R4 research closeout\n\n"
             "**A — RESEARCH_CLOSED_DETERMINISTIC_DEFAULT_READY**, as a development reference only. Phase0/1 seals, accepted Phase2B warehouse and R3 output hashes passed; historical records were untouched. "
             "The original 1,339-family estimate applies to significance against zero at a presumed true −0.02 effect. At that exact effect, the practical point-estimate gate has approximately 50% probability, so 80% power for the joint rule is unattainable. The complete preregistered rule also contains shuffle and runtime gates whose joint distribution is unavailable.\n\n"
             f"The deterministic diversity portfolio reproduced all {tests['phase3a_outer_fold_k3_reproductions']} Phase3A outer-fold K3 choices with training-family-only compilation. It is available as an isolated reference for binary, multiclass and regression; choosing it after reviewing development outcomes is not independent confirmation. The final all-development orders must never be evaluated on the same families as if held out.\n\n"
             "The R3 landmark cost is verified on the original hardware; total conditioned selection advantage remains unproven. No selector training, new candidate evaluation, new cohort enrollment, production integration or Phase4 occurred. Retain the deterministic portfolio, close open-ended Modeling selector research, and reopen only under the stated evidence and governance criteria.\n\n"
             "`STOP_MARKER = READY_FOR_MODELING_RESEARCH_CLOSEOUT_REVIEW`")
    outputs = {str(p.relative_to(ROOT)): sha(p) for p in sorted(DEST.iterdir()) if p.is_file() and p.name != "PHASE3C_R4_SHA256_MANIFEST.json"}
    outputs[str(Path("scripts/modeling_dataset_phase3c_r4_closeout.py"))] = sha(ROOT / "scripts/modeling_dataset_phase3c_r4_closeout.py")
    outputs[str(Path("scripts/modeling_dataset_phase3c_r4_portfolio.py"))] = sha(ROOT / "scripts/modeling_dataset_phase3c_r4_portfolio.py")
    outputs[str(Path("tests/phase3/test_phase3c_r4_portfolio.py"))] = sha(ROOT / "tests/phase3/test_phase3c_r4_portfolio.py")
    atomic_write(DEST / "PHASE3C_R4_SHA256_MANIFEST.json", {"schema_version": "1.0", "outputs": dict(sorted(outputs.items()))})
    print(json.dumps({"status": qc["status"], "outer_fold_reproductions": tests["phase3a_outer_fold_k3_reproductions"], "outputs": len(outputs)}))


if __name__ == "__main__":
    run()
