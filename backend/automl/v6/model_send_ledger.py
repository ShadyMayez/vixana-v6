"""Durable, no-replay accounting for bounded local model requests."""

from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

from .canonical import canonical_digest
from .sealed_artifact import require_no_symlink_components, write_sealed_artifact
from .successor_request_slots import RequestSlotAuthority


class AmbiguousModelSendError(RuntimeError):
    """A model request may have executed; the campaign must stop."""


class DefinitelyNotSentError(RuntimeError):
    """The connection was refused before request bytes could be delivered."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request: object, fp: object, code: int, msg: str, headers: object, newurl: str) -> None:
        return None


class DurableModelSender:
    """One append-only ledger for a sequential campaign's model sends."""

    MAX_REQUEST_BYTES = 256 * 1024
    MAX_RESPONSE_BYTES = 2 * 1024 * 1024
    STATUSES = frozenset({
        "REQUEST_PREPARED", "SEND_INTENT_RECORDED", "SEND_TRANSMITTING",
        "SEND_COMPLETED", "SEND_DEFINITELY_NOT_SENT", "SEND_AMBIGUOUS",
        "RESPONSE_VALIDATED", "TERMINAL_FAILURE",
    })

    def __init__(
        self, directory: Path, *, url: str, trusted_root: Path | None = None,
        request_slots: dict[str, list[dict[str, Any]]] | None = None,
        pre_send_check: Callable[[], object] | None = None,
    ) -> None:
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("model transport must use a loopback HTTP endpoint")
        if ".." in Path(directory).parts:
            raise ValueError("model-send ledger path traversal forbidden")
        self.directory = Path(directory).absolute()
        require_no_symlink_components(self.directory)
        if trusted_root is not None:
            require_no_symlink_components(Path(trusted_root).absolute())
            root = Path(trusted_root).resolve(strict=True)
            if not self.directory.is_relative_to(root) or self.directory == root:
                raise ValueError("model-send ledger must be inside trusted root")
        self.directory.mkdir(parents=True, exist_ok=True)
        require_no_symlink_components(self.directory)
        self.url = url
        self._opener = urllib.request.build_opener(_NoRedirect)
        self._events = self._load_events()
        self._request_slots = request_slots
        self._pre_send_check = pre_send_check
        self._active_slots: tuple[str, str] | None = None
        if request_slots is not None:
            RequestSlotAuthority(request_slots)
            logical = request_slots.get("logical")
            physical = request_slots.get("physical")
            if (type(logical) is not list or type(physical) is not list
                    or request_slots.get("repair") != []):
                raise ValueError("exact request/send authority required")
            self._logical_slots = {row["slot_id"]: row for row in logical}
            self._physical_slots = {row["slot_id"]: row for row in physical}
            if len(self._logical_slots) != len(logical) or len(self._physical_slots) != len(physical):
                raise ValueError("duplicate request/send slot")
            if any("logical_slot_id" not in event or "physical_slot_id" not in event
                   for event in self._events):
                raise AmbiguousModelSendError("historical send ledger lacks exact slot custody")
            self._logical_authority_dir = self.directory / "logical_authority"
            require_no_symlink_components(self._logical_authority_dir)
            self._logical_authority_dir.mkdir(exist_ok=True)

    def _load_events(self) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        previous: str | None = None
        for index, path in enumerate(sorted(self.directory.glob("*.json"))):
            require_no_symlink_components(path)
            if not path.is_file():
                raise AmbiguousModelSendError("model-send ledger entry is not a regular file")
            try:
                event = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise AmbiguousModelSendError("model-send ledger entry unreadable") from exc
            if not isinstance(event, dict):
                raise AmbiguousModelSendError("model-send ledger entry is not an object")
            if not path.name.startswith(f"{index:06d}_"):
                raise AmbiguousModelSendError("model-send ledger sequence gap")
            if event.get("sequence") != index or event.get("previous_digest") != previous:
                raise AmbiguousModelSendError("model-send ledger chain mismatch")
            if event.get("status") not in self.STATUSES:
                raise AmbiguousModelSendError("unknown model-send ledger status")
            previous = canonical_digest(event)
            events.append(event)
        return events

    @property
    def last_status(self) -> str | None:
        return self._events[-1]["status"] if self._events else None

    def _append(self, request_id: str, ordinal: int, status: str, payload_digest: str) -> None:
        event = {
            "schema_version": "vixana.v6.model-send-event/1.0",
            "sequence": len(self._events),
            "previous_digest": canonical_digest(self._events[-1]) if self._events else None,
            "request_id": request_id,
            "logical_request_ordinal": ordinal,
            "status": status,
            "payload_digest": payload_digest,
        }
        if self._active_slots is not None:
            event["logical_slot_id"], event["physical_slot_id"] = self._active_slots
        path = self.directory / f"{len(self._events):06d}_{status.lower()}.json"
        write_sealed_artifact(path, event)
        self._events.append(event)

    def _request_events(self, request_id: str) -> list[dict[str, Any]]:
        return [event for event in self._events if event["request_id"] == request_id]

    def _require_can_send(self, request_id: str) -> None:
        if self._request_events(request_id):
            raise AmbiguousModelSendError(f"request {request_id} already recorded; replay forbidden")
        if self.last_status not in {None, "RESPONSE_VALIDATED"}:
            raise AmbiguousModelSendError("prior model send unresolved or terminal; campaign halt")

    def authorize_logical_request(
        self, request_id: str, *, task_id: int, ordinal: int, logical_slot_id: str,
    ) -> None:
        """Durably consume exact logical authority before prompt/request work."""
        if self._request_slots is None:
            raise ValueError("exact logical authority is not configured")
        if not request_id:
            raise ValueError("model request identity required")
        row = self._logical_slots.get(logical_slot_id)
        if row is None or row["task_id"] != task_id or row["ordinal"] != ordinal:
            raise ValueError("unregistered exact logical request slot")
        self._require_can_send(request_id)
        for prior in self._logical_authority_dir.glob("*.json"):
            require_no_symlink_components(prior)
            try:
                consumed = json.loads(prior.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise AmbiguousModelSendError("logical authority ledger unreadable") from exc
            if consumed.get("request_id") == request_id:
                raise AmbiguousModelSendError("logical request identity already consumed")
        path = self._logical_authority_dir / f"{logical_slot_id}.json"
        if path.exists():
            raise AmbiguousModelSendError("logical request slot already consumed")
        write_sealed_artifact(path, {
            "schema_version": "vixana.v6.logical-model-request-consumption/1.0",
            "request_id": request_id, "task_id": task_id,
            "ordinal": ordinal, "logical_slot_id": logical_slot_id,
        })

    def _require_logical_consumption(
        self, request_id: str, task_id: int, ordinal: int, logical_slot_id: str,
    ) -> None:
        path = self._logical_authority_dir / f"{logical_slot_id}.json"
        require_no_symlink_components(path)
        if not path.is_file():
            raise ValueError("logical request slot was not authorized before processing")
        try:
            receipt = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError("logical request authority receipt unreadable") from exc
        if receipt != {
            "schema_version": "vixana.v6.logical-model-request-consumption/1.0",
            "request_id": request_id, "task_id": task_id,
            "ordinal": ordinal, "logical_slot_id": logical_slot_id,
        }:
            raise ValueError("logical request authority receipt mismatch")

    def prepare(self, request_id: str, ordinal: int, payload: dict[str, Any]) -> str:
        if self._request_slots is not None and self._active_slots is None:
            raise ValueError("exact request/send slots required before preparation")
        self._require_can_send(request_id)
        if not request_id or ordinal <= 0:
            raise ValueError("model request identity and ordinal are required")
        encoded = json.dumps(payload, sort_keys=True, allow_nan=False).encode("utf-8")
        if len(encoded) > self.MAX_REQUEST_BYTES:
            raise ValueError("model request exceeds byte ceiling")
        digest = hashlib.sha256(encoded).hexdigest()
        self._append(request_id, ordinal, "REQUEST_PREPARED", digest)
        self._append(request_id, ordinal, "SEND_INTENT_RECORDED", digest)
        return digest

    def mark_transmitting(self, request_id: str) -> None:
        events = self._request_events(request_id)
        if not events or events[-1]["status"] != "SEND_INTENT_RECORDED":
            raise AmbiguousModelSendError("send intent is missing or already transmitting")
        event = events[-1]
        self._append(request_id, event["logical_request_ordinal"], "SEND_TRANSMITTING", event["payload_digest"])

    def send(
        self, request_id: str, ordinal: int, payload: dict[str, Any], *, timeout: float,
        task_id: int | None = None, logical_slot_id: str | None = None,
        physical_slot_id: str | None = None,
    ) -> dict[str, Any]:
        if timeout <= 0:
            raise ValueError("model timeout must be positive")
        self._require_can_send(request_id)
        if self._request_slots is not None:
            logical = self._logical_slots.get(logical_slot_id)
            physical = self._physical_slots.get(physical_slot_id)
            if logical is None or physical is None:
                raise ValueError("unregistered exact request/send slot")
            if (type(task_id) is not int or logical["task_id"] != task_id
                    or physical["task_id"] != task_id
                    or logical["ordinal"] != ordinal
                    or physical["ordinal"] != ordinal):
                raise ValueError("request/send slot coordinate mismatch")
            if any(event.get("logical_slot_id") == logical_slot_id
                   or event.get("physical_slot_id") == physical_slot_id
                   for event in self._events):
                raise AmbiguousModelSendError("exact request/send slot already consumed")
            self._require_logical_consumption(request_id, task_id, ordinal, logical_slot_id)
            self._active_slots = (logical_slot_id, physical_slot_id)
        elif task_id is not None or logical_slot_id is not None or physical_slot_id is not None:
            raise ValueError("request/send slots require registered authority")
        try:
            if self._pre_send_check is not None:
                self._pre_send_check()
            encoded = json.dumps(payload, sort_keys=True, allow_nan=False).encode("utf-8")
            digest = self.prepare(request_id, ordinal, payload)
            self.mark_transmitting(request_id)
            request = urllib.request.Request(
                self.url, data=encoded, headers={"Content-Type": "application/json"}, method="POST"
            )
        except BaseException:
            self._active_slots = None
            raise
        try:
            with self._opener.open(request, timeout=timeout) as response:
                body = response.read(self.MAX_RESPONSE_BYTES + 1)
            self._append(request_id, ordinal, "SEND_COMPLETED", digest)
            if len(body) > self.MAX_RESPONSE_BYTES:
                raise ValueError("model response exceeds byte ceiling")
            parsed = json.loads(body.decode("utf-8"))
            if not isinstance(parsed, dict):
                raise ValueError("model response must be a JSON object")
            if "response" not in parsed:
                raise ValueError("model response lacks proposal payload")
            proposal = json.loads(parsed["response"])
            if not isinstance(proposal, dict):
                raise ValueError("model proposal must be a JSON object")
            self._append(request_id, ordinal, "RESPONSE_VALIDATED", digest)
            return parsed
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, ConnectionRefusedError):
                self._append(request_id, ordinal, "SEND_DEFINITELY_NOT_SENT", digest)
                self._append(request_id, ordinal, "TERMINAL_FAILURE", digest)
                raise DefinitelyNotSentError("model endpoint refused connection before send") from exc
            self._append(request_id, ordinal, "SEND_AMBIGUOUS", digest)
            self._append(request_id, ordinal, "TERMINAL_FAILURE", digest)
            raise AmbiguousModelSendError("model request may have executed; campaign halt") from exc
        except Exception as exc:
            self._append(request_id, ordinal, "SEND_AMBIGUOUS", digest)
            self._append(request_id, ordinal, "TERMINAL_FAILURE", digest)
            raise AmbiguousModelSendError("model request may have executed; campaign halt") from exc
        finally:
            self._active_slots = None
