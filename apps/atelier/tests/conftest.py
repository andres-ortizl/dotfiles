"""Builders for tests: a PR that is ready unless a test says otherwise, and a host in memory."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from project import Project

from atelier.cli import main
from atelier.domain.events import Actor, Draft, NoteAdded
from atelier.domain.pull_request import (
    BotReview,
    Check,
    CheckOutcome,
    Mergeable,
    ParentPullRequest,
    PullRequest,
    PullRequestRef,
    State,
)
from atelier.domain.redaction import Redactor
from atelier.infrastructure.loop_folder import LoopFolder
from atelier.ports import HostError
from atelier.usecases.record_events import record_events

HEAD = "a" * 40
GREEN = Check("test", CheckOutcome.GREEN)
RUNNING = Check("test", CheckOutcome.PENDING)
FAILED = Check("lint", CheckOutcome.FAILED)

READY = PullRequest(
    ref=PullRequestRef("o/r", 1),
    state=State.OPEN,
    base="main",
    head=HEAD,
    head_branch="branch-1",
    checks=(GREEN,),
    review=BotReview(5, HEAD),
    mergeable=Mergeable.YES,
    behind=0,
)


def ref(number: int, repo: str = "o/r") -> PullRequestRef:
    return PullRequestRef(repo, number)


def pull_request(number: int = 1, *, repo: str = "o/r", **facts) -> PullRequest:
    named = {"ref": ref(number, repo), "head_branch": f"branch-{number}"}
    return replace(READY, **{**named, **facts})


@dataclass
class MemoryHost:
    """Answers from a list of PRs; `then` is what it holds after each wait."""

    pull_requests: Sequence[PullRequest]
    then: list[list[PullRequest]] = field(default_factory=list)
    protected: frozenset[str] = frozenset()
    parent_error: str | None = None
    fetched: list[int] = field(default_factory=list)

    def fetch(self, ref: PullRequestRef) -> PullRequest:
        self.fetched.append(ref.number)
        if not self.pull_requests:
            raise HostError("the host does not answer", "timeout")
        return next(pr for pr in self.pull_requests if pr.ref == ref)

    def is_long_lived(self, repo: str, branch: str) -> bool:
        return branch == "main" or branch in self.protected

    def parent_from(self, repo: str, branch: str) -> ParentPullRequest | None:
        if self.parent_error:
            raise HostError("the host failed", self.parent_error)
        for pr in self.pull_requests:
            if (pr.ref.repo, pr.head_branch) == (repo, branch):
                return ParentPullRequest(pr.ref, pr.state)
        return None


@pytest.fixture(autouse=True)
def own_environment(tmp_path, monkeypatch):
    """Nothing of the person who runs the tests: colours, rules of their repositories, state."""
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


@pytest.fixture(scope="session")
def project(tmp_path_factory) -> Project:
    return Project(tmp_path_factory.mktemp("project").resolve() / "repo")


@pytest.fixture
def loop_path(tmp_path: Path) -> Path:
    """A loop with two slices and no events."""
    path = tmp_path / "repo/loops/epic"
    path.mkdir(parents=True)
    (path / "plan.md").write_text("# Epic\n### S1-first: One\n### S2-second: Two\n")
    return path


@pytest.fixture
def folder(loop_path: Path) -> LoopFolder:
    return LoopFolder(loop_path, Redactor())


@pytest.fixture
def now() -> datetime:
    return datetime(2026, 12, 25, 10, 30, tzinfo=UTC)


@pytest.fixture
def note(folder, now):
    def add(text: str) -> None:
        record_events([Draft(NoteAdded(text), Actor.MAIN)], folder, lambda: now)

    return add


@pytest.fixture
def atelier(monkeypatch, capfd):
    def run(*arguments: str) -> tuple[int, str, str]:
        monkeypatch.setattr("sys.argv", ["atelier", *arguments])
        with pytest.raises(SystemExit) as stop:
            main()
        out, err = capfd.readouterr()
        # Python prints a text code on stderr and exits 1; pytest catches it before that.
        code = stop.value.code
        return (1, out, err + code) if isinstance(code, str) else (code or 0, out, err)

    return run
