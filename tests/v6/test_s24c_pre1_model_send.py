"""Development-only fake HTTP tests for durable model-send accounting."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import shutil


@pytest.fixture(autouse=True)
def cleanup_model_send_scratch(tmp_path: Path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)

from backend.automl.v6.model_send_ledger import (
    AmbiguousModelSendError,
    DurableModelSender,
)
from backend.automl.v6.successor_request_slots import build_request_slots


class _FakeModelHandler(BaseHTTPRequestHandler):
    accepted: list[bytes] = []
    mode = "normal"
    accepted_event = threading.Event()
    release_event = threading.Event()

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        type(self).accepted.append(body)
        type(self).accepted_event.set()
        if type(self).mode == "block":
            type(self).release_event.wait(timeout=5)
        if type(self).mode == "drop":
            self.close_connection = True
            return
        response = (
            b"{malformed"
            if type(self).mode == "malformed"
            else json.dumps({"response": '{"proposals": []}', "eval_count": 0}).encode()
        )
        self.send_response(200)
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def fake_model_server() -> tuple[str, type[_FakeModelHandler]]:
    _FakeModelHandler.accepted = []
    _FakeModelHandler.mode = "normal"
    _FakeModelHandler.accepted_event = threading.Event()
    _FakeModelHandler.release_event = threading.Event()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeModelHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/api/generate", _FakeModelHandler
    finally:
        _FakeModelHandler.release_event.set()
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def test_normal_send_records_validated_response(tmp_path: Path, fake_model_server: tuple[str, type[_FakeModelHandler]]) -> None:
    url, handler = fake_model_server
    sender = DurableModelSender(tmp_path / "ledger", url=url)
    response = sender.send("req_1", 1, {"prompt": "synthetic"}, timeout=2)
    assert json.loads(response["response"]) == {"proposals": []}
    assert len(handler.accepted) == 1
    assert sender.last_status == "RESPONSE_VALIDATED"
    with pytest.raises(AmbiguousModelSendError, match="already"):
        sender.send("req_1", 1, {"prompt": "synthetic"}, timeout=2)


def test_exact_send_slots_gate_network_and_survive_restart(
    tmp_path: Path, fake_model_server: tuple[str, type[_FakeModelHandler]],
) -> None:
    url, handler = fake_model_server
    slots = build_request_slots("a" * 64, "synthetic", [15, 29], [15])
    ledger = tmp_path / "slot_ledger"
    sender = DurableModelSender(ledger, url=url, request_slots=slots)
    logical = slots["logical"][0]["slot_id"]
    physical = slots["physical"][0]["slot_id"]
    with pytest.raises(ValueError, match="unregistered"):
        sender.send("req_1", 1, {"prompt": "synthetic"}, timeout=2,
                    task_id=15, logical_slot_id="0" * 64, physical_slot_id=physical)
    with pytest.raises(ValueError, match="coordinate"):
        sender.send("req_1", 1, {"prompt": "synthetic"}, timeout=2,
                    task_id=29, logical_slot_id=logical, physical_slot_id=physical)
    assert handler.accepted == []
    with pytest.raises(ValueError, match="not authorized before processing"):
        sender.send("req_1", 1, {"prompt": "synthetic"}, timeout=2,
                    task_id=15, logical_slot_id=logical, physical_slot_id=physical)
    sender.authorize_logical_request("req_1", task_id=15, ordinal=1, logical_slot_id=logical)
    sender.send("req_1", 1, {"prompt": "synthetic"}, timeout=2,
                task_id=15, logical_slot_id=logical, physical_slot_id=physical)
    assert len(handler.accepted) == 1
    restarted = DurableModelSender(ledger, url=url, request_slots=slots)
    with pytest.raises(AmbiguousModelSendError, match="consumed"):
        restarted.send("another_id", 1, {"prompt": "synthetic"}, timeout=2,
                       task_id=15, logical_slot_id=logical, physical_slot_id=physical)
    assert len(handler.accepted) == 1


def test_logical_request_identity_cannot_consume_two_slots(tmp_path: Path) -> None:
    slots = build_request_slots("a" * 64, "synthetic", [15], [15])
    sender = DurableModelSender(
        tmp_path / "ledger", url="http://127.0.0.1:1/api/generate", request_slots=slots,
    )
    sender.authorize_logical_request(
        "req_1", task_id=15, ordinal=1, logical_slot_id=slots["logical"][0]["slot_id"],
    )
    with pytest.raises(AmbiguousModelSendError, match="already consumed"):
        sender.authorize_logical_request(
            "req_1", task_id=15, ordinal=2, logical_slot_id=slots["logical"][1]["slot_id"],
        )


def test_ambiguous_slot_send_cannot_continue(
    tmp_path: Path, fake_model_server: tuple[str, type[_FakeModelHandler]],
) -> None:
    url, handler = fake_model_server
    handler.mode = "drop"
    slots = build_request_slots("a" * 64, "synthetic", [15], [15])
    ledger = tmp_path / "ambiguous_slot_ledger"
    sender = DurableModelSender(ledger, url=url, request_slots=slots)
    sender.authorize_logical_request(
        "req_1", task_id=15, ordinal=1, logical_slot_id=slots["logical"][0]["slot_id"],
    )
    with pytest.raises(AmbiguousModelSendError):
        sender.send("req_1", 1, {"prompt": "synthetic"}, timeout=2, task_id=15,
                    logical_slot_id=slots["logical"][0]["slot_id"],
                    physical_slot_id=slots["physical"][0]["slot_id"])
    restarted = DurableModelSender(ledger, url=url, request_slots=slots)
    with pytest.raises(AmbiguousModelSendError, match="prior model send"):
        restarted.authorize_logical_request(
            "req_2", task_id=15, ordinal=2, logical_slot_id=slots["logical"][1]["slot_id"],
        )
    with pytest.raises(AmbiguousModelSendError, match="prior model send"):
        restarted.send("req_2", 2, {"prompt": "another"}, timeout=2, task_id=15,
                       logical_slot_id=slots["logical"][1]["slot_id"],
                       physical_slot_id=slots["physical"][1]["slot_id"])
    assert len(handler.accepted) == 1


def test_stale_runtime_readiness_blocks_before_send_intent(
    tmp_path: Path, fake_model_server: tuple[str, type[_FakeModelHandler]],
) -> None:
    url, handler = fake_model_server
    slots = build_request_slots("a" * 64, "synthetic", [15], [15])
    ledger = tmp_path / "stale_readiness_ledger"
    def fail_readiness() -> None:
        raise ValueError("MODEL_RUNTIME_READINESS_FAILURE")
    sender = DurableModelSender(
        ledger, url=url, request_slots=slots, pre_send_check=fail_readiness,
    )
    sender.authorize_logical_request(
        "req_1", task_id=15, ordinal=1, logical_slot_id=slots["logical"][0]["slot_id"],
    )
    with pytest.raises(ValueError, match="MODEL_RUNTIME_READINESS_FAILURE"):
        sender.send("req_1", 1, {"prompt": "synthetic"}, timeout=2, task_id=15,
                    logical_slot_id=slots["logical"][0]["slot_id"],
                    physical_slot_id=slots["physical"][0]["slot_id"])
    assert list(ledger.glob("*.json")) == []
    assert handler.accepted == []


@pytest.mark.parametrize("mode", ["drop", "malformed"])
def test_post_send_failure_is_durable_and_never_replayed(
    tmp_path: Path, fake_model_server: tuple[str, type[_FakeModelHandler]], mode: str
) -> None:
    url, handler = fake_model_server
    handler.mode = mode
    sender = DurableModelSender(tmp_path / "ledger", url=url)
    with pytest.raises(AmbiguousModelSendError):
        sender.send("req_1", 1, {"prompt": "synthetic"}, timeout=2)
    assert len(handler.accepted) == 1
    restarted = DurableModelSender(tmp_path / "ledger", url=url)
    with pytest.raises(AmbiguousModelSendError):
        restarted.send("req_2", 2, {"prompt": "second"}, timeout=2)
    assert len(handler.accepted) == 1


def test_restart_from_transmitting_state_blocks_all_future_sends(tmp_path: Path) -> None:
    sender = DurableModelSender(tmp_path / "ledger", url="http://127.0.0.1:1/api/generate")
    sender.prepare("req_1", 1, {"prompt": "synthetic"})
    sender.mark_transmitting("req_1")
    restarted = DurableModelSender(tmp_path / "ledger", url="http://127.0.0.1:1/api/generate")
    with pytest.raises(AmbiguousModelSendError):
        restarted.send("req_2", 2, {"prompt": "second"}, timeout=1)


def test_model_send_ledger_rejects_symlink_and_untrusted_root(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    with pytest.raises(ValueError, match="symlink"):
        DurableModelSender(link, url="http://127.0.0.1:1/api/generate")
    trusted = tmp_path / "trusted"
    trusted.mkdir()
    with pytest.raises(ValueError, match="trusted root"):
        DurableModelSender(real / "ledger", url="http://127.0.0.1:1/api/generate", trusted_root=trusted)


def test_os_kill_after_server_accept_has_no_replay(
    tmp_path: Path, fake_model_server: tuple[str, type[_FakeModelHandler]]
) -> None:
    url, handler = fake_model_server
    handler.mode = "block"
    ledger = tmp_path / "ledger"
    script = (
        "import sys; "
        "from pathlib import Path; "
        "from backend.automl.v6.model_send_ledger import DurableModelSender; "
        "DurableModelSender(Path(sys.argv[1]), url=sys.argv[2]).send("
        "'req_1', 1, {'prompt': 'synthetic'}, timeout=10)"
    )
    proc = subprocess.Popen([sys.executable, "-c", script, str(ledger), url])
    try:
        assert handler.accepted_event.wait(timeout=5), "fake server never accepted request"
        proc.kill()
        assert proc.wait(timeout=5) != 0
    finally:
        handler.release_event.set()
    assert len(handler.accepted) == 1
    restarted = DurableModelSender(ledger, url=url)
    assert restarted.last_status == "SEND_TRANSMITTING"
    with pytest.raises(AmbiguousModelSendError):
        restarted.send("req_2", 2, {"prompt": "second"}, timeout=2)
    assert len(handler.accepted) == 1


@pytest.mark.parametrize(
    "fault_status,server_mode,accepted_count",
    [
        ("REQUEST_PREPARED", "normal", 0),
        ("SEND_INTENT_RECORDED", "normal", 0),
        ("SEND_TRANSMITTING", "normal", 0),
        ("SEND_COMPLETED", "normal", 1),
        ("RESPONSE_VALIDATED", "normal", 1),
        ("SEND_AMBIGUOUS", "malformed", 1),
        ("TERMINAL_FAILURE", "malformed", 1),
    ],
)
def test_os_crash_at_each_model_send_receipt_never_replays_same_request(
    tmp_path: Path,
    fake_model_server: tuple[str, type[_FakeModelHandler]],
    fault_status: str,
    server_mode: str,
    accepted_count: int,
) -> None:
    url, handler = fake_model_server
    handler.mode = server_mode
    ledger = tmp_path / "ledger"
    script = """
import os
import sys
from pathlib import Path
from backend.automl.v6.model_send_ledger import DurableModelSender
sender = DurableModelSender(Path(sys.argv[1]), url=sys.argv[2])
original_append = sender._append
def crash_after_receipt(request_id, ordinal, status, payload_digest):
    original_append(request_id, ordinal, status, payload_digest)
    if status == sys.argv[3]:
        os._exit(75)
sender._append = crash_after_receipt
sender.send('req_1', 1, {'prompt': 'synthetic'}, timeout=5)
"""
    proc = subprocess.run(
        [sys.executable, "-c", script, str(ledger), url, fault_status],
        timeout=10, capture_output=True, text=True,
    )
    assert proc.returncode == 75, proc.stderr
    assert len(handler.accepted) == accepted_count
    restarted = DurableModelSender(ledger, url=url)
    assert restarted.last_status == fault_status
    with pytest.raises(AmbiguousModelSendError, match="already"):
        restarted.send("req_1", 1, {"prompt": "synthetic"}, timeout=2)
    assert len(handler.accepted) == accepted_count
    if fault_status != "RESPONSE_VALIDATED":
        with pytest.raises(AmbiguousModelSendError, match="prior model send"):
            restarted.send("req_2", 2, {"prompt": "second"}, timeout=2)
    assert len(handler.accepted) == accepted_count
