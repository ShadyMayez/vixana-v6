from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from typing import Any


@dataclass
class AdvancedModelAdapter:
    name: str
    module_name: str
    model_families: list[str]
    stage: str = "stage_3_advanced_lab"
    optional: bool = True

    def available(self) -> dict[str, Any]:
        try:
            available = importlib.util.find_spec(self.module_name) is not None
        except Exception as exc:
            return {
                "name": self.name,
                "available": False,
                "status": "adapter_unavailable",
                "reason": str(exc),
                "model_families": self.model_families,
                "optional": self.optional,
            }
        return {
            "name": self.name,
            "available": available,
            "status": "adapter_available" if available else "adapter_unavailable",
            "reason": "" if available else f"Python package '{self.module_name}' is not installed.",
            "model_families": self.model_families,
            "optional": self.optional,
        }


class AdvancedAdapterRegistry:
    """Optional Stage 3 tabular adapters.

    These adapters are intentionally status-first. Vixana's built-in
    VixanaTabularNN remains the guaranteed local neural path, while heavier
    packages can be installed later without making normal runs fail.
    """

    def __init__(self) -> None:
        self.adapters = [
            AdvancedModelAdapter(
                name="vixana_tabular_nn",
                module_name="torch",
                model_families=["VixanaTabularNNClassifier", "VixanaTabularNNRegressor"],
                optional=False,
            ),
            AdvancedModelAdapter(
                name="pytorch_tabular",
                module_name="pytorch_tabular",
                model_families=["PyTorchTabularMLP", "PyTorchTabularFTTransformer"],
            ),
            AdvancedModelAdapter(
                name="pytorch_tabnet",
                module_name="pytorch_tabnet",
                model_families=["TabNetClassifier", "TabNetRegressor"],
            ),
            AdvancedModelAdapter(
                name="tabpfn",
                module_name="tabpfn",
                model_families=["TabPFNClassifier"],
            ),
            AdvancedModelAdapter(
                name="autogluon_tabular",
                module_name="autogluon.tabular",
                model_families=["AutoGluonTabularPredictor"],
            ),
        ]

    def status(self) -> dict[str, Any]:
        statuses = [adapter.available() for adapter in self.adapters]
        return {
            "adapters": statuses,
            "available_adapters": [item["name"] for item in statuses if item.get("available")],
            "missing_optional_adapters": [item["name"] for item in statuses if item.get("optional") and not item.get("available")],
            "guaranteed_local_neural": "vixana_tabular_nn",
        }
