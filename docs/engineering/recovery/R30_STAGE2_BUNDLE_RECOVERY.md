# Pre-R12 Stage 2 bundle custody recovery

The historical scientific-closure handoff at SHA-256 `d937a03f031cf7b0a585ea9730fab22453a0d20b149c5ea1596cdd032b4c6e62` was treated as a read-only origin. `tools/recovery/historical_stage2_bundle.py` is byte-identical to its accepted `verify_bundle.py` (REC-2587, SHA-256 `98feb8a62ccebe0583f556139d7d7bd30b3101c591dd78f6a5f6daa8dc198a64`). The historical test (REC-2345) was adapted only to import the repository-owned module from `tests/v6/test_r30_historical_stage2_bundle.py`.

This recovers a **bounded historical ZIP custody verifier**: it checks member inventory, names, regular-file types, forbidden paths/extensions, digest mapping, optional candidate allowlist, and ZIP integrity. The 19 fixture cases pass in normal and optimized Python. A read-only run against the original closure archive verified 1,208 manifested members. No archive member was extracted or executed.

Its size checks occur after `ZipFile.testzip()`, so this historical implementation must not be advertised as a hardened verifier for arbitrary hostile ZIPs. It remains a tool for the known archived format, not a live source installer, transaction engine, scientific approval, or runtime authorization. The unsafe R11 in-place transaction path remains blocked. The accepted R29 scientific source is unchanged.
