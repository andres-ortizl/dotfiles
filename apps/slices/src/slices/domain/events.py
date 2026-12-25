"""The facts of a loop. Each class is one event type; its fields are the event's data."""

from dataclasses import dataclass, fields
from datetime import date, datetime
from enum import StrEnum
from typing import ClassVar

from slices.domain.errors import SlicesError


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
class EventData:
    type: ClassVar[str]
    id_prefix: ClassVar[str] = "L"

    def __post_init__(self) -> None:
        for field in fields(self):
            value = getattr(self, field.name)
            if not isinstance(value, str):
                continue
            if not value.strip():
                raise SlicesError(f"{field.name} is empty")
            try:
                value.encode()
            except UnicodeEncodeError:
                raise SlicesError(f"{field.name} is not valid UTF-8 text") from None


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


BY_HAND: dict[str, type[EventData]] = {
    data.type: data
    for data in (DecisionMade, NoticeRaised, FollowupOpened, ItemClosed, NoteAdded)
}
EVENT_TYPES = BY_HAND | {CommandFinished.type: CommandFinished}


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
