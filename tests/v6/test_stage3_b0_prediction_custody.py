"""No-fit B0 prediction custody, scoring, and receipt integration."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import unittest

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_b0_comparator_configs import (
    BenchmarkComparatorConfiguration, proposed_slot_configuration_payload,
)
from tools.release_engineering.stage3_b0_core_adapter import CoreB0AdapterContract
from tools.release_engineering.stage3_b0_core_scopes import VerifiedCoreScope
from tools.release_engineering.stage3_b0_dependency_evidence import (
    DependencyEnvironmentBinding, ENVIRONMENT_DIGESTS, VerifiedDependencyEnvironment,
)
from tools.release_engineering.stage3_b0_prediction_custody import (
    HeldOutTruthEvidence, IndependentMetricEvidence, PredictionEvidence,
    ReportedScoreComparison, RUNNER_DIGESTS, SyntheticCustodyContext,
    bind_synthetic_recomputation_receipt, proposed_artifact_payload,
)
from tools.release_engineering.stage3_benchmark_dataset_evidence import (
    DATASET_SCHEMA, SPLIT_SCHEMA, SYNTHETIC_DATASET, SYNTHETIC_SPLIT,
    DatasetAdmissionEvidence, EvaluationSplitEvidence,
)
from tools.release_engineering.stage3_benchmark_objectives import (
    BenchmarkObjectiveBinding, proposed_objective_payload,
)
from tools.release_engineering.stage3_benchmark_protocol import (
    BenchmarkProtocolDraft, proposed_b0_protocol_payload,
)
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, NormalizedBudget, build_safe_b0_comparison_matrix,
    build_safe_b0_dry_run,
)
from tools.release_engineering.stage3_benchmark_receipts import (
    EVIDENCE_KEYS, RECEIPT_SCHEMA, RECEIPT_SCHEMA_V2, SYNTHETIC,
    ValidatedBenchmarkResultReceipt,
)
from tools.release_engineering.stage3_official_split_evidence import pinned_official_splits

ROOT = Path(__file__).resolve().parents[2]
WHEELS = ROOT / "artifacts/stage3_b0_dependency_closure/wheels"
CORE_SOURCE = ROOT / "docs/benchmark/stage3_b0_environments/core"


class PredictionCustodyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = build_safe_b0_dry_run(budget=NormalizedBudget(240, 1024, 2, 20261019, 24))
        cls.protocol = BenchmarkProtocolDraft(proposed_b0_protocol_payload(cls.plan), cls.plan)
        cls.slots = build_safe_b0_comparison_matrix(cls.plan)

    def bound(self, task_id=168757, comparator="VIXANA_CORE", core_adapter=None):
        slot = next(s for s in self.slots if s.task.task_id == task_id and s.comparator == comparator)
        objective = BenchmarkObjectiveBinding(proposed_objective_payload(self.protocol, slot), self.protocol, slot)
        config = BenchmarkComparatorConfiguration(
            proposed_slot_configuration_payload(objective, self.protocol, slot),
            objective, self.protocol, slot)
        row_ids = ["train-0", "valid-0", "outer-0", "outer-1", "outer-2", "outer-3"]
        columns = ["feature", slot.task.target]
        dataset = DatasetAdmissionEvidence({
            "schema": DATASET_SCHEMA, "task": slot.task.primitive(),
            "status": SYNTHETIC_DATASET, "source_provenance": "SYNTHETIC_FIXTURE",
            "source_provenance_ref": None,
            "content_sha256": hashlib.sha256(f"synthetic-{task_id}".encode()).hexdigest(),
            "rights_license_ref": None, "admission_decision_ref": None,
            "admission_authority_ref": None,
            "schema_digest": canonical_digest({"column_ids": columns, "target": slot.task.target}),
            "row_ids": row_ids, "row_ids_digest": canonical_digest(row_ids),
            "column_ids": columns,
        }, slot.task)
        split = EvaluationSplitEvidence({
            "schema": SPLIT_SCHEMA, "task": slot.task.primitive(),
            "dataset_digest": dataset.digest, "plan_digest": slot.plan_digest,
            "split_id": slot.task.split_id, "seed": slot.budget.seed,
            "strategy_version": "synthetic-explicit-folds/1", "strategy_reference": None,
            "status": SYNTHETIC_SPLIT,
            "folds": [{"fold_id": "synthetic-fold-0", "train_rows": ["train-0"],
                       "validation_rows": ["valid-0"],
                       "outer_evaluation_rows": row_ids[2:],
                       "preprocessing_fit_rows": ["train-0"],
                       "candidate_selection_rows": ["train-0", "valid-0"]}],
        }, slot, dataset, expected_fold_ids=("synthetic-fold-0",))
        context = SyntheticCustodyContext(
            self.protocol, slot, objective, config, dataset, split,
            fold_id="synthetic-fold-0", repeat=0, fold=0,
            environment_digest=ENVIRONMENT_DIGESTS[comparator],
            runner_digest=RUNNER_DIGESTS[comparator], core_adapter=core_adapter)
        return slot, objective, config, dataset, split, context

    def artifacts(self, context, targets, predictions, classes, positive=None, kind="CLASS_PROBABILITIES"):
        ids = context.primitive()["outer_evaluation_rows"]
        truth_raw = proposed_artifact_payload(
            context, rows=[{"row_id": i, "value": v} for i, v in zip(ids, targets, strict=True)],
            class_order=classes, positive_class=positive)
        pred_raw = proposed_artifact_payload(
            context, rows=[{"row_id": i, "values": v} for i, v in zip(ids, predictions, strict=True)],
            class_order=classes, positive_class=positive, prediction_kind=kind)
        return truth_raw, pred_raw

    def scored(self, task_id=168757, comparator="VIXANA_CORE", *, tied=False):
        slot, obj, config, ds, split, ctx = self.bound(task_id, comparator)
        if task_id == 168757:
            truth, pred = self.artifacts(ctx, ["neg", "pos", "neg", "pos"],
                                         [[.5], [.5], [.1], [.9]] if tied else
                                         [[.1], [.9], [.2], [.8]],
                                         ["neg", "pos"], "pos", "BINARY_SCORE")
            expected = .875 if tied else 1.0
        elif task_id == 7593:
            truth, pred = self.artifacts(ctx, ["a", "b", "c", "a"],
                                         [[.8, .1, .1], [.1, .7, .2],
                                          [.2, .2, .6], [.5, .25, .25]],
                                         ["a", "b", "c"])
            expected = -sum(map(math.log, [.8, .7, .6, .5])) / 4
        else:
            truth, pred = self.artifacts(ctx, [1, 3, 5, 7],
                                         [[2], [5], [4], [8]], [], None, "SCALAR")
            expected = 1.25
        te = HeldOutTruthEvidence(truth, ctx)
        pe = PredictionEvidence(pred, ctx)
        metric = IndependentMetricEvidence(ctx, pe, te, claimed_metric=slot.task.metric,
                                           claimed_direction=ctx.primitive()["direction"])
        return (slot, obj, config, ds, split, ctx, truth, pred, te, pe, metric, expected)

    def receipt(self, slot, ds, split, schema=RECEIPT_SCHEMA_V2):
        raw = {"schema": schema, "plan_digest": slot.plan_digest,
               "slot_digest": slot.digest, "slot": slot.primitive(),
               "metric": slot.task.metric,
               "metric_direction": "MAXIMIZE" if slot.task.metric == "roc_auc" else "MINIMIZE",
               "outcome": "INCOMPLETE_EVIDENCE", "score": None,
               "failure_detail": "synthetic source calculation without execution evidence",
               "provenance": SYNTHETIC, "evidence": dict.fromkeys(EVIDENCE_KEYS)}
        if schema == RECEIPT_SCHEMA_V2:
            raw["development_evidence"] = {"dataset_admission": ds.digest,
                                           "split_manifest": split.digest}
        return raw

    def compare(self, ctx, metric, score=None, representation="RAW_SCIENTIFIC", outcome="SUCCESS"):
        return ReportedScoreComparison(ctx, metric, reported_metric=ctx.primitive()["metric"],
                                       reported_direction=ctx.primitive()["direction"],
                                       reported_score=score, representation=representation,
                                       reported_outcome=outcome)

    def test_three_metrics_and_complete_synthetic_receipt_chain(self):
        for task_id in (168757, 7593, 362423):
            with self.subTest(task_id=task_id):
                slot, _, _, ds, split, ctx, _, _, te, pe, metric, expected = self.scored(task_id)
                self.assertAlmostEqual(metric.score, expected, places=14)
                self.assertEqual(ctx.primitive()["official_fold_correspondence"],
                                 "NOT_ESTABLISHED_SYNTHETIC_FIXTURE")
                self.assertEqual(ctx.primitive()["physical_fit_authority"], 0)
                comparison = self.compare(ctx, metric, score=expected)
                self.assertEqual(comparison.status, "MATCH_WITH_PROPOSED_NUMERIC_POLICY")
                trace = bind_synthetic_recomputation_receipt(
                    ctx, pe, te, metric, comparison, self.receipt(slot, ds, split), slot, ds, split)
                self.assertEqual(trace["metric_evidence_digest"], metric.digest)
                self.assertEqual(trace["status"], "SYNTHETIC_SOURCE_TEST_ONLY_RUNTIME_UNVERIFIED")
                self.assertIsNone(self.receipt(slot, ds, split)["score"])

    def test_auc_ties_probability_semantics_and_single_class(self):
        *_, ctx, truth, pred, te, pe, metric, expected = self.scored(168757, tied=True)
        self.assertEqual(metric.score, .875)
        self.assertEqual(expected, .875)
        probabilities = deepcopy(pred)
        probabilities["prediction_kind"] = "CLASS_PROBABILITIES"
        for row in probabilities["rows"]:
            score = row["values"][0]
            row["values"] = [1 - score, score]
        probabilities["artifact_digest"] = canonical_digest(probabilities["rows"])
        self.assertEqual(IndependentMetricEvidence(
            ctx, PredictionEvidence(probabilities, ctx), te,
            claimed_metric="roc_auc", claimed_direction="MAXIMIZE").score, .875)
        single = deepcopy(truth)
        for row in single["rows"]:
            row["value"] = "neg"
        single["artifact_digest"] = canonical_digest(single["rows"])
        with self.assertRaisesRegex(BenchmarkContractError, "single-class"):
            IndependentMetricEvidence(ctx, pe, HeldOutTruthEvidence(single, ctx),
                                      claimed_metric="roc_auc", claimed_direction="MAXIMIZE")

    def test_log_loss_zero_floor_and_explicit_amlb_sign(self):
        _, _, _, _, _, ctx, truth, pred, te, _, metric, expected = self.scored(7593)
        zero = deepcopy(pred)
        zero["rows"][0]["values"] = [0, .5, .5]
        zero["artifact_digest"] = canonical_digest(zero["rows"])
        result = IndependentMetricEvidence(ctx, PredictionEvidence(zero, ctx), te,
                                           claimed_metric="log_loss", claimed_direction="MINIMIZE")
        self.assertAlmostEqual(result.score,
                               (-math.log(1e-15) - sum(map(math.log, [.7, .6, .5]))) / 4)
        self.assertGreater(result.score, expected)
        rf = self.scored(7593, "TUNED_RF")
        rf_ctx, rf_metric = rf[5], rf[10]
        self.assertEqual(rf_ctx.primitive()["runner_metric_argument"], "neg_log_loss")
        match = self.compare(rf_ctx, rf_metric, -rf_metric.score, "AMLB_NEGATED_OPTIMIZATION")
        self.assertEqual(match.status, "MATCH_WITH_PROPOSED_NUMERIC_POLICY")
        self.assertAlmostEqual(match.primitive()["normalized_reported_score"], rf_metric.score)
        for score in (rf_metric.score, 0.1):
            with self.subTest(score=score), self.assertRaises(BenchmarkContractError):
                self.compare(rf_ctx, rf_metric, score, "AMLB_NEGATED_OPTIMIZATION")
        with self.assertRaises(BenchmarkContractError):
            self.compare(ctx, metric, -metric.score, "AMLB_NEGATED_OPTIMIZATION")

    def test_mae_is_not_rmse_and_wrong_reported_scores_disagree(self):
        _, _, _, _, _, ctx, _, _, _, _, metric, _ = self.scored(362423)
        rmse = math.sqrt(7 / 4)
        self.assertEqual(metric.score, 1.25)
        self.assertNotEqual(metric.score, rmse)
        self.assertEqual(self.compare(ctx, metric, rmse).status, "DISAGREEMENT")
        self.assertEqual(self.compare(ctx, metric, None, "MISSING").status, "MISSING_REPORTED_SCORE")
        for bad in (float("nan"), float("inf"), -1):
            with self.subTest(bad=bad), self.assertRaises(BenchmarkContractError):
                self.compare(ctx, metric, bad)
        for outcome in ("FAILURE", "TIMEOUT", "INCOMPLETE_EVIDENCE"):
            with self.subTest(outcome=outcome), self.assertRaises(BenchmarkContractError):
                self.compare(ctx, metric, 0, outcome=outcome)
        _, _, _, _, _, ctx, truth, pred, _, _, _, _ = self.scored(362423)
        for row in truth["rows"]:
            row["value"] = 1e308
        for row in pred["rows"]:
            row["values"] = [-1e308]
        truth["artifact_digest"] = canonical_digest(truth["rows"])
        pred["artifact_digest"] = canonical_digest(pred["rows"])
        with self.assertRaises(BenchmarkContractError):
            IndependentMetricEvidence(ctx, PredictionEvidence(pred, ctx),
                                      HeldOutTruthEvidence(truth, ctx),
                                      claimed_metric="mean_absolute_error",
                                      claimed_direction="MINIMIZE")

    def test_adversarial_artifact_identity_rows_digests_and_provenance(self):
        _, _, _, _, _, ctx, truth, pred, _, _, _, _ = self.scored()
        cases = [
            ("wrong task", "task_digest", "0" * 64),
            ("wrong dataset", "dataset_digest", "0" * 64),
            ("wrong split", "split_digest", "0" * 64),
            ("wrong slot", "slot_digest", "0" * 64),
            ("wrong config", "configuration_digest", "0" * 64),
            ("wrong environment", "environment_digest", "0" * 64),
            ("wrong runner", "runner_digest", "0" * 64),
            ("wrong metric", "metric", "log_loss"),
            ("wrong direction", "direction", "MINIMIZE"),
            ("wrong fold", "fold", 1),
            ("wrong repeat", "repeat", 1),
            ("wrong partition", "partition_role", "TRAIN"),
            ("false provenance", "provenance", "GENUINE_OPENML"),
            ("false fit", "physical_fit_authority", 1),
            ("tampered digest", "artifact_digest", "0" * 64),
            ("tampered row digest", "row_ids_digest", "0" * 64),
        ]
        for label, key, value in cases:
            with self.subTest(label=label), self.assertRaises(BenchmarkContractError):
                bad = deepcopy(pred)
                bad[key] = value
                PredictionEvidence(bad, ctx)
        row_cases = [pred["row_ids"][::-1], pred["row_ids"][:-1],
                     pred["row_ids"] + ["outer-extra"],
                     [pred["row_ids"][0]] * 4,
                     ["train-0"] + pred["row_ids"][1:],
                     [["unhashable"]] + pred["row_ids"][1:]]
        for ids in row_cases:
            with self.subTest(ids=ids), self.assertRaises(BenchmarkContractError):
                bad = deepcopy(pred)
                bad["row_ids"] = ids
                bad["row_ids_digest"] = canonical_digest(ids)
                PredictionEvidence(bad, ctx)
        for raw in (truth, pred):
            with self.subTest(kind=raw["schema"]), self.assertRaises(BenchmarkContractError):
                bad = deepcopy(raw)
                bad["artifact_digest"] = "0" * 64
                (HeldOutTruthEvidence if raw is truth else PredictionEvidence)(bad, ctx)

    def test_shape_classes_nonfinite_and_truth_custody(self):
        for task_id in (168757, 7593, 362423):
            *_, ctx, truth, pred, te, pe, metric, _ = self.scored(task_id)
            with self.subTest(task=task_id):
                bad = deepcopy(pred)
                bad["rows"][0]["values"] = []
                bad["artifact_digest"] = canonical_digest(bad["rows"])
                with self.assertRaises(BenchmarkContractError):
                    PredictionEvidence(bad, ctx)
                for number in (float("nan"), float("inf")):
                    bad = deepcopy(pred)
                    bad["rows"][0]["values"][0] = number
                    with self.assertRaises(BenchmarkContractError):
                        PredictionEvidence(bad, ctx)
                for key in ("class_order", "positive_class"):
                    bad = deepcopy(pred)
                    bad[key] = ["substituted"] if key == "class_order" else "substituted"
                    with self.assertRaises(BenchmarkContractError):
                        IndependentMetricEvidence(
                            ctx, PredictionEvidence(bad, ctx), te,
                            claimed_metric=ctx.primitive()["metric"],
                            claimed_direction=ctx.primitive()["direction"])
                with self.assertRaises(BenchmarkContractError):
                    IndependentMetricEvidence(ctx, pe, te, claimed_metric="rmse",
                                              claimed_direction=ctx.primitive()["direction"])
                with self.assertRaises(BenchmarkContractError):
                    IndependentMetricEvidence(ctx, pe, te,
                                              claimed_metric=ctx.primitive()["metric"],
                                              claimed_direction="MAXIMIZE" if task_id != 168757 else "MINIMIZE")
        _, _, _, _, _, ctx, truth, pred, _, _, _, _ = self.scored(7593)
        for new_values in ([.5, .5], [.25, .25, .25, .25], [.5, .4, .2], [-.1, .5, .6]):
            with self.subTest(values=new_values), self.assertRaises(BenchmarkContractError):
                bad = deepcopy(pred)
                bad["rows"][0]["values"] = new_values
                bad["artifact_digest"] = canonical_digest(bad["rows"])
                PredictionEvidence(bad, ctx)
        for classes in (["a", "c", "b"], ["a", "b", "b"], ["a", "b"], ["a", "b", "c", "d"]):
            with self.subTest(classes=classes), self.assertRaises(BenchmarkContractError):
                bad = deepcopy(pred)
                bad["class_order"] = classes
                PredictionEvidence(bad, ctx) if len(classes) != 3 else IndependentMetricEvidence(
                    ctx, PredictionEvidence(bad, ctx), HeldOutTruthEvidence(truth, ctx),
                    claimed_metric="log_loss", claimed_direction="MINIMIZE")
        bad = deepcopy(truth)
        bad["rows"][0]["value"] = "unknown"
        bad["artifact_digest"] = canonical_digest(bad["rows"])
        with self.assertRaises(BenchmarkContractError):
            HeldOutTruthEvidence(bad, ctx)

    def test_comparison_identity_receipt_v1_v2_and_immutable_snapshots(self):
        slot, _, _, ds, split, ctx, truth, pred, te, pe, metric, _ = self.scored()
        old_pred_digest = pe.digest
        pred["rows"][0]["values"][0] = .99
        pe.primitive()["rows"][0]["values"][0] = .77
        self.assertEqual(pe.digest, old_pred_digest)
        self.assertEqual(pe.primitive()["rows"][0]["values"][0], .1)
        self.assertEqual(PredictionEvidence(pe.primitive(), ctx).digest, pe.digest)
        for args in ({"reported_metric": "rmse"}, {"reported_direction": "MINIMIZE"}):
            with self.subTest(args=args), self.assertRaises(BenchmarkContractError):
                ReportedScoreComparison(ctx, metric,
                                        reported_metric=args.get("reported_metric", "roc_auc"),
                                        reported_direction=args.get("reported_direction", "MAXIMIZE"),
                                        reported_score=1.0, representation="RAW_SCIENTIFIC")
        comparison = self.compare(ctx, metric, 1)
        for schema in (RECEIPT_SCHEMA, RECEIPT_SCHEMA_V2):
            raw = self.receipt(slot, ds, split, schema)
            receipt = ValidatedBenchmarkResultReceipt(raw, slot)
            self.assertEqual(receipt.primitive()["score"], None)
            if schema == RECEIPT_SCHEMA:
                with self.assertRaises(BenchmarkContractError):
                    bind_synthetic_recomputation_receipt(ctx, pe, te, metric, comparison,
                                                         raw, slot, ds, split)
            else:
                bind_synthetic_recomputation_receipt(ctx, pe, te, metric, comparison,
                                                     raw, slot, ds, split)
        raw = self.receipt(slot, ds, split)
        for key, value in (("score", 1), ("outcome", "SUCCESS"),
                           ("provenance", "EXECUTION_CLAIM_UNVERIFIED")):
            bad = deepcopy(raw)
            bad[key] = value
            with self.subTest(key=key), self.assertRaises(BenchmarkContractError):
                bind_synthetic_recomputation_receipt(ctx, pe, te, metric, comparison,
                                                     bad, slot, ds, split)
        bad = deepcopy(raw)
        bad["evidence"]["predictions"] = "0" * 64
        with self.assertRaises(BenchmarkContractError):
            bind_synthetic_recomputation_receipt(ctx, pe, te, metric, comparison,
                                                 bad, slot, ds, split)
        other = self.scored(7593)
        with self.assertRaises(BenchmarkContractError):
            bind_synthetic_recomputation_receipt(ctx, pe, te, other[10], comparison,
                                                 raw, slot, ds, split)

        changed_prediction = pe.primitive()
        changed_prediction["rows"][0]["values"] = [.2]
        changed_prediction["artifact_digest"] = canonical_digest(changed_prediction["rows"])
        substituted_pe = PredictionEvidence(changed_prediction, ctx)
        with self.assertRaises(BenchmarkContractError):
            bind_synthetic_recomputation_receipt(ctx, substituted_pe, te, metric, comparison,
                                                 raw, slot, ds, split)
        changed_truth = te.primitive()
        changed_truth["rows"][0]["value"] = "pos"
        changed_truth["artifact_digest"] = canonical_digest(changed_truth["rows"])
        substituted_te = HeldOutTruthEvidence(changed_truth, ctx)
        with self.assertRaises(BenchmarkContractError):
            bind_synthetic_recomputation_receipt(ctx, pe, substituted_te, metric, comparison,
                                                 raw, slot, ds, split)

    def test_context_rejects_wrong_fold_build_and_partition_parent(self):
        slot, objective, config, ds, split, ctx = self.bound()
        kwargs = {"fold_id": "synthetic-fold-0", "repeat": 0, "fold": 0,
                  "environment_digest": ENVIRONMENT_DIGESTS[slot.comparator],
                  "runner_digest": RUNNER_DIGESTS[slot.comparator]}
        for key, value in (("fold_id", "synthetic-fold-1"), ("fold", 1),
                           ("repeat", 1), ("environment_digest", "0" * 64),
                           ("runner_digest", "0" * 64)):
            with self.subTest(key=key), self.assertRaises(BenchmarkContractError):
                SyntheticCustodyContext(self.protocol, slot, objective, config, ds, split,
                                        **{**kwargs, key: value})
        other = self.bound(7593)
        with self.assertRaises(BenchmarkContractError):
            SyntheticCustodyContext(self.protocol, slot, objective, config, other[3],
                                    other[4], **kwargs)
        with self.assertRaises(BenchmarkContractError):
            SyntheticCustodyContext(self.protocol, slot, objective, other[2], ds,
                                    split, **kwargs)
        self.assertEqual(ctx.primitive()["training_rows_digest"], canonical_digest(["train-0"]))
        self.assertEqual(ctx.primitive()["inner_validation_rows_digest"], canonical_digest(["valid-0"]))

    @unittest.skipUnless(WHEELS.is_dir(), "ignored local wheel bytes unavailable")
    def test_core_adapter_and_official_reference_remain_distinct(self):
        slot = next(s for s in self.slots if s.task.task_id == 168757 and s.comparator == "VIXANA_CORE")
        objective = BenchmarkObjectiveBinding(proposed_objective_payload(self.protocol, slot), self.protocol, slot)
        config = BenchmarkComparatorConfiguration(
            proposed_slot_configuration_payload(objective, self.protocol, slot),
            objective, self.protocol, slot)
        env = VerifiedDependencyEnvironment(
            json.loads((CORE_SOURCE / "manifest.json").read_text()),
            input_path=CORE_SOURCE / "requirements.in", pylock_path=CORE_SOURCE / "pylock.toml",
            wheel_dir=WHEELS, metadata_dir=WHEELS.parent / "metadata")
        binding = DependencyEnvironmentBinding(env, config, objective, self.protocol, slot)
        scopes = []
        for scope in ("core_no_fit", "core_execution"):
            source = CORE_SOURCE.parent / scope
            scopes.append(VerifiedCoreScope(
                json.loads((source / "manifest.json").read_text()),
                input_path=source / "requirements.in", lock_path=source / "pylock.toml",
                wheel_dir=WHEELS, metadata_dir=WHEELS.parent / "metadata"))
        adapter = CoreB0AdapterContract(self.protocol, slot, objective, config, env, binding,
                                        pinned_official_splits()[168757], *scopes, fold=0)
        ctx = self.bound(168757, core_adapter=adapter)[5]
        record = ctx.primitive()
        self.assertEqual(record["core_adapter_digest"], adapter.digest)
        self.assertEqual(record["official_split_reference_digest"],
                         pinned_official_splits()[168757].digest)
        self.assertEqual(record["official_fold_correspondence"],
                         "NOT_ESTABLISHED_SYNTHETIC_FIXTURE")
        self.assertEqual(record["outer_evaluation_rows"],
                         ["outer-0", "outer-1", "outer-2", "outer-3"])
