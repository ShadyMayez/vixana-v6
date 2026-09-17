# Vixana Baseline 2.1 — Threat Model & Process-Identity Architecture

**Controlling Plan Digest:** `71f58e1a7c3a820b46bb061b4988a4340bbe69221612b87afbe4308cce3f5eb4`  

---

## 1. Threat Matrix

| Threat Vector | Severity | Attack Mechanism | Mitigating Boundary / Normative Rule |
|---|---|---|---|
| **Holdout Label Exfiltration** | Critical | Pipeline agent or code inspecting holdout ground-truth array to overfit features. | `BL21-CLAUSE-20`, `BL21-CLAUSE-25`: Deny holdout labels/predictions to main pipeline. Separate OS user / container boundary. |
| **Confirmation Multi-Pass Overfitting** | High | Re-scoring confirmation rows across multiple iterations until a candidate passes. | `BL21-CLAUSE-16`, `BL21-CLAUSE-18`: Single confirmation attempt per study. `FAIL` terminates study immediately. |
| **Pickle Deserialization RCE** | Critical | Malicious model artifact payload executing arbitrary code during evaluator unpickling. | `BL21-CLAUSE-20`: Safe model loading via evaluator-owned adapters / JSON schemas (zero arbitrary unpickling). |
| **Evaluator Signing Key Theft** | High | Main pipeline process reading evaluator private key file from disk. | `BL21-CLAUSE-20`, `BL21-CLAUSE-24`: Key file owned by restricted UID `vixana-evaluator` (`chmod 400`). |
| **GPU Resource Starvation / Crash** | Medium | Concurrent PyTorch NN fitting attempting to allocate VRAM while LLM resides in GPU. | `BL21-CLAUSE-23`, `BL21-CLAUSE-24`: Dynamic host eBPF cgroup v2 device isolation + broker-launched worker execution. |
| **Audit Receipt Forgery** | High | Tampering with summary JSON to report inflated test scores. | `BL21-CLAUSE-22`: Asymmetric Ed25519 signature verification using evaluator public key. |

---

## 2. Process-Identity & Systemd Socket Provisioning Model

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  LLM AGENT RUNNERS (UID: vixana-agent / 1002)                               │
│  - Stage 1 / Stage 2 Councils, GodSupervisor                               │
│  - Membership: NO membership in vixana-pipeline-group                       │
│  - Access: Cannot access /run/vixana/evaluator/evaluator.sock (Mode 0660)   │
└─────────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────────┐
│  DETERMINISTIC PIPELINE ORCHESTRATOR (UID: vixana-pipeline / 1001)          │
│  - Pipeline Orchestrator & Deterministic Gatekeeper                        │
│  - Membership: Sole member of vixana-pipeline-group                         │
│  - Access: Connects to socket via systemd peer cred validation              │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │ Systemd Socket Activation & tmpfiles.d
                                       │ Path: /run/vixana/evaluator/evaluator.sock
                                       │ Systemd tmpfiles.d: d /run/vixana/evaluator 0710 vixana-evaluator vixana-pipeline-group
                                       │ Unit: vixana-evaluator.socket (SocketUser=vixana-evaluator, SocketGroup=vixana-pipeline-group)
                                       │ SocketMode=0660, DirectoryMode=0710
                                       │ Kernel Credential Transport: SO_PEERCRED socket option
                                       │ Application Authorization: Evaluator reads kernel UID and closes connections
                                       │ if calling UID != vixana-pipeline (1001)
                                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  PROTECTED EVALUATOR EXECUTION SPACE (UID: vixana-evaluator / 1000)        │
│  - Isolated Process / Container                                             │
│  - Secret Storage: Private Ed25519 Key (`chmod 400`), Holdout Labels        │
│  - Evaluator-Owned Model Adapters (Safe Deserialization)                    │
│  - Confinement: Scalar Summary Metrics Only Returned                        │
│  - Memory Access: Confirmation & Terminal Holdout Datasets                  │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Process Identity & Socket Provisioning Invariants
1. **Agent Process Identity Isolation:** LLM agent runners execute strictly under OS user identity `vixana-agent` (UID `1002`). `vixana-agent` has ZERO membership in `vixana-pipeline-group`.
2. **Deterministic Pipeline Client Identity:** The deterministic pipeline orchestrator executes strictly under OS user identity `vixana-pipeline` (UID `1001`), which is the sole authorized member of `vixana-pipeline-group`.
3. **Directory & Socket Permission Enforcers:**
   - Systemd `tmpfiles.d` rule: `d /run/vixana/evaluator 0710 vixana-evaluator vixana-pipeline-group`
   - Systemd socket unit `vixana-evaluator.socket`: `SocketUser=vixana-evaluator`, `SocketGroup=vixana-pipeline-group`, `SocketMode=0660`, `DirectoryMode=0710`.
4. **Application Peer-Credential Authorization:** The evaluator socket listener inspects caller UID credentials provided by the kernel via `SO_PEERCRED` on socket accept and explicitly closes connections where calling UID != `vixana-pipeline` (`1001`). Socket connections from `vixana-agent` (`1002`) are immediately rejected.

---

## 3. Enforceable Dynamic GPU Device Cgroup v2 & Broker Execution Model

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  MAIN PIPELINE & AGENTS (cgroup v2: vixana-pipeline.slice / vixana-agent.slice)│
│  - Dynamic Discovery: Runtime stat() interrogation resolves host NVIDIA dev │
│    nodes (/dev/nvidia*, /dev/nvidiactl, /dev/nvidia-uvm, /dev/dri/*, /dev/nvidia-caps/*)│
│  - eBPF Attachment: BPF_CGROUP_DEVICE filter denies read/write/mmap/ioctl open │
│  - Fail-Closed Probe: Startup probe process asserts non-access before start │
│  - Inotify Watch: Real-time watcher triggers eBPF update if new dev nodes appear│
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │ Lease Request
                                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  EXCLUSIVE GPU LEASE BROKER (Daemon)                                        │
│  - Admission: Polls NVML for >90% VRAM headroom                             │
│  - Execution: Launches worker in permitted vixana-gpu-worker.slice container│
│  - Termination: Evicts process and verifies VRAM release via NVML           │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Dynamic GPU Control Lifecycle
1. **Dynamic Host Discovery Protocol:** The system interrogates active host `/dev/` nodes at runtime via `stat()` to resolve active major/minor device numbers for `/dev/nvidia*`, `/dev/nvidiactl`, `/dev/nvidia-uvm`, `/dev/dri/*`, `/dev/nvidia-caps/*`.
2. **eBPF Program Attachment:** Attach fail-closed `BPF_CGROUP_DEVICE` eBPF bytecode to `vixana-pipeline.slice` and `vixana-agent.slice` cgroup v2 Unified Hierarchy mounts denying read, write, mmap, ioctl-capable open, and device node creation (`BPF_DEVT_CHAR`, `BPF_DEVT_BLOCK`).
3. **Fail-Closed Startup Probe Check:** Before starting pipeline execution, a test probe process is executed inside `vixana-pipeline.slice`; if device open/read/ioctl access does NOT raise `EACCES` / `EPERM`, startup is immediately aborted.
4. **Inotify Watch Update Policy:** An inotify watch on `/dev/` triggers immediate eBPF rule re-evaluation and probe re-verification if new device nodes appear.
5. **Broker Worker Execution:** `ExclusiveGPULeaseBroker` launches dedicated GPU worker processes inside the permitted `vixana-gpu-worker.slice` cgroup container ONLY after confirming NVML >90% VRAM headroom.
