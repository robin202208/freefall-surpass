"""Task-ledger and read-only `expect` evidence before `done`."""

from __future__ import annotations

import asyncio

import pytest

from freefall.act.executor import Executor
from freefall.act.quartz import DryRunBackend
from freefall.brain import Brain, BrainConfig
from freefall.brain.prompt import system_prompt
from freefall.capture.ring import FrameRing
from freefall.clock import SessionClock
from freefall.commands import Command, Rejected, parse_line
from freefall.decide.fake import FakeDecider
from freefall.providers.fake import FakeProvider
from freefall.safety.gate import SafetyGate
from freefall.safety.killswitch import KillSwitch
from freefall.tasks.ledger import TaskLedger
from freefall.types import DisplayGeometry, Frame


def test_ledger_only_supports_a_claim_with_enough_confidence_after_the_action():
    ledger = TaskLedger(goal="change the row")
    weak = ledger.add_evidence(
        claim="the row is 42", verifier="test", confidence=0.3, frame_seq=1, frame_digest="a", observed_at=0.1
    )
    assert ledger.latest_support(min_confidence=0.5) is None
    strong = ledger.add_evidence(
        claim="the row is 42", verifier="test", confidence=0.9, frame_seq=2, frame_digest="b", observed_at=0.2
    )
    assert ledger.latest_support(min_confidence=0.5) is strong
    assert ledger.latest_support(min_confidence=0.5, after_seq=2) is None  # old frame, old state
    assert ledger.latest_support(min_confidence=0.5, after_seq=1) is strong
    assert weak.id == "ev-0001" and strong.id == "ev-0002"
    assert ledger.to_dict()["evidence"][1]["claim"] == "the row is 42"


def test_ledger_refuses_invalid_evidence_instead_of_recording_uncertainty():
    ledger = TaskLedger()
    for kwargs in (
        {"claim": "  ", "confidence": 0.9, "frame_seq": 1},
        {"claim": "ok", "confidence": 1.1, "frame_seq": 1},
        {"claim": "ok", "confidence": 0.9, "frame_seq": -1},
    ):
        with pytest.raises(ValueError):
            ledger.add_evidence(verifier="test", frame_digest="x", observed_at=0.0, **kwargs)


def test_expect_is_a_read_only_quoted_assertion():
    parsed = parse_line('expect "the total is 42"')
    assert isinstance(parsed, Command) and parsed.verb == "expect"
    assert parsed.args == {"text": "the total is 42"}
    assert isinstance(parse_line("expect"), Rejected)
    assert isinstance(parse_line('expect ""'), Rejected)
    assert isinstance(parse_line("expect " + "x" * 301), Rejected)
    assert "expect" in system_prompt(require_evidence=True)
    assert 'expect "what is visibly true now"' in system_prompt(require_evidence=True)
    assert 'expect "what is visibly true now"' not in system_prompt()


def make(script, decider, ring=None, clock=None, provider=None, **cfg):
    clock = clock or SessionClock()
    ring = ring or FrameRing()
    display = DisplayGeometry(1, 0, 0, 1280, 831, 2.0)
    if ring.newest() is None:
        ring.push(Frame(b"\xff\xd8jpeg", 1280, 831, clock.now(), display=display))
    provider = provider or FakeProvider(script=script, chunk=5)
    killswitch = KillSwitch()
    brain = Brain(
        provider=provider,
        decider=decider,
        ring=ring,
        executor=Executor(DryRunBackend(), clock, killswitch),
        gate=SafetyGate(decider),
        clock=clock,
        killswitch=killswitch,
        config=BrainConfig(**{"max_turns": 3, **cfg}),
        printer=lambda _msg: None,
    )
    return brain, provider, clock, display, ring


def test_expect_records_evidence_and_done_accepts_it():
    decider = FakeDecider({"risk": 0, "step_done": 0.9})
    brain, provider, *_ = make('expect "the result is Ready"\ndone "verified"\n', decider, require_evidence=True)
    result = asyncio.run(brain.run("finish the form"))
    assert result.status == "done", result.error
    assert result.evidence and result.evidence[0]["claim"] == "the result is Ready"
    assert result.evidence[0]["frame_seq"] == 1
    assert "expect" in provider.calls[0]["messages"][0].content


def test_done_after_an_action_is_refused_without_a_fresh_passing_expect():
    decider = FakeDecider({"risk": 0, "step_done": 0.9})
    brain, _, *_ = make('click 10 10\ndone "clicked"\n', decider, require_evidence=True, max_turns=1)
    result = asyncio.run(brain.run("click the result"))
    assert result.status == "unverified"
    assert result.error and "expect" in result.error
    assert result.evidence == []


def test_a_new_frame_after_the_action_lets_a_passing_expect_unlock_done():
    class FreshFrameProvider(FakeProvider):
        def __init__(self, ring, clock, **kwargs):
            super().__init__(**kwargs)
            self._ring, self._clock = ring, clock

        async def stream(self, messages, *, images=(), tools=(), max_tokens=800):
            if self.calls:
                self._ring.push(
                    Frame(
                        b"\xff\xd8new-frame",
                        1280,
                        831,
                        self._clock.now(),
                        display=DisplayGeometry(1, 0, 0, 1280, 831, 2.0),
                    )
                )
            async for chunk in super().stream(messages, images=images, tools=tools, max_tokens=max_tokens):
                yield chunk

    clock, ring = SessionClock(), FrameRing()
    decider = FakeDecider({"risk": 0, "step_done": 0.9})
    provider = FreshFrameProvider(
        ring,
        clock,
        script=['click 10 10\ndone "clicked"\n', 'expect "the result is Ready"\ndone "clicked"\n'],
        chunk=5,
    )
    brain, *_ = make("", decider, ring=ring, clock=clock, provider=provider, require_evidence=True)
    result = asyncio.run(brain.run("click the result"))
    assert result.status == "done", result.error
    assert len(result.evidence) == 1 and result.evidence[0]["frame_seq"] == 2
    # The first complete turn was refused: no evidence yet, even though its
    # step_done answer was high.
    assert "expect" in "\n".join(str(m.content) for m in provider.calls[1]["messages"])
