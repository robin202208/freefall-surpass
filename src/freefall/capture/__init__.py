"""Screen capture: continuous, change-gated, downscaled, timestamped frames."""

from .events import EventDetector, PerceptionEvent
from .gate import ChangeGate, diff_score, downscale, encode_jpeg, fit_size
from .ring import FrameRing

__all__ = [
    "ChangeGate",
    "EventDetector",
    "FrameRing",
    "PerceptionEvent",
    "diff_score",
    "downscale",
    "encode_jpeg",
    "fit_size",
]
