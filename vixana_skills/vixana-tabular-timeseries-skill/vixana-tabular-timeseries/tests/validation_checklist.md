# Validation Checklist

- A temporal dataset cannot use random split.
- Rolling target features are shifted.
- Future covariates are known-in-advance.
- Panel time splits do not leak future entity rows.
- All preprocessing is fit within training folds.
- Optional libraries missing should degrade gracefully.
