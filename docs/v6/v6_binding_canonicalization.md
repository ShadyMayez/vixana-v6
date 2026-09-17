# V-6 — custody `row_content_bindings` canonicalization

**Reviewer-owned specification.** Reproduced and verified: **1820/1820 agreement** on `v6_cls`,
`r0` → `b23ddd6e15475663`, matching `docs/v6/custody/v6_cls_search_membership.json` exactly.

This was **under-documented, not wrong**. Codex correctly refused to guess or tune an encoding until
it matched — *a binding encoding adjusted until it agrees is fitted to the answer, not verified
against it.* Twelfth halt this project, and the right one.

## The producer, verbatim

```python
# feat: every column of the SEARCH frame except the target. `_row_id` IS INCLUDED.
feat = [c for c in search_df.columns if c != target_col]

for _, row in search_df.iterrows():
    payload = {k: v for k, v in row.items() if k in feat}
    digest  = hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode()
    ).hexdigest()[:16]
    bindings[str(row["_row_id"])] = digest
```

## The three details a feature-only serialization misses

1. **`_row_id` is part of the payload.** Only the *target* is excluded, not the id. This alone
   produces a total mismatch.
2. **`default=str`, not a numeric cast.** `json.dumps` cannot serialize `numpy.float64`, so
   `default=str` stringifies it — the digest is over pandas' string rendering, not over the float.
3. **`.hexdigest()[:16]`** — truncated to 16 hex characters.

Frame: the **search partition as returned by `generate_split`**, in its returned row order, after
the authorized normalization — `Drafted in {0,1,0.0,1.0}` → cast int → `_row_id = f"r{i}"` in
original order.

## Why the bindings matter

They exclude the target, **proved** by permuting it and confirming all bindings byte-identical
across 5916 rows. So they verify *which underlying rows an id denotes* without exposing labels.

> ⛔ **The fairness attack proves identity DELIVERY, not that the selected rows are AUTHORIZED.**
> Set equality over id strings says nothing about which rows those ids point at. The binding check
> supplies the missing half: a wrong filter, wrong order or wrong index base moves the feature
> content under an id and the digest fails.

**Fail closed on any mismatch.** Never re-index until it agrees.

## ⛔ ONE implementation only

Extract this into a single shared helper in `split_policy.py`; both producer and verifier call it.
Do **not** add a second implementation in `v6_arms.py`. The membership-digest bug earlier in this
same task was two components computing the same thing slightly differently, and this project has
already lost a session to that pattern.
