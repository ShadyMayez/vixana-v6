"""Static contract checks for the explicit local candidate deployment path."""
from pathlib import Path
import unittest

from tools.release_engineering.stage2_local_authorization import (
    LOCAL_AUTHORIZATION_ROOT, LOCAL_SOCKET_PATH,
)


ROOT = Path(__file__).resolve().parents[2]


class LocalCandidateDeploymentTests(unittest.TestCase):
    def test_candidate_units_are_distinct_and_inactive(self):
        service = (ROOT / "deploy/systemd/vixana-stage2-local-broker.service").read_text()
        sock = (ROOT / "deploy/systemd/vixana-stage2-local-broker.socket").read_text()
        self.assertIn("vixana-stage2-local-broker.socket", service)
        self.assertIn("stage2_local_broker_entrypoint", service)
        self.assertIn("--activate", service)
        self.assertIn("--systemd-socket", service)
        self.assertIn("RefuseManualStart=yes", service)
        self.assertNotIn("[Install]", service)
        self.assertNotIn("supervisor-ed25519.pub", service)
        self.assertIn(f"ListenStream={LOCAL_SOCKET_PATH}", sock)
        self.assertIn("FileDescriptorName=stage2-local-broker", sock)
        self.assertNotIn("vixana-stage2-broker.socket", sock)
        self.assertNotIn("[Install]", sock)
        tmpfiles = (ROOT / "deploy/tmpfiles/vixana-stage2-local-broker.conf").read_text()
        self.assertIn("d /var/lib/vixana-stage2/authorization 0700 root root -", tmpfiles)
        self.assertNotIn("broker.jsonl", tmpfiles)

    def test_candidate_uses_fixed_policy_and_ledger_paths(self):
        entrypoint = (ROOT / "tools/release_engineering/stage2_local_broker_entrypoint.py").read_text()
        self.assertIn(str(LOCAL_AUTHORIZATION_ROOT), entrypoint)
        self.assertIn("LOCAL_LEDGER_ROOT", entrypoint)
        self.assertIn("LOCAL_SOCKET_PATH", entrypoint)
        self.assertIn("load_root_local_authorization", entrypoint)
        self.assertNotIn("os.environ.get(\"VIXANA", entrypoint)

    def test_historical_unit_and_verifier_remain_separate(self):
        historical = (ROOT / "deploy/systemd/vixana-stage2-broker.service").read_text()
        self.assertIn("stage2_broker_service", historical)
        self.assertIn("supervisor-ed25519.pub", historical)
        self.assertNotIn("stage2_local_broker_entrypoint", historical)


if __name__ == "__main__":
    unittest.main()
