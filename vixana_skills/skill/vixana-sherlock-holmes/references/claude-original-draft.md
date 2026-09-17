---
name: vixana-sherlock-holmes
description: >
  The Sherlock Holmes intelligence layer for Vixana. Use this skill whenever Vixana needs to
  reason deeply about data before touching it, search the internet for pre-trained models or
  algorithms on Kaggle/HuggingFace/GitHub/ArXiv, detect accuracy plateaus and break out of
  loops, handle time series data, or apply any advanced data processing and engineering
  technique. This skill gives Vixana the ability to SEE BEYOND the standard choices by
  forming hypotheses about the DATA ITSELF first — understanding its nature, structure,
  pathologies, and best-fit techniques before running any preprocessing or model selection.
  Also covers the full universe of data processing, feature engineering, and model knowledge.
compatibility: "Python >=3.11. Requires: vixana-automl skill, vixana-model-preprocessing-diversity skill. Additional: arxiv, kaggle, huggingface_hub, requests, prophet, statsmodels, tslearn, sktime"
---

# Vixana Sherlock Holmes Skill
## "The data always tells a story. You just have to know how to read it."

This skill gives Vixana a completely new first step before anything else runs:
**DATA UNDERSTANDING** — deep, reasoning-based observation of what the data IS,
not just what it contains. Like Sherlock Holmes observing a person before speaking a word.

---

## PART 1: THE SHERLOCK HOLMES ENGINE

### What Is It?

Before DataProfiler runs any ydata-profiling.
Before FeatureEngineer touches a column.
Before HypothesisOrchestrator proposes a single model.

**SherlockAgent runs first.** It reads the raw data with pure reasoning and asks:

> "What kind of world does this data come from? What story is it trying to tell?
> What has happened to it before it reached me? What is hiding in it that
> standard tools will miss? What is the single most important thing to understand
> about this data before I do anything else?"

---

### SherlockAgent — Full Implementation

```python
# backend/agents/sherlock_agent.py

import pandas as pd
import numpy as np
import requests
from ollama import Client as OllamaClient

class SherlockAgent:
    """
    First agent to run. Forms deep hypotheses about the data's nature
    before any preprocessing or model selection occurs.
    Inspires all downstream agents with its observations.
    """

    def __init__(self, llm_client: OllamaClient):
        self.llm = llm_client
        self.search_engine = VixanaSearchEngine()  # see Part 3

    def observe(self, df: pd.DataFrame, target_col: str) -> dict:
        """
        The Sherlock method. Runs in 3 phases:
        Phase 1: Silent observation (pure statistics, no LLM)
        Phase 2: Deep reasoning (LLM forms hypotheses about data nature)
        Phase 3: Search validation (search internet if data is novel/hard)
        """
        # PHASE 1: Observe silently
        clues = self._collect_clues(df, target_col)

        # PHASE 2: Reason about the clues
        deductions = self._reason(clues)

        # PHASE 3: Search if needed
        if deductions["needs_external_search"]:
            search_results = self.search_engine.search_for_task(
                task_description=deductions["data_description"],
                search_type="general_first"
            )
            deductions["external_knowledge"] = search_results

        return deductions

    def _collect_clues(self, df: pd.DataFrame, target_col: str) -> dict:
        """Phase 1: Pure statistical observation — no LLM, no assumptions."""
        y = df[target_col]
        X = df.drop(columns=[target_col])

        clues = {
            # Basic shape
            "n_rows": len(df),
            "n_cols": len(X.columns),
            "memory_mb": df.memory_usage(deep=True).sum() / 1e6,

            # Target analysis
            "target_dtype": str(y.dtype),
            "target_nunique": y.nunique(),
            "target_distribution": y.value_counts(normalize=True).to_dict() if y.nunique() < 50 else "continuous",
            "target_skewness": float(y.skew()) if pd.api.types.is_numeric_dtype(y) else None,
            "imbalance_ratio": float(y.value_counts().max() / y.value_counts().min()) if y.nunique() < 50 else None,

            # Feature analysis
            "numeric_cols": list(X.select_dtypes(include=np.number).columns),
            "categorical_cols": list(X.select_dtypes(include="object").columns),
            "datetime_cols": list(X.select_dtypes(include="datetime").columns),
            "bool_cols": list(X.select_dtypes(include="bool").columns),
            "high_cardinality_cols": [c for c in X.select_dtypes(include="object").columns if X[c].nunique() > 20],
            "low_variance_cols": [c for c in X.select_dtypes(include=np.number).columns if X[c].std() < 1e-6],
            "constant_cols": [c for c in X.columns if X[c].nunique() == 1],

            # Missing data patterns
            "missing_total_pct": float(df.isnull().mean().mean()),
            "missing_by_col": df.isnull().mean().to_dict(),
            "cols_missing_over_50pct": [c for c in df.columns if df[c].isnull().mean() > 0.5],
            "missing_pattern": self._detect_missing_pattern(df),

            # Statistical properties
            "numeric_skewness": X.select_dtypes(include=np.number).skew().to_dict(),
            "numeric_kurtosis": X.select_dtypes(include=np.number).kurt().to_dict(),
            "outlier_cols": self._detect_outliers(X),
            "correlations_with_target": self._correlations(X, y),
            "multicollinear_pairs": self._detect_multicollinearity(X),

            # Time series clues
            "has_datetime_index": pd.api.types.is_datetime64_any_dtype(df.index),
            "has_datetime_cols": len(list(X.select_dtypes(include="datetime").columns)) > 0,
            "suspected_time_series": self._suspect_time_series(df, X),
            "time_series_frequency": self._detect_ts_frequency(df, X),

            # Data quality
            "duplicate_rows_pct": float(df.duplicated().mean()),
            "near_duplicate_cols": self._near_duplicate_cols(X),
            "data_leakage_suspects": self._suspect_leakage(X, y),

            # Advanced patterns
            "suspected_clusters": self._suspect_clusters(X),
            "suspected_nonlinear": self._suspect_nonlinear(X, y),
            "suspected_interactions": self._suspect_interactions(X, y),
            "text_like_cols": [c for c in X.select_dtypes(include="object").columns if X[c].str.split().str.len().mean() > 3],
        }

        # Infer task type
        if y.nunique() == 2:
            clues["task_type"] = "binary_classification"
        elif 2 < y.nunique() <= 20 and not pd.api.types.is_float_dtype(y):
            clues["task_type"] = "multiclass_classification"
        elif pd.api.types.is_numeric_dtype(y) and y.nunique() > 20:
            clues["task_type"] = "regression"
        else:
            clues["task_type"] = "unknown"

        if clues["suspected_time_series"]:
            clues["task_type"] = f"timeseries_{clues['task_type']}"

        return clues

    def _reason(self, clues: dict) -> dict:
        """Phase 2: LLM reasons about the clues and forms deep hypotheses."""

        prompt = f"""
You are Vixana's Sherlock Holmes intelligence module. You have just observed the following
statistical clues about a dataset. Reason deeply about what this data IS before deciding
what to do with it.

## CLUES OBSERVED:
{clues}

## YOUR TASK:
Think like Sherlock Holmes. Form hypotheses about:

1. DATA NATURE: What kind of real-world phenomenon does this data represent?
   (e.g., "This looks like medical diagnostic data with severe class imbalance,
   likely rare disease detection")

2. DATA PATHOLOGIES: What is wrong or unusual about this data that standard
   tools will miss? (e.g., missing data is not random — it has a pattern,
   suggesting the missingness itself is informative)

3. HIDDEN SIGNALS: What features are likely to be most predictive and why?
   What interactions between features are likely important?

4. BEST APPROACH: Given the nature of this data, what is the SINGLE most
   important thing to do first? What approach is likely to work best and why?

5. WHAT TO AVOID: What approaches will definitely fail for this data and why?

6. NOVELTY ASSESSMENT: Is this a standard well-understood problem type, or
   something unusual that requires searching for specialized approaches?
   Rate novelty 0-10 (0=textbook problem, 10=never seen before).

7. TIME SERIES AWARENESS: If time patterns are detected, what temporal
   structure exists? (trend, seasonality, cycles, regime changes?)

8. SEARCH NEEDED: Should we search the internet for specialized pre-trained
   models, papers, or techniques? (True if novelty > 6 or accuracy expected < 70%)

Respond in JSON format with keys:
- data_nature (str)
- data_pathologies (list of str)
- hidden_signals (list of str)
- best_approach (str)
- approaches_to_avoid (list of str)
- novelty_score (int 0-10)
- novelty_reason (str)
- time_series_structure (dict or null)
- needs_external_search (bool)
- search_queries (list of str, max 3)
- data_description (str, one paragraph for search queries)
- preprocessing_hypotheses (list of str, ordered by confidence)
- model_hypotheses (list of str, ordered by confidence)
- confidence_in_analysis (float 0-1)
- sherlock_summary (str, one powerful insight in plain English)
"""

        response = self.llm.chat(
            model="qwen3:4b",
            messages=[{"role": "user", "content": prompt}]
        )

        import json
        try:
            deductions = json.loads(response["message"]["content"])
        except Exception:
            # Fallback if LLM doesn't return clean JSON
            deductions = {
                "data_nature": "Unknown — JSON parse failed",
                "needs_external_search": False,
                "novelty_score": 3,
                "preprocessing_hypotheses": [],
                "model_hypotheses": [],
                "sherlock_summary": response["message"]["content"][:200]
            }

        deductions["raw_clues"] = clues
        return deductions

    # ─── Helper Methods ──────────────────────────────────────────────────────

    def _detect_missing_pattern(self, df: pd.DataFrame) -> str:
        """MCAR / MAR / MNAR detection via simple correlation of missingness."""
        missing_flags = df.isnull().astype(int)
        if missing_flags.sum().sum() == 0:
            return "none"
        correlations = missing_flags.corr().abs()
        max_corr = correlations.values[correlations.values < 1].max() if len(correlations) > 1 else 0
        if max_corr > 0.5:
            return "MAR"  # Missing At Random — missingness correlated with other cols
        return "MCAR"  # Missing Completely At Random

    def _detect_outliers(self, X: pd.DataFrame) -> list:
        """IQR-based outlier detection per numeric column."""
        outlier_cols = []
        for col in X.select_dtypes(include=np.number).columns:
            Q1, Q3 = X[col].quantile(0.25), X[col].quantile(0.75)
            IQR = Q3 - Q1
            outlier_pct = ((X[col] < Q1 - 3 * IQR) | (X[col] > Q3 + 3 * IQR)).mean()
            if outlier_pct > 0.01:
                outlier_cols.append({"col": col, "outlier_pct": float(outlier_pct)})
        return outlier_cols

    def _correlations(self, X: pd.DataFrame, y: pd.Series) -> dict:
        """Pearson correlation of numeric features with target."""
        corrs = {}
        if pd.api.types.is_numeric_dtype(y):
            for col in X.select_dtypes(include=np.number).columns:
                corrs[col] = float(X[col].corr(y))
        return corrs

    def _detect_multicollinearity(self, X: pd.DataFrame) -> list:
        """Find pairs of features with correlation > 0.95."""
        num = X.select_dtypes(include=np.number)
        if len(num.columns) < 2:
            return []
        corr = num.corr().abs()
        pairs = []
        for i in range(len(corr.columns)):
            for j in range(i + 1, len(corr.columns)):
                if corr.iloc[i, j] > 0.95:
                    pairs.append((corr.columns[i], corr.columns[j], float(corr.iloc[i, j])))
        return pairs

    def _suspect_time_series(self, df: pd.DataFrame, X: pd.DataFrame) -> bool:
        """Heuristic: is this likely a time series dataset?"""
        # Check index
        if pd.api.types.is_datetime64_any_dtype(df.index):
            return True
        # Check for datetime columns
        if len(X.select_dtypes(include="datetime").columns) > 0:
            return True
        # Check for column names suggesting time
        time_keywords = ["date", "time", "year", "month", "day", "hour", "week",
                         "timestamp", "period", "quarter", "datetime"]
        for col in df.columns:
            if any(kw in col.lower() for kw in time_keywords):
                return True
        # Check if index is monotonically increasing integers (could be time index)
        if df.index.is_monotonic_increasing and len(df) > 100:
            return True
        return False

    def _detect_ts_frequency(self, df: pd.DataFrame, X: pd.DataFrame) -> str:
        """Try to detect time series frequency."""
        datetime_cols = X.select_dtypes(include="datetime").columns
        if len(datetime_cols) > 0:
            col = datetime_cols[0]
            diffs = df[col].sort_values().diff().dropna()
            median_diff = diffs.median()
            if median_diff <= pd.Timedelta("1H"):
                return "hourly"
            elif median_diff <= pd.Timedelta("1D"):
                return "daily"
            elif median_diff <= pd.Timedelta("7D"):
                return "weekly"
            elif median_diff <= pd.Timedelta("31D"):
                return "monthly"
            else:
                return "yearly"
        return "unknown"

    def _near_duplicate_cols(self, X: pd.DataFrame) -> list:
        """Detect columns that are near-duplicates of each other."""
        num = X.select_dtypes(include=np.number)
        pairs = []
        cols = list(num.columns)
        for i in range(len(cols)):
            for j in range(i + 1, len(cols)):
                corr = abs(num[cols[i]].corr(num[cols[j]]))
                if corr > 0.99:
                    pairs.append((cols[i], cols[j]))
        return pairs

    def _suspect_leakage(self, X: pd.DataFrame, y: pd.Series) -> list:
        """Flag features with suspiciously high correlation to target."""
        suspects = []
        if pd.api.types.is_numeric_dtype(y):
            for col in X.select_dtypes(include=np.number).columns:
                corr = abs(X[col].corr(y))
                if corr > 0.95:
                    suspects.append({"col": col, "corr": float(corr), "warning": "possible data leakage"})
        return suspects

    def _suspect_clusters(self, X: pd.DataFrame) -> bool:
        """Quick check: does the data appear to have natural clusters?"""
        num = X.select_dtypes(include=np.number).dropna()
        if len(num) < 100 or len(num.columns) < 2:
            return False
        sample = num.sample(min(500, len(num)), random_state=42)
        from sklearn.preprocessing import StandardScaler
        from sklearn.cluster import KMeans
        scaled = StandardScaler().fit_transform(sample)
        inertias = []
        for k in [2, 3, 4]:
            km = KMeans(n_clusters=k, random_state=42, n_init=5)
            km.fit(scaled)
            inertias.append(km.inertia_)
        # If inertia drops significantly, clusters likely exist
        return (inertias[0] - inertias[-1]) / inertias[0] > 0.3

    def _suspect_nonlinear(self, X: pd.DataFrame, y: pd.Series) -> bool:
        """Quick check: does a linear model perform much worse than a tree?"""
        from sklearn.linear_model import Ridge, LogisticRegression
        from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor
        from sklearn.preprocessing import StandardScaler
        from sklearn.model_selection import cross_val_score

        num = X.select_dtypes(include=np.number).fillna(0)
        if len(num.columns) == 0 or len(num) < 50:
            return False

        sample_X = num.sample(min(500, len(num)), random_state=42)
        sample_y = y.loc[sample_X.index]

        try:
            scaler = StandardScaler()
            X_scaled = scaler.fit_transform(sample_X)
            if pd.api.types.is_numeric_dtype(y) and y.nunique() > 20:
                linear_score = cross_val_score(Ridge(), X_scaled, sample_y, cv=3, scoring="r2").mean()
                tree_score = cross_val_score(DecisionTreeRegressor(max_depth=5), X_scaled, sample_y, cv=3, scoring="r2").mean()
            else:
                linear_score = cross_val_score(LogisticRegression(max_iter=200), X_scaled, sample_y, cv=3).mean()
                tree_score = cross_val_score(DecisionTreeClassifier(max_depth=5), X_scaled, sample_y, cv=3).mean()

            return (tree_score - linear_score) > 0.05
        except Exception:
            return False

    def _suspect_interactions(self, X: pd.DataFrame, y: pd.Series) -> bool:
        """Simple check: polynomial features improve score meaningfully?"""
        from sklearn.preprocessing import PolynomialFeatures, StandardScaler
        from sklearn.linear_model import LogisticRegression, Ridge
        from sklearn.model_selection import cross_val_score

        num = X.select_dtypes(include=np.number).fillna(0)
        if len(num.columns) > 20 or len(num) < 100:
            return False

        try:
            scaler = StandardScaler()
            X_scaled = scaler.fit_transform(num.sample(min(300, len(num)), random_state=42))
            sample_y = y.iloc[:len(X_scaled)]
            X_poly = PolynomialFeatures(degree=2, include_bias=False).fit_transform(X_scaled)

            if pd.api.types.is_numeric_dtype(y) and y.nunique() > 20:
                base = cross_val_score(Ridge(), X_scaled, sample_y, cv=3, scoring="r2").mean()
                poly = cross_val_score(Ridge(), X_poly, sample_y, cv=3, scoring="r2").mean()
            else:
                base = cross_val_score(LogisticRegression(max_iter=200), X_scaled, sample_y, cv=3).mean()
                poly = cross_val_score(LogisticRegression(max_iter=200), X_poly, sample_y, cv=3).mean()

            return (poly - base) > 0.03
        except Exception:
            return False
```

---

## PART 2: THE COMPLETE KNOWLEDGE UNIVERSE

### 2A — Full Data Processing Technology

Every data transformation technique Vixana should know and be able to apply:

#### SCALING & NORMALIZATION
```python
SCALING_TECHNIQUES = {
    "StandardScaler": "Zero mean, unit variance. Best for: linear models, SVM, neural nets",
    "MinMaxScaler": "Scale to [0,1]. Best for: neural nets, KNN, when distribution is bounded",
    "RobustScaler": "Median/IQR based. Best for: data with outliers",
    "MaxAbsScaler": "Scale by max absolute value. Best for: sparse data",
    "Normalizer": "L1/L2 norm per sample. Best for: text data, frequency vectors",
    "QuantileTransformer": "Maps to uniform/Gaussian. Best for: non-Gaussian distributions",
    "PowerTransformer": "Yeo-Johnson/Box-Cox. Best for: skewed data, make Gaussian",
    "Log1pTransformer": "log(1+x). Best for: right-skewed count data",
    "SqrtTransformer": "sqrt(x). Best for: moderate right skew, count data",
    "ReciprocalTransformer": "1/x. Best for: ratio/rate data with extreme values",
    "BinaryThresholdScaler": "Binarize at threshold. Best for: presence/absence features",
}
```

#### ENCODING TECHNIQUES
```python
ENCODING_TECHNIQUES = {
    "OneHotEncoder": "Dummy variables. Best for: low cardinality (<20 unique), nominal",
    "OrdinalEncoder": "Integer encoding. Best for: ordinal categories (low/med/high)",
    "TargetEncoder": "Mean target per category. Best for: high cardinality, tree models",
    "LeaveOneOutEncoder": "Target encoding without leakage. Best for: small datasets",
    "BinaryEncoder": "Binary representation. Best for: medium-high cardinality",
    "HashingEncoder": "Hash function. Best for: very high cardinality, memory constrained",
    "FrequencyEncoder": "Replace with frequency. Best for: high cardinality, tree models",
    "WOEEncoder": "Weight of Evidence. Best for: binary classification, credit scoring",
    "CatBoostEncoder": "Ordered target encoding. Best for: gradient boosting with categoricals",
    "EmbeddingEncoder": "Neural embedding. Best for: very high cardinality, NLP-like",
    "BaseNEncoder": "Base N encoding. Best for: medium-high cardinality",
    "CountEncoder": "Replace with count. Best for: high cardinality",
    "RankHotEncoder": "Rank-based. Best for: ordinal with non-linear effects",
    "GrayEncoder": "Gray code encoding. Best for: ordered categories",
}
```

#### IMPUTATION TECHNIQUES
```python
IMPUTATION_TECHNIQUES = {
    "MeanImputer": "Replace with column mean. Best for: MCAR, numeric, small missingness",
    "MedianImputer": "Replace with median. Best for: MCAR with outliers, numeric",
    "ModeImputer": "Replace with mode. Best for: categorical, MCAR",
    "ConstantImputer": "Fill with 0 or 'missing'. Best for: tree models, MAR",
    "KNNImputer": "k-NN based imputation. Best for: MAR, small-medium datasets",
    "IterativeImputer": "MICE — model each column. Best for: MAR, complex patterns",
    "MissForestImputer": "Random Forest imputation. Best for: mixed types, MNAR",
    "GainImputer": "GAN-based imputation. Best for: MNAR, complex dependencies",
    "SoftImputer": "Matrix factorization. Best for: sparse matrices",
    "MissingnessIndicator": "Add binary flag for missing. Best for: MNAR — missingness is signal",
    "ForwardFill": "Propagate last known. Best for: time series, sequential data",
    "BackwardFill": "Propagate next known. Best for: time series",
    "InterpolateLinear": "Linear interpolation. Best for: smooth time series",
    "InterpolateSpline": "Spline interpolation. Best for: smooth, non-linear time series",
    "GroupImputer": "Impute within groups. Best for: grouped data (by category/region)",
}
```

#### FEATURE ENGINEERING TECHNIQUES
```python
FEATURE_ENGINEERING = {
    # Numerical
    "PolynomialFeatures": "Degree 2/3 products. Best for: interactions suspected, linear models",
    "InteractionFeatures": "Selected pairwise products. Best for: known domain interactions",
    "RatioFeatures": "A/B features. Best for: ratio data (revenue/users, speed=dist/time)",
    "DifferenceFeatures": "A-B features. Best for: comparison, change detection",
    "LogFeatures": "log(x+1) of numeric. Best for: right-skewed, multiplicative relationships",
    "BinFeatures": "Equal-width/quantile binning. Best for: non-linear effects, outliers",
    "KMeansFeatures": "Distance to cluster centers. Best for: clustered data",
    "RBFFeatures": "Radial basis function. Best for: non-linear, SVM-like features",
    "IsotonicFeatures": "Monotone transformation. Best for: monotone relationships",

    # Deep Feature Synthesis
    "FeaturetoolsDFS": "Automated relational features. Best for: multi-table, relational data",
    "AutoFeat": "Non-linear combinations. Best for: boosting linear model performance",
    "TSFresh": "Time series feature extraction. Best for: time series classification",

    # Feature Selection
    "SelectKBest": "Top K by ANOVA/chi2/MI. Best for: high-dim, quick filter",
    "RFESelector": "Recursive elimination. Best for: linear models, interpretability",
    "LassoSelector": "L1 regularization. Best for: regression, sparse features",
    "BorutaSelector": "Shadow feature comparison. Best for: robust selection, tree models",
    "MutualInfoSelector": "Mutual information. Best for: non-linear dependencies",
    "VarianceThreshold": "Remove low-variance. Best for: binary/quasi-constant features",
    "CorrelationFilter": "Remove correlated. Best for: multicollinearity",
    "PCASelector": "Dimensionality reduction. Best for: high-dim, linear models, SVM",
    "UMAPSelector": "Non-linear dim reduction. Best for: visualization, cluster structure",
    "TruncatedSVD": "SVD decomposition. Best for: sparse data, text",

    # Text-like columns
    "TFIDFVectorizer": "Term frequency. Best for: text columns",
    "CountVectorizer": "Word counts. Best for: text columns",
    "SentenceTransformer": "BERT embeddings. Best for: semantic text features",

    # Date/Time
    "DatetimeExtractor": "Day, month, year, weekday, hour, quarter, is_weekend",
    "CyclicalEncoding": "sin/cos of cyclic features (hour, month). Best for: periodicity",
    "TimeSinceEvent": "Days since reference date. Best for: recency effects",
    "LagFeatures": "t-1, t-2, t-n values. Best for: time series, sequential",
    "RollingFeatures": "Rolling mean/std/min/max. Best for: time series smoothing",
    "ExpandingFeatures": "Expanding statistics. Best for: cumulative patterns",
    "SeasonalDecompose": "Trend + seasonal + residual. Best for: time series decomposition",
}
```

#### DATA BALANCING TECHNIQUES
```python
BALANCING_TECHNIQUES = {
    "SMOTE": "Synthetic minority oversampling. Best for: binary classification, tabular",
    "ADASYN": "Adaptive SMOTE. Best for: complex class boundaries",
    "BorderlineSMOTE": "Boundary-focused SMOTE. Best for: difficult boundary cases",
    "SVMSMOTE": "SVM-based SMOTE. Best for: support vector cases",
    "RandomOverSampler": "Random duplication. Best for: simple baseline oversampling",
    "RandomUnderSampler": "Random deletion. Best for: very large majority class",
    "TomekLinks": "Remove Tomek links. Best for: cleaning class boundary noise",
    "EditedNearestNeighbours": "Remove misclassified neighbors. Best for: cleaning data",
    "ClusterCentroids": "Centroid-based undersampling. Best for: large datasets",
    "SMOTETomek": "SMOTE + Tomek cleaning. Best for: combined approach",
    "ClassWeights": "Weight parameter in model. Best for: avoids data duplication",
    "ScalePosWeight": "XGBoost/LightGBM param. Best for: gradient boosting + imbalance",
}
```

### 2B — Full Model Universe

#### CLASSIFICATION MODELS (32 models)
```python
ALL_CLASSIFICATION_MODELS = {
    # Linear
    "LogisticRegression": {"type": "linear", "interpretable": True, "handles_large": True},
    "RidgeClassifier": {"type": "linear", "interpretable": True},
    "SGDClassifier": {"type": "linear", "handles_large": True, "online_learning": True},
    "LinearSVC": {"type": "linear", "handles_large": True},
    "Perceptron": {"type": "linear", "online_learning": True},
    "PassiveAggressiveClassifier": {"type": "linear", "online_learning": True},

    # Probabilistic
    "GaussianNB": {"type": "probabilistic", "fast": True},
    "BernoulliNB": {"type": "probabilistic", "best_for": "binary features"},
    "MultinomialNB": {"type": "probabilistic", "best_for": "count features, text"},
    "ComplementNB": {"type": "probabilistic", "best_for": "imbalanced text"},

    # Tree-based
    "DecisionTreeClassifier": {"type": "tree", "interpretable": True},
    "RandomForestClassifier": {"type": "ensemble_tree", "robust": True},
    "ExtraTreesClassifier": {"type": "ensemble_tree", "faster_than_rf": True},
    "BaggingClassifier": {"type": "ensemble", "variance_reduction": True},
    "AdaBoostClassifier": {"type": "boosting"},
    "GradientBoostingClassifier": {"type": "boosting", "accurate": True},
    "HistGradientBoostingClassifier": {"type": "boosting", "handles_large": True, "native_missing": True},
    "XGBoostClassifier": {"type": "boosting", "accurate": True, "gpu_capable": True},
    "LightGBMClassifier": {"type": "boosting", "fast": True, "handles_large": True},
    "CatBoostClassifier": {"type": "boosting", "native_categoricals": True},

    # Kernel/Distance
    "SVC": {"type": "kernel", "accurate_small_data": True},
    "NuSVC": {"type": "kernel"},
    "KNeighborsClassifier": {"type": "instance_based", "non_parametric": True},
    "RadiusNeighborsClassifier": {"type": "instance_based"},

    # Neural
    "MLPClassifier": {"type": "neural", "non_linear": True},

    # Discriminant
    "LinearDiscriminantAnalysis": {"type": "discriminant", "interpretable": True},
    "QuadraticDiscriminantAnalysis": {"type": "discriminant", "non_linear": True},

    # Calibration
    "CalibratedClassifierCV": {"type": "wrapper", "use_for": "probability calibration"},

    # Stacking/Voting
    "VotingClassifier": {"type": "ensemble", "diverse_models": True},
    "StackingClassifier": {"type": "ensemble", "meta_learning": True},

    # Special
    "IsolationForest": {"type": "anomaly", "unsupervised": True},
    "OneClassSVM": {"type": "anomaly", "unsupervised": True},
    "EllipticEnvelope": {"type": "anomaly"},
}
```

#### TIME SERIES MODELS (20 models)
```python
ALL_TIMESERIES_MODELS = {
    # Statistical
    "ARIMA": {"library": "statsmodels", "use": "univariate, non-seasonal"},
    "SARIMA": {"library": "statsmodels", "use": "univariate, seasonal"},
    "ARIMAX": {"library": "statsmodels", "use": "univariate + exogenous vars"},
    "ExponentialSmoothing": {"library": "statsmodels", "use": "trend + seasonality"},
    "HoltWinters": {"library": "statsmodels", "use": "double/triple exponential"},
    "VAR": {"library": "statsmodels", "use": "multivariate, linear"},
    "VARMAX": {"library": "statsmodels", "use": "multivariate + exogenous"},
    "STL": {"library": "statsmodels", "use": "decomposition: trend+seasonal+residual"},
    "UCM": {"library": "statsmodels", "use": "unobserved components"},

    # ML-based
    "Prophet": {"library": "prophet", "use": "trend + seasonality, missing data, holidays"},
    "NeuralProphet": {"library": "neuralprophet", "use": "Prophet + neural components"},
    "LightGBM_TS": {"library": "lightgbm", "use": "with lag features — often best"},
    "XGBoost_TS": {"library": "xgboost", "use": "with lag features"},
    "RandomForest_TS": {"library": "sklearn", "use": "with lag features"},

    # Deep learning
    "LSTM": {"library": "tensorflow/pytorch", "use": "sequence learning, long dependencies"},
    "GRU": {"library": "tensorflow/pytorch", "use": "faster LSTM alternative"},
    "Transformer_TS": {"library": "huggingface", "use": "attention-based TS"},
    "N-BEATS": {"library": "darts", "use": "pure DL TS, no feature engineering"},
    "TFT": {"library": "pytorch_forecasting", "use": "Temporal Fusion Transformer"},
    "PatchTST": {"library": "huggingface", "use": "state-of-art TS transformer"},

    # Specialized
    "TBATS": {"library": "tbats", "use": "multiple seasonalities"},
    "TCN": {"library": "darts", "use": "temporal convolutional network"},
    "DeepAR": {"library": "gluonts", "use": "probabilistic forecasting"},
    "Chronos": {"library": "huggingface", "use": "pre-trained TS foundation model (Amazon)"},
    "TimeGPT": {"library": "nixtla", "use": "pre-trained TS foundation model"},
    "Lag-Llama": {"library": "huggingface", "use": "pre-trained TS foundation model"},
}
```

---

## PART 3: THE SEARCH ENGINE

```python
# backend/search/vixana_search_engine.py

import requests
import json

class VixanaSearchEngine:
    """
    Sherlock's external eyes. Searches the internet when built-in
    knowledge is insufficient for a novel or complex dataset.
    """

    SEARCH_SOURCES = {
        "kaggle": "https://www.kaggle.com/search?q=",
        "huggingface": "https://huggingface.co/models?search=",
        "arxiv": "https://arxiv.org/search/?query=",
        "github": "https://github.com/search?q=",
        "paperswithcode": "https://paperswithcode.com/search?q_meta=&q_type=&q=",
    }

    def search_for_task(self, task_description: str, search_type: str = "general_first") -> dict:
        """
        Two-phase search strategy:
        Phase 1: General — can this be done with existing technology?
        Phase 2: Specialized — find pre-trained models, papers, Kaggle notebooks
        """
        results = {"phase1": None, "phase2": None, "recommendation": None}

        # PHASE 1: General feasibility
        phase1_queries = self._build_phase1_queries(task_description)
        phase1_results = []
        for query in phase1_queries[:2]:  # max 2 queries
            res = self._search_paperswithcode(query)
            if res:
                phase1_results.extend(res)

        results["phase1"] = {
            "queries": phase1_queries,
            "findings": phase1_results[:5],
            "is_standard_problem": len(phase1_results) > 3
        }

        # PHASE 2: Only if novel/hard problem
        if not results["phase1"]["is_standard_problem"]:
            phase2_results = {}
            phase2_results["huggingface"] = self._search_huggingface(task_description)
            phase2_results["kaggle"] = self._search_kaggle(task_description)
            phase2_results["arxiv"] = self._search_arxiv(task_description)
            phase2_results["github"] = self._search_github(task_description)
            results["phase2"] = phase2_results

        # Build recommendation
        results["recommendation"] = self._synthesize_recommendation(results)
        return results

    def _build_phase1_queries(self, task_description: str) -> list[str]:
        """Extract key terms for general search."""
        # Let the LLM extract search terms
        return [
            task_description[:100].replace(" ", "+"),
            f"machine+learning+{task_description.split()[0]}+{task_description.split()[-1]}"
        ]

    def _search_paperswithcode(self, query: str) -> list:
        """Search Papers With Code for SOTA methods."""
        try:
            url = f"https://paperswithcode.com/api/v1/papers/?q={query}&format=json"
            r = requests.get(url, timeout=10)
            if r.status_code == 200:
                data = r.json()
                return [{"title": p.get("title"), "url": p.get("url_pdf")}
                        for p in data.get("results", [])[:5]]
        except Exception:
            pass
        return []

    def _search_huggingface(self, task_description: str) -> list:
        """Search HuggingFace for pre-trained models."""
        try:
            query = "+".join(task_description.split()[:5])
            url = f"https://huggingface.co/api/models?search={query}&limit=5"
            r = requests.get(url, timeout=10)
            if r.status_code == 200:
                models = r.json()
                return [{"id": m.get("id"), "downloads": m.get("downloads"),
                         "task": m.get("pipeline_tag")} for m in models[:5]]
        except Exception:
            pass
        return []

    def _search_kaggle(self, task_description: str) -> list:
        """Search Kaggle for similar competitions/notebooks."""
        # Kaggle requires auth for API; return search URL for now
        query = "+".join(task_description.split()[:5])
        return [{"url": f"https://www.kaggle.com/search?q={query}", "note": "Manual review recommended"}]

    def _search_arxiv(self, task_description: str) -> list:
        """Search ArXiv for relevant papers."""
        try:
            query = "+".join(task_description.split()[:5])
            url = f"https://export.arxiv.org/api/query?search_query=all:{query}&max_results=5"
            r = requests.get(url, timeout=10)
            if r.status_code == 200:
                # Parse XML
                import xml.etree.ElementTree as ET
                root = ET.fromstring(r.text)
                ns = {"atom": "http://www.w3.org/2005/Atom"}
                entries = root.findall("atom:entry", ns)
                return [{"title": e.find("atom:title", ns).text,
                         "url": e.find("atom:id", ns).text} for e in entries[:5]]
        except Exception:
            pass
        return []

    def _search_github(self, task_description: str) -> list:
        """Search GitHub for relevant repos."""
        try:
            query = "+".join(task_description.split()[:5])
            url = f"https://api.github.com/search/repositories?q={query}+machine+learning&sort=stars&per_page=5"
            r = requests.get(url, timeout=10, headers={"Accept": "application/vnd.github.v3+json"})
            if r.status_code == 200:
                repos = r.json().get("items", [])
                return [{"name": repo["full_name"], "stars": repo["stargazers_count"],
                         "url": repo["html_url"]} for repo in repos[:5]]
        except Exception:
            pass
        return []

    def _synthesize_recommendation(self, results: dict) -> str:
        """Turn search results into an actionable recommendation."""
        if results["phase1"] and results["phase1"]["is_standard_problem"]:
            return "Standard problem — use built-in model registry. No external resources needed."
        if results["phase2"]:
            hf = results["phase2"].get("huggingface", [])
            if hf:
                return f"Novel problem — consider pre-trained model: {hf[0].get('id', 'Unknown')} from HuggingFace"
        return "Novel problem — manual research recommended via search URLs provided."
```

---

## PART 4: PLATEAU AWARENESS & ESCAPE SYSTEM

```python
# backend/agents/plateau_detector.py

class PlateauAwareness:
    """
    Sherlock's meta-awareness: detects when Vixana is stuck in a loop
    and forces a fundamentally different approach.
    """

    def __init__(self, patience_rounds: int = 3, min_improvement: float = 0.005):
        self.history = []         # list of (model, preprocessor, score)
        self.patience = patience_rounds
        self.min_improvement = min_improvement
        self.escape_strategies = self._build_escape_strategies()

    def record(self, model: str, preprocessor: str, score: float):
        self.history.append({"model": model, "preprocessor": preprocessor, "score": score})

    def is_plateaued(self) -> bool:
        if len(self.history) < self.patience + 1:
            return False
        recent = [h["score"] for h in self.history[-(self.patience + 1):]]
        improvement = max(recent) - min(recent)
        return improvement < self.min_improvement

    def get_escape_strategy(self, sherlock_deductions: dict) -> dict:
        """
        When stuck, return a fundamentally different strategy.
        Not just another model — a completely different APPROACH.
        """
        tried_models = set(h["model"] for h in self.history)
        tried_preprocessors = set(h["preprocessor"] for h in self.history)
        current_best = max(h["score"] for h in self.history)

        # Escape level depends on how bad things are
        if current_best < 0.60:
            escape_level = "EMERGENCY"  # Very bad — rethink everything
        elif current_best < 0.75:
            escape_level = "MAJOR"      # Bad — change approach entirely
        else:
            escape_level = "MINOR"      # OK — try different model family

        strategies = []

        if escape_level == "EMERGENCY":
            strategies = [
                {
                    "name": "RETHINK_FEATURES",
                    "action": "Stop model search. Go back to FeatureEngineer with deep DFS (depth=3). "
                              "The features are the problem, not the model.",
                    "new_preprocessor": "featuretools_dfs_deep",
                    "new_model": None  # re-run feature engineering first
                },
                {
                    "name": "EXTERNAL_SEARCH",
                    "action": "Trigger search engine — this task may need specialized algorithms "
                              "from HuggingFace, ArXiv, or Kaggle.",
                    "trigger_search": True,
                    "search_type": "specialized"
                },
                {
                    "name": "UNSUPERVISED_FIRST",
                    "action": "Run clustering/PCA to understand data structure before supervised modeling. "
                              "The target column relationship may be non-obvious.",
                    "new_preprocessor": "umap_cluster",
                    "new_model": "KNeighborsClassifier"
                },
                {
                    "name": "ANOMALY_REFRAME",
                    "action": "Reframe the problem as anomaly detection — the minority class "
                              "may be an anomaly, not a class.",
                    "new_preprocessor": "standard_ohe",
                    "new_model": "IsolationForest"
                }
            ]
        elif escape_level == "MAJOR":
            strategies = [
                {
                    "name": "SWITCH_MODEL_FAMILY",
                    "action": "All tree models tried — switch to kernel methods (SVM) or neural networks.",
                    "new_preprocessor": "standard_ohe",
                    "new_model": "SVC" if "SVC" not in tried_models else "MLPClassifier"
                },
                {
                    "name": "FEATURE_SELECTION_AGGRESSIVE",
                    "action": "Too many features diluting signal — use Boruta to keep only truly important features.",
                    "new_preprocessor": "boruta_selection",
                    "new_model": "XGBoostClassifier"
                },
                {
                    "name": "STACKING_DIVERSE",
                    "action": "Force diverse stacking: use the best tree model + best linear model + best kernel model.",
                    "new_preprocessor": "standard_ohe",
                    "new_model": "StackingClassifier_diverse"
                }
            ]
        else:  # MINOR
            # Just try untried model families
            untried = [m for m in ALL_CLASSIFICATION_MODELS if m not in tried_models]
            strategies = [
                {
                    "name": "UNTRIED_MODEL",
                    "action": f"Try untried model: {untried[0] if untried else 'None'}",
                    "new_model": untried[0] if untried else None
                }
            ]

        return {
            "escape_level": escape_level,
            "current_best_score": current_best,
            "rounds_without_improvement": len(self.history),
            "tried_models": list(tried_models),
            "recommended_strategies": strategies,
            "sherlock_override": sherlock_deductions.get("best_approach")
        }

    def _build_escape_strategies(self) -> list:
        return []
```

---

## PART 5: TIME SERIES PIPELINE

```python
# backend/agents/timeseries_engine.py

class TimeSeriesEngine:
    """
    Activated when SherlockAgent detects time series structure.
    Handles the complete TS pipeline: decomposition → feature engineering → model selection.
    """

    def run(self, df: pd.DataFrame, target_col: str, ts_profile: dict) -> dict:
        frequency = ts_profile.get("time_series_frequency", "unknown")
        structure = ts_profile.get("time_series_structure", {})

        # Step 1: Decompose
        decomposed = self._decompose(df, target_col, frequency)

        # Step 2: Engineer TS features
        features = self._engineer_ts_features(df, target_col, frequency, decomposed)

        # Step 3: Select TS models
        model_candidates = self._select_ts_models(ts_profile, decomposed, df)

        return {
            "decomposed": decomposed,
            "engineered_features": features,
            "model_candidates": model_candidates
        }

    def _decompose(self, df, target_col, frequency):
        """STL decomposition — separate trend, seasonality, residual."""
        try:
            from statsmodels.tsa.seasonal import STL
            stl = STL(df[target_col].dropna(), period=self._freq_to_period(frequency))
            result = stl.fit()
            return {
                "trend": result.trend.tolist(),
                "seasonal": result.seasonal.tolist(),
                "residual": result.resid.tolist(),
                "has_trend": abs(result.trend.mean()) > result.resid.std(),
                "has_seasonality": abs(result.seasonal).mean() > result.resid.std() * 0.5
            }
        except Exception:
            return {"has_trend": False, "has_seasonality": False}

    def _engineer_ts_features(self, df, target_col, frequency, decomposed):
        """Create lag features, rolling stats, calendar features."""
        lag_periods = {
            "hourly": [1, 2, 3, 6, 12, 24],
            "daily": [1, 2, 3, 7, 14, 30],
            "weekly": [1, 2, 4, 8, 12, 52],
            "monthly": [1, 2, 3, 6, 12]
        }
        lags = lag_periods.get(frequency, [1, 2, 3, 7])
        features = {}
        for lag in lags:
            features[f"lag_{lag}"] = df[target_col].shift(lag)
        windows = [7, 14, 30] if frequency == "daily" else [3, 6, 12]
        for w in windows:
            features[f"rolling_mean_{w}"] = df[target_col].rolling(w).mean()
            features[f"rolling_std_{w}"] = df[target_col].rolling(w).std()
            features[f"rolling_max_{w}"] = df[target_col].rolling(w).max()
            features[f"rolling_min_{w}"] = df[target_col].rolling(w).min()
        return features

    def _select_ts_models(self, ts_profile, decomposed, df):
        """Select appropriate TS models based on data characteristics."""
        candidates = []
        n = len(df)

        # Foundation models first if available (best for novel TS)
        candidates.append({
            "model": "Chronos",
            "reason": "Amazon pre-trained TS foundation model — no training needed",
            "confidence": 0.80,
            "library": "chronos-forecasting (pip)"
        })

        # Prophet for trend + seasonality
        if decomposed.get("has_trend") or decomposed.get("has_seasonality"):
            candidates.append({
                "model": "Prophet",
                "reason": "Detected trend/seasonality — Prophet handles both naturally",
                "confidence": 0.82,
                "library": "prophet"
            })

        # LightGBM with lag features — often best for TS
        candidates.append({
            "model": "LightGBM_TS",
            "reason": "LightGBM with engineered lag/rolling features — state-of-art for tabular TS",
            "confidence": 0.85,
            "library": "lightgbm"
        })

        # ARIMA for simple univariate
        if n < 1000:
            candidates.append({
                "model": "ARIMA",
                "reason": "Small dataset — ARIMA reliable for univariate TS",
                "confidence": 0.70,
                "library": "statsmodels"
            })

        candidates.sort(key=lambda x: x["confidence"], reverse=True)
        return candidates

    def _freq_to_period(self, frequency: str) -> int:
        return {"hourly": 24, "daily": 7, "weekly": 52, "monthly": 12}.get(frequency, 7)
```

---

## PART 6: HOW SHERLOCK CONNECTS TO EVERYTHING

**Execution order in Vixana pipeline:**

```
1. SherlockAgent.observe(df, target_col)
   → Collects 35+ statistical clues
   → Reasons with LLM: "what IS this data?"
   → Decides if external search is needed
   → Produces: data_nature, pathologies, model_hypotheses, preprocessing_hypotheses

2. IF sherlock.needs_external_search:
   → VixanaSearchEngine.search_for_task()
   → Phase 1: Is this a known problem type?
   → Phase 2 (if novel): Search HuggingFace, ArXiv, Kaggle, GitHub
   → Returns: pre-trained model candidates or SOTA papers

3. IF sherlock.suspected_time_series:
   → TimeSeriesEngine.run()
   → Decompose, engineer TS features, select TS models

4. SkillInjector.recommend(sherlock_output)
   → Match YAML skills against sherlock's clues

5. HypothesisOrchestrator.generate(sherlock_output, skills, search_results)
   → Sherlock's hypotheses become TOP of the candidate list
   → Warm-started from AgentDB similar runs
   → Full model registry (32+ models) ordered by sherlock confidence

6. TrainingLoop:
   → PlateauAwareness.record() after each model
   → IF plateau detected: PlateauAwareness.get_escape_strategy()
   → Escape: rethink features / trigger search / switch model family / anomaly reframe
   → Continue until target met or budget exhausted

7. EnsembleBuilder → deduplicated names (fixed bug)
8. QualityEvaluator → SHAP + metrics
9. ReportWriter → sherlock_summary included in report
10. MemoryRecorder → save to AgentDB for future warm-start
```

---

## PART 7: KEY RULES FOR ALL DEVELOPERS

1. **Sherlock runs FIRST — always.** Never skip it, even for simple datasets.
2. **Search before failing.** If accuracy < 65% after 10 models tried → trigger search engine.
3. **Plateau = signal, not failure.** When stuck, re-read sherlock deductions and try escape strategies in order.
4. **Time series = separate pipeline.** Never apply standard tabular preprocessing to time series without lag features.
5. **Ensemble deduplication is mandatory.** Always use Counter-based unique naming.
6. **Search results are suggestions, not commands.** Sherlock evaluates them; human can override.
7. **Never loop more than 20 hypotheses without a plateau escape.** If 20 tried and target not met, escalate to EMERGENCY escape.