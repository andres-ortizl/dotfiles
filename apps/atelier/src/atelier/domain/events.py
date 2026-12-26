"""The facts of a loop. Each class is one event type; its fields are the event's data."""

from dataclasses import dataclass, fields
from datetime import date, datetime
from enum import StrEnum
from typing import ClassVar

from atelier.domain.errors import AtelierError


class Actor(StrEnum):
    """Who states the fact."""

    USER = "user"
    MAIN = "main"
    CODER = "coder"
    REVIEWER = "reviewer"
    EXPLORER = "explorer"


class Scope(StrEnum):
    """Where the cause of a notice is."""

    SLICE = "slice"
    REPO = "repo"
    TOOLING = "tooling"
    PRODUCT = "product"


class Result(StrEnum):
    USED = "used"
    DUPLICATE = "dup"
    ISSUE = "issue"
    FIXED = "fixed"
    DROPPED = "dropped"
    VETOED = "vetoed"


@dataclass(frozen=True)
class Text:
    """Values whose text says something: never empty, and always possible to store."""

    def __post_init__(self) -> None:
        for field in fields(self):
            value = getattr(self, field.name)
            if not isinstance(value, str):
                continue
            if not value.strip():
                raise AtelierError(f"{field.name} is empty")
            try:
                value.encode()
            except UnicodeEncodeError:
                raise AtelierError(f"{field.name} is not valid UTF-8 text") from None


@dataclass(frozen=True)
class EventData(Text):
    type: ClassVar[str]
    id_prefix: ClassVar[str] = "L"


@dataclass(frozen=True)
class DecisionMade(EventData):
    """A choice; `revises` names the decision that it changes."""

    type = "decision.made"
    chosen: str
    over: str | None = None
    why: str | None = None
    revert: str | None = None
    revises: str | None = None


@dataclass(frozen=True)
class NoticeRaised(EventData):
    """Friction that somebody hit, for the retro."""

    type = "notice.raised"
    text: str
    scope: Scope
    fix: str | None = None


@dataclass(frozen=True)
class FollowupOpened(EventData):
    """A minor finding that a shipped slice leaves behind."""

    type = "followup.opened"
    finding: str
    location: str


@dataclass(frozen=True)
class ItemClosed(EventData):
    """The end of a notice, a follow-up or a decision."""

    type = "item.closed"
    closes: str
    result: Result
    ref: str | None = None
    why: str | None = None


@dataclass(frozen=True)
class NoteAdded(EventData):
    """Anything worth keeping that no other type covers."""

    type = "note.added"
    text: str
    evidence: str | None = None


@dataclass(frozen=True)
class CommandFinished(EventData):
    """A shell command of an agent; `exit` is None when nobody knows how it ended.

    Its output is in the loop, under the id of the event, unless `output_lines` is 0.
    `task` names a command in the background. A later event with the same task corrects it.
    """

    type = "command.finished"
    id_prefix = "C"
    command: str
    cwd: str
    output_lines: int
    exit: int | None = None
    seconds: float | None = None
    task: str | None = None


@dataclass(frozen=True)
class LoopStarted(EventData):
    """The user approved the plan; `approval` is what they said."""

    type = "loop.started"
    approval: str


@dataclass(frozen=True)
class LoopFinished(EventData):
    """Nothing is left; `retro` says what the loop taught."""

    type = "loop.finished"
    retro: str


@dataclass(frozen=True)
class RehearsalFinished(EventData):
    """Every check of a slice could run before the work; `exits` is how each one ended then.

    `checks` changes when somebody changes a command in the plan.
    """

    type = "rehearsal.finished"
    checks: str
    exits: dict[str, int]


@dataclass(frozen=True)
class AssignmentIssued(EventData):
    """An agent asked for its work; `head` is the commit that a reviewer reads."""

    type = "assignment.issued"
    worktree: str
    base: str
    branch: str | None = None
    head: str | None = None


@dataclass(frozen=True)
class ReportSubmitted(EventData):
    """A coder's work whose checks all passed at `head`; the whole report is in the file `report`.

    `checks` says which ones they were, as in RehearsalFinished.
    """

    type = "report.submitted"
    head: str
    checks: str
    summary: str
    report: str
    passed: tuple[str, ...] = ()


@dataclass(frozen=True)
class ReportRejected(EventData):
    """A coder's work with a check that failed; the ones that passed need not run again at `head`."""

    type = "report.rejected"
    head: str
    checks: str
    failed: tuple[str, ...]
    passed: tuple[str, ...] = ()


@dataclass(frozen=True)
class ReviewFinished(EventData):
    """A review of the commit `head`; the whole report is in the file `report`."""

    type = "review.finished"
    head: str
    verdict: str
    must_fix: int
    should_fix: int
    report: str


@dataclass(frozen=True)
class SliceStopped(EventData):
    """The coder met a decision that is not theirs; the whole report is in the file `report`."""

    type = "slice.stopped"
    gate: str
    reason: str
    report: str


@dataclass(frozen=True)
class SliceFinished(EventData):
    """The end of a slice without a PR; `result` says where its work is, or why there is none."""

    type = "slice.finished"
    result: str


@dataclass(frozen=True)
class PrOpened(EventData):
    type = "pr.opened"
    pr: str


@dataclass(frozen=True)
class PrMerged(EventData):
    type = "pr.merged"
    pr: str
    commit: str


BY_HAND: dict[str, type[EventData]] = {
    data.type: data
    for data in (
        DecisionMade,
        NoticeRaised,
        FollowupOpened,
        ItemClosed,
        NoteAdded,
        LoopStarted,
        PrOpened,
        SliceFinished,
        LoopFinished,
    )
}
BY_CODE: dict[str, type[EventData]] = {
    data.type: data
    for data in (
        RehearsalFinished,
        AssignmentIssued,
        CommandFinished,
        ReportRejected,
        ReportSubmitted,
        SliceStopped,
        ReviewFinished,
        PrMerged,
    )
}
EVENT_TYPES = BY_HAND | BY_CODE


@dataclass(frozen=True)
class Draft:
    """An event that the loop has not accepted yet; without a slice it is about the whole loop."""

    data: EventData
    by: Actor
    slice: str | None = None
    agent: str | None = None
    round: int | None = None


@dataclass(frozen=True)
class Event:
    id: str
    time: datetime
    by: Actor
    slice: str | None
    data: EventData
    agent: str | None = None
    round: int | None = None

    @property
    def type(self) -> str:
        return self.data.type

    @property
    def day(self) -> date:
        """The day it was for the people here, not in UTC."""
        return self.time.astimezone().date()
