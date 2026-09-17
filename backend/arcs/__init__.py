from .advanced_arc import ADVANCED_ARC
from .emergency_arc import EMERGENCY_ARC
from .medium_arc import MEDIUM_ARC
from .simple_arc import SIMPLE_ARC

ARCS = {
    "simple": SIMPLE_ARC,
    "medium": MEDIUM_ARC,
    "advanced": ADVANCED_ARC,
    "emergency": EMERGENCY_ARC,
}

__all__ = ["ADVANCED_ARC", "ARCS", "EMERGENCY_ARC", "MEDIUM_ARC", "SIMPLE_ARC"]
