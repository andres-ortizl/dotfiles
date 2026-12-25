from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from slices.domain.errors import SlicesError
from slices.domain.events import (
    Actor,
    CommandFinished,
    DecisionMade,
    Draft,
    Event,
    FollowupOpened,
    ItemClosed,
    NoticeRaised,
    Result,
)
from slices.domain.plan import Plan

NEEDS_REFERENCE = {Result.USED, Result.DUPLICATE, Result.ISSUE}
ENDS_A_DECISION = {Result.VETOED, Result.DROPPED}


@dataclass(frozen=True)
class Loop:
    """A plan and what happened to it. An event enters only through `admit`."""

    plan: Plan
    events: tuple[Event, ...] = ()

    def admit(self, drafts: Sequence[Draft], time: datetime) -> list[Event]:
        """The events that the drafts become, in order; one that breaks a rule refuses them all."""
        loop = self
        for draft in drafts:
            loop = replace(loop, events=(*loop.events, loop.accept(draft, time)))
        return list(loop.events[len(self.events) :])

    def accept(self, draft: Draft, time: datetime) -> Event:
        """An event about a slice names it; a closing takes the slice of what it closes."""
        slice_id = self.plan.slice_id(draft.slice) if draft.slice else None
        match draft.data:
            case DecisionMade() as decision:
                self.check_decision(decision, draft.by)
            case ItemClosed() as closing:
                slice_id = self.check_closing(closing).slice
        return Event(
            self.next_id(draft.data.id_prefix),
            time,
            draft.by,
            slice_id,
            draft.data,
            draft.agent,
            draft.round,
        )

    def next_id(self, prefix: str) -> str:
        numbers = (int(e.id[1:]) for e in self.events if e.id.startswith(prefix))
        return f"{prefix}{max(numbers, default=0) + 1}"

    def find(self, event_id: str) -> Event:
        for event in self.events:
            if event.id == event_id:
                return event
        raise SlicesError(f"no event {event_id}")

    def commands(self) -> list[Event]:
        """The commands of the agents, with only the last word on each one in the background."""
        last: dict[tuple[str | None, str], Event] = {}
        for event in self.events:
            if isinstance(event.data, CommandFinished):
                last[event.agent, event.data.task or event.id] = event
        return sorted(last.values(), key=lambda event: int(event.id[1:]))

    def is_news(self, agent: str, task: str, exit: int | None) -> bool:
        """False for a command in the background that is here already, unless we now learn its exit code."""
        for event in self.commands():
            data = event.data
            if (
                isinstance(data, CommandFinished)
                and data.task == task
                and event.agent == agent
            ):
                return data.exit is None and exit is not None
        return True

    def closing_of(self, event: Event) -> Event | None:
        for other in self.events:
            if isinstance(other.data, ItemClosed) and other.data.closes == event.id:
                return other
        return None

    def is_open(self, event: Event) -> bool:
        """True for a notice or a follow-up that nobody has closed."""
        waits = isinstance(event.data, NoticeRaised | FollowupOpened)
        return waits and self.closing_of(event) is None

    def check_decision(self, decision: DecisionMade, by: Actor) -> None:
        missing = [
            name for name in ("over", "why", "revert") if not getattr(decision, name)
        ]
        if by is not Actor.USER and missing:
            raise SlicesError(
                f"a decision that is not the user's needs {', '.join(missing)}"
            )
        if decision.revises and not isinstance(
            self.find(decision.revises).data, DecisionMade
        ):
            raise SlicesError(f"revises {decision.revises}, which is not a decision")

    def check_closing(self, closing: ItemClosed) -> Event:
        target = self.find(closing.closes)
        if not isinstance(target.data, NoticeRaised | FollowupOpened | DecisionMade):
            raise SlicesError(f"{target.id} is a {target.type}, which nobody closes")
        if earlier := self.closing_of(target):
            raise SlicesError(f"{target.id} is already closed by {earlier.id}")
        is_decision = isinstance(target.data, DecisionMade)
        if is_decision and closing.result not in ENDS_A_DECISION:
            raise SlicesError(f"a decision is vetoed or dropped, not {closing.result}")
        if closing.result is Result.VETOED and not is_decision:
            raise SlicesError(f"only a decision is vetoed; {target.id} is not one")
        if closing.result in NEEDS_REFERENCE and not closing.ref:
            raise SlicesError(f"the result {closing.result} needs ref")
        if closing.result is Result.DROPPED and not closing.why:
            raise SlicesError("the result dropped needs why")
        return target
