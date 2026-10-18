# Disposable Stage 2 release engineering

This package restores the R15/R16 offline source builder and verification code to Git. It is **not** a host installer or an operational release command. The engine's production pin remains the historical accepted commit `185f2add38055e91b4c76854456d249ce28a5e58` and tree `7fc4cc3461e41761e0b9ed0e7762d7d58ac155ab`. The current R29 tree is different. Any new release specification, privileged policy application, account setup, service-context denial or selector change requires its separate review and authorization.

Provenance in the R30 recovery catalog:

- REC-1597: corrected R16 `release_engine.py`, copied byte-identically from the R16 Science correction archive.
- REC-1566 and REC-1567: R15 `custody_policy.py` and `dependency_audit.py`, adapted only to use package-relative imports.
- REC-1611: corrected R16 `test_release_engine.py`; its 37 synthetic `PipelineTests` were adapted into `tests/v6/test_r30_release_engineering.py`. The separate OS-boundary test class was not imported or executed in this batch.
- REC-1573: earlier R15 release engine. Direct diff against R16 found only a transfer-chunk hook and safer file-descriptor closure around create-only adoption; the R16 version supersedes it for this package.
- REC-1552 and REC-1565: corrected R14 proposal/post-creation document validator and its 31 synthetic tests. The validator is copied byte-identically; the test uses a package import. `OWNER_DECISION_TEMPLATE.json` is copied from that same accepted archive because the validator loads it at import. The earlier R14 validator is not used.

All originals are SHA-256-bound in the recovery catalog and independently rehashed by the register builder. The code does not import VIXANA modules. Tests create temporary Git repositories and synthetic files, then exercise exact source identity, path/mode restrictions, interruption handling, copy-time mutation detection, receipt tampering and policy observation. `pinned=False` in tests applies only to generated fixtures. Passing them is not proof of root-owned custody or runtime readiness.

Run:

```sh
python -m unittest tests.v6.test_r30_release_engineering -v
python -O -m unittest tests.v6.test_r30_release_engineering -v
python -m unittest tests.v6.test_r30_decision_validator -v
python -O -m unittest tests.v6.test_r30_decision_validator -v
```

The R14 validator uses a fake authenticated verifier and NSS in its tests. Its successful result is explicitly review-only and never `host_installation_authorized`. No real approvals, account creation or host installation are performed by these tests.
