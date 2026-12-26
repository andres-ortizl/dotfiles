"""When a pull request is ready to merge, whatever host it lives on."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Self

from atelier.domain.errors import AtelierError

REVIEW_THRESHOLD = 4
PR_URL = re.compile(r"github\.com/([^/\s]+)/([^/\s]+)/pull/(\d+)")
PR_SHORT = re.compile(r"^([^/#\s]+/[^/#\s]+)#(\d+)$")


@dataclass(frozen=True)
class PullRequestRef:
    repo: str
    number: int

    @property
    def url(self) -> str:
        return f"https://github.com/{self.repo}/pull/{self.number}"

    def __str__(self) -> str:
        return f"{self.repo}#{self.number}"


def parse_reference(text: str) -> PullRequestRef:
    if short := PR_SHORT.match(text):
        return PullRequestRef(short[1], int(short[2]))
    if url := PR_URL.search(text):
        return PullRequestRef(f"{url[1]}/{url[2]}", int(url[3]))
    raise AtelierError(f"not a PR reference: {text}; use a PR URL or owner/repo#N")


class State(StrEnum):
    OPEN = "open"
    MERGED = "merged"
    CLOSED = "closed"


class Mergeable(StrEnum):
    YES = "MERGEABLE"
    CONFLICTING = "CONFLICTING"
    UNKNOWN = "UNKNOWN"


class CheckOutcome(StrEnum):
    GREEN = "green"
    FAILED = "failed"
    PENDING = "pending"


class CiState(StrEnum):
    NONE = "none"
    FAILED = "failed"
    PENDING = "pending"
    OK = "ok"


@dataclass(frozen=True)
class Check:
    name: str
    outcome: CheckOutcome


@dataclass(frozen=True)
class BotReview:
    """The score of the review bot, which belongs to the commit it reviewed."""

    score: int
    reviewed_sha: str | None

    def is_stale(self, head: str) -> bool:
        return not (self.reviewed_sha and head.startswith(self.reviewed_sha))


@dataclass(frozen=True)
class BaseMovement:
    """What landed on the base branch since the PR left it."""

    commits: int
    files: frozenset[str]


@dataclass(frozen=True)
class UnknownMovement:
    reason: str
    commits: int | None = None


@dataclass(frozen=True)
class PullRequest:
    """The facts of a PR as its host tells them; only an open PR has the ones with a default."""

    ref: PullRequestRef
    state: State
    base: str
    head: str
    head_branch: str
    merge_commit: str | None = None
    draft: bool = False
    checks: tuple[Check, ...] = ()
    review: BotReview | None = None
    open_threads: int = 0
    mergeable: Mergeable | None = None
    behind: int | None = None
    files: frozenset[str] = frozenset()
    base_movement: BaseMovement | UnknownMovement | None = None

    @property
    def is_open(self) -> bool:
        return self.state is State.OPEN

    @property
    def ci(self) -> CiState | None:
        if not self.is_open:
            return None
        outcomes = {check.outcome for check in self.checks}
        if not outcomes:
            return CiState.NONE
        if CheckOutcome.FAILED in outcomes:
            return CiState.FAILED
        return CiState.PENDING if CheckOutcome.PENDING in outcomes else CiState.OK

    @property
    def review_is_stale(self) -> bool:
        return self.review is not None and self.review.is_stale(self.head)

    def check_names(self, outcome: CheckOutcome) -> list[str]:
        """Each name once: a check that ran twice is still one check to fix."""
        names = (check.name for check in self.checks if check.outcome is outcome)
        return list(dict.fromkeys(names))


@dataclass(frozen=True)
class ParentPullRequest:
    """The PR whose head is another PR's base branch."""

    ref: PullRequestRef
    state: State


class FindingKind(StrEnum):
    CI_PENDING = "ci_pending"
    CI_FAILED = "ci_failed"
    BOT_MISSING = "bot_missing"
    BOT_BELOW_THRESHOLD = "bot_below_threshold"
    BOT_STALE = "bot_stale"
    OPEN_THREADS = "open_threads"
    CONFLICT = "conflict"
    MERGEABLE_UNKNOWN = "mergeable_unknown"
    BASE_MOVED = "base_moved"
    STACK_PARENT_NOT_READY = "stack_parent_not_ready"
    DRAFT = "draft"


SETTLES_BY_ITSELF = {
    FindingKind.CI_PENDING,
    FindingKind.BOT_MISSING,
    FindingKind.MERGEABLE_UNKNOWN,
}


@dataclass(frozen=True)
class Finding:
    kind: FindingKind
    detail: str
    data: Mapping[str, object] = field(default_factory=dict)


class Standing(StrEnum):
    """In the order in which they need a person."""

    READY = "ready"
    BLOCKED = "blocked"
    WAITING = "waiting"
    MERGED = "merged"
    CLOSED = "closed"


@dataclass(frozen=True)
class Assessment:
    """A PR with what stops its merge and what is only worth knowing."""

    pull_request: PullRequest
    blockers: tuple[Finding, ...] = ()
    notes: tuple[Finding, ...] = ()

    @property
    def ready(self) -> bool:
        return self.pull_request.is_open and not self.blockers

    @property
    def is_waiting(self) -> bool:
        """True while CI, the bot or the host still has an answer to give."""
        return any(blocker.kind in SETTLES_BY_ITSELF for blocker in self.blockers)

    @property
    def standing(self) -> Standing:
        if not self.pull_request.is_open:
            return Standing(self.pull_request.state)
        if self.ready:
            return Standing.READY
        only_time = all(b.kind in SETTLES_BY_ITSELF for b in self.blockers)
        return Standing.WAITING if only_time else Standing.BLOCKED

    def blocked_by(self, finding: Finding) -> Self:
        return replace(self, blockers=(*self.blockers, finding))


def counted(count: int, name: str) -> str:
    return f"{count} {name}" if count == 1 else f"{count} {name}s"


def assess(pr: PullRequest) -> Assessment:
    if not pr.is_open:
        return Assessment(pr)
    found = (
        draft_blocker(pr),
        ci_blocker(pr),
        review_blocker(pr),
        threads_blocker(pr),
        merge_blocker(pr),
        base_blocker(pr),
    )
    return Assessment(
        pr,
        blockers=tuple(finding for finding in found if finding),
        notes=stale_review_notes(pr),
    )


def draft_blocker(pr: PullRequest) -> Finding | None:
    return Finding(FindingKind.DRAFT, "the PR is a draft") if pr.draft else None


def ci_blocker(pr: PullRequest) -> Finding | None:
    match pr.ci:
        case CiState.FAILED:
            failed = ",".join(pr.check_names(CheckOutcome.FAILED))
            return Finding(FindingKind.CI_FAILED, f"CI failed: {failed}")
        case CiState.NONE:
            return Finding(FindingKind.CI_PENDING, "no CI checks yet")
        case CiState.PENDING:
            pending = len(pr.check_names(CheckOutcome.PENDING))
            return Finding(
                FindingKind.CI_PENDING, f"{counted(pending, 'CI check')} pending"
            )
    return None


def review_blocker(pr: PullRequest) -> Finding | None:
    if pr.review is None:
        return Finding(FindingKind.BOT_MISSING, "no Greptile score")
    if pr.review.score < REVIEW_THRESHOLD:
        return Finding(
            FindingKind.BOT_BELOW_THRESHOLD, f"Greptile score {pr.review.score}/5"
        )
    return None


def stale_review_notes(pr: PullRequest) -> tuple[Finding, ...]:
    """A good score with every thread closed still counts on a newer head, so staleness is a note."""
    if pr.review is None or not pr.review_is_stale:
        return ()
    reviewed = (pr.review.reviewed_sha or "")[:8] or "unknown commit"
    detail = f"score reviewed {reviewed}, not the head"
    return (Finding(FindingKind.BOT_STALE, detail),)


def threads_blocker(pr: PullRequest) -> Finding | None:
    if not pr.open_threads:
        return None
    detail = f"{counted(pr.open_threads, 'Greptile thread')} open"
    return Finding(FindingKind.OPEN_THREADS, detail, {"count": pr.open_threads})


def merge_blocker(pr: PullRequest) -> Finding | None:
    match pr.mergeable:
        case Mergeable.YES:
            return None
        case Mergeable.CONFLICTING:
            return Finding(FindingKind.CONFLICT, "mergeable CONFLICTING")
    return Finding(FindingKind.MERGEABLE_UNKNOWN, f"mergeable {pr.mergeable}")


def base_blocker(pr: PullRequest) -> Finding | None:
    """Commits on the base matter when they touch a file the PR changes, or when nobody can tell."""
    moved = pr.base_movement
    if moved is None:
        return None
    if isinstance(moved, UnknownMovement):
        data = {"commits": moved.commits, "files": None}
        return Finding(FindingKind.BASE_MOVED, f"unknown: {moved.reason}", data)
    overlap = sorted(moved.files & pr.files)
    if not overlap:
        return None
    return Finding(
        FindingKind.BASE_MOVED,
        f"{counted(moved.commits, 'commit')} on {pr.base} since the merge base touched {counted(len(overlap), 'file')} of this PR",
        {"commits": moved.commits, "files": overlap},
    )


def unknown_parent(reason: str) -> Finding:
    return Finding(FindingKind.STACK_PARENT_NOT_READY, f"unknown: {reason}")


def parent_is_gone(parent: ParentPullRequest) -> Finding:
    return Finding(
        FindingKind.STACK_PARENT_NOT_READY,
        f"base branch belongs to {parent.state} #{parent.ref.number}; retarget",
        {"parent": parent.ref.number},
    )


def block_on_parents(assessments: Sequence[Assessment]) -> list[Assessment]:
    """A PR waits for the nearest PR below it in its stack that has a blocker of its own."""
    by_branch = {
        (a.pull_request.ref.repo, a.pull_request.head_branch): a
        for a in assessments
        if a.pull_request.is_open
    }

    def blocked_parent(child: PullRequest) -> PullRequest | None:
        seen = {child.head_branch}
        base = child.base
        while (parent := by_branch.get((child.ref.repo, base))) and base not in seen:
            if parent.blockers:
                return parent.pull_request
            seen.add(base)
            base = parent.pull_request.base
        return None

    result = []
    for assessment in assessments:
        pr = assessment.pull_request
        if pr.is_open and (parent := blocked_parent(pr)):
            number = parent.ref.number
            assessment = assessment.blocked_by(
                Finding(
                    FindingKind.STACK_PARENT_NOT_READY,
                    f"base #{number} not ready",
                    {"parent": number},
                )
            )
        result.append(assessment)
    return result
