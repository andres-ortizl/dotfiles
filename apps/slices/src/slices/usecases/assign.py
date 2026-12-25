from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from slices.domain.assignment import Assignment
from slices.domain.errors import SlicesError, listed
from slices.domain.events import (
    Actor,
    AssignmentIssued,
    DecisionMade,
    Draft,
    ReportSubmitted,
    ReviewFinished,
)
from slices.domain.loop import Loop
from slices.domain.plan import Slice
from slices.domain.progress import State
from slices.domain.report import CoderReport, ReviewerReport
from slices.ports import LoopStore, Repository


@dataclass(frozen=True)
class Work:
    """All that the text of an assignment says."""

    assignment: Assignment
    slice: Slice
    issued: AssignmentIssued
    scratch: Path
    locked: str
    decisions: tuple[DecisionMade, ...]
    is_here: bool
    coder: CoderReport | None = None
    review: ReviewerReport | None = None


def assign(
    slice_name: str,
    role: Actor,
    folder: Path,
    *,
    loops: LoopStore,
    repository: Repository,
    clock: Callable[[], datetime],
    base: str | None = None,
    here: bool = False,
) -> Work:
    """Give an agent the next round of a slice, in a worktree that is ready."""
    loop = loops.load()
    progress = loop.progress(slice_name)
    slice = progress.slice
    earlier = progress.last(AssignmentIssued)
    if role is Actor.REVIEWER:
        round = loop.review_round(progress)
        report = progress.last(ReportSubmitted)
        if not earlier or not report:
            raise SlicesError(f"{slice.id} has no work to review")
        issued = replace(earlier, head=report.head)
    else:
        round = loop.coding_round(progress)
        if earlier:
            issued = again(earlier, base, repository)
        else:
            branch = f"slices/{loops.name}-{slice.id}"
            issued = prepare(loop, slice.id, folder, branch, base, here, repository)
        check_dependencies(loop, slice.id, issued, repository)
    draft = Draft(issued, role, slice.id, round=round)
    loops.extend(lambda loop: loop.admit([draft], clock()))
    submitted = progress.last(ReportSubmitted) if role is Actor.REVIEWER else None
    reviewed = progress.last(ReviewFinished)
    return Work(
        Assignment(str(loops.path), slice.id, role, round),
        slice,
        issued,
        loops.scratch(slice.id),
        loop.plan.locked,
        user_decisions(loop, slice.id),
        repository.top(folder) == Path(issued.worktree),
        loops.coder_report(submitted.report) if submitted else None,
        loops.reviewer_report(reviewed.report) if reviewed else None,
    )


def again(
    earlier: AssignmentIssued, base: str | None, repository: Repository
) -> AssignmentIssued:
    """The same place as the last round; a new base is for a branch that somebody rebased."""
    worktree = Path(earlier.worktree)
    if not base:
        return replace(earlier, head=None)
    return replace(earlier, base=repository.resolve_commit(worktree, base), head=None)


def prepare(
    loop: Loop,
    slice_id: str,
    folder: Path,
    branch: str,
    base: str | None,
    here: bool,
    repository: Repository,
) -> AssignmentIssued:
    """The worktree that the agent is in; from the main checkout, a new one."""
    top = repository.top(folder)
    start = repository.resolve_commit(top, base or "HEAD")
    if here or repository.is_linked(top):
        # Before git changes anything: another slice can be at work there.
        loop.check_worktree(slice_id, str(top))
        if changed := repository.changes(top):
            raise SlicesError(f"{top} has changes without a commit: {listed(changed)}")
        if start != repository.resolve_commit(top, "HEAD"):
            repository.start_branch(top, branch, start)
        return AssignmentIssued(str(top), start, repository.branch(top))
    made = repository.add_worktree(top, branch, start)
    # A hook of the repository can move a new branch forward.
    return AssignmentIssued(str(made), repository.resolve_commit(made, "HEAD"), branch)


def check_dependencies(
    loop: Loop, slice_id: str, issued: AssignmentIssued, repository: Repository
) -> None:
    """Once a PR is merged its commits can be others, so only the earlier states are sure."""
    for name in loop.plan.dependencies(slice_id):
        other = loop.progress(name)
        report = other.last(ReportSubmitted)
        if not report or other.state not in (State.PASSED, State.PR):
            continue
        if not repository.contains(Path(issued.worktree), report.head, issued.base):
            raise SlicesError(
                f"{issued.base[:10]} does not have the work of {name}; pass --base {report.head}"
            )


def user_decisions(loop: Loop, slice_id: str) -> tuple[DecisionMade, ...]:
    """What the user decided for the slice or for the whole loop, and did not change later."""
    revised = {e.data.revises for e in loop.events if isinstance(e.data, DecisionMade)}
    return tuple(
        event.data
        for event in loop.events
        if isinstance(event.data, DecisionMade)
        and event.by is Actor.USER
        and event.slice in (None, slice_id)
        and event.id not in revised
        and loop.closing_of(event) is None
    )
