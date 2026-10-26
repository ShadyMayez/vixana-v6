"""Regression tests for the real-shaped Core custody and scoring boundary."""
from __future__ import annotations

import hashlib
import unittest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import (
    EvaluationScope, FitLineage, PredictionBlock, PredictionKind, ProvenanceOrigin,
)
from backend.automl.v6.v6_mainline_contracts import V6MainlinePredictionExport
from tools.release_engineering.stage3_b0_authenticated_custody import (
    IndependentCoreScore, IndependentTruthCustody, REAL_TRUTH_PROVENANCE,
    SYNTHETIC_TRUTH_PROVENANCE, TRUTH_SCHEMA, build_core_execution_receipt,
    build_core_execution_failure_receipt,
    build_synthetic_terminal_receipt, reject_execution_promotion,
    validate_synthetic_terminal_receipt,
)
from tools.release_engineering.stage3_benchmark_dataset_evidence import (
    ADMISSION_CLAIM, DATASET_SCHEMA, SPLIT_CLAIM, SPLIT_SCHEMA,
    SYNTHETIC_DATASET, SYNTHETIC_SPLIT, DatasetAdmissionEvidence,
    EvaluationSplitEvidence,
)
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, NormalizedBudget, build_safe_b0_comparison_matrix,
    build_safe_b0_dry_run,
)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class AuthenticatedCustodyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        plan = build_safe_b0_dry_run(budget=NormalizedBudget(240, 1024, 2, 20261019, 24))
        cls.slot = next(s for s in build_safe_b0_comparison_matrix(plan)
                        if s.task.task_id == 168757 and s.comparator == "VIXANA_CORE")

    def export(self, worker="gate6_real_worker_child/1.0", values=None):
        rows = ("outer-0", "outer-1", "outer-2", "outer-3")
        values = values or ((.1, .9), (.9, .1), (.2, .8), (.8, .2))
        lineage = FitLineage(_sha("train"), _sha("pre"), _sha("fit"),
                             dataset_digest=_sha("dataset"), task_digest=_sha("task"),
                             random_seed=42, provenance_origin=ProvenanceOrigin.DETERMINISTIC)
        block = PredictionBlock(
            block_id="terminal-block", row_ids=rows,
            values=values,
            class_order=("good", "bad"), completeness_mask=(True,) * 4,
            evaluation_scope=EvaluationScope.TERMINAL, fit_lineage=lineage,
            prediction_kind=PredictionKind.PROBABILITY, partition_id="outer",
            fold_id="fold-0", learner_id="core", provenance_origin=ProvenanceOrigin.MODEL,
        )
        return V6MainlinePredictionExport(
            block=block, task_id="168757", comparator="VIXANA_CORE", metric_id="roc_auc",
            positive_class="bad", finalist_id="finalist", planned_fit_id="finalist_refit_eval",
            authorization_digest=_sha("authorization"), commitment_digest=_sha("commitment"),
            started_receipt_digest=_sha("started"), finished_receipt_digest=_sha("finished"),
            resource_observation_digest=_sha("resource"), prediction_artifact_sha256=_sha("pred"),
            model_artifact_sha256=_sha("model"), input_bundle_sha256=_sha("input"),
            training_row_ids_digest=_sha("train-rows"), evaluation_row_ids_digest=canonical_digest(rows),
            worker_identity=worker, os_boundary_observation_digest=_sha("os"),
        )

    def dataset_split(self, *, real=False):
        rows = ["train-0", "valid-0", "outer-0", "outer-1", "outer-2", "outer-3"]
        task = self.slot.task
        dataset_payload = {
            "schema": DATASET_SCHEMA, "task": task.primitive(),
            "status": ADMISSION_CLAIM if real else SYNTHETIC_DATASET,
            "source_provenance": "OpenML" if real else "SYNTHETIC_FIXTURE",
            "source_provenance_ref": _sha("openml-source") if real else None,
            "content_sha256": _sha("content"), "rights_license_ref": _sha("rights") if real else None,
            "admission_decision_ref": _sha("decision") if real else None,
            "admission_authority_ref": _sha("authority") if real else None,
            "schema_digest": canonical_digest({"column_ids": ["feature", task.target], "target": task.target}),
            "row_ids": rows, "row_ids_digest": canonical_digest(rows), "column_ids": ["feature", task.target],
        }
        dataset = DatasetAdmissionEvidence(dataset_payload, task)
        split_payload = {
            "schema": SPLIT_SCHEMA, "task": task.primitive(), "dataset_digest": dataset.digest,
            "plan_digest": self.slot.plan_digest, "split_id": task.split_id, "seed": self.slot.budget.seed,
            "strategy_version": "explicit-registered-folds/1", "strategy_reference": _sha("split") if real else None,
            "status": SPLIT_CLAIM if real else SYNTHETIC_SPLIT,
            "folds": [{"fold_id": "fold-0", "train_rows": ["train-0"],
                       "validation_rows": ["valid-0"], "outer_evaluation_rows": rows[2:],
                       "preprocessing_fit_rows": ["train-0"], "candidate_selection_rows": ["train-0", "valid-0"]}],
        }
        return dataset, EvaluationSplitEvidence(split_payload, self.slot, dataset, expected_fold_ids=("fold-0",))

    def truth(self, export, *, synthetic=True, dataset_digest=None, split_digest=None):
        ids = list(export.block.row_ids)
        return IndependentTruthCustody({
            "schema": TRUTH_SCHEMA, "export_digest": export.digest, "task_id": "168757",
            "metric": "roc_auc", "row_ids": ids, "row_ids_digest": canonical_digest(ids),
            "labels": ["bad", "good", "bad", "good"], "class_order": ["good", "bad"],
            "positive_class": "bad", "dataset_admission_digest": dataset_digest or _sha("dataset-admission"),
            "split_manifest_digest": split_digest or _sha("split-manifest"),
            "official_split_digest": split_digest or _sha("split-manifest"),
            "repeat": 0, "fold": 0,
            "registered_authorization_digest": export.authorization_digest,
            "registered_experiment_digest": export.commitment_digest,
            "custody_authority_digest": _sha("custody-authority"),
            "custody_receipt_digest": _sha("custody-receipt"),
            "provenance": SYNTHETIC_TRUTH_PROVENANCE if synthetic else REAL_TRUTH_PROVENANCE,
            "verification_status": "STRUCTURAL_ONLY" if synthetic else "CUSTODIAN_RECEIPT_UNVERIFIED",
            "physical_fit_authority": 0,
        }, export)

    def test_synthetic_custody_score_and_terminal_receipt(self):
        export = self.export()
        truth = self.truth(export)
        score = IndependentCoreScore(export, truth, self.slot)
        self.assertEqual(score.score, 1.0)
        receipt = build_synthetic_terminal_receipt(score, truth, export, self.slot)
        self.assertEqual(receipt["outcome"], "SUCCESS")
        self.assertEqual(receipt["provenance"], "SYNTHETIC_FIXTURE")
        self.assertEqual(receipt["physical_fit_authority"], 0)
        self.assertEqual(validate_synthetic_terminal_receipt(receipt, score, truth, export, self.slot), receipt)
        replay = dict(receipt)
        replay["export_digest"] = self.export(worker="other-fixture/1").digest
        with self.assertRaisesRegex(BenchmarkContractError, "custody chain"):
            validate_synthetic_terminal_receipt(replay, score, truth, export, self.slot)

    def test_synthetic_truth_cannot_be_promoted(self):
        truth = self.truth(self.export())
        with self.assertRaisesRegex(BenchmarkContractError, "cannot be promoted"):
            reject_execution_promotion(truth)

    def test_real_receipt_requires_real_admission_and_split(self):
        export = self.export()
        dataset, split = self.dataset_split(real=False)
        truth = self.truth(export, synthetic=False, dataset_digest=dataset.digest, split_digest=split.digest)
        score = IndependentCoreScore(export, truth, self.slot)
        with self.assertRaisesRegex(BenchmarkContractError, "admitted dataset"):
            build_core_execution_receipt(score, truth, export, self.slot, dataset, split)

    def test_real_shaped_receipt_is_unverified_execution_claim(self):
        export = self.export()
        dataset, split = self.dataset_split(real=True)
        truth = self.truth(export, synthetic=False, dataset_digest=dataset.digest, split_digest=split.digest)
        score = IndependentCoreScore(export, truth, self.slot)
        receipt = build_core_execution_receipt(score, truth, export, self.slot, dataset, split)
        self.assertEqual(receipt.primitive()["provenance"], "EXECUTION_CLAIM_UNVERIFIED")
        self.assertEqual(receipt.evidence_status, "EXECUTION_CLAIM_UNVERIFIED")
        self.assertEqual(receipt.primitive()["score"], 1.0)

    def test_real_failure_receipt_has_no_score_or_prediction_claim(self):
        export = self.export()
        dataset, split = self.dataset_split(real=True)
        receipt = build_core_execution_failure_receipt(
            export, self.slot, dataset, split, outcome="TIMEOUT", detail="slot watchdog expired")
        record = receipt.primitive()
        self.assertEqual(record["outcome"], "TIMEOUT")
        self.assertIsNone(record["score"])
        self.assertIsNone(record["evidence"]["predictions"])
        self.assertEqual(receipt.evidence_status, "EXECUTION_CLAIM_UNVERIFIED")

    def test_invalid_provenance_split_and_class_order_are_rejected(self):
        export = self.export()
        invalid = self.truth(export).primitive()
        invalid["provenance"] = "SIGNED_BY_UNKNOWN"
        with self.assertRaisesRegex(BenchmarkContractError, "provenance"):
            IndependentTruthCustody(invalid, export)
        wrong_class = self.truth(export).primitive()
        wrong_class["class_order"] = ["bad", "good"]
        with self.assertRaisesRegex(BenchmarkContractError, "class order"):
            IndependentTruthCustody(wrong_class, export)
        dataset, split = self.dataset_split(real=True)
        real_truth = self.truth(export, synthetic=False,
                                dataset_digest=dataset.digest, split_digest=_sha("other-split"))
        score = IndependentCoreScore(export, real_truth, self.slot)
        with self.assertRaisesRegex(BenchmarkContractError, "detached"):
            build_core_execution_receipt(score, real_truth, export, self.slot, dataset, split)

    def test_invalid_probability_missing_custody_and_incomplete_receipt_are_rejected(self):
        invalid_export = self.export(values=((.1, 1.2), (.9, .1), (.2, .8), (.8, .2)))
        with self.assertRaisesRegex(BenchmarkContractError, "probabilities"):
            IndependentCoreScore(invalid_export, self.truth(invalid_export), self.slot)
        unnormalized = self.export(values=((.3, .3), (.9, .1), (.2, .8), (.8, .2)))
        with self.assertRaisesRegex(BenchmarkContractError, "normalized"):
            IndependentCoreScore(unnormalized, self.truth(unnormalized), self.slot)
        missing_auth = self.truth(self.export()).primitive()
        missing_auth["custody_authority_digest"] = None
        with self.assertRaisesRegex(BenchmarkContractError, "custody_authority_digest"):
            IndependentTruthCustody(missing_auth, self.export())
        export = self.export()
        score = IndependentCoreScore(export, self.truth(export), self.slot)
        receipt = build_synthetic_terminal_receipt(score, self.truth(export), export, self.slot)
        receipt.pop("score_digest")
        with self.assertRaisesRegex(BenchmarkContractError, "exact fields"):
            validate_synthetic_terminal_receipt(receipt, score, self.truth(export), export, self.slot)

    def test_row_substitution_and_worker_identity_are_rejected(self):
        export = self.export(worker="test-fixture-worker/1")
        valid = self.truth(export).primitive()
        valid["row_ids"] = ["substituted", *valid["row_ids"][1:]]
        valid["row_ids_digest"] = canonical_digest(valid["row_ids"])
        with self.assertRaisesRegex(Exception, "row identities"):
            IndependentTruthCustody(valid, export)
        with self.assertRaisesRegex(BenchmarkContractError, "worker identity"):
            real_export = self.export(worker="test-fixture-worker/1")
            real_truth = self.truth(real_export, synthetic=False,
                                    dataset_digest=self.dataset_split(real=True)[0].digest,
                                    split_digest=self.dataset_split(real=True)[1].digest)
            score = IndependentCoreScore(real_export, real_truth, self.slot)
            ds, sp = self.dataset_split(real=True)
            build_core_execution_receipt(score, real_truth, real_export, self.slot, ds, sp)


if __name__ == "__main__":
    unittest.main()
