from collections.abc import Callable, Sequence
from pathlib import Path

from atelier.ports import PythonEnvironment, Repository


def run_tests_at_commit(
    worktree: Path,
    revision: str,
    pytest_arguments: Sequence[str],
    *,
    repository: Repository,
    python: PythonEnvironment,
    report: Callable[[str], None],
) -> int:
    """Run a worktree's tests against another commit's source, so a new test can fail at the parent commit."""
    sha = repository.resolve_commit(worktree, revision)
    with repository.detached_worktree(worktree, sha) as source:
        return python.run_pytest(worktree, source, pytest_arguments, report)
