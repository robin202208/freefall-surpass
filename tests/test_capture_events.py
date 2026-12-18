"""Cheap local visual-change events: testable without capture or a model."""

from __future__ import annotations

from PIL import Image, ImageDraw

from freefall.capture.capturer import Capturer
from freefall.capture.events import EventDetector, PerceptionEvent
from freefall.capture.gate import ChangeGate
from freefall.capture.ring import FrameRing
from freefall.clock import SessionClock
from freefall.types import DisplayGeometry


def image(rect=None) -> Image.Image:
    im = Image.new("RGB", (384, 240), (240, 240, 240))
    if rect:
        ImageDraw.Draw(im).rectangle(rect, fill=(10, 10, 10))
    return im


def test_first_frame_is_a_baseline_and_identical_frames_emit_nothing():
    detector = EventDetector()
    assert detector.observe(image(), t=0.0, seq=0) is None
    assert detector.observe(image(), t=0.1, seq=1) is None


def test_large_change_emits_one_bounded_event_in_original_screenshot_pixels():
    detector = EventDetector(threshold=1.0)
    detector.observe(image(), t=0.0, seq=0)
    event = detector.observe(image((100, 40, 300, 200)), t=0.1, seq=1)
    assert isinstance(event, PerceptionEvent)
    assert event.kind == "visual_change" and event.seq == 1 and event.t == 0.1
    assert event.score > 1.0 and event.area > 0.1
    assert event.bbox is not None
    assert event.bbox[0] <= 101 and event.bbox[1] <= 41
    assert event.bbox[2] >= 299 and event.bbox[3] >= 199
    # The event becomes the new baseline: the same screen is now quiet.
    assert detector.observe(image((100, 40, 300, 200)), t=0.2, seq=2) is None


def test_a_transient_screen_still_emits_on_entry_and_on_exit():
    detector = EventDetector(threshold=1.0)
    plain, menu = image(), image((20, 20, 220, 100))
    assert detector.observe(plain, t=0.0, seq=0) is None
    assert detector.observe(menu, t=0.04, seq=1) is not None  # seen for one 30fps frame
    assert detector.observe(plain, t=0.08, seq=2) is not None
    assert detector.observe(plain, t=0.12, seq=3) is None


def test_tiny_cursor_like_change_below_threshold_is_ignored():
    detector = EventDetector(threshold=1.5)
    detector.observe(image(), t=0.0, seq=0)
    tiny = image()
    ImageDraw.Draw(tiny).rectangle((50, 50, 51, 51), fill=(0, 0, 0))
    assert detector.observe(tiny, t=0.033, seq=1) is None
    # A quiet baseline is not replaced, so repeated tiny changes can accumulate
    # into one meaningful event later instead of resetting every frame.
    assert detector.observe(image((100, 40, 300, 200)), t=0.066, seq=2) is not None


def test_event_has_a_json_ready_wire_shape():
    detector = EventDetector(threshold=1.0)
    detector.observe(image(), t=0.0, seq=0)
    event = detector.observe(image((100, 40, 300, 200)), t=0.1, seq=1)
    wire = event.to_wire()
    assert set(wire) == {"t", "seq", "kind", "score", "area", "bbox"}
    assert wire["kind"] == "visual_change" and len(wire["bbox"]) == 4


def test_capturer_runs_the_detector_even_when_the_change_gate_skips_the_frame():
    class Backend:
        name = "test"

        def __init__(self):
            self.frames = [image(), image((100, 40, 300, 200))]

        def grab(self, _display, _max_edge):
            return self.frames.pop(0) if self.frames else image()

    events = []
    clock = SessionClock()
    capturer = Capturer(
        Backend(),
        DisplayGeometry(1, 0, 0, 384, 240, 1.0),
        clock,
        FrameRing(),
        fps=30.0,
        gate=ChangeGate(threshold=200.0, heartbeat_s=999),
        event_detector=EventDetector(threshold=1.0),
        on_event=events.append,
    )
    assert capturer.capture_once() is not None
    assert capturer.capture_once() is None  # the gate kept no changed frame
    assert len(events) == 1 and events[0].seq == 2 and events[0].kind == "visual_change"
    assert capturer.event_samples == 2 and capturer.stats["grabs"] == 2
