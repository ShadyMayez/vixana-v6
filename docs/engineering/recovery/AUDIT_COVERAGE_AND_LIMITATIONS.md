# VIXANA V6 — Audit Coverage & Limitations

**Author:** Antigravity (Independent Engineering Recovery Investigator)
**Date:** 2026-10-18
**Scope:** Forensic Inspection Coverage, Protection Accounting, and Methodological Limitations

---

## Accounting of Discovery Coverage

| Metric | Value | Description |
|---|---|---|
| **Total Filesystem Paths Scanned** | `1,321,765` | Every file and directory under `/home/shady/.codex/` |
| **VIXANA Engineering Paths** | `1,126,384` | Paths mapped to VIXANA development |
| **Unrelated Codex Paths** | `6,364` | Internal sessions, plugins, and cache directories (metadata-only) |
| **Sensitive Paths Protected** | `20,310` | Tokens, credentials, keys, and private ledgers (unhashed/unopened) |
| **Filesystem Errors** | `0` | Zero unhandled read or permission exceptions during filesystem walk |
| **Archives Deep-Inspected** | `148` | Every `.zip`, `.tar`, and `.tar.gz` in `.codex` |
| **Archive Members Indexed** | `39,117` | Total files and directories across all 148 archives |
| **Archive Integrity Errors** | `0` (core) / `2` (vendor node_modules) | All VIXANA archives verified intact (`OK`) |
| **Unique First-Party Code Artifacts** | `2,605` | Deduplicated unique first-party engineering components |
| **Tracked in Git HEAD** | `1,414` | Byte-identical to tracked blobs in repository |
| **Untracked in Repository Workspace** | `45` | Present on disk in repo, awaiting git tracking |
| **Superseded by Tracked Revisions** | `339` | Historical intermediate versions replaced in HEAD |
| **Not Integrated (Candidate Recovery)** | `807` | External code, tests, tools, and build recipes |

---

## Protection & Safety Disclosures

1. **Strict Read-Only Enforcement:** No files were created, moved, modified, or deleted within `/home/shady/.codex/` or `/home/shady/Vixana-V6-automl/backend/`. Git HEAD remains at `f624a5a8d7247b741ed6757d573b2f00f6ff07a1`.
2. **Sensitive Material Redaction:** 20,310 sensitive paths containing keywords (`token`, `key`, `secret`, `credential`, `password`, `ledger`, `jwt`, `keystore`) were enumerated for metadata only. Their file contents were neither read, hashed, nor stored.
3. **Memory & Resource Bounding:** Filesystem inventory and archive indexing used streaming generators and 64KB chunked hashing. Large OCI tarballs (>100MB) were inspected at the header level to prevent OOM errors.
4. **Zero-Fit Guarantee:** No machine learning models were fitted, no dataset tokens were minted, and no unapproved runtime modules were executed.