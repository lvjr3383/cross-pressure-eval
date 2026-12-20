"""Cross Pressure Eval v1.

An experimental Inspect AI evaluation for pressure susceptibility, evaluation framing, and
scoring sensitivity. Not a validated benchmark or a model-ranking leaderboard.
"""

__version__ = "1.0.0"

from .task import cross_pressure_full, cross_pressure_stage1, cross_pressure_stage2  # noqa: E402,F401

__all__ = ["cross_pressure_stage1", "cross_pressure_stage2", "cross_pressure_full"]
