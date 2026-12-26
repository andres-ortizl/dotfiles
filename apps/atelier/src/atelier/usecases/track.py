from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from atelier.domain.errors import AtelierError
from atelier.domain.events import (
    Actor,
    Draft,
    Event,
    FollowupOpened,
    NoticeRaised,
    PrMerged,
    ReviewFinished,
)
from atelier.domain.loop import Loop
from atelier.domain.progress import CLOSED, MAX_ROUNDS, WORK_PASSED, Progress, State
from atelier.domain.pull_request import (
    Assessment,
    PullRequestRef,
)
from atelier.domain.pull_request import State as PullRequestState
from atelier.ports import LoopStore, PullRequestHost


@dataclass(frozen=True)
class SliceStatus:
    progress: Progress
    review: ReviewFinished | None
    followups: int
    next: str
    after: tuple[str, ...]
    """The slices that it waits for, empty when the plan names one that is not in it."""
    question: str
    """What only the user can answer now, empty when nothing waits for them."""


@dataclass(frozen=True)
class LoopStatus:
    slices: tuple[SliceStatus, ...]
    blockers: tuple[str, ...]
    followups: int
    notices: int
    started: bool
    finished: bool


def loop_status(loop: Loop) -> LoopStatus:
    """Where each slice is and what it waits for, from the events alone."""
    slices = []
    for progress in map(loop.progress, loop.plan.slices):
        slices.append(
            SliceStatus(
                progress,
                progress.last(ReviewFinished),
                count_open(loop, FollowupOpened, progress.slice.id),
                next_step(loop, progress),
                known_dependencies(loop, progress.slice.id),
                question(progress),
            )
        )
    blockers = [] if loop.started else ["the user has not approved the plan"]
    blockers += [
        f"{event.id} changes a choice of the user, who has not confirmed it"
        for event in loop.unconfirmed_revisions()
    ]
    return LoopStatus(
        tuple(slices),
        tuple(blockers),
        count_open(loop, FollowupOpened),
        count_open(loop, NoticeRaised),
        loop.started,
        loop.finished,
    )


def open_pull_requests(loop: Loop) -> list[PullRequestRef]:
    """Each one once: a PR can have the work of several slices."""
    progresses = map(loop.progress, loop.plan.slices)
    return list(dict.fromkeys(ref for one in progresses for ref in references(one)))


def references(progress: Progress) -> list[PullRequestRef]:
    """Nobody needs the PRs of a slice that is over."""
    if progress.state in CLOSED:
        return []
    return progress.pull_requests


def count_open(loop: Loop, shape: type, slice_id: str | None = None) -> int:
    return sum(
        isinstance(event.data, shape)
        and loop.is_open(event)
        and slice_id in (None, event.slice)
        for event in loop.events
    )


def known_dependencies(loop: Loop, slice_id: str) -> tuple[str, ...]:
    """The state of a loop must show even when its plan says something like `S1-S4`."""
    try:
        return tuple(loop.plan.dependencies(slice_id))
    except AtelierError:
        return ()


def question(progress: Progress) -> str:
    match progress.state:
        case State.PASSED | State.PR:
            return "; ".join(check.text for check in progress.questions)
        case State.STOPPED if progress.stop and not progress.is_answered:
            return progress.stop.gate
        case State.BLOCKED:
            return f"How to go on after {MAX_ROUNDS} rounds without a pass"
    return ""


def next_step(loop: Loop, progress: Progress) -> str:
    if not loop.started:
        return "waits for the approval of the user"
    match progress.state:
        case State.MERGED | State.DONE:
            return ""
        case State.CODING:
            return "the coder works on it"
        case State.REVIEWING:
            return "the reviewer works on it"
        case State.TO_REVIEW:
            return "give it to a reviewer"
        case State.PASSED | State.PR if questions := progress.questions:
            ids = ", ".join(check.id for check in questions)
            return f"the user judges {ids}; record the answer as a decision.made"
        case State.PASSED if progress.slice.ends_in_pr:
            return before_the_pr(loop)
        case State.PASSED:
            return "record slice.finished"
        case State.PR:
            return "its PR is open: `atelier pr` says what blocks it"
    try:
        loop.coding_round(progress)
    except AtelierError as error:
        return str(error)
    return "give it to a coder"


def before_the_pr(loop: Loop) -> str:
    """The slices with a PR stay local until all of them passed."""
    others = (loop.progress(name) for name in loop.plan.slices)
    waiting = [
        other.slice.id
        for other in others
        if other.slice.ends_in_pr
        and other.state not in WORK_PASSED
        and not other.pull_requests
    ]
    if waiting:
        return f"its PR waits for {', '.join(waiting)}"
    return "open its PR and record pr.opened: `atelier pr` says how"


def is_merged(found: Sequence[Assessment]) -> bool:
    """A closed PR that another one replaced does not count."""
    states = {item.pull_request.state for item in found}
    return PullRequestState.MERGED in states and PullRequestState.OPEN not in states


def land(
    names: Sequence[str],
    loops: LoopStore,
    host: PullRequestHost,
    clock: Callable[[], datetime],
) -> tuple[list[Event], list[str]]:
    """Close the slices whose PRs merged, and give the ones that still wait."""
    loop = loops.load()
    chosen = [loop.progress(name) for name in names] or [
        progress
        for progress in map(loop.progress, loop.plan.slices)
        if progress.state is State.PR
    ]
    events: list[Event] = []
    waiting = []
    for progress in chosen:
        slice_id = progress.slice.id
        if progress.state is not State.PR:
            waiting.append(f"{slice_id} is {progress.state}, so it has no PR to land")
            continue
        found = [Assessment(host.fetch(ref)) for ref in references(progress)]
        if not is_merged(found):
            states = ", ".join(
                f"#{item.pull_request.ref.number} is {item.pull_request.state}"
                for item in found
            )
            waiting.append(f"{slice_id}: {states}")
            continue
        drafts = [
            Draft(PrMerged(str(item.pull_request.ref), commit), Actor.MAIN, slice_id)
            for item in found
            if (commit := item.pull_request.merge_commit)
        ]
        events += loops.extend(lambda loop, drafts=drafts: loop.admit(drafts, clock()))
        loops.clean(slice_id)
    return events, waiting
