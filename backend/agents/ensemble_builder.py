from __future__ import annotations

from typing import Any

from sklearn.ensemble import StackingClassifier, StackingRegressor, VotingClassifier, VotingRegressor
from sklearn.linear_model import LogisticRegression, Ridge

from . import compute_primary_metric, relative_gap


class EnsembleBuilder:
    def build(
        self,
        models_with_scores: list[tuple[Any, float, str]],
        X_train,
        y_train,
        X_val,
        y_val,
        task_type: str,
    ) -> tuple[Any | None, float]:
        if len(models_with_scores) < 2:
            return None, 0.0
        ranked = sorted(models_with_scores, key=lambda item: item[1], reverse=True)
        best_score = ranked[0][1]
        top_two_close = relative_gap(ranked[0][1], ranked[1][1]) <= 0.05

        def get_unique_estimators(ranked_items):
            seen = {}
            estimators = []
            for model, _, name in ranked_items:
                unique_name = name
                seen[name] = seen.get(name, 0) + 1
                if seen[name] > 1:
                    unique_name = f"{name}_v{seen[name]}"
                estimators.append((unique_name, model))
            return estimators

        candidates: list[Any] = []
        if task_type == "classification" and top_two_close and all(hasattr(item[0], "predict_proba") for item in ranked[:2]):
            candidates.append(VotingClassifier(estimators=get_unique_estimators(ranked[:2]), voting="soft"))
        elif task_type == "regression" and top_two_close:
            candidates.append(VotingRegressor(estimators=get_unique_estimators(ranked[:2])))

        if len(ranked) >= 3:
            estimators = get_unique_estimators(ranked[:3])
            if task_type == "classification":
                candidates.append(StackingClassifier(estimators=estimators, final_estimator=LogisticRegression(max_iter=1000), cv=3))
            else:
                candidates.append(StackingRegressor(estimators=estimators, final_estimator=Ridge(), cv=3))

        best_ensemble = None
        best_ensemble_score = best_score
        for ensemble in candidates:
            ensemble.fit(X_train, y_train)
            y_pred = ensemble.predict(X_val)
            y_proba = ensemble.predict_proba(X_val)[:, 1] if task_type == "classification" and hasattr(ensemble, "predict_proba") else None
            score = compute_primary_metric(task_type, y_val, y_pred, y_proba)
            if score >= best_score + 0.005 and score > best_ensemble_score:
                best_ensemble = ensemble
                best_ensemble_score = score
        return best_ensemble, float(best_ensemble_score)

