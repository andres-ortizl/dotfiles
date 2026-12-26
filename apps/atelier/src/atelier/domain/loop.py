from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from atelier.domain.errors import AtelierError
from atelier.domain.events import (
    Actor,
    AssignmentIssued,
    CommandFinished,
    DecisionMade,
    Draft,
    Event,
    FollowupOpened,
    ItemClosed,
    LoopFinished,
    LoopStarted,
    NoticeRaised,
    PrMerged,
    PrOpened,
    RehearsalFinished,
    ReportRejected,
    ReportSubmitted,
    Result,
    ReviewFinished,
    SliceFinished,
    SliceStopped,
)
from atelier.domain.plan import Plan
from atelier.domain.progress import (
    BUSY,
    CLOSED,
    MAX_ROUNDS,
    WORK_PASSED,
    Progress,
    State,
)
from atelier.domain.pull_request import parse_reference

NEEDS_REFERENCE = {Result.USED, Result.DUPLICATE, Result.ISSUE}
ABOUT_A_SLICE = (
    RehearsalFinished,
    AssignmentIssued,
    ReportRejected,
    ReportSubmitted,
    ReviewFinished,
    SliceStopped,
    SliceFinished,
    PrOpened,
    PrMerged,
)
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
        if self.finished and not isinstance(draft.data, CommandFinished):
            raise AtelierError("the loop has finished; nothing follows loop.finished")
        if isinstance(draft.data, ABOUT_A_SLICE):
            if not slice_id:
                raise AtelierError(f"{draft.data.type} needs a slice")
            if not isinstance(draft.data, RehearsalFinished):
                self.check_approved()
        match draft.data:
            case DecisionMade() as decision:
                self.check_decision(decision, draft.by)
            case ItemClosed() as closing:
                slice_id = self.check_closing(closing, draft.by).slice
            case LoopStarted():
                self.check_start(draft)
            case LoopFinished():
                self.check_finish(draft)
        if isinstance(draft.data, ABOUT_A_SLICE) and slice_id:
            self.check_progress(draft, slice_id)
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
        raise AtelierError(f"no event {event_id}")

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

    @property
    def started(self) -> bool:
        return any(isinstance(event.data, LoopStarted) for event in self.events)

    @property
    def finished(self) -> bool:
        return any(isinstance(event.data, LoopFinished) for event in self.events)

    def progress(self, name: str) -> Progress:
        slice_id = self.plan.slice_id(name)
        events = tuple(event for event in self.events if event.slice == slice_id)
        return Progress(self.plan.slices[slice_id], events)

    def unconfirmed_revisions(self) -> list[Event]:
        """The changes to a choice of the user that the user has neither confirmed nor vetoed."""
        confirmed = {
            event.data.revises
            for event in self.events
            if isinstance(event.data, DecisionMade) and event.by is Actor.USER
        }
        return [
            event
            for event in self.events
            if isinstance(event.data, DecisionMade)
            and event.by is not Actor.USER
            and event.data.revises
            and self.find(event.data.revises).by is Actor.USER
            and event.id not in confirmed
            and self.closing_of(event) is None
        ]

    def user_choices(
        self, slice_id: str
    ) -> list[tuple[DecisionMade, DecisionMade | None]]:
        """What the user decided for the slice or for the whole loop, and did not change later.

        With each one goes the choice of somebody else that it answers, if it answers one.
        """
        # A change made for another slice leaves the choice as it was here.
        live = [
            (event, event.data)
            for event in self.events
            if isinstance(event.data, DecisionMade)
            and event.by is Actor.USER
            and event.slice in (None, slice_id)
            and self.closing_of(event) is None
        ]
        changed: set[str] = set()
        for _, data in live:
            while data and data.revises and data.revises not in changed:
                changed.add(data.revises)
                data = self.decision(data.revises)
        choices = []
        for event, data in live:
            if event.id in changed:
                continue
            other = self.find(data.revises) if data.revises else None
            answers = other and other.by is not Actor.USER
            choices.append((data, self.decision(other.id) if answers else None))
        return choices

    def decision(self, event_id: str) -> DecisionMade | None:
        data = self.find(event_id).data
        return data if isinstance(data, DecisionMade) else None

    def check_approved(self) -> None:
        if not self.started:
            raise AtelierError(
                "the user has not approved the plan; when they do, record it with"
                " `atelier record <loop> loop.started --slice plan --by user approval=...`"
            )

    def check_start(self, draft: Draft) -> None:
        if draft.by is not Actor.USER:
            raise AtelierError("only the user approves a plan: use --by user")
        if self.started:
            raise AtelierError(
                "the loop has started; a later change of the plan is a decision.made"
            )

    def check_finish(self, draft: Draft) -> None:
        if draft.slice:
            raise AtelierError(
                "loop.finished is about the whole loop: use --slice plan"
            )
        states = {name: self.progress(name).state for name in self.plan.slices}
        left = [f"{name} is {s}" for name, s in states.items() if s not in CLOSED]
        left += [
            f"the user has not judged {check.id} of {name}"
            for name in self.plan.slices
            for check in self.progress(name).questions
        ]
        left += [f"{event.id} is open" for event in self.events if self.is_open(event)]
        left += [
            f"{event.id} waits for the user" for event in self.unconfirmed_revisions()
        ]
        if left:
            raise AtelierError(f"the loop is not finished: {'; '.join(left)}")

    def check_progress(self, draft: Draft, slice_id: str) -> None:
        progress = self.progress(slice_id)
        match draft.data:
            case AssignmentIssued() as issued if draft.by is Actor.REVIEWER:
                self.check_order(draft, self.review_round(progress))
                self.check_head(progress, issued.head)
            case AssignmentIssued() as issued:
                self.check_order(draft, self.coding_round(progress))
                self.check_worktree(slice_id, issued.worktree)
            case ReportSubmitted() as report:
                self.check_assigned(progress, draft)
                self.check_rehearsed(progress)
                if report.checks != progress.slice.fingerprint:
                    raise AtelierError(
                        f"the checks of {slice_id} changed while they ran; submit again"
                    )
            case ReportRejected() | SliceStopped():
                self.check_assigned(progress, draft)
            case ReviewFinished() as review:
                self.check_assigned(progress, draft)
                self.check_head(progress, review.head)
            case PrOpened() as opened:
                parse_reference(opened.pr)
                if progress.state not in (State.PASSED, State.PR):
                    raise AtelierError(
                        f"{slice_id} is {progress.state}; a PR follows a review that says `ship`"
                    )
            case PrMerged() as merged:
                if parse_reference(merged.pr) not in progress.pull_requests:
                    raise AtelierError(f"{merged.pr} is not a PR of {slice_id}")
            case SliceFinished() if draft.by is not Actor.USER:
                if progress.state is not State.PASSED:
                    raise AtelierError(
                        f"{slice_id} is {progress.state}; only the user ends it before a review passes"
                    )
                if progress.slice.ends_in_pr:
                    raise AtelierError(f"{slice_id} ends in a PR: record pr.opened")
                if progress.questions:
                    ids = ", ".join(check.id for check in progress.questions)
                    raise AtelierError(
                        f"the user has not judged {ids} of {slice_id}; record their answer as a decision.made on it, by user"
                    )

    def coding_round(self, progress: Progress) -> int:
        """The round that a coder may start now."""
        slice_id, state = progress.slice.id, progress.state
        self.check_approved()
        if state in CLOSED:
            raise AtelierError(f"{slice_id} is {state}")
        if state in (State.TO_REVIEW, State.REVIEWING):
            raise AtelierError(
                f"{slice_id} is {state}; the next coder waits for the review"
            )
        if not progress.is_answered:
            raise AtelierError(
                f"{slice_id} stopped for the user; record their answer as a decision.made on it, by user"
            )
        if state is State.BLOCKED:
            raise AtelierError(
                f"{slice_id} had {MAX_ROUNDS} rounds without a pass; the user must decide something on it"
            )
        self.check_rehearsed(progress)
        for event in self.unconfirmed_revisions():
            raise AtelierError(
                f"{event.id} changes a choice of the user, who has not confirmed it"
            )
        for name in self.plan.dependencies(slice_id):
            if (other := self.progress(name).state) not in WORK_PASSED:
                raise AtelierError(f"{slice_id} depends on {name}, which is {other}")
        return progress.coding_round

    def review_round(self, progress: Progress) -> int:
        """The round that a reviewer may start now: the one of the coder's last report."""
        report = progress.last_event(ReportSubmitted)
        if progress.state not in (State.TO_REVIEW, State.REVIEWING) or not report:
            raise AtelierError(
                f"{progress.slice.id} is {progress.state}; a review needs a new report of the coder"
            )
        return report.round or 1

    def check_rehearsed(self, progress: Progress) -> None:
        if not progress.is_rehearsed:
            raise AtelierError(
                f"the checks of {progress.slice.id} are not rehearsed as they are now; run `atelier rehearse`"
            )

    def check_order(self, draft: Draft, round: int) -> None:
        if draft.round != round:
            raise AtelierError(
                f"the next round of the {draft.by} is {round}, not {draft.round}"
            )

    def check_worktree(self, slice_id: str, worktree: str) -> None:
        for name in self.plan.slices:
            other = self.progress(name)
            issued = other.last(AssignmentIssued)
            if (
                name != slice_id
                and other.state in BUSY
                and issued
                and issued.worktree == worktree
            ):
                raise AtelierError(
                    f"{name} is {other.state} in {worktree}; use another worktree"
                )

    def check_assigned(self, progress: Progress, draft: Draft) -> None:
        issued = progress.open_assignment
        if not issued or (issued.by, issued.round) != (draft.by, draft.round):
            raise AtelierError(
                f"{progress.slice.id} has no open assignment for the {draft.by}, round {draft.round};"
                " run `atelier assignment` first"
            )

    def check_head(self, progress: Progress, head: str | None) -> None:
        report = progress.last(ReportSubmitted)
        if report and report.head != head:
            raise AtelierError(f"the coder reported {report.head}, not {head}")

    def check_decision(self, decision: DecisionMade, by: Actor) -> None:
        missing = [
            name for name in ("over", "why", "revert") if not getattr(decision, name)
        ]
        if by is not Actor.USER and missing:
            raise AtelierError(
                f"a decision that is not the user's needs {', '.join(missing)}"
            )
        if decision.revises and not isinstance(
            self.find(decision.revises).data, DecisionMade
        ):
            raise AtelierError(f"revises {decision.revises}, which is not a decision")

    def check_closing(self, closing: ItemClosed, by: Actor) -> Event:
        target = self.find(closing.closes)
        if not isinstance(target.data, NoticeRaised | FollowupOpened | DecisionMade):
            raise AtelierError(f"{target.id} is a {target.type}, which nobody closes")
        if earlier := self.closing_of(target):
            raise AtelierError(f"{target.id} is already closed by {earlier.id}")
        is_decision = isinstance(target.data, DecisionMade)
        if is_decision and target.by is Actor.USER and by is not Actor.USER:
            raise AtelierError(
                f"{target.id} is a decision of the user, and only they close it"
            )
        if is_decision and closing.result not in ENDS_A_DECISION:
            raise AtelierError(f"a decision is vetoed or dropped, not {closing.result}")
        if closing.result is Result.VETOED and not is_decision:
            raise AtelierError(f"only a decision is vetoed; {target.id} is not one")
        if closing.result is Result.VETOED and by is not Actor.USER:
            raise AtelierError("only the user vetoes: use --by user")
        if closing.result in NEEDS_REFERENCE and not closing.ref:
            raise AtelierError(f"the result {closing.result} needs ref")
        if closing.result is Result.DROPPED and not closing.why:
            raise AtelierError("the result dropped needs why")
        return target
