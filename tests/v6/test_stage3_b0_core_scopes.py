"""No-fit tests for expanded Core wheel scopes and AMLB runner blockers."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError
from tools.release_engineering.stage3_b0_core_scopes import (
    SCOPE_DIGESTS, VerifiedCoreScope, rebuild_scope,
)

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "docs/benchmark/stage3_b0_environments"
LOCAL = ROOT / "artifacts/stage3_b0_dependency_closure"
RUNNER = ROOT / "docs/benchmark/stage3_b0_runner_readiness.json"


class CommittedIdentityTests(unittest.TestCase):
    def test_scope_and_runner_evidence_is_pinned_and_unqualified(self):
        for scope, digest in SCOPE_DIGESTS.items():
            with self.subTest(scope=scope):
                record = json.loads((SOURCE / scope / "manifest.json").read_text())
                self.assertEqual(canonical_digest(record), digest)
                self.assertEqual(record["physical_fit_authority"], 0)
                self.assertEqual(record["runtime_status"], "NOT_VERIFIED")
        record = json.loads(RUNNER.read_text())
        self.assertEqual(canonical_digest(record),
                         "faf7cddfd9e6a2f7831eaa12f03d5bf6bddb5bec7faef466f1db0d76ab26fe6d")
        self.assertEqual(record["runner_distribution_status"], "BLOCKED_SOURCE_BUILD_REQUIRED")
        self.assertEqual({x["name"] for x in record["source_only_blockers"]},
                         {"openml", "liac-arff"})
        self.assertTrue(all(not x["artifact_bytes_verified"]
                            for x in record["source_only_blockers"]))
        self.assertEqual({x["comparator"] for x in record["candidate_comparators"]},
                         {"VIXANA_CORE", "TUNED_RF", "FLAML", "AUTOGLUON"})
        for candidate in record["candidate_comparators"]:
            for mode in ("stock", "compat"):
                attempt = candidate[mode]
                self.assertEqual(hashlib.sha256((ROOT / attempt["requirements_path"])
                                                .read_bytes()).hexdigest(),
                                 attempt["requirements_sha256"])


@unittest.skipUnless((LOCAL / "wheels").is_dir(), "ignored wheel bytes unavailable")
class LocalCoreScopeTests(unittest.TestCase):
    @staticmethod
    def args(scope):
        d = SOURCE / scope
        return dict(input_path=d / "requirements.in", lock_path=d / "pylock.toml",
                    wheel_dir=LOCAL / "wheels", metadata_dir=LOCAL / "metadata")

    def test_recomputes_all_selected_wheels_and_dependency_graphs(self):
        for scope, count in (("core_no_fit", 2), ("core_execution", 25)):
            with self.subTest(scope=scope):
                record = json.loads((SOURCE / scope / "manifest.json").read_text())
                verified = VerifiedCoreScope(record, **self.args(scope))
                self.assertEqual(verified.digest, SCOPE_DIGESTS[scope])
                self.assertEqual(len(verified.primitive()["packages"]), count)
                self.assertEqual(record["artifact_bytes_status"],
                                 "VERIFIED_FROM_PYPI_AND_LOCAL_BYTES")

    def test_hash_substitution_missing_bytes_and_provenance_fail(self):
        args = self.args("core_no_fit")
        record = json.loads((SOURCE / "core_no_fit/manifest.json").read_text())
        altered = copy.deepcopy(record)
        altered["packages"][0]["verified_sha256"] = "0" * 64
        with self.assertRaisesRegex(BenchmarkContractError, "canonical digest"):
            VerifiedCoreScope(altered, **args)
        with patch("tools.release_engineering.stage3_b0_core_scopes._sha256", return_value="0" * 64):
            with self.assertRaisesRegex(BenchmarkContractError, "wheel bytes"):
                rebuild_scope("core_no_fit", **args)
        with self.assertRaisesRegex(BenchmarkContractError, "wheel bytes"):
            rebuild_scope("core_no_fit", **{**args, "wheel_dir": ROOT / "missing-wheel-dir"})
        with self.assertRaisesRegex(BenchmarkContractError, "PyPI provenance"):
            rebuild_scope("core_no_fit", **{**args, "metadata_dir": ROOT / "missing-metadata-dir"})
        with self.assertRaisesRegex(BenchmarkContractError, "roots changed"):
            rebuild_scope("core_execution", **self.args("core_no_fit"))
