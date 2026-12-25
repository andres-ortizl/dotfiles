from collections.abc import Callable, Sequence
from pathlib import Path

from slices.ports import PythonEnvironment, Repository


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
    install = python.editable_install(worktree)
    sha = repository.resolve_commit(worktree, revision)
    with repository.detached_worktree(worktree, sha) as other:
        sources = []
        for source in install.sources:
            old = other / source.relative_to(worktree)
            if old.is_dir():
                sources.append(old)
                report(f"{source} -> {old}")
            else:
                report(f"{source} -> (missing at {sha[:10]}, left out)")
        return python.run_pytest(
            worktree, [*sources, install.site_packages], pytest_arguments
        )
