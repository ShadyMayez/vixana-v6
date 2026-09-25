# PRE1-R-CONT N58 feature-name audit

This is non-confirmatory development evidence. It uses the 58 entries of
`n58_materialization_inventory_v1.json`, the corresponding immutable ARFF
headers, and their materialization manifests. Each ARFF header's ordered
feature names matched its manifest before the name checks were applied.

| Check | Result |
|---|---:|
| Tasks checked | 58 |
| Ordered input features checked | 28,932 |
| Duplicate exact source names | 0 |
| Duplicate display names after ARFF quote decoding | 0 |
| Duplicate display names after Unicode NFC normalization | 0 |
| Duplicate display names after Unicode NFKC normalization | 0 |
| Case-folded name collisions | 0 |
| Duplicate materialized storage names | 0 |
| Collisions under the unsuffixed storage sanitizer | 0 |
| Target or `__target__` collisions | 0 |
| `prog_`, `generated_feature_`, or `feature_` prefix collisions | 0 |
| Empty or whitespace-only names | 0 |
| Tasks with quoted feature labels | 1 (359994) |
| Tasks with non-ASCII labels | 1 (34536) |
| Tasks with special characters | 6 (43, 3954, 7592, 34536, 146606, 359962) |

For Task 359994, source labels `'X'` and `'Y'` decode to semantic/display
names `X` and `Y`; the sealed materialization uses `f__X_` and `f__Y_` as
storage columns. The successor mapping binds both representations to ordinal
execution IDs without renaming Arrow columns.

`N58_SOURCE_NAME_COLLISIONS = 0`

`N58_PROMPT_DISPLAY_COLLISIONS = 0`

`N58_STORAGE_SANITIZATION_COLLISIONS = 0`

No roster exclusion or collision suffix policy was needed. Any future genuine
prompt-display collision remains a scientific review stop, not a reason to
remove a task or silently alter its model-visible name.
