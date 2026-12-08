"""V6.0 cost- and memory-aware policy (docs/research/vixana_core_v6_0_spec.md §3).

Step 2 (this file set): the plan layer with the policy off. ``mode="off"`` returns the frozen plan everywhere, so the
V6 presets reproduce the frozen arms; ``plan_override`` forces a plan in any mode (D0 grid and tests). The
``"prior"`` and ``"learned"`` modes arrive in step 7 (``choose.py``, ``cost.py``, ``gain.py``).
RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from .plan import (Plan, Shape, apply_p1a, choose_p1a, choose_p1b, choose_p2, frozen_plan, member_allowed,
                   nvml_context_default, shape_from_bundle, shape_from_features)

__all__ = ["Plan", "Shape", "apply_p1a", "choose_p1a", "choose_p1b", "choose_p2", "frozen_plan", "member_allowed",
           "nvml_context_default", "shape_from_bundle", "shape_from_features"]
