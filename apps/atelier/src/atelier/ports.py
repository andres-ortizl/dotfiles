"""What the use cases need from the outside; `infrastructure` has the implementations."""

from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any, Protocol

from atelier.domain.agents import AgentChoice
from atelier.domain.assignment import Assignment
from atelier.domain.checks import Outcome
from atelier.domain.command import CommandRun
from atelier.domain.errors import AtelierError
from atelier.domain.events import Actor, Event
from atelier.domain.loop import Loop
from atelier.domain.plan import Check
from atelier.domain.pull_request import (
    ParentPullRequest,
    PullRequest,
    PullRequestRef,
)
from atelier.domain.report import CoderReport, Report, ReviewerReport
from atelier.domain.role import Role


class HostError(AtelierError):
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

    def top(self, folder: Path) -> Path:
        """The first folder of the checkout that `folder` is in."""
        ...

    def is_linked(self, worktree: Path) -> bool:
        """True for a second worktree, false for the main checkout."""
        ...

    def branch(self, worktree: Path) -> str | None: ...

    def start_branch(self, worktree: Path, branch: str, base: str) -> None:
        """Make the branch at `base`, or take one that is there and has no work, and switch the worktree to it."""
        ...

    def add_worktree(self, repository: Path, branch: str, base: str) -> Path:
        """A new worktree on a new branch, ready to work in."""
        ...

    def is_on(self, worktree: Path, branch: str | None) -> bool:
        """True when the worktree is there and has this branch; None is no branch at all."""
        ...

    def open_worktree(self, repository: Path, branch: str) -> Path:
        """The worktree of a branch that exists, a new one when it has none."""
        ...

    def changes(self, worktree: Path) -> list[str]:
        """The files that are not as they are in the last commit, also the new ones."""
        ...

    def contains(self, worktree: Path, ancestor: str, commit: str) -> bool:
        """True when `ancestor` is `commit` or comes before it."""
        ...

    def added_files(self, worktree: Path, base: str, head: str) -> list[str]: ...


class Shell(Protocol):
    def run(self, command: str, folder: Path) -> Outcome: ...


class AgentRunner(Protocol):
    def check(self, role: Actor, choice: AgentChoice) -> None:
        """Raise when such an agent cannot start."""
        ...

    def run(self, choice: AgentChoice, assignment: Assignment, folder: Path) -> Outcome:
        """Start an agent on an assignment and wait for its end."""
        ...

    def stop(self) -> None:
        """End every agent that runs now, and start no other."""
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

    def one_assignment(self) -> AbstractContextManager[None]:
        """Nobody else prepares an assignment of this loop meanwhile; `extend` still works."""
        ...

    def one_run(self, slice_id: str) -> AbstractContextManager[None]:
        """Refuses when another process runs the agents of this slice."""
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

    @property
    def name(self) -> str: ...

    @property
    def path(self) -> Path: ...

    def keep_evidence(
        self, kind: str, slice_id: str, check: Check, outcome: Outcome
    ) -> Path:
        """Write how a check ended, over the last time that it ran; `kind` is `checks` or `rehearsal`."""
        ...

    def keep_report(self, path: str, report: Report) -> None:
        """Store a report at a path in the loop's folder; only `change` may call it."""
        ...

    def coder_report(self, path: str) -> CoderReport: ...

    def reviewer_report(self, path: str) -> ReviewerReport: ...

    def scratch(self, slice_id: str) -> Path:
        """A folder for the files of an agent that nobody keeps."""
        ...

    def keep_log(self, slice_id: str, name: str, text: str) -> Path:
        """Write what an agent printed, in the scratch folder of the slice."""
        ...

    def clean(self, slice_id: str) -> None:
        """Remove the scratch folder of a slice, and the outputs that a dead process left."""
        ...


class AgentStore(Protocol):
    """What we know of the agents that run now."""

    def assign(self, agent: str, assignment: Assignment) -> None: ...

    def assignment_of(self, agent: str) -> Assignment | None: ...

    def release(self, agent: str) -> None:
        """Its next commands are not about the assignment."""
        ...

    def keep_running(self, run: CommandRun, assignment: Assignment) -> None: ...

    def running(self, agent: str) -> Sequence[tuple[CommandRun, Assignment]]: ...

    def forget_running(self, runs: Sequence[CommandRun]) -> None: ...


class Harness(Protocol):
    """Knows how the harness wants its roles, and how to start an agent in it."""

    home: Path
    """Its folder, from the home of the user. Without it the harness is not installed."""
    roles: Path

    def role_file(self, role: Role, model: str | None) -> str: ...

    def command(self, role: str, model: str | None, prompt: str) -> list[str]:
        """Starts an agent of that role that works alone until it ends."""
        ...


class HookReader(Protocol):
    """Reads what a harness tells its hooks. Each reader declares the shape of its own payload."""

    def read_command(self, payload: Any) -> CommandRun | None:
        """The command of an agent that this payload reports, if it reports one."""
        ...

    def stopped_agent(self, payload: Any) -> str | None:
        """The agent whose end this payload reports, if it reports one."""
        ...

    def finish(self, payload: Any, running: Sequence[CommandRun]) -> list[CommandRun]:
        """How the background commands of a stopped agent ended, and what they printed."""
        ...
