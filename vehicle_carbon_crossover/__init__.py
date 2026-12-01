"""Vehicle emission comparison with explicit units and piecewise factors."""

from .model import ScenarioError, analyze, validate
from .us_units import normalize_us_scenario

__all__ = ["ScenarioError", "analyze", "validate", "normalize_us_scenario"]
__version__ = "0.2.0"
