"""
Canonical two-column interaction operator vocabulary.

Four modules independently grew their own spelling of the same four
operations, which meant a specification produced by one was silently dropped
by another:

  * ``data_transforms``            accepted ratio/div, mult/prod, add, sub
  * ``iterative_feature_research`` accepted ratio, sum, diff, product
  * ``cloud_research_agent``       emitted ratio, sum, diff, product
  * ``stage1_data_council``        prompted the LLM for ratio, mult, add, sub

A research-derived ``product`` interaction therefore reached
``data_transforms``, matched none of its branches, and produced no column and
no warning.  This module is the single source of truth: every producer
normalises through :func:`canonical_interaction_op` and every consumer
evaluates through :func:`apply_interaction_op`.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

# Canonical names.  Aliases map onto these; anything unrecognised is rejected
# rather than silently defaulted, so a typo surfaces instead of quietly
# becoming a ratio.
CANONICAL_OPS: tuple[str, ...] = ("ratio", "mult", "add", "sub")

_OP_ALIASES: dict[str, str] = {
    "ratio": "ratio", "div": "ratio", "divide": "ratio", "/": "ratio",
    "mult": "mult", "prod": "mult", "product": "mult", "times": "mult", "*": "mult",
    "add": "add", "sum": "add", "plus": "add", "+": "add",
    "sub": "sub", "diff": "sub", "difference": "sub", "minus": "sub", "-": "sub",
}

# Guards division against a zero denominator without shifting the numerator's
# scale, matching the epsilon already used by data_transforms.
_EPSILON = 1e-6


def canonical_interaction_op(op: object) -> str | None:
    """Normalise an operator spelling to its canonical name.

    Returns ``None`` for anything unrecognised so callers can skip the
    specification explicitly instead of defaulting to an arbitrary operation.
    """
    if not isinstance(op, str):
        return None
    return _OP_ALIASES.get(op.strip().lower())


def apply_interaction_op(a: pd.Series, b: pd.Series, op: str) -> pd.Series:
    """Evaluate a canonical interaction over two numeric columns.

    Non-numeric entries are coerced to NaN rather than raising, so one dirty
    value cannot abort a whole feature batch.
    """
    canonical = canonical_interaction_op(op)
    if canonical is None:
        raise ValueError(f"Unknown interaction operator: {op!r}")

    a_num = pd.to_numeric(a, errors="coerce")
    b_num = pd.to_numeric(b, errors="coerce")

    if canonical == "ratio":
        return a_num / (b_num.replace(0, np.nan) + _EPSILON)
    if canonical == "mult":
        return a_num * b_num
    if canonical == "add":
        return a_num + b_num
    return a_num - b_num
