"""Vixana V5 Model Store Registry.

Defines model metadata, capabilities, supported task types, resource classes, and search space schemas.
"""
from __future__ import annotations
from typing import Any, Dict, List, Optional
import os
import sys

MODEL_REGISTRY: Dict[str, Dict[str, Any]] = {
    "catboost": {
        "id": "catboost",
        "family": "gbdt",
        "name": "CatBoost Classifier/Regressor",
        "tasks": ["binary", "multiclass", "regression"],
        "supports_categorical": "native",
        "supports_missing": True,
        "supports_gpu": True,
        "resource_class": "medium",
        "priority": 1,
        "status": "production_candidate",
    },
    "lightgbm": {
        "id": "lightgbm",
        "family": "gbdt",
        "name": "LightGBM Classifier/Regressor",
        "tasks": ["binary", "multiclass", "regression"],
        "supports_categorical": "native_or_encoded",
        "supports_missing": True,
        "supports_gpu": True,
        "resource_class": "fast",
        "priority": 2,
        "status": "production_candidate",
    },
    "xgboost": {
        "id": "xgboost",
        "family": "gbdt",
        "name": "XGBoost Hist Classifier/Regressor",
        "tasks": ["binary", "multiclass", "regression"],
        "supports_categorical": "encoded",
        "supports_missing": True,
        "supports_gpu": True,
        "resource_class": "medium",
        "priority": 3,
        "status": "production_candidate",
    },
    "ft_transformer": {
        "id": "ft_transformer",
        "family": "transformer",
        "name": "Feature Tokenizer Transformer (FT-Transformer)",
        "tasks": ["binary", "multiclass", "regression"],
        "supports_categorical": "embeddings",
        "supports_missing": False,
        "supports_gpu": True,
        "resource_class": "high",
        "priority": 4,
        "status": "production_candidate",
    },
    "tabm": {
        "id": "tabm",
        "family": "neural_ensemble",
        "name": "TabM Parameter-Efficient Neural Ensemble",
        "tasks": ["binary", "multiclass", "regression"],
        "supports_categorical": "embeddings",
        "supports_missing": False,
        "supports_gpu": True,
        "resource_class": "medium",
        "priority": 5,
        "status": "production_candidate",
    },
    "tabnet": {
        "id": "tabnet",
        "family": "attentive_neural",
        "name": "TabNet Attentive Canonical Model",
        "tasks": ["binary", "multiclass", "regression"],
        "supports_categorical": "embeddings",
        "supports_missing": True,
        "supports_gpu": True,
        "resource_class": "high",
        "priority": 6,
        "status": "optional",
    },
    "tabpfn": {
        "id": "tabpfn",
        "family": "foundation",
        "name": "TabPFN Prior-Fitted Network",
        "tasks": ["binary", "multiclass"],
        "supports_categorical": "encoded",
        "supports_missing": True,
        "supports_gpu": True,
        "resource_class": "fast",
        "max_rows": 10000,
        "priority": 7,
        "status": "optional",
    },
}

def get_model_entry(model_id: str) -> Optional[Dict[str, Any]]:
    return MODEL_REGISTRY.get(model_id.lower())

def list_candidate_models(task_type: str = "binary", n_rows: int = 1000) -> List[Dict[str, Any]]:
    candidates = []
    for m_id, entry in MODEL_REGISTRY.items():
        if task_type in entry["tasks"]:
            max_r = entry.get("max_rows")
            if max_r is None or n_rows <= max_r:
                candidates.append(entry)
    candidates.sort(key=lambda x: x.get("priority", 99))
    return candidates
