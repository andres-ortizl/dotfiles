"""What the use cases need from the outside; `infrastructure` has the implementations."""

from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Protocol

from atelier.harness import CommandRun

from slices.domain.assignment import Assignment
from slices.domain.errors import SlicesError
from slices.domain.events import Event
from slices.domain.loop import Loop
from slices.domain.pull_request import (
    ParentPullRequest,
    PullRequest,
    PullRequestRef,
)


class HostError(SlicesError):
    """The PR host did not answer; `reason` is its own explanation."""

    def __init__(self, message: str, reason: str) -> None:
        super().__init__(message)
        self.reason = reason


class PullRequestHost(Protocol):
    def fetch(self, ref: PullRequestRef) -> PullRequest: ...

    def is_long_lived(self, repo: str, branch: str) -> bool:
        """True for a branch such as `main` or `release/*`: its old PRs are not a stack parent."""
        ...

    def parent_from(self, repo: str, branch: str) -> ParentPullRequest | None:
        """The PR whose head is this branch, an open one first."""
        ...


class Repository(Protocol):
    def resolve_commit(self, worktree: Path, revision: str) -> str: ...

    def detached_worktree(
        self, worktree: Path, sha: str
    ) -> AbstractContextManager[Path]:
        """The same folder as `worktree`, in a second checkout at `sha` that is removed on exit."""
        ...


class PythonEnvironment(Protocol):
    def run_pytest(
        self,
        worktree: Path,
        source: Path,
        arguments: Sequence[str],
        report: Callable[[str], None],
    ) -> int:
        """Run the worktree's own tests against the code in `source`, another checkout of it.

        Reports where each package comes from and returns pytest's exit code.
        """
        ...


class LoopStore(Protocol):
    def load(self) -> Loop: ...

    def extend(self, change: Callable[[Loop], Sequence[Event]]) -> Sequence[Event]:
        """Add the events that `change` makes from the loop as it is now.

        No other writer gets in between, and when `change` raises nothing is written.
        Returns them as they were stored, without the secrets.
        """
        ...

    def stage_output(self, output: str) -> Path:
        """Write what a command printed, without the secrets, before its event has an id."""
        ...

    def keep_output(self, event_id: str, staged: Path | None) -> None:
        """Give an output to its event; only `change` may call it. None: it printed nothing."""
        ...

    def drop_output(self, staged: Path) -> None:
        """Forget an output that no event took."""
        ...


class AgentStore(Protocol):
    """What we know of the agents that run now."""

    def assign(self, agent: str, assignment: Assignment) -> None: ...

    def assignment_of(self, agent: str) -> Assignment | None: ...

    def keep_running(self, run: CommandRun, assignment: Assignment) -> None: ...

    def running(self, agent: str) -> Sequence[tuple[CommandRun, Assignment]]: ...

    def forget_running(self, runs: Sequence[CommandRun]) -> None: ...
