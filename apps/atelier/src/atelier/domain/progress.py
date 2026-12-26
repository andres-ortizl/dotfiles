"""Where a slice is, worked out from its events. Nobody writes it down."""

from dataclasses import dataclass
from enum import StrEnum

from atelier.domain.events import (
    Actor,
    AssignmentIssued,
    DecisionMade,
    Event,
    EventData,
    PrMerged,
    PrOpened,
    RehearsalFinished,
    ReportRejected,
    ReportSubmitted,
    ReviewFinished,
    SliceFinished,
    SliceStopped,
)
from atelier.domain.plan import Check, Slice
from atelier.domain.pull_request import PullRequestRef, parse_reference
from atelier.domain.report import Verdict

MAX_ROUNDS = 3


class State(StrEnum):
    TODO = "todo"
    CODING = "coding"
    TO_REVIEW = "to review"
    REVIEWING = "reviewing"
    TO_FIX = "to fix"
    STOPPED = "stopped"
    BLOCKED = "blocked"
    PASSED = "passed"
    PR = "pr"
    MERGED = "merged"
    DONE = "done"


BUSY = {State.CODING, State.TO_REVIEW, State.REVIEWING, State.TO_FIX, State.STOPPED}
CLOSED = {State.MERGED, State.DONE}
WORK_PASSED = {State.PASSED, State.PR, *CLOSED}


@dataclass(frozen=True)
class Progress:
    slice: Slice
    events: tuple[Event, ...]

    @property
    def state(self) -> State:
        """The last fact that moved the slice."""
        state = State.TODO
        for event in self.events:
            match event.data:
                case AssignmentIssued() if event.by is Actor.REVIEWER:
                    state = State.REVIEWING
                case AssignmentIssued():
                    state = State.CODING
                case ReportSubmitted():
                    state = State.TO_REVIEW
                case SliceStopped():
                    state = State.STOPPED
                case ReviewFinished(verdict=Verdict.SHIP):
                    state = State.PR if self.pull_requests else State.PASSED
                case ReviewFinished():
                    state = State.TO_FIX
                case PrOpened():
                    state = State.PR
                case PrMerged():
                    state = State.MERGED
                case SliceFinished():
                    state = State.DONE
        if state is State.TO_FIX and self.rounds_left == 0:
            return State.BLOCKED
        return state

    def last[T: EventData](self, shape: type[T]) -> T | None:
        found = self.last_event(shape)
        return found.data if found and isinstance(found.data, shape) else None

    def last_event(
        self, shape: type[EventData], by: Actor | None = None
    ) -> Event | None:
        for event in reversed(self.events):
            if isinstance(event.data, shape) and by in (None, event.by):
                return event
        return None

    @property
    def pull_requests(self) -> list[PullRequestRef]:
        opened = [e.data.pr for e in self.events if isinstance(e.data, PrOpened)]
        return list(dict.fromkeys(map(parse_reference, opened)))

    @property
    def open_assignment(self) -> Event | None:
        """The last assignment, until its agent hands in the work or the slice ends."""
        for event in reversed(self.events):
            match event.data:
                case ReportSubmitted() | ReviewFinished() | SliceStopped():
                    return None
                case PrMerged() | SliceFinished():
                    return None
                case AssignmentIssued():
                    return event
        return None

    @property
    def stop(self) -> SliceStopped | None:
        """Why the work of this round stopped before, if it did."""
        for event in reversed(self.events):
            match event.data:
                case SliceStopped() as stopped:
                    return stopped
                case ReportSubmitted():
                    return None
        return None

    @property
    def coder_reports(self) -> list[str]:
        """The files of every report that a coder handed in and nobody refused."""
        shapes = ReportSubmitted | SliceStopped
        return [e.data.report for e in self.events if isinstance(e.data, shapes)]

    @property
    def round(self) -> int:
        """The last one that somebody started, 0 when nobody did."""
        last = self.last_event(AssignmentIssued)
        return (last.round or 0) if last else 0

    @property
    def coding_round(self) -> int:
        """The round of the next coder: the same one until its report is in."""
        report = self.last_event(ReportSubmitted)
        return ((report.round or 0) if report else 0) + 1

    @property
    def rounds_left(self) -> int:
        """The count starts again when a review passes, and when the user decides something after one."""
        used = 0
        for event in self.events:
            match event.data:
                case ReviewFinished(verdict=Verdict.SHIP):
                    used = 0
                case ReviewFinished():
                    used += 1
                case DecisionMade() if event.by is Actor.USER:
                    used = 0
        return max(0, MAX_ROUNDS - used)

    @property
    def is_rehearsed(self) -> bool:
        rehearsal = self.last(RehearsalFinished)
        return rehearsal is not None and rehearsal.checks == self.slice.fingerprint

    @property
    def is_answered(self) -> bool:
        """After a stop, the user must decide something on this slice."""
        for event in reversed(self.events):
            if isinstance(event.data, DecisionMade) and event.by is Actor.USER:
                return True
            if isinstance(event.data, SliceStopped):
                return False
        return True

    @property
    def questions(self) -> list[Check]:
        """What only the user can judge, until they decide something, or end the slice, after the last review."""
        for event in reversed(self.events):
            answer = isinstance(event.data, DecisionMade | SliceFinished)
            if answer and event.by is Actor.USER:
                return []
            if isinstance(event.data, ReviewFinished):
                break
        return self.slice.for_the_user

    def passed_at(self, head: str) -> set[str]:
        """The checks of a refused report that need not run again at this commit."""
        found = (head, self.slice.fingerprint)
        return {
            check
            for event in self.events
            if isinstance(event.data, ReportRejected)
            and (event.data.head, event.data.checks) == found
            for check in event.data.passed
        }
