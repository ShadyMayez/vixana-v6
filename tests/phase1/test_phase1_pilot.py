"""Phase-1 custody and reproducibility gates. No model fitting."""
import json
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import modeling_dataset_phase1 as phase1


class Phase1PilotEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pilot = phase1.read(phase1.PHASE1 / "PHASE1_PILOT_FAMILY_MANIFEST.json")
        cls.pool = phase1.read(phase1.PHASE1 / "PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json")
        cls.smoke = phase1.read(phase1.PHASE1 / "PHASE1_COST_SMOKE_REPORT.json")

    def test_phase0_authority_intact(self):
        phase1.verify_phase0()

    def test_pilot_is_distinct_and_excludes_reserve(self):
        reserve = phase1.read(phase1.PHASE0 / "CONFIRMATORY_50_FAMILY_MANIFEST.json")
        protected = {row["alias_cluster_id"] for row in reserve["families"]}
        clusters = [row["alias_cluster_id"] for row in self.pilot["families"]]
        self.assertEqual(len(clusters), 30)
        self.assertEqual(len(set(clusters)), 30)
        self.assertFalse(set(clusters) & protected)

    def test_candidate_generation_reproduces_identical_bytes(self):
        actual = (phase1.PHASE1 / "PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json").read_bytes()
        self.assertEqual(phase1.encoded(phase1.candidate_registry()), actual)
        candidates = self.pool["candidates"]
        self.assertEqual(len(candidates), 250)
        self.assertEqual(len({x["candidate_id"] for x in candidates}), 250)
        self.assertTrue(all(x["validated"] for x in candidates))

    def test_shared_folds_cover_every_smoke_row_once(self):
        for dataset_id in self.smoke["families"]:
            path = phase1.PHASE1 / "smoke_splits" / (dataset_id.replace(":", "_") + ".json")
            split = phase1.read(path)
            validation = [row for fold in split["folds"] for row in fold["validation"]]
            self.assertEqual(sorted(validation), list(range(split["row_count"])))
            self.assertEqual(len(split["folds"]), 5)
            hashes = {x["fold_split_sha256"] for x in self.smoke["evaluations"] if x["dataset_id"] == dataset_id}
            self.assertEqual(hashes, {split["split_sha256"]})

    def test_completed_smoke_has_finite_metric_and_full_folds(self):
        for row in self.smoke["evaluations"]:
            if row["status"] == "COMPLETED":
                self.assertEqual(row["folds_completed"], 5)
                self.assertTrue(math.isfinite(row["original_metric"]))
                self.assertTrue(math.isfinite(row["canonical_loss"]))

    def test_cost_gate_halts_full_pilot(self):
        self.assertEqual(self.smoke["status"], "STOP_PROJECTED_COMPUTE_UNREASONABLE")
        self.assertGreater(self.smoke["guarded_projection_seconds"], self.smoke["safe_full_pilot_limit_seconds"])
        self.assertEqual(self.smoke["next_action"], "STOP_AND_REVIEW_REDUCED_SAFE_PLAN")


if __name__ == "__main__":
    unittest.main()
