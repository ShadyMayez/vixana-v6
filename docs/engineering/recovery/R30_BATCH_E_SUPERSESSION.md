# R30 alleged-supersession byte and Git-object check

The original audit labeled 339 historical files `SUPERSEDED_BY_TRACKED` by filename. `scripts/recovery/reconcile_superseded.py` reopens those exact disk/archive origins without extracting or executing them, rejects nonregular or duplicate archive members, rechecks their catalog SHA-256 digests, computes each origin's Git blob ID, and compares it with every blob in the current committed tree. The check is limited to this repository's SHA-1 Git object format.

All **339/339 original hashes matched**. **0/339** historical blobs are byte-identical to a current tracked blob. Sixty blob IDs exist somewhere in the local Git object database, but this existence check does not establish reachability from a branch, acceptance, or behavioral equivalence. The remaining 279 were not found as local Git objects. The per-ID facts are in `R30_SUPERSESSION_BYTE_COMPARISON.csv`.

No case is relabeled a verified functional supersession on this evidence. The 339 records remain `UNRESOLVED_WITH_EVIDENCE` in `R30_RECOVERY_REGISTER.csv`. In particular, a historical controller, authority, or scientific source variant requires source/behavior review before it can replace current code. This is not an instruction to copy those versions or remove their origin evidence.

Reproduce from the repository root with read-only access to the original evidence:

```sh
python scripts/recovery/reconcile_superseded.py \
  --catalog docs/engineering/recovery/REPOSITORY_INTEGRATION_RECONCILIATION.csv \
  --evidence-root /home/shady/.codex --repo . \
  --output docs/engineering/recovery/R30_SUPERSESSION_BYTE_COMPARISON.csv
python -m unittest discover -s tests/v6 -p test_r30_supersession_reconciliation.py -v
python -O -m unittest discover -s tests/v6 -p test_r30_supersession_reconciliation.py -v
```

This report includes source paths and digests, not historical source bytes, private inventories, ledger contents, or key material.
