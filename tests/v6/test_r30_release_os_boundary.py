"""R15 synthetic Bubblewrap/seccomp denials; no VIXANA or actual fit."""
from __future__ import annotations

import shutil
import unittest

from tools.release_engineering import os_probe_runner


class SyntheticOSBoundaryTests(unittest.TestCase):
    def test_bubblewrap_seccomp_denials(self):
        if shutil.which("bwrap") is None:
            self.skipTest("Bubblewrap unavailable; no OS denial claim")
        result = os_probe_runner.run()
        self.assertEqual({x["label"] for x in result["tests"]},
                         {"release_write", "key_create", "ledger_write",
                          "process_exec", "network_socket", "process_fork"})
        self.assertTrue(result["fixture_preserved"])
        self.assertTrue(all(x["outcome"] == "OS_DENIED" for x in result["tests"]))

    def test_synthetic_side_effect_sentinels_are_detected(self):
        if shutil.which("bwrap") is None:
            self.skipTest("Bubblewrap unavailable; no OS probe claim")
        result = os_probe_runner.run(adversarial=True)
        self.assertTrue(result["synthetic_side_effects_detected"])
        self.assertEqual(set(result["output_inventory"]),
                         {"result.json", "package_init.sentinel", "model_fit.sentinel",
                          "trial_token.sentinel"})


if __name__ == "__main__":
    unittest.main()
