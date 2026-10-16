"""
Vixana V6 — Host Authority Service Daemon (vixana-hostd) & Client
STEP_ID: VIXANA_V6_DESIGN2_GATE4_STAGE1_SYNTHETIC_OPERATIONAL_BOUNDARY_BUILD1

Implements the authenticated host authority daemon running over Unix domain socket IPC
with SO_PEERCRED kernel credential inspection, per-operation capability authorization,
Ed25519 root authority signing, and durable WAL state persistence.
"""

import os
import sys
import time
import uuid
import struct
import socket
import select
import threading
import json
import rfc8785
from typing import Optional, Dict, Any, List, Set, Tuple
from cryptography.hazmat.primitives.asymmetric import ed25519

from backend.automl.v6.stage1_operational.wal import (
    DurableWAL,
    RECORD_TYPE_SEAL,
    RECORD_TYPE_LEDGER_HEAD,
    RECORD_TYPE_SNAPSHOT
)

MAX_IPC_MSG_SIZE = 4 * 1024 * 1024  # 4 MiB
RUN_CONTRACT_VERSION = "vixana-run-contract/v1"
HOST_SNAPSHOT_VERSION = "vixana-host-snapshot/v1"


class HostDaemonError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


def canonical_json_bytes(obj: Any) -> bytes:
    """Return deterministic canonical RFC 8785 bytes."""
    return rfc8785.dumps(obj)


class VixanaHostDaemon:
    def __init__(
        self,
        runtime_dir: str,
        socket_name: str = "vixana_host.sock",
        socket_path: Optional[str] = None,
        authorized_uid: Optional[int] = None,
        science_capability_token: Optional[str] = None,
        private_key: Optional[ed25519.Ed25519PrivateKey] = None,
        authority_priv_key: Optional[ed25519.Ed25519PrivateKey] = None
    ):
        self.runtime_dir = os.path.abspath(runtime_dir)
        os.makedirs(self.runtime_dir, mode=0o700, exist_ok=True)
        self.socket_path = os.path.abspath(socket_path) if socket_path else os.path.join(self.runtime_dir, socket_name)
        
        self.authorized_uid = authorized_uid if authorized_uid is not None else os.getuid()
        self.science_token = science_capability_token or str(uuid.uuid4())
        
        # Ephemeral or provided root authority key
        self._private_key = private_key or authority_priv_key or ed25519.Ed25519PrivateKey.generate()
        self.public_key_hex = self._private_key.public_key().public_bytes_raw().hex()
        
        # Initialize WAL
        wal_dir = os.path.join(self.runtime_dir, "wal")
        self.wal = DurableWAL(wal_dir)
        
        # In-memory authoritative state reconstructed from WAL
        self._state_lock = threading.RLock()
        self.epoch = 1
        self.sealed_runs: Dict[str, Dict[str, Any]] = {}
        self.ledger_heads: Dict[str, Dict[str, Any]] = {}  # run_id -> {"head_sha256": ..., "sequence": ...}
        self._replay_wal_state()
        
        self._server_sock: Optional[socket.socket] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None

    @property
    def private_bytes(self) -> bytes:
        return self._private_key.private_bytes_raw()


    def _replay_wal_state(self):
        """Reconstruct host authority state from durable WAL records."""
        for rec in self.wal.records:
            if rec.record_type == RECORD_TYPE_SEAL:
                contract = json.loads(rec.payload.decode("utf-8"))
                run_id = contract["run_id"]
                self.sealed_runs[run_id] = contract
                self.epoch += 1
            elif rec.record_type == RECORD_TYPE_LEDGER_HEAD:
                head_data = json.loads(rec.payload.decode("utf-8"))
                run_id = head_data["run_id"]
                self.ledger_heads[run_id] = head_data
                self.epoch += 1

    def start(self):
        """Bind socket and launch daemon listener thread."""
        if os.path.exists(self.socket_path):
            os.remove(self.socket_path)
            
        self._server_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server_sock.bind(self.socket_path)
        os.chmod(self.socket_path, 0o600)
        self._server_sock.listen(16)
        self._server_sock.settimeout(0.2)
        
        self._running = True
        self._thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._thread.start()

    def stop(self):
        """Stop daemon, close socket, and close WAL."""
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        if self._server_sock:
            try:
                self._server_sock.close()
            except Exception:
                pass
            self._server_sock = None
        if os.path.exists(self.socket_path):
            try:
                os.remove(self.socket_path)
            except Exception:
                pass
        self.wal.close()

    def _accept_loop(self):
        while self._running:
            try:
                conn, _ = self._server_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
                
            client_thread = threading.Thread(target=self._handle_client, args=(conn,), daemon=True)
            client_thread.start()

    def _get_peer_cred(self, sock: socket.socket) -> Tuple[int, int, int]:
        """Inspect caller credentials via Linux SO_PEERCRED."""
        SO_PEERCRED = getattr(socket, "SO_PEERCRED", 17)
        cred = sock.getsockopt(socket.SOL_SOCKET, SO_PEERCRED, struct.calcsize("3i"))
        pid, uid, gid = struct.unpack("3i", cred)
        return pid, uid, gid

    def _read_frame(self, sock: socket.socket) -> Optional[bytes]:
        """Read a 4-byte length-prefixed frame."""
        raw_len = self._recv_exact(sock, 4)
        if not raw_len:
            return None
        length = struct.unpack(">I", raw_len)[0]
        if length > MAX_IPC_MSG_SIZE:
            raise HostDaemonError("OVERSIZED_IPC_FRAME", f"Frame length {length} exceeds maximum {MAX_IPC_MSG_SIZE}")
        return self._recv_exact(sock, length)

    def _recv_exact(self, sock: socket.socket, num_bytes: int) -> Optional[bytes]:
        data = bytearray()
        while len(data) < num_bytes:
            chunk = sock.recv(num_bytes - len(data))
            if not chunk:
                return None
            data.extend(chunk)
        return bytes(data)

    def _send_frame(self, sock: socket.socket, data: bytes):
        """Send a 4-byte length-prefixed frame."""
        hdr = struct.pack(">I", len(data))
        sock.sendall(hdr + data)

    def _handle_client(self, sock: socket.socket):
        try:
            # 1. Verify SO_PEERCRED
            try:
                pid, uid, gid = self._get_peer_cred(sock)
            except Exception as e:
                self._send_error(sock, "unknown", "PEER_CREDENTIAL_INSPECTION_FAILED", str(e))
                return
                
            if uid != self.authorized_uid:
                self._send_error(sock, "unknown", "UNAUTHORIZED_PEER_UID", f"Caller UID {uid} != authorized {self.authorized_uid}")
                return

            # 2. Process requests in session
            while self._running:
                try:
                    raw_req = self._read_frame(sock)
                    if raw_req is None:
                        break
                    req = json.loads(raw_req.decode("utf-8"))
                    req_id = req.get("request_id", str(uuid.uuid4()))
                    op = req.get("op")
                    cap_token = req.get("capability_token")
                    args = req.get("args", {})

                    resp_data = self._dispatch_op(req_id, op, cap_token, args)
                    self._send_frame(sock, json.dumps(resp_data).encode("utf-8"))
                except HostDaemonError as e:
                    self._send_error(sock, "unknown", e.code, e.message)
                    break
                except Exception as e:
                    self._send_error(sock, "unknown", "INTERNAL_DAEMON_ERROR", str(e))
                    break
        finally:
            try:
                sock.close()
            except Exception:
                pass

    def _send_error(self, sock: socket.socket, req_id: str, code: str, msg: str):
        resp = {
            "request_id": req_id,
            "status": "ERROR",
            "error_code": code,
            "error_message": msg
        }
        try:
            self._send_frame(sock, json.dumps(resp).encode("utf-8"))
        except Exception:
            pass

    def _dispatch_op(self, req_id: str, op: str, cap_token: Optional[str], args: Dict[str, Any]) -> Dict[str, Any]:
        with self._state_lock:
            return self._dispatch_op_locked(req_id, op, cap_token, args)

    def _dispatch_op_locked(self, req_id, op, cap_token, args):
        if op == "HEALTH_PING":
            return {
                "request_id": req_id,
                "status": "OK",
                "result": {
                    "daemon_status": "RUNNING",
                    "authority_pubkey_hex": self.public_key_hex,
                    "epoch": self.epoch,
                    "active_runs_count": len(self.sealed_runs)
                }
            }
        elif op == "GET_ACTIVE_SNAPSHOT":
            return {
                "request_id": req_id,
                "status": "OK",
                "result": self.get_signed_host_snapshot()
            }
        elif op == "GET_RUN_COMMITMENT":
            run_id = args.get("run_id")
            if not run_id or run_id not in self.sealed_runs:
                raise HostDaemonError("MISSING_SEALED_RUN_COMMITMENT", f"Run '{run_id}' has not been sealed by host authority.")
            return {
                "request_id": req_id,
                "status": "OK",
                "result": self.sealed_runs[run_id]
            }
        elif op == "GET_LEDGER_HEAD":
            run_id = args.get("run_id")
            if not run_id or run_id not in self.ledger_heads:
                raise HostDaemonError("MISSING_COMMITTED_HEAD_ANCHOR", f"Run '{run_id}' has no committed ledger head anchor.")
            return {
                "request_id": req_id,
                "status": "OK",
                "result": self.ledger_heads[run_id]
            }
        elif op == "SEAL_RUN_CONTRACT":
            # State-mutating: requires Science capability token
            self._verify_science_capability(cap_token)
            signed_contract = self._seal_run_contract(args)
            return {
                "request_id": req_id,
                "status": "OK",
                "result": signed_contract
            }
        elif op == "RECORD_LEDGER_HEAD":
            # State-mutating: requires Science capability token
            self._verify_science_capability(cap_token)
            result = self._record_ledger_head(args)
            return {
                "request_id": req_id,
                "status": "OK",
                "result": result
            }
        else:
            raise HostDaemonError("UNSUPPORTED_OP", f"Operation '{op}' is not supported.")

    def _verify_science_capability(self, token: Optional[str]):
        if not token or token != self.science_token:
            raise HostDaemonError("UNAUTHORIZED_CAPABILITY", "Operation requires an authentic Science capability token.")

    def _seal_run_contract(self, args: Dict[str, Any]) -> Dict[str, Any]:
        run_id = args.get("run_id")
        if not run_id or not isinstance(run_id, str):
            raise HostDaemonError("INVALID_RUN_CONTRACT_SCHEMA", "Missing or invalid contract run_id.")

        grid = args.get("candidate_grid")
        if not isinstance(grid, list) or len(grid) != 32:
            raise HostDaemonError("INVALID_RUN_CONTRACT_GRID", f"Candidate grid must contain exactly 32 entries, got {len(grid) if isinstance(grid, list) else 0}")

        seen_cids = set()
        seen_cfgs = set()
        for entry in grid:
            cid = entry.get("candidate_id")
            cfg = entry.get("configuration_sha256")
            if not cid or cid in seen_cids or not cfg or cfg in seen_cfgs:
                raise HostDaemonError("DUPLICATE_CANDIDATE_IDENTITY", f"Duplicate or malformed candidate in grid: {cid} / {cfg}")
            seen_cids.add(cid)
            seen_cfgs.add(cfg)

        direction = args.get("metric_direction")
        if direction not in ("MAXIMIZE", "MINIMIZE"):
            raise HostDaemonError("UNRECOGNIZED_METRIC_DIRECTION", f"Metric direction must be MAXIMIZE or MINIMIZE, got {direction!r}")

        contract = {
            "version": RUN_CONTRACT_VERSION,
            "run_id": run_id,
            "dataset_id": str(args.get("dataset_id", "synth_study")),
            "group_id": args.get("group_id"),
            "learner_id": str(args.get("learner_id", "RidgeClassifier")),
            "preprocessing_recipe_id": str(args.get("preprocessing_recipe_id", "recipe_standard_scaler")),
            "metric_name": str(args.get("metric_name", "accuracy")),
            "metric_direction": direction,
            "expected_population_size": 32,
            "minimum_success_threshold": 16,
            "candidate_grid": grid,
            "trusted_worker_pubkeys": sorted(list(args.get("trusted_worker_pubkeys", []))),
            "authority_pubkey_hex": self.public_key_hex
        }

        # Compare normalized substantive fields, including generated defaults.
        if run_id in self.sealed_runs:
            existing = self.sealed_runs[run_id]
            if {k: v for k, v in existing.items() if k != "signature_hex"} == contract:
                return existing
            raise HostDaemonError("CONTRADICTORY_RUN_COMMITMENT", f"Run '{run_id}' is already sealed with conflicting parameters.")

        # Sign canonical contract body
        body_to_sign = {k: v for k, v in contract.items() if k not in ("authority_pubkey_hex", "signature_hex")}
        sig_bytes = self._private_key.sign(canonical_json_bytes(body_to_sign))
        contract["signature_hex"] = sig_bytes.hex()

        # Persist to WAL before updating in-memory state
        payload_bytes = json.dumps(contract).encode("utf-8")
        self.wal.append(RECORD_TYPE_SEAL, payload_bytes)
        self.wal.sync_directory()

        self.sealed_runs[run_id] = contract
        self.epoch += 1
        return contract

    def _record_ledger_head(self, args: Dict[str, Any]) -> Dict[str, Any]:
        run_id = args.get("run_id")
        head_sha = args.get("head_sha256")
        seq = args.get("sequence")

        if not run_id or run_id not in self.sealed_runs:
            raise HostDaemonError("MISSING_SEALED_RUN_COMMITMENT", f"Cannot commit ledger head for unsealed run '{run_id}'.")
        if not head_sha or not isinstance(head_sha, str) or len(head_sha) != 64:
            raise HostDaemonError("MALFORMED_HEAD_ANCHOR", "Invalid head_sha256 format.")
        if seq is None or not isinstance(seq, int) or seq < 0:
            raise HostDaemonError("MALFORMED_SEQUENCE", "Invalid sequence number.")

        if run_id in self.ledger_heads:
            curr = self.ledger_heads[run_id]
            curr_seq = curr["sequence"]
            if seq <= curr_seq:
                raise HostDaemonError("SEQUENCE_ROLLBACK_PROHIBITED", f"Sequence rollback prohibited: incoming {seq} <= committed {curr_seq}.")

        head_record = {
            "run_id": run_id,
            "head_sha256": head_sha,
            "sequence": seq,
            "epoch": self.epoch
        }

        # Persist to WAL
        payload_bytes = json.dumps(head_record).encode("utf-8")
        self.wal.append(RECORD_TYPE_LEDGER_HEAD, payload_bytes)
        self.wal.sync_directory()

        self.ledger_heads[run_id] = head_record
        self.epoch += 1
        return {"status": "COMMITTED", "epoch": self.epoch, "head_record": head_record}

    def get_signed_host_snapshot(self) -> Dict[str, Any]:
        """Produce an Ed25519-signed host snapshot."""
        body = {
            "version": HOST_SNAPSHOT_VERSION,
            "epoch": self.epoch,
            "authority_pubkey_hex": self.public_key_hex,
            "sealed_run_ids": sorted(list(self.sealed_runs.keys())),
            "ledger_head_sha256": {k: v["head_sha256"] for k, v in self.ledger_heads.items()},
            "timestamp": int(time.time())
        }
        sig_bytes = self._private_key.sign(canonical_json_bytes(body))
        return {
            "body": body,
            "signature_hex": sig_bytes.hex()
        }


class VixanaHostClient:
    """Client for connecting to vixana-hostd via Unix domain socket."""
    def __init__(
        self,
        socket_path: str,
        pinned_authority_pubkey_hex: Optional[str] = None,
        science_capability_token: Optional[str] = None,
        timeout: float = 3.0
    ):
        self.socket_path = socket_path
        self.pinned_pubkey = pinned_authority_pubkey_hex
        self.science_token = science_capability_token
        self.timeout = timeout

    def _call(self, op: str, args: Dict[str, Any] = None, cap_token: Optional[str] = None) -> Dict[str, Any]:
        if not os.path.exists(self.socket_path):
            raise HostDaemonError("DAEMON_UNAVAILABLE", f"Host daemon socket {self.socket_path} does not exist.")

        req_id = str(uuid.uuid4())
        req = {
            "request_id": req_id,
            "op": op,
            "capability_token": cap_token or self.science_token,
            "args": args or {}
        }

        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        try:
            s.connect(self.socket_path)
            
            # Send length-prefixed frame
            req_bytes = json.dumps(req).encode("utf-8")
            hdr = struct.pack(">I", len(req_bytes))
            s.sendall(hdr + req_bytes)

            # Receive length-prefixed response
            raw_len = self._recv_exact(s, 4)
            if not raw_len:
                raise HostDaemonError("DAEMON_DISCONNECTED", "Daemon closed connection without response.")
            if len(raw_len) != 4:
                raise HostDaemonError("DAEMON_DISCONNECTED", "Truncated response header")
            resp_len = struct.unpack(">I", raw_len)[0]
            if resp_len > MAX_IPC_MSG_SIZE:
                raise HostDaemonError("OVERSIZED_IPC_FRAME", "Response exceeds IPC ceiling")
            resp_bytes = self._recv_exact(s, resp_len)
            if len(resp_bytes) != resp_len:
                raise HostDaemonError("DAEMON_DISCONNECTED", "Truncated response body")
            resp = json.loads(resp_bytes.decode("utf-8"))
            if not isinstance(resp, dict) or (resp.get("status") != "ERROR" and resp.get("request_id") != req_id):
                raise HostDaemonError("INVALID_IPC_RESPONSE", "Response identity mismatch")

            if resp.get("status") == "ERROR":
                raise HostDaemonError(resp.get("error_code", "UNKNOWN_ERROR"), resp.get("error_message", "No message"))

            return resp.get("result", {})
        except HostDaemonError:
            raise
        except (socket.error, OSError) as e:
            raise HostDaemonError("DAEMON_COMMUNICATION_FAILURE", str(e))
        finally:
            s.close()

    def _recv_exact(self, s: socket.socket, num_bytes: int) -> bytes:
        data = bytearray()
        while len(data) < num_bytes:
            chunk = s.recv(num_bytes - len(data))
            if not chunk:
                break
            data.extend(chunk)
        return bytes(data)

    def health_ping(self) -> Dict[str, Any]:
        res = self._call("HEALTH_PING")
        pubkey = res.get("authority_pubkey_hex")
        if self.pinned_pubkey is not None and pubkey != self.pinned_pubkey:
            raise HostDaemonError("AUTHORITY_KEY_PIN_MISMATCH", f"Server key {pubkey} != pinned {self.pinned_pubkey}")
        return res

    def get_active_snapshot(self) -> Dict[str, Any]:
        if self.pinned_pubkey is None:
            raise HostDaemonError("MISSING_PINNED_AUTHORITY_KEY", "Security-sensitive snapshot verification requires an independently pinned authority public key.")
        snapshot = self._call("GET_ACTIVE_SNAPSHOT")
        # Verify Ed25519 signature
        body = snapshot.get("body", {})
        sig_hex = snapshot.get("signature_hex", "")
        pubkey_hex = body.get("authority_pubkey_hex", "")

        if pubkey_hex != self.pinned_pubkey:
            raise HostDaemonError("AUTHORITY_KEY_PIN_MISMATCH", f"Snapshot pubkey {pubkey_hex} != pinned {self.pinned_pubkey}")

        pk = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(pubkey_hex))
        try:
            pk.verify(bytes.fromhex(sig_hex), canonical_json_bytes(body))
        except Exception as e:
            raise HostDaemonError("INVALID_SNAPSHOT_SIGNATURE", f"Snapshot signature verification failed: {e}")

        return snapshot

    def get_run_commitment(self, run_id: str) -> Dict[str, Any]:
        if self.pinned_pubkey is None:
            raise HostDaemonError("MISSING_PINNED_AUTHORITY_KEY", "Security-sensitive contract verification requires an independently pinned authority public key.")
        contract = self._call("GET_RUN_COMMITMENT", {"run_id": run_id})
        # Verify contract signature
        sig_hex = contract.get("signature_hex", "")
        pubkey_hex = contract.get("authority_pubkey_hex", "")
        if pubkey_hex != self.pinned_pubkey:
            raise HostDaemonError("AUTHORITY_KEY_PIN_MISMATCH", f"Contract pubkey {pubkey_hex} != pinned {self.pinned_pubkey}")

        body = {k: v for k, v in contract.items() if k not in ("authority_pubkey_hex", "signature_hex")}
        pk = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(pubkey_hex))
        try:
            pk.verify(bytes.fromhex(sig_hex), canonical_json_bytes(body))
        except Exception as e:
            raise HostDaemonError("INVALID_RUN_CONTRACT_SIGNATURE", f"Contract signature verification failed: {e}")

        return contract

    def seal_run_contract(self, contract_args: Dict[str, Any]) -> Dict[str, Any]:
        return self._call("SEAL_RUN_CONTRACT", contract_args)

    def record_ledger_head(self, run_id: str, head_sha256: str, sequence: int) -> Dict[str, Any]:
        return self._call("RECORD_LEDGER_HEAD", {"run_id": run_id, "head_sha256": head_sha256, "sequence": sequence})

    def get_ledger_head(self, run_id: str) -> Dict[str, Any]:
        return self._call("GET_LEDGER_HEAD", {"run_id": run_id})


def main():
    import argparse
    import signal
    parser = argparse.ArgumentParser(description="Vixana V6 Host Authority Daemon (vixana-hostd)")
    parser.add_argument("--storage-dir", required=True, help="Storage directory for active.wal")
    parser.add_argument("--socket-path", required=True, help="Path for Unix domain socket")
    parser.add_argument("--capability-token", required=True, help="Secret capability token")
    parser.add_argument("--key-file", default=None, help="Path to Ed25519 private key file (optional)")
    args = parser.parse_args()

    priv_key = None
    if args.key_file and os.path.exists(args.key_file):
        with open(args.key_file, "rb") as f:
            priv_key = ed25519.Ed25519PrivateKey.from_private_bytes(f.read())

    daemon = VixanaHostDaemon(
        runtime_dir=args.storage_dir,
        socket_path=args.socket_path,
        science_capability_token=args.capability_token,
        authority_priv_key=priv_key
    )

    if args.key_file and not os.path.exists(args.key_file):
        os.makedirs(os.path.dirname(os.path.abspath(args.key_file)), mode=0o700, exist_ok=True)
        with open(args.key_file, "wb") as f:
            f.write(daemon.private_bytes)
        os.chmod(args.key_file, 0o600)

    daemon.start()
    print(f"VIXANA_HOSTD_READY pid={os.getpid()} pubkey={daemon.public_key_hex}", flush=True)

    stop_event = threading.Event()
    def sig_handler(signum, frame):
        stop_event.set()

    signal.signal(signal.SIGTERM, sig_handler)
    signal.signal(signal.SIGINT, sig_handler)

    try:
        while not stop_event.is_set():
            stop_event.wait(timeout=0.2)
    finally:
        daemon.stop()


if __name__ == "__main__":
    main()

