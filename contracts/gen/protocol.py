from __future__ import annotations
from typing import Any, NotRequired, TypedDict

class TraceCandidatesItem(TypedDict):
    action: str
    score: float

class TraceRejectedItem(TypedDict):
    action: str
    reason: str

class Trace(TypedDict):
    candidates: list[TraceCandidatesItem]
    rejected: list[TraceRejectedItem]
    evidence: list[int]
    expected: str

class Action(TypedDict):
    version: int
    event_id: int
    action: str
    trace: Trace

class ViewObservationsItem(TypedDict):
    event_id: int
    scope: str
    parts: list[Any]

class View(TypedDict):
    version: int
    game: str
    seat: str
    can_act: bool
    event_id: int
    observations: list[ViewObservationsItem]
    step: NotRequired[int]
    walls: NotRequired[str | None]
    round: NotRequired[int]
    block_pool: NotRequired[list[str]]
    exits: NotRequired[int | None]
    pool_confidence: NotRequired[str]
    target_position: NotRequired[int | None]

