from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from atelier.domain.checks import Outcome
from atelier.domain.errors import AtelierError, Problems, listed
from atelier.domain.events import (
    Actor,
    AssignmentIssued,
    DecisionMade,
    Draft,
    Event,
    EventData,
    FollowupOpened,
    NoticeRaised,
    ReportRejected,
    ReportSubmitted,
    ReviewFinished,
    SliceStopped,
)
from atelier.domain.loop import Loop
from atelier.domain.plan import Check
from atelier.domain.progress import Progress
from atelier.domain.report import (
    CoderReport,
    Notice,
    Report,
    ReviewerReport,
    Severity,
    Verdict,
    coder_problems,
    reviewer_problems,
    unproven_tests,
)
from atelier.ports import LoopStore, Repository, Shell

LAST_LINES = 15
Clock = Callable[[], datetime]


@dataclass(frozen=True)
class Task:
    """An open assignment of a slice."""

    progress: Progress
    role: Actor
    round: int
    issued: AssignmentIssued
    event_id: str


def open_task(loop: Loop, slice_name: str) -> Task:
    progress = loop.progress(slice_name)
    event = progress.open_assignment
    if not event or not isinstance(event.data, AssignmentIssued) or not event.round:
        raise AtelierError(
            f"{progress.slice.id} is {progress.state} and nobody has an assignment on it;"
            " a report is handed in once"
        )
    return Task(progress, event.by, event.round, event.data, event.id)


def submit_coder(
    task: Task,
    report: CoderReport,
    *,
    loops: LoopStore,
    repository: Repository,
    shell: Shell,
    clock: Clock,
) -> Sequence[Event]:
    """Accept the work of a coder when every check passes on the commit that they name."""
    if report.stop:
        stop = report.stop
        data = SliceStopped(stop.gate, stop.reason, stop_path(task))
        return keep(task, data, report, loops, clock)
    slice = task.progress.slice
    worktree = Path(task.issued.worktree)
    if problems := coder_problems(report, [check.id for check in slice.paid]):
        raise refusal(problems)
    loops.load().check_rehearsed(task.progress)
    head = repository.resolve_commit(worktree, report.head or "")
    check_commit(worktree, head, repository)
    if not repository.contains(worktree, task.issued.base, head):
        raise AtelierError(
            f"{head[:10]} does not come from the base {task.issued.base[:10]}; after a rebase,"
            " ask for the assignment again with --base"
        )
    added = repository.added_files(worktree, task.issued.base, head)
    earlier = [loops.coder_report(path) for path in task.progress.coder_reports]
    if problems := unproven_tests([*earlier, report], added):
        raise refusal(problems)

    known = task.progress.passed_at(head)
    passed, failed = [], []
    for check in slice.checks:
        if not check.runs_alone:
            continue
        if check.id in known:
            passed.append(check.id)
            continue
        outcome = shell.run(check.text, worktree)
        evidence = loops.keep_evidence("checks", slice.id, check, outcome)
        if check.is_met(outcome.exit, outcome.output):
            passed.append(check.id)
        else:
            failed.append((check, failure(check, outcome, evidence)))
    check_commit(worktree, head, repository, after=True)
    if failed:
        ids = tuple(check.id for check, _ in failed)
        data = ReportRejected(head, slice.fingerprint, ids, tuple(passed))
        add(task, [data], loops, clock)
        raise refusal([text for _, text in failed])
    data = ReportSubmitted(
        head, slice.fingerprint, report.summary, report_path(task), tuple(passed)
    )
    return keep(task, data, replace(report, head=head), loops, clock)


def submit_reviewer(
    task: Task,
    report: ReviewerReport,
    *,
    loops: LoopStore,
    repository: Repository,
    clock: Clock,
) -> Sequence[Event]:
    if problems := reviewer_problems(report, task.round):
        raise refusal(problems)
    head = repository.resolve_commit(Path(task.issued.worktree), report.head)
    data = ReviewFinished(
        head,
        report.verdict,
        report.count(Severity.BLOCKS) + report.count(Severity.MUST_FIX),
        report.count(Severity.SHOULD_FIX),
        report_path(task),
    )
    return keep(task, data, replace(report, head=head), loops, clock)


def keep(
    task: Task,
    data: ReportSubmitted | ReviewFinished | SliceStopped,
    report: Report,
    loops: LoopStore,
    clock: Clock,
) -> Sequence[Event]:
    """The report as a file, with its facts and what it leaves for others as events."""
    return add(task, [data, *loose_ends(report)], loops, clock, (data.report, report))


def add(
    task: Task,
    items: Sequence[EventData],
    loops: LoopStore,
    clock: Clock,
    file: tuple[str, Report] | None = None,
) -> Sequence[Event]:
    slice_id = task.progress.slice.id
    drafts = [Draft(data, task.role, slice_id, round=task.round) for data in items]

    def change(loop: Loop) -> list[Event]:
        now = loop.progress(slice_id).open_assignment
        if now and now.id != task.event_id:
            raise AtelierError(
                f"the assignment of {slice_id} changed in the meantime; submit again"
            )
        events = loop.admit(drafts, clock())
        if file:
            loops.keep_report(*file)
        return events

    return loops.extend(change)


def loose_ends(report: Report) -> list[EventData]:
    ends: list[EventData] = [notice(item) for item in report.notices]
    if isinstance(report, CoderReport):
        ends += [
            DecisionMade(item.chosen, item.over, item.why, item.revert)
            for item in report.decisions
        ]
    elif report.verdict is Verdict.SHIP:
        ends += [
            FollowupOpened(f"{finding.title}: {finding.problem}", finding.location)
            for finding in report.findings
        ]
    return ends


def notice(item: Notice) -> NoticeRaised:
    return NoticeRaised(item.text, item.scope, item.fix)


def report_path(task: Task) -> str:
    return f"reports/{task.progress.slice.id}-{task.role}-r{task.round}.json"


def stop_path(task: Task) -> str:
    """A round can stop more than once."""
    earlier = sum(isinstance(e.data, SliceStopped) for e in task.progress.events)
    return report_path(task).replace(".json", f"-stop{earlier + 1}.json")


def check_commit(
    worktree: Path, head: str, repository: Repository, *, after: bool = False
) -> None:
    """The checks run on files, so the files must be the ones of the commit."""
    if (now := repository.resolve_commit(worktree, "HEAD")) != head:
        raise AtelierError(f"{worktree} is at {now[:10]}, not at the head {head[:10]}")
    if changed := repository.changes(worktree):
        why = (
            "the checks changed files that git follows or does not ignore"
            if after
            else "commit these files or remove them"
        )
        raise AtelierError(f"{why}: {listed(changed)}")


def failure(check: Check, outcome: Outcome, evidence: Path) -> str:
    ended = "it did not end in time" if outcome.exit is None else f"exit {outcome.exit}"
    last = "\n".join(outcome.output.rstrip().splitlines()[-LAST_LINES:])
    return f"{check} gave {ended}; the whole output is in {evidence}\n{last}"


def refusal(problems: Sequence[str]) -> AtelierError:
    return Problems("the report is refused", problems)
