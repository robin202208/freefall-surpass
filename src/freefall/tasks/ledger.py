"""A small evidence ledger for claims made during a computer-use task.

The ledger does not decide whether a claim is true. It records the claim, the
verifier that judged it, the confidence and the exact screen frame that was
judged. The `expect` command writes here and `done` can require a supporting
record newer than the last mutating action.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class Evidence:
    id: str
    kind: str
    claim: str
    verifier: str
    confidence: float
    frame_seq: int
    frame_digest: str
    observed_at: float

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class TaskLedger:
    """The claims and the observations that support them for one task run."""

    goal: str = ""
    constraints: list[str] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    _next_id: int = 1

    def add_evidence(
        self,
        *,
        claim: str,
        verifier: str,
        confidence: float,
        frame_seq: int,
        frame_digest: str,
        observed_at: float,
        kind: str = "expectation",
    ) -> Evidence:
        claim = " ".join(str(claim).split())
        if not claim:
            raise ValueError("evidence needs a non-empty claim")
        if not 0.0 <= float(confidence) <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        if not isinstance(frame_seq, int) or frame_seq < 0:
            raise ValueError("frame_seq must be a non-negative integer")
        evidence = Evidence(
            id=f"ev-{self._next_id:04d}",
            kind=str(kind),
            claim=claim,
            verifier=str(verifier),
            confidence=round(float(confidence), 4),
            frame_seq=frame_seq,
            frame_digest=str(frame_digest),
            observed_at=float(observed_at),
        )
        self._next_id += 1
        self.evidence.append(evidence)
        return evidence

    def latest_support(self, *, min_confidence: float = 0.5, after_seq: int | None = None) -> Evidence | None:
        """The newest passing piece of evidence, optionally after a frame seq.

        `after_seq` is the frame seq recorded before the last mutating action;
        evidence from an older frame can describe the old state and must not
        support a completion claim about the new state.
        """
        for evidence in reversed(self.evidence):
            if evidence.confidence < float(min_confidence):
                continue
            if after_seq is not None and evidence.frame_seq <= after_seq:
                continue
            return evidence
        return None

    def to_dict(self) -> dict:
        return {
            "goal": self.goal,
            "constraints": list(self.constraints),
            "evidence": [evidence.to_dict() for evidence in self.evidence],
        }
