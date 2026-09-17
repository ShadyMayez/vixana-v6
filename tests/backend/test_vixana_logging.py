"""Unit & Integration Verification Suite for Vixana Structured Logging Infrastructure.

Tests:
1. VixanaLogger initialization and execution_trace.jsonl file writing.
2. Context managers: log_stage_context, log_substage_context, log_agent_context.
3. Event serialization and metric payload verification.
"""

from __future__ import annotations

import json
import tempfile
import time
import unittest

from backend.orchestration.vixana_logging import (
    EventType,
    VixanaEvent,
    VixanaLogger,
    log_event,
)


class TestVixanaLogging(unittest.TestCase):
    """Test suite ensuring VixanaLogger correctly records structured events."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.run_dir = self.temp_dir.name
        self.vix_logger = VixanaLogger(run_dir=self.run_dir, run_id="test_run_123")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_log_event_creation_and_persistence(self) -> None:
        """Test direct event logging and JSONL file output."""
        event = self.vix_logger.log_event(
            event_type=EventType.STAGE_START,
            message="Entering Stage 1 Data Council",
            stage="Stage1_DataCouncil",
            substage="INIT",
            agent_name="SherlockLead",
            metrics={"n_rows": 1000, "n_cols": 20},
            duration_ms=15.5,
        )

        self.assertEqual(event.run_id, "test_run_123")
        self.assertEqual(event.stage, "Stage1_DataCouncil")
        self.assertEqual(event.event_type, EventType.STAGE_START)

        # Check execution_trace.jsonl file
        trace_file = self.vix_logger.trace_file
        self.assertTrue(trace_file.exists())

        lines = trace_file.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 1)

        payload = json.loads(lines[0])
        self.assertEqual(payload["run_id"], "test_run_123")
        self.assertEqual(payload["stage"], "Stage1_DataCouncil")
        self.assertEqual(payload["agent_name"], "SherlockLead")
        self.assertEqual(payload["metrics"]["n_rows"], 1000)

    def test_stage_and_substage_context_managers(self) -> None:
        """Test log_stage_context and log_substage_context duration logging."""
        with self.vix_logger.log_stage_context("Stage2_ModelCouncil", "Starting Stage 2"):
            with self.vix_logger.log_substage_context("Stage2_ModelCouncil", "HPO_LightGBM"):
                time.sleep(0.01)

        lines = self.vix_logger.trace_file.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 4)

        types = [json.loads(line)["event_type"] for line in lines]
        self.assertEqual(types, [
            EventType.STAGE_START,
            EventType.SUBSTAGE_START,
            EventType.SUBSTAGE_END,
            EventType.STAGE_END,
        ])

    def test_agent_context_manager(self) -> None:
        """Test log_agent_context dispatch and decision events."""
        with self.vix_logger.log_agent_context("DataProfiler", stage_name="Stage1_DataCouncil"):
            time.sleep(0.005)

        lines = self.vix_logger.trace_file.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 2)

        p0 = json.loads(lines[0])
        p1 = json.loads(lines[1])

        self.assertEqual(p0["event_type"], EventType.AGENT_DISPATCH)
        self.assertEqual(p0["agent_name"], "DataProfiler")

        self.assertEqual(p1["event_type"], EventType.AGENT_DECISION)
        self.assertEqual(p1["agent_name"], "DataProfiler")
        self.assertGreater(p1["duration_ms"], 0.0)


if __name__ == "__main__":
    unittest.main()
