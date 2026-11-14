"""Vixana table preparation, ``PrepV56`` (``research_prep_v5_6``, verbatim; ``docs/research/v5_6_feature_engineering_plan.md``).

Runs once per outer training set, before the core; everything is fitted on the training rows only and replayed
on the evaluation rows. Input and output are the harness's column dicts (numbers as floats, everything else as
strings, ``None`` for missing).

- R0: ±infinity becomes missing.
- R1: text columns whose values are numbers ("1,234", "12%", "$5", "(3.5)") become numbers.
- C: constant columns, all-unique non-text string columns (IDs) and exact duplicate columns are dropped.
  Numeric IDs are kept (a row index often carries a time trend; AutoGluon and FLAML keep them too).
- D: date columns (≥ 95% of values parse, day-first or month-first) become year, month, day, weekday, day of
  year, hour/minute when present, days since 1970, cyclic month/weekday/hour, a missing flag, and the gap in
  days between each pair of date columns.
- T: free-text columns (> 1% unique, ≥ 3 words on average; AutoGluon's rule) become length/word/case/digit
  counts, a 64-dimensional SVD of word and character TF-IDF, and out-of-fold linear-model scores on the
  TF-IDF (one column per class, or one for regression). The raw column is kept as a category when fewer than
  half its values are unique.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np

NUMERIC_TEXT = re.compile(r"^\(?[+-]?[$€£¥]?\s*(\d{1,3}(,\d{3})+|\d+)?(\.\d+)?([eE][+-]?\d+)?\s*%?\)?$")
PARSE_SHARE = 0.95       # R1 and D: share of non-missing values that must parse
TEXT_UNIQUE, TEXT_WORDS = 0.01, 3.0
TEXT_KEEP_RAW = 0.5      # keep a text column as a category below this unique share
SVD_DIMS, TFIDF_FEATURES, TEXT_FOLDS = 64, 20000, 5
MAX_DATE_PAIRS = 10


def _num(v: str) -> float | None:
    s = v.strip().replace(" ", "")
    if not s or not NUMERIC_TEXT.match(s) or not any(ch.isdigit() for ch in s):
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()").replace(",", "").rstrip("%").lstrip("$€£¥")
    s = s.replace("$", "").replace("€", "").replace("£", "").replace("¥", "")
    try:
        x = float(s)
    except ValueError:
        return None
    return -x if neg else x


def _strings(col: Sequence[Any]) -> list[str]:
    return [v for v in col if isinstance(v, str) and v.strip() != ""]


def _dates(col: Sequence[Any], dayfirst: bool, fast: bool = False) -> Any:
    import pandas as pd
    s = pd.Series([v if isinstance(v, str) and v.strip() else None for v in col], dtype=object)
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        d = None
        if fast:  # vectorised parse with the format inferred from the first value; kept only if every value parses
            try:
                d = pd.to_datetime(s, errors="coerce", dayfirst=dayfirst, utc=True)
                if d.notna().sum() < s.notna().sum():
                    d = None
            except (ValueError, TypeError):
                d = None
        if d is None:
            d = pd.to_datetime(s, errors="coerce", dayfirst=dayfirst, format="mixed", utc=True)
    return d.dt.tz_convert(None)  # one naive UTC clock, whatever offsets the strings carried


@dataclass
class PrepV56:
    task_type: str
    class_order: Sequence[str] = ()
    seed: int = 0
    text: bool = True
    dates: bool = True
    clean: bool = True
    numtext_min_unique: int = 0  # V5.7: plain digit strings with at most this many levels stay categories
    text_fit_rows: int = 0       # V5.7: SVD and text models fit on at most this many training rows (0 = all)
    text_folds: int = TEXT_FOLDS  # V5.7: folds for the out-of-fold text-model scores
    text_max_iter: int = 2000     # V5.7: logistic-regression iterations for the text scores
    text_char_min: int = 2        # V5.7: shortest character n-gram
    text_char_max_rows: int = 0   # V5.7: character n-grams only up to this many training rows (0 = always)
    fast_dates: bool = False      # V5.7: one inferred date format first, per-value parsing only if it fails
    report: dict[str, list[str]] = field(default_factory=dict)
    _plan: dict[str, tuple] = field(default_factory=dict)
    _dups: list[str] = field(default_factory=list)
    _date_cols: list[str] = field(default_factory=list)

    # ---------------------------------------------------------------- fit
    def fit_transform(self, X: Mapping[str, Sequence[Any]], y: Sequence[Any]) -> dict[str, list]:
        n = len(y)
        self.report = {k: [] for k in ("numeric_text", "dropped_constant", "dropped_id", "dropped_duplicate",
                                       "dates", "text")}
        for c, col in X.items():
            col = list(col)
            strs = _strings(col)
            nonmiss = [v for v in col if v is not None and not (isinstance(v, float) and math.isnan(v))]
            if self.clean and len({str(v) for v in nonmiss}) + (len(nonmiss) < n) <= 1:
                self._plan[c] = ("drop",)
                self.report["dropped_constant"].append(c)
                continue
            if not strs:
                self._plan[c] = ("num",)
                continue
            parsed = [_num(v) for v in strs]
            formatted = any(ch in v for v in strs[:2000] for ch in ",%$€£¥(.")
            if sum(p is not None for p in parsed) >= PARSE_SHARE * len(strs) and (
                    formatted or len(set(strs)) > self.numtext_min_unique):
                self._plan[c] = ("numtext",)
                self.report["numeric_text"].append(c)
                continue
            if self.dates:
                best = None
                for dayfirst in (False, True):
                    ok = _dates(strs[:2000], dayfirst, self.fast_dates).notna().mean()
                    if ok >= PARSE_SHARE and (best is None or ok > best[1]):
                        best = (dayfirst, ok)
                if best is not None:
                    self._plan[c] = ("date", best[0])
                    self._date_cols.append(c)
                    self.report["dates"].append(c)
                    continue
            uniq = len(set(strs)) / max(1, len(strs))
            words = float(np.mean([len(v.split()) for v in strs])) if strs else 0.0
            if self.text and uniq > TEXT_UNIQUE and words >= TEXT_WORDS:
                self._plan[c] = ("text", uniq < TEXT_KEEP_RAW)
                self.report["text"].append(c)
                continue
            if self.clean and len(set(strs)) == len(strs) and len(strs) >= 0.99 * n:
                self._plan[c] = ("drop",)
                self.report["dropped_id"].append(c)
                continue
            self._plan[c] = ("cat",)
        self._fit_text(X, y)
        out = self._apply(X, fit=True)
        if self.clean:  # exact duplicate columns, decided on the training rows
            seen: dict[tuple, str] = {}
            for c in list(out):
                key = tuple("" if v is None else v for v in out[c])
                if len(set(key)) <= 1:  # derived columns that came out constant
                    self._dups.append(c)
                    self.report["dropped_constant"].append(c)
                elif key in seen:
                    self._dups.append(c)
                    self.report["dropped_duplicate"].append(c)
                else:
                    seen[key] = c
            out = {c: v for c, v in out.items() if c not in self._dups}
        return out

    def transform(self, X: Mapping[str, Sequence[Any]]) -> dict[str, list]:
        out = self._apply(X, fit=False)
        return {c: v for c, v in out.items() if c not in self._dups}

    # ---------------------------------------------------------------- text
    def _fit_text(self, X: Mapping[str, Sequence[Any]], y: Sequence[Any]) -> None:
        cols = [c for c, p in self._plan.items() if p[0] == "text"]
        self._text: dict[str, tuple] = {}
        self._train_M: dict[str, Any] = {}
        if not cols:
            return
        from scipy.sparse import hstack
        from sklearn.decomposition import TruncatedSVD
        from sklearn.feature_extraction.text import TfidfVectorizer
        regression = self.task_type == "REGRESSION"
        index = {c: i for i, c in enumerate(self.class_order)}
        target = np.asarray(y, dtype=float) if regression else np.asarray([index[str(v)] for v in y])
        for c in cols:
            docs = [v if isinstance(v, str) else "" for v in X[c]]
            word = TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=TFIDF_FEATURES, sublinear_tf=True)
            char = TfidfVectorizer(analyzer="char_wb", ngram_range=(self.text_char_min, 5), min_df=2,
                                   max_features=TFIDF_FEATURES,
                                   sublinear_tf=True)
            if self.text_char_max_rows and len(docs) > self.text_char_max_rows:
                char = None  # word n-grams only: character n-grams cost most of the time on long tables
            try:
                M = hstack([word.fit_transform(docs)] + ([char.fit_transform(docs)] if char else [])).tocsr()
            except ValueError:  # empty vocabulary
                self._text[c] = (None, None, None, None, None)
                continue
            dims = max(1, min(SVD_DIMS, M.shape[1] - 1, M.shape[0] - 1))
            svd = TruncatedSVD(dims, random_state=self.seed % (2**31)).fit(M[self._rows(M.shape[0])])
            oof, final = self._text_scores(M, target, regression)
            self._text[c] = (word, char, svd, oof, final)
            self._train_M[c] = M  # reused once by the training-row transform, then released

    def _text_scores(self, M: Any, target: np.ndarray, regression: bool) -> tuple[np.ndarray, Any]:
        """Out-of-fold linear scores on the TF-IDF (training rows) and a full-data model (evaluation rows)."""
        from sklearn.linear_model import LogisticRegression, Ridge
        from sklearn.model_selection import KFold, StratifiedKFold

        def model() -> Any:
            return Ridge(alpha=1.0) if regression else LogisticRegression(C=4.0, max_iter=self.text_max_iter)

        k = 1 if regression else len(self.class_order)
        oof = np.zeros((M.shape[0], 1 if k <= 2 else k))  # binary: one log-odds column
        n_folds = self.text_folds
        if not regression:
            n_folds = int(min(TEXT_FOLDS, np.bincount(target).min()))
        if n_folds < 2:
            return oof, None
        split = (KFold if regression else StratifiedKFold)(n_folds, shuffle=True, random_state=self.seed % (2**31))
        for tr, va in split.split(np.zeros(len(target)), target):
            tr = tr[self._rows(len(tr))]
            m = model().fit(M[tr], target[tr])
            oof[va] = self._score(m, M[va], k, regression)
        full = self._rows(M.shape[0])
        return oof, model().fit(M[full], target[full])

    def _rows(self, n: int) -> np.ndarray:
        """Positions of the rows a text model is fitted on: all, or a seeded sample of ``text_fit_rows``."""
        if not self.text_fit_rows or n <= self.text_fit_rows:
            return np.arange(n)
        return np.sort(np.random.default_rng(self.seed % (2**31)).choice(n, self.text_fit_rows, replace=False))

    def _score(self, m: Any, M: Any, k: int, regression: bool) -> np.ndarray:
        if regression:
            return m.predict(M).reshape(-1, 1)
        out = np.full((M.shape[0], k), 1e-6)
        out[:, [int(c) for c in m.classes_]] = m.predict_proba(M)
        return np.log(out[:, 1:2] / out[:, :1]) if k == 2 else np.log(out)

    # ---------------------------------------------------------------- apply
    def _apply(self, X: Mapping[str, Sequence[Any]], fit: bool) -> dict[str, list]:
        out: dict[str, list] = {}
        parsed_dates: dict[str, Any] = {}
        for c, plan in self._plan.items():
            col = list(X[c])
            kind = plan[0]
            if kind == "drop":
                continue
            if kind == "num":
                out[c] = [None if v is None or (isinstance(v, float) and not math.isfinite(v)) else float(v)
                          if not isinstance(v, str) else _num(v) for v in col]
            elif kind == "numtext":
                out[c] = [(_num(v) if isinstance(v, str) else (float(v) if v is not None else None)) for v in col]
                out[c] = [None if v is None or not math.isfinite(v) else v for v in out[c]]
            elif kind == "cat":
                out[c] = [None if v is None else str(v) for v in col]
            elif kind == "date":
                d = _dates(col, plan[1], self.fast_dates)
                parsed_dates[c] = d
                out.update(self._date_features(c, d))
            elif kind == "text":
                out.update(self._text_features(c, col, fit))
                if plan[1]:
                    out[c] = [v if isinstance(v, str) else None for v in col]
        cols = [c for c in self._date_cols if c in parsed_dates][:MAX_DATE_PAIRS + 1]
        for i in range(len(cols)):
            for j in range(i + 1, len(cols)):
                gap = (parsed_dates[cols[j]] - parsed_dates[cols[i]]).dt.total_seconds() / 86400.0
                out[f"{cols[j]}__minus__{cols[i]}__days"] = [None if math.isnan(v) else float(v) for v in gap]
        return out

    @staticmethod
    def _date_features(c: str, d: Any) -> dict[str, list]:
        def vals(s: Any) -> list:
            return [None if v is None or (isinstance(v, float) and math.isnan(v)) else float(v)
                    for v in s.astype(float).tolist()]
        f: dict[str, list] = {}
        f[f"{c}__days"] = vals((d - np.datetime64("1970-01-01")).dt.total_seconds() / 86400.0)
        for part in ("year", "month", "day", "dayofweek", "dayofyear"):
            f[f"{c}__{part}"] = vals(getattr(d.dt, part))
        if (d.dt.hour.fillna(0) != 0).any() or (d.dt.minute.fillna(0) != 0).any():
            f[f"{c}__hour"] = vals(d.dt.hour + d.dt.minute / 60.0)
            f[f"{c}__hour_sin"] = vals(np.sin(2 * np.pi * (d.dt.hour + d.dt.minute / 60.0) / 24))
            f[f"{c}__hour_cos"] = vals(np.cos(2 * np.pi * (d.dt.hour + d.dt.minute / 60.0) / 24))
        f[f"{c}__month_sin"] = vals(np.sin(2 * np.pi * d.dt.month / 12))
        f[f"{c}__month_cos"] = vals(np.cos(2 * np.pi * d.dt.month / 12))
        f[f"{c}__weekday_sin"] = vals(np.sin(2 * np.pi * d.dt.dayofweek / 7))
        f[f"{c}__weekday_cos"] = vals(np.cos(2 * np.pi * d.dt.dayofweek / 7))
        f[f"{c}__missing"] = [1.0 if v else 0.0 for v in d.isna().tolist()]
        return f

    def _text_features(self, c: str, col: list, fit: bool) -> dict[str, list]:
        docs = [v if isinstance(v, str) else "" for v in col]
        f: dict[str, list] = {
            f"{c}__chars": [float(len(v)) for v in docs],
            f"{c}__words": [float(len(v.split())) for v in docs],
            f"{c}__upper": [sum(ch.isupper() for ch in v) / max(1, len(v)) for v in docs],
            f"{c}__digits": [sum(ch.isdigit() for ch in v) / max(1, len(v)) for v in docs],
            f"{c}__punct": [float(sum(ch in "!?.,;:" for ch in v)) for v in docs],
        }
        word, char, svd, oof, final = self._text.get(c, (None,) * 5)
        if word is None:
            return f
        from scipy.sparse import hstack
        M = self._train_M.pop(c, None) if fit else None
        if M is None:
            M = hstack([word.transform(docs)] + ([char.transform(docs)] if char is not None else [])).tocsr()
        Z = svd.transform(M)
        for j in range(Z.shape[1]):
            f[f"{c}__svd{j}"] = Z[:, j].tolist()
        regression = self.task_type == "REGRESSION"
        k = 1 if regression else len(self.class_order)
        S = oof if fit else (self._score(final, M, k, regression) if final is not None else None)
        if S is not None:
            for j in range(S.shape[1]):
                f[f"{c}__score{j}"] = S[:, j].tolist()
        return f
