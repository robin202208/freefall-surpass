"""Offline checks for the OSWorld 2.1 evaluation bridge (no VM or network)."""

from __future__ import annotations

import asyncio
import json
from io import BytesIO

import pytest
from PIL import Image, ImageDraw

from benchmarks.osworld.actions import script_for_events
from benchmarks.osworld.bridge import OSWorldExecutor, OSWorldRuntime
from benchmarks.osworld.record import TaskResult, score_to_float, summarize, token_totals, write_report
from freefall.act.events import HeldState, plan_events
from freefall.act.mapping import Mapping
from freefall.clock import SessionClock
from freefall.commands import parse_all
from freefall.decide.fake import FakeDecider
from freefall.providers.fake import FakeProvider
from freefall.safety import KillSwitch
from freefall.types import DisplayGeometry, Frame


class FakeController:
    def __init__(self, env):
        self.env = env

    def get_screenshot(self) -> bytes:
        return self.env.screenshot()


class FakeEnv:
    """Just enough of OSWorld's DesktopEnv for the bridge's real code paths."""

    def __init__(self):
        self.controller = FakeController(self)
        self.action_history: list[str] = []
        self.step_calls: list[tuple[str, float]] = []
        self.tick = 0

    def screenshot(self) -> bytes:
        im = Image.new("RGB", (96, 72), (250, 250, 250))
        draw = ImageDraw.Draw(im)
        if self.tick:
            draw.rectangle((0, 0, 95, 71), fill=(20, 20, 20))
        else:
            draw.rectangle((10, 10, 30, 30), fill=(120, 120, 120))
        buf = BytesIO()
        im.save(buf, "PNG")
        return buf.getvalue()

    def step(self, action, pause=2):
        self.step_calls.append((action, pause))
        self.action_history.append(action)
        self.tick += 1
        return {"screenshot": self.screenshot(), "instruction": ""}, 0, False, {}


def a_frame(width: int = 100, height: int = 80) -> Frame:
    display = DisplayGeometry(0, 0.0, 0.0, float(width), float(height), 1.0)
    return Frame(jpeg=b"", width=width, height=height, t=0.0, display=display)


def commands(text: str) -> list:
    parsed = parse_all(text, width=100, height=80, space="pixels")
    assert all(not isinstance(item, str) for item in parsed), parsed
    return parsed


# ---------------------------------------------------------------- records
def test_scores_are_never_rounded_up_to_full_success():
    assert score_to_float({"score": 0.7}) == 0.7
    assert score_to_float(1) == 1.0
    assert score_to_float(True) is None
    assert score_to_float(None) is None
    assert score_to_float("not a score") is None
    result = TaskResult(task_id="t", status="done", score=0.999)
    assert result.full_success is False
    assert summarize([result]).success_rate == 0.0
    assert summarize([result]).mean_score == 0.999


def test_token_totals_only_count_usage_the_brain_logged():
    events = [
        {"type": "turn_done", "input_tokens": 100, "output_tokens": 20},
        {"type": "turn_done", "input_tokens": None, "output_tokens": 30},
        {"type": "other", "input_tokens": 999},
    ]
    assert token_totals(events) == (100, 50)
    assert token_totals([]) == (None, None)


def test_summary_and_serialized_report_keep_failures_and_partial_scores(tmp_path):
    results = [
        TaskResult(task_id="a", status="done", score=1.0, full_success=True, duration_s=2.0, commands=3),
        TaskResult(task_id="b", status="max_turns", score=0.25, duration_s=7.0, commands=5),
        TaskResult(task_id="c", status="error", error="boom", confirm_requests=2),
    ]
    summary = summarize(results)
    assert summary.tasks == 3 and summary.full_success == 1 and summary.success_rate == pytest.approx(1 / 3)
    assert summary.mean_score == 0.625 and summary.total_commands == 8 and summary.confirm_requests == 2
    assert summary.statuses == {"done": 1, "error": 1, "max_turns": 1}

    path = tmp_path / "report.json"
    write_report(path, results, {"release": "osworld-v2.1"})
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["summary"]["tasks"] == 3
    assert payload["results"][1]["score"] == 0.25
    assert payload["results"][2]["error"] == "boom"
    assert TaskResult.from_dict(payload["results"][0]).task_id == "a"


# --------------------------------------------------------------- translation
def test_translation_keeps_click_text_and_keyboard_semantics():
    frame = a_frame()
    mapping = Mapping.for_frame(frame)

    click = commands("click 50 40")[0]
    script = script_for_events(plan_events(click, mapping, HeldState()))
    assert "pyautogui.moveTo(50.5, 40.5, duration=0)" in script
    assert "pyautogui.mouseDown(x=50.5, y=40.5, button='left')" in script
    assert "pyautogui.mouseUp(x=50.5, y=40.5, button='left')" in script

    text = commands('type "héllo\\nworld"')[0]
    script = script_for_events(plan_events(text, mapping, HeldState()))
    assert "pyperclip.copy('héllo\\nworld')" in script
    assert "pyautogui.hotkey('ctrl', 'v')" in script

    key = commands("press ctrl+a")[0]
    script = script_for_events(plan_events(key, mapping, HeldState()))
    assert "pyautogui.keyDown('ctrl')" in script
    assert "pyautogui.keyDown('a')" in script
    assert "pyautogui.keyUp('a')" in script and "pyautogui.keyUp('ctrl')" in script


def test_executor_posts_one_guest_script_and_appends_one_osworld_step():
    env = FakeEnv()
    clock = SessionClock()
    executor = OSWorldExecutor(env, clock, KillSwitch())
    frame = a_frame()
    result = asyncio.run(executor.execute(commands("click 50 40")[0], frame))
    assert result.error is None and result.injected
    assert len(env.step_calls) == 1 and len(env.action_history) == 1
    script, pause = env.step_calls[0]
    assert "pyautogui.mouseDown" in script and "pyautogui.mouseUp" in script
    assert pause == 0.0


# ----------------------------------------------------------- whole runtime
def test_runtime_runs_the_real_brain_loop_against_a_fake_osworld(tmp_path, monkeypatch):
    """The scripted planner clicks, gets a new frame, says done and is verified."""
    import brain_host

    brain_host.as_brain_host(monkeypatch, "linux")

    async def run():
        env = FakeEnv()
        provider = FakeProvider(script=["click 50 40\n", 'expect "the screen changed"\ndone "clicked"\n'])
        decider = FakeDecider({"risk": 0, "step_done": 0.9})
        settings = {
            "fps": 20.0,
            "max_turns": 4,
            "max_seconds": 20.0,
            "trace_dir": str(tmp_path / "traces"),
            "log_file": str(tmp_path / "run.log"),
            "show_events": False,
            "capture_timeout": 5.0,
            "require_evidence": True,
        }
        runtime = OSWorldRuntime(env, provider=provider, decider=decider, runtime_settings=settings)
        try:
            result = await runtime.run("fake-task", "click the button", seed=0)
        finally:
            runtime.close()
        return result, env

    result, env = asyncio.run(run())
    assert result.status == "done", result.error
    assert result.commands >= 1
    assert len(env.action_history) >= 1
    assert "pyautogui.mouseDown" in env.action_history[0]
    assert result.turns >= 1 and result.turns <= 4
    assert result.confirm_requests == 0
    assert result.evidence and result.evidence[0]["claim"] == "the screen changed"
    assert isinstance(result.telemetry, str) and result.telemetry.endswith(".jsonl")
