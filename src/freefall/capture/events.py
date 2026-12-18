"""Local visual-change events: cheap, model-free signals from camera frames.

This is the first building block of the 30 FPS local perception lane.  It does
not call a model and does not talk on the wire yet: it turns one captured PIL
image into zero or one bounded change event so a client can keep the high-rate
frames local and wake the planner only for meaningful changes.
"""

from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageChops, ImageStat

DEFAULT_THUMB = (192, 120)
DEFAULT_PIXEL_THRESHOLD = 12


@dataclass(frozen=True)
class PerceptionEvent:
    """One locally-detected visual change.

    Coordinates are pixels in the original screenshot.  `area` is the share of
    the thumbnail whose pixels exceeded the per-pixel threshold; `score` is the
    mean absolute difference (0..255), the same unit as ChangeGate's diff.
    """

    t: float
    seq: int
    kind: str
    score: float
    area: float
    bbox: tuple[int, int, int, int] | None = None

    def to_wire(self) -> dict:
        """The fields a future `perception.event` client event can carry."""
        return {
            "t": self.t,
            "seq": self.seq,
            "kind": self.kind,
            "score": self.score,
            "area": self.area,
            "bbox": list(self.bbox) if self.bbox is not None else None,
        }


class EventDetector:
    """Detects changes against the last event's thumbnail (not the previous sample).

    Comparing with the last *reported* frame lets many tiny changes add up to a
    reportable event.  It deliberately emits only `visual_change`; naming a
    dialog/menu or deciding that a change matters for a task belongs to the
    decision layer, not this cheap local signal.
    """

    def __init__(
        self,
        *,
        threshold: float = 1.5,
        pixel_threshold: int = DEFAULT_PIXEL_THRESHOLD,
        thumb: tuple[int, int] = DEFAULT_THUMB,
    ):
        self.threshold = float(threshold)
        self.pixel_threshold = int(pixel_threshold)
        self.thumb = thumb
        self._last: Image.Image | None = None

    def reset(self) -> None:
        self._last = None

    def _small(self, image: Image.Image) -> Image.Image:
        if image.size == self.thumb:
            return image.convert("L")
        return image.convert("L").resize(self.thumb, Image.Resampling.BILINEAR)

    def observe(self, image: Image.Image, *, t: float, seq: int) -> PerceptionEvent | None:
        thumb = self._small(image)
        if self._last is None:
            self._last = thumb
            return None
        diff = ImageChops.difference(thumb, self._last)
        score = float(ImageStat.Stat(diff).mean[0])
        if score < self.threshold:
            return None
        mask = diff.point(lambda p: 255 if p >= self.pixel_threshold else 0)
        bbox = mask.getbbox()
        hist = mask.histogram()
        area = hist[255] / float(mask.width * mask.height) if mask.width and mask.height else 0.0
        self._last = thumb
        if bbox is not None:
            sx = image.width / float(thumb.width)
            sy = image.height / float(thumb.height)
            bbox = (round(bbox[0] * sx), round(bbox[1] * sy), round(bbox[2] * sx), round(bbox[3] * sy))
        return PerceptionEvent(
            t=float(t), seq=int(seq), kind="visual_change", score=round(score, 3), area=round(area, 4), bbox=bbox
        )
