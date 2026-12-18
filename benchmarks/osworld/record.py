"""Machine-readable records for the OSWorld 2.1 evaluation harness.

The harness reports the evaluator's score verbatim.  A score of 1.0 is the only
value we call a full success; a partial score is never rounded up to "passed".
"""

from __future__ import annotations

import json
import statistics
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class TaskResult:
    schema_version: int = 1
    task_id: str = ""
    instruction: str = ""
    provider: str = ""
    model: str = ""
    seed: int = 0
    status: str = "error"
    summary: str = ""
    error: str | None = None
    score: float | None = None
    full_success: bool = False
    evaluation: Any = None
    duration_s: float = 0.0
    turns: int = 0
    commands: int = 0
    confirm_requests: int = 0
    osworld_steps: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    started_at: str = ""
    telemetry: str | None = None
    timings: list[dict[str, Any]] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TaskResult":
        known = set(cls.__dataclass_fields__)
        return cls(**{key: value for key, value in data.items() if key in known})

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def score_to_float(value: Any) -> float | None:
    """The official evaluator's scalar score, or None if it returned nothing usable."""
    if isinstance(value, dict):
        value = value.get("score")
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def token_totals(events: list[dict[str, Any]]) -> tuple[int | None, int | None]:
    """Sum the usage fields the brain writes in its own `turn_done` records."""
    inputs = [e.get("input_tokens") for e in events if e.get("type") == "turn_done"]
    outputs = [e.get("output_tokens") for e in events if e.get("type") == "turn_done"]
    in_sum = sum(v for v in inputs if isinstance(v, (int, float)) and not isinstance(v, bool))
    out_sum = sum(v for v in outputs if isinstance(v, (int, float)) and not isinstance(v, bool))
    return (
        int(in_sum) if any(isinstance(v, (int, float)) for v in inputs) else None,
        int(out_sum) if any(isinstance(v, (int, float)) for v in outputs) else None,
    )


@dataclass
class Summary:
    tasks: int = 0
    full_success: int = 0
    success_rate: float | None = None
    mean_score: float | None = None
    median_duration_s: float | None = None
    total_commands: int = 0
    confirm_requests: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    statuses: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def summarize(results: list[TaskResult]) -> Summary:
    scores = [r.score for r in results if r.score is not None]
    durations = [r.duration_s for r in results if r.duration_s > 0]
    ins = [r.input_tokens for r in results if r.input_tokens is not None]
    outs = [r.output_tokens for r in results if r.output_tokens is not None]
    statuses: dict[str, int] = {}
    for result in results:
        statuses[result.status] = statuses.get(result.status, 0) + 1
    full = sum(1 for result in results if result.full_success)
    return Summary(
        tasks=len(results),
        full_success=full,
        success_rate=(full / len(results)) if results else None,
        mean_score=(sum(scores) / len(scores)) if scores else None,
        median_duration_s=statistics.median(durations) if durations else None,
        total_commands=sum(result.commands for result in results),
        confirm_requests=sum(result.confirm_requests for result in results),
        input_tokens=sum(ins) if ins else None,
        output_tokens=sum(outs) if outs else None,
        statuses=dict(sorted(statuses.items())),
    )


def write_report(path: str | Path, results: list[TaskResult], meta: dict[str, Any] | None = None) -> dict[str, Any]:
    """Write one JSON document containing the aggregate and every task record."""
    payload = {
        "schema_version": 1,
        "meta": meta or {},
        "summary": summarize(results).to_dict(),
        "results": [result.to_dict() for result in results],
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    return payload
