"""Run Freefall's real planner loop against an OSWorld DesktopEnv.

This is deliberately an in-process *client bridge*.  OSWorld owns the VM,
its screenshot endpoint and its official evaluator; Freefall owns the planner,
the safety gate and the input semantics.  No Streamlit/HTTP wrapper is involved.

The bridge does not add a second way to post input: it subclasses Freefall's
real `Executor`, translates the resulting OS events to a PyAutoGUI script and
executes that script through OSWorld's existing controller.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import tempfile
import time
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image

from freefall.act.events import OSEvent
from freefall.act.executor import ExecResult, Executor
from freefall.brain import Brain, BrainConfig, Printer
from freefall.capture.capturer import Capturer
from freefall.capture.gate import ChangeGate, downscale
from freefall.capture.ring import FrameRing
from freefall.clock import SessionClock
from freefall.safety import KillSwitch, SafetyGate
from freefall.tasks import TaskStore
from freefall.telemetry import Telemetry, read_run
from freefall.types import DisplayGeometry

from .actions import script_for_events
from .record import TaskResult, token_totals


class _RecordingBackend:
    """Where Executor posts its OS events before this bridge sends them to OSWorld."""

    name = "osworld-record"
    max_type_chars = None

    def __init__(self) -> None:
        self.events: list[OSEvent] = []

    def post(self, event: OSEvent) -> None:  # Executor calls this synchronously
        self.events.append(event)


class OSWorldExecutor(Executor):
    """Freefall's Executor whose inputs go through OSWorld's pyautogui action space.

    The parent's plan/held/kill-switch logic is reused.  Only the transport is
    replaced: after the parent has planned the OS events, this class sends one
    Python snippet to the guest via `DesktopEnv.step`.  The VM's screenshot
    endpoint feeds the normal FrameRing independently.
    """

    def __init__(self, env, clock: SessionClock, killswitch: KillSwitch, *, pause_s: float = 0.0):
        self._record = _RecordingBackend()
        super().__init__(self._record, clock, killswitch, live=True)
        self.env = env
        self.pause_s = max(0.0, float(pause_s))

    def _send(self, events: list[OSEvent]) -> None:
        if not events:
            return
        script = script_for_events(events)
        # The synchronous DesktopEnv API is executed in the guest by its
        # controller.  A click produces several events; one call for the whole
        # command keeps timing and acknowledgement meaningful.
        self.env.step(script, self.pause_s)

    async def execute(self, cmd, frame) -> ExecResult:
        self._record.events.clear()
        result = await super().execute(cmd, frame)
        events = list(self._record.events)
        if not events:
            return result
        try:
            await asyncio.to_thread(self._send, events)
        except Exception as exc:  # a guest/controller error is a failed input
            result.error = f"osworld: {type(exc).__name__}: {exc}"[:300]
            self._release_without_raising()
            return result
        result.posted_t = self.clock.now()
        result.injected = True
        return result

    def _release_without_raising(self) -> None:
        self._record.events.clear()
        events = Executor.release_all(self)
        try:
            self._send(events)
        except Exception:
            pass

    def release_all(self) -> list[OSEvent]:
        self._record.events.clear()
        events = Executor.release_all(self)
        try:
            self._send(events)
        except Exception:
            pass
        return events


class OSWorldCaptureBackend:
    """The minimal capture-backend interface Capturer needs, backed by OSWorld."""

    name = "osworld"

    def __init__(self, controller):
        self.controller = controller

    def grab(self, _display, max_edge: int) -> Image.Image:
        raw = self.controller.get_screenshot()
        if not raw:
            raise RuntimeError("OSWorld returned no screenshot")
        with Image.open(BytesIO(raw)) as image:
            return downscale(image.convert("RGB"), max_edge)


def probe_display(controller) -> DisplayGeometry:
    """Read one screenshot to get the display geometry used by the frame mapping."""
    raw = controller.get_screenshot()
    if not raw:
        raise RuntimeError("OSWorld returned no screenshot; cannot start the benchmark")
    with Image.open(BytesIO(raw)) as image:
        return DisplayGeometry(0, 0.0, 0.0, float(image.width), float(image.height), 1.0)


class OSWorldRuntime:
    """One Freefall episode in an OSWorld DesktopEnv.

    Construct after `env.reset(task_config=...)`; call `await run(instruction)`.
    The caller is responsible for calling `env.evaluate()` and closing the env.
    """

    def __init__(
        self,
        env,
        *,
        provider,
        decider,
        clock: SessionClock | None = None,
        runtime_settings: dict[str, Any] | None = None,
    ):
        self.env = env
        self.provider = provider
        self.decider = decider
        self.clock = clock or SessionClock()
        self.settings = runtime_settings or {}
        self.killswitch = KillSwitch()
        self.ring = FrameRing(int(self.settings.get("ring_size", 8)))
        self.display = probe_display(env.controller)

        self.capturer = Capturer(
            OSWorldCaptureBackend(env.controller),
            self.display,
            self.clock,
            self.ring,
            fps=float(self.settings.get("fps", 4.0)),
            max_edge=int(self.settings.get("max_edge", 1280)),
            gate=ChangeGate(
                float(self.settings.get("change_threshold", 1.5)), float(self.settings.get("heartbeat_s", 2.0))
            ),
            on_capture_lost=self._capture_lost,
        )
        self.confirm_requests = 0
        self.confirm_policy = str(self.settings.get("confirm_policy", "deny"))
        self._out = None

        async def confirm(_cmd, _verdict) -> bool:
            self.confirm_requests += 1
            # Confirmations are a safety intervention.  The benchmark records
            # every one; `allow` simulates an operator who approves each ask and
            # is an explicit, separate condition, never the silent default.
            return self.confirm_policy == "allow"

        self.gate = SafetyGate(
            decider,
            threshold=float(self.settings.get("risk_threshold", 0.6)),
            timeout_s=float(self.settings.get("risk_timeout_s", 2.5)),
            mode=str(self.settings.get("risk_check", "mutating")),
            confirm=confirm,
            live=True,
            confirmations=bool(self.settings.get("confirmations", True)),
            platform=str(self.settings.get("platform", "linux")),
            fast_path=bool(self.settings.get("risk_fast_path", True)),
        )
        self.executor = OSWorldExecutor(
            env, self.clock, self.killswitch, pause_s=float(self.settings.get("pause_s", 0.0))
        )
        self.tasks = TaskStore(":memory:", session="osworld")
        self.telemetry = Telemetry(
            Path(self.settings["trace_dir"])
            if self.settings.get("trace_dir")
            else Path(tempfile.gettempdir()) / "freefall-osworld-trace",
            self.clock,
        )
        if self.settings.get("log_file"):
            self._out = open(self.settings["log_file"], "a", encoding="utf-8")
        printer = Printer(self.clock, self._out) if self._out is not None else (lambda _message: None)
        bcfg = BrainConfig(
            max_turns=int(self.settings.get("max_turns", 60)),
            max_seconds=float(self.settings.get("max_seconds", 1800.0)),
            max_tokens=int(self.settings.get("max_tokens", 600)),
            frames_per_turn=int(self.settings.get("frames_per_turn", 1)),
            app_response_timeout_s=float(self.settings.get("app_response_timeout_s", 2.0)),
            dry_run=False,
            show_events=bool(self.settings.get("show_events", True)),
            coordinate_space=str(self.settings.get("coordinate_space", "auto")),
            platform=str(self.settings.get("platform", "linux")),
            draw=False,
            app_client=False,
            background=False,
            require_evidence=bool(self.settings.get("require_evidence", False)),
        )
        self.brain = Brain(
            provider=provider,
            decider=decider,
            ring=self.ring,
            executor=self.executor,
            gate=self.gate,
            clock=self.clock,
            telemetry=self.telemetry,
            tasks=self.tasks,
            killswitch=self.killswitch,
            printer=printer,
            config=bcfg,
        )

    def _capture_lost(self) -> None:
        self.killswitch.trigger("OSWorld screenshot failed")

    async def run(self, task_id: str, instruction: str, *, seed: int = 0) -> TaskResult:
        started_at = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        started_mono = time.monotonic()
        run_result = None
        error = None
        try:
            self.capturer.start()
            first = await self.ring.wait_first(15.0)
            if first is None:
                raise RuntimeError("no OSWorld screen frame in 15 s")
            run_result = await self.brain.run(instruction)
        except Exception as exc:  # the failed episode is evidence; do not lose it
            error = f"{type(exc).__name__}: {exc}"[:500]
        finally:
            self.capturer.stop()
            self.telemetry.close()
        duration = max(0.0, time.monotonic() - started_mono)
        events = read_run(self.telemetry.path) if self.telemetry.path and self.telemetry.path.exists() else []
        ins, outs = token_totals(events)
        result = TaskResult(
            task_id=task_id,
            instruction=instruction,
            seed=seed,
            status=run_result.status if run_result is not None else "error",
            summary=getattr(run_result, "summary", "") or "",
            error=error or getattr(run_result, "error", None),
            duration_s=duration,
            turns=getattr(run_result, "turns", 0) or 0,
            commands=getattr(run_result, "commands", 0) or 0,
            confirm_requests=self.confirm_requests,
            osworld_steps=len(self.env.action_history),
            input_tokens=ins,
            output_tokens=outs,
            started_at=started_at,
            telemetry=str(self.telemetry.path) if self.telemetry.path else None,
            timings=[t.to_dict() for t in (getattr(run_result, "timings", None) or [])],
            evidence=list(getattr(run_result, "evidence", None) or []),
        )
        if self._out is not None:
            self._out.close()
            self._out = None
        return result

    def close(self) -> None:
        self.capturer.stop()
        try:
            self.tasks.close()
        except Exception:
            pass
        if self._out is not None:
            self._out.close()
            self._out = None
