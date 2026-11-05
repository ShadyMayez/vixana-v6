"""RESEARCH_ONLY numbers inside text (vs_autogluon_v1 Stage L loss review, cause T10). V5.6's preparation parses
plain and currency-formatted numbers only, so on ae_price_prediction the list price ("26.95 USD") and on
Indicators_of_Anxiety_or_Depression the confidence intervals ("22.7 - 24.3", 12,037 levels) stay categories: costly
for one-hot members and of no use as levels. This step runs before V5.6's preparation, decides each column's plan on
the training rows only, and rewrites three shapes when at least 95% of a column's non-missing strings match:

- ``unit``: a number after a currency sign or before a space and a short unit ("26.95 USD", "12 kg", "€ 3.5"),
  one unit on at least 90% of the values (codes such as "VS1" or "CO10" do not match) -> the number;
- ``range``: two numbers joined by "-", "–" or "to", the second not below the first ("22.7 - 24.3"; a date such as
  "2019-01" does not count) -> ``<c>__lo``, ``<c>__hi``, ``<c>__width``;
- ``list``: a JSON-style list ('["XS", "S"]') -> ``<c>__n`` (its length); the column itself is kept.

Anything else is passed through unchanged for V5.6's preparation.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any, Mapping, Sequence

NUM = r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
UNIT = re.compile(rf"^\s*(?:([$€£¥])\s*)?({NUM})(?:\s+([A-Za-z$€£¥%/.]{{1,12}}))?\s*$")
RANGE = re.compile(rf"^\s*({NUM})\s*(?:-|–|to)\s*({NUM})\s*$")
LIST = re.compile(r"^\s*\[.*\]\s*$", re.S)
PARSE_SHARE, UNIT_SHARE, SAMPLE = 0.95, 0.9, 5000


def _f(s: str) -> float:
    return float(s.replace(",", ""))


def _list_len(v: str) -> float | None:
    try:
        x = json.loads(v)
    except ValueError:
        return None
    return float(len(x)) if isinstance(x, list) else None


class UnitPrep:
    def __init__(self) -> None:
        self.plan: dict[str, str] = {}

    def fit(self, X: Mapping[str, Sequence[Any]]) -> "UnitPrep":
        for c, col in X.items():
            strs = [v for v in list(col)[:SAMPLE] if isinstance(v, str) and v.strip()]
            if not strs:
                continue
            need = PARSE_SHARE * len(strs)
            plain = sum(bool(re.fullmatch(rf"\s*{NUM}\s*", v)) for v in strs)
            if plain >= need:
                continue  # plain numbers: V5.6's preparation handles them
            ranges = [m for v in strs if (m := RANGE.match(v))]
            if len(ranges) >= need and sum(_f(m.group(2)) >= _f(m.group(1)) for m in ranges) >= need:
                self.plan[c] = "range"  # low <= high, so dates such as "2019-01" are not ranges
            elif self._unit(strs, need):
                self.plan[c] = "unit"
            elif sum(bool(LIST.match(v)) and _list_len(v) is not None for v in strs) >= need:
                self.plan[c] = "list"
        return self

    @staticmethod
    def _unit(strs: list[str], need: float) -> bool:
        units = [(m.group(1) or "") + "|" + (m.group(3) or "") for v in strs if (m := UNIT.match(v))]
        if len(units) < need or all(u == "|" for u in units):
            return False
        top = max(set(units), key=units.count)
        return top != "|" and units.count(top) >= UNIT_SHARE * len(units)

    def transform(self, X: Mapping[str, Sequence[Any]]) -> dict[str, list]:
        out: dict[str, list] = {}
        for c, col in X.items():
            kind = self.plan.get(c)
            col = list(col)
            if kind is None:
                out[c] = col
            elif kind == "unit":
                out[c] = [_f(m.group(2)) if isinstance(v, str) and (m := UNIT.match(v)) else None for v in col]
            elif kind == "range":
                lo, hi = [], []
                for v in col:
                    m = RANGE.match(v) if isinstance(v, str) else None
                    lo.append(_f(m.group(1)) if m else None)
                    hi.append(_f(m.group(2)) if m else None)
                out[f"{c}__lo"], out[f"{c}__hi"] = lo, hi
                out[f"{c}__width"] = [None if a is None or b is None else b - a for a, b in zip(lo, hi)]
            else:
                out[c] = col
                out[f"{c}__n"] = [_list_len(v) if isinstance(v, str) else None for v in col]
        return {c: [None if isinstance(v, float) and not math.isfinite(v) else v for v in vals]
                for c, vals in out.items()}

    def report(self) -> dict[str, list[str]]:
        return {k: sorted(c for c, p in self.plan.items() if p == k) for k in ("unit", "range", "list")}
