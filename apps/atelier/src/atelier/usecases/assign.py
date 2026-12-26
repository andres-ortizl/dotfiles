from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from atelier.domain.assignment import Assignment
from atelier.domain.errors import AtelierError, listed
from atelier.domain.events import (
    Actor,
    AssignmentIssued,
    DecisionMade,
    Draft,
    ReportSubmitted,
    ReviewFinished,
)
from atelier.domain.loop import Loop
from atelier.domain.plan import Slice
from atelier.domain.progress import Progress, State
from atelier.domain.report import CoderReport, ReviewerReport
from atelier.ports import LoopStore, Repository


@dataclass(frozen=True)
class Work:
    """All that the text of an assignment says."""

    assignment: Assignment
    slice: Slice
    issued: AssignmentIssued
    scratch: Path
    locked: str
    choices: tuple[tuple[DecisionMade, DecisionMade | None], ...]
    is_here: bool
    coder: CoderReport | None = None
    review: ReviewerReport | None = None
    stopped: CoderReport | None = None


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
    apart: bool = False,
) -> Work:
    """Give an agent the next round of a slice, in a worktree that is ready.

    A linked worktree is the place of the slice, unless it must be `apart` from the others.
    The event comes last, so nobody has an assignment without its text.
    """
    with loops.one_assignment():
        loop = loops.load()
        progress = loop.progress(slice_name)
        slice_id = progress.slice.id
        top = repository.top(folder)
        if role is Actor.REVIEWER:
            round = loop.review_round(progress)
            issued = to_review(progress, top, repository)
        else:
            round = loop.coding_round(progress)
            if earlier := progress.last(AssignmentIssued):
                issued = again(loop, slice_id, earlier, top, base, repository)
            else:
                branch = f"atelier/{loops.name}-{slice_id}"
                stay = here or (repository.is_linked(top) and not apart)
                issued = prepare(loop, slice_id, top, branch, base, stay, repository)
        submitted = progress.last(ReportSubmitted) if role is Actor.REVIEWER else None
        reviewed = progress.last(ReviewFinished)
        stop = progress.stop if role is Actor.CODER else None
        work = Work(
            Assignment(str(loops.path), slice_id, role, round),
            progress.slice,
            issued,
            loops.scratch(slice_id),
            loop.plan.locked,
            tuple(loop.user_choices(slice_id)),
            top == Path(issued.worktree),
            loops.coder_report(submitted.report) if submitted else None,
            loops.reviewer_report(reviewed.report) if reviewed else None,
            loops.coder_report(stop.report) if stop else None,
        )
        given = progress.open_assignment
        if not given or (given.by, given.round, given.data) != (role, round, issued):
            draft = Draft(issued, role, slice_id, round=round)
            loops.extend(lambda loop: loop.admit([draft], clock()))
        return work


def to_review(
    progress: Progress, top: Path, repository: Repository
) -> AssignmentIssued:
    earlier = progress.last(AssignmentIssued)
    report = progress.last(ReportSubmitted)
    if not earlier or not report:
        raise AtelierError(f"{progress.slice.id} has no work to review")
    return replace(in_its_worktree(earlier, top, repository), head=report.head)


def again(
    loop: Loop,
    slice_id: str,
    earlier: AssignmentIssued,
    top: Path,
    base: str | None,
    repository: Repository,
) -> AssignmentIssued:
    """The same branch as the last round; a new base is for a branch that somebody rebased."""
    issued = replace(in_its_worktree(earlier, top, repository), head=None)
    worktree = Path(issued.worktree)
    if base:
        issued = replace(issued, base=repository.resolve_commit(worktree, base))
    check_dependencies(loop, slice_id, worktree, issued.base, repository)
    return issued


def in_its_worktree(
    earlier: AssignmentIssued, top: Path, repository: Repository
) -> AssignmentIssued:
    """Somebody can have removed the worktree since, or used it for another branch."""
    if repository.is_on(Path(earlier.worktree), earlier.branch):
        return earlier
    if not earlier.branch:
        raise AtelierError(
            f"{earlier.worktree} is gone or has a branch now, and the work there had none"
        )
    return replace(earlier, worktree=str(repository.open_worktree(top, earlier.branch)))


def prepare(
    loop: Loop,
    slice_id: str,
    top: Path,
    branch: str,
    base: str | None,
    stay: bool,
    repository: Repository,
) -> AssignmentIssued:
    """The worktree that the agent is in, or a new one.

    Git changes nothing until every reason to refuse is out of the way.
    """
    start = repository.resolve_commit(top, base or "HEAD")
    check_dependencies(loop, slice_id, top, start, repository)
    if stay:
        loop.check_worktree(slice_id, str(top))
        if changed := repository.changes(top):
            raise AtelierError(f"{top} has changes without a commit: {listed(changed)}")
        if start != repository.resolve_commit(top, "HEAD"):
            repository.start_branch(top, branch, start)
        return AssignmentIssued(str(top), start, repository.branch(top))
    made = repository.add_worktree(top, branch, start)
    # A hook of the repository can move a new branch forward.
    return AssignmentIssued(str(made), repository.resolve_commit(made, "HEAD"), branch)


def check_dependencies(
    loop: Loop, slice_id: str, worktree: Path, base: str, repository: Repository
) -> None:
    """Once a PR is merged its commits can be others, so only the earlier states are sure."""
    for name in loop.plan.dependencies(slice_id):
        other = loop.progress(name)
        report = other.last(ReportSubmitted)
        if not report or other.state not in (State.PASSED, State.PR):
            continue
        if not repository.contains(worktree, report.head, base):
            raise AtelierError(
                f"{base[:10]} does not have the work of {name}; pass --base {report.head}"
            )
