"""What the use cases need from the outside; `infrastructure` has the implementations."""

from collections.abc import Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from slices.domain.errors import SlicesError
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
        """A second worktree at `sha` that is removed on exit."""
        ...


@dataclass(frozen=True)
class EditableInstall:
    """A worktree's site-packages and the source folders its editable installs point to."""

    site_packages: Path
    sources: tuple[Path, ...]


class PythonEnvironment(Protocol):
    def editable_install(self, worktree: Path) -> EditableInstall: ...

    def run_pytest(
        self, worktree: Path, import_from: Sequence[Path], arguments: Sequence[str]
    ) -> int:
        """Run the worktree's pytest with only `import_from` as import paths; return its exit code."""
        ...
