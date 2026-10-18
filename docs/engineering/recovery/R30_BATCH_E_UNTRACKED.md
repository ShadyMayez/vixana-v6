# R30 historical untracked-path reconciliation

`R30_UNTRACKED_PHYSICAL_RECONCILIATION.csv` records a fresh, path-by-path inspection of the 45 records that the original audit labeled `UNTRACKED_IN_REPO`. The repository-owned `scripts/recovery/reconcile_untracked.py` checks each catalog SHA-256 against the physical regular file, refuses symlink components and path traversal, verifies Python syntax without importing it, and checks native Git tracking. The 45 original paths are present, all 45 hashes match, and all 45 remain untracked. Each has a tracked canonical source or test counterpart, but none has identical bytes.

Those byte differences do not by themselves establish regression, approval, or functional supersession. The 45 historical variants remain `UNRESOLVED_WITH_EVIDENCE` in the master register. They are preserved in place; this batch neither stages them nor executes them. They require source-level compatibility and Science review before any accepted scientific behavior is replaced.

Reproduce with read-only access to the historical paths:

```sh
python scripts/recovery/reconcile_untracked.py \
  --catalog docs/engineering/recovery/REPOSITORY_INTEGRATION_RECONCILIATION.csv \
  --repo . \
  --output docs/engineering/recovery/R30_UNTRACKED_PHYSICAL_RECONCILIATION.csv
python -m unittest discover -s tests/v6 -p test_r30_untracked_reconciliation.py -v
python -O -m unittest discover -s tests/v6 -p test_r30_untracked_reconciliation.py -v
```

The CSV contains paths and hashes, not source bytes, private file contents, or signing-key material.
