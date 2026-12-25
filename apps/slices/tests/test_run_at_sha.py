"""Real git, a real virtual environment and a real pytest: the command is only about them."""

import subprocess
import sys
from pathlib import Path

import pytest

from slices.domain.errors import SlicesError
from slices.infrastructure.git import GitRepository
from slices.infrastructure.python_environment import UvEnvironment
from slices.usecases.run_tests_at_commit import run_tests_at_commit


def git(cwd: Path, *arguments: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(cwd), *arguments], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def commit(root: Path, message: str) -> str:
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD")


class Project:
    """Three layouts that change between two commits, each with a test for the new behaviour."""

    def __init__(self, root: Path) -> None:
        self.root = root
        subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
        git(root, "config", "user.email", "t@example.com")
        git(root, "config", "user.name", "t")
        write(root / ".gitignore", ".venv\n")
        write(root / "pkg/src/mypkg/__init__.py", "V = 1\n")
        write(root / "ns/src/ns/a/__init__.py", "V = 1\n")
        write(root / "flat/flatpkg/__init__.py", "V = 1\n")
        for package in ("mypkg", "ns.b", "flatpkg"):
            test = (
                f"def test_v():\n    import {package}\n\n    assert {package}.V == 2\n"
            )
            write(root / f"tests/test_{package.replace('.', '_')}.py", test)
        self.parent = commit(root, "parent")
        for package in ("pkg/src/mypkg", "ns/src/ns/b", "flat/flatpkg"):
            write(root / package / "__init__.py", "V = 2\n")
        self.head = commit(root, "head")
        self.make_environment()

    def make_environment(self) -> None:
        """A `.venv` with this suite's own pytest and the .pth file that `uv sync` writes."""
        subprocess.run(
            [sys.executable, "-m", "venv", "--without-pip", str(self.root / ".venv")],
            check=True,
        )
        (site,) = (self.root / ".venv/lib").glob("python*/site-packages")
        for installed in Path(pytest.__file__).parents[1].iterdir():
            if installed.suffix != ".pth":
                (site / installed.name).symlink_to(installed)
        sources = ("pkg/src", "ns/src", "flat")
        write(site / "editable.pth", "".join(f"{self.root / s}\n" for s in sources))

    def run_at(self, sha: str, *arguments: str) -> tuple[int, list[str]]:
        lines: list[str] = []
        code = run_tests_at_commit(
            self.root,
            sha,
            ["-q", "-p", "no:cacheprovider", *arguments],
            repository=GitRepository(),
            python=UvEnvironment(),
            report=lines.append,
        )
        return code, lines

    def leftovers(self) -> list[str]:
        folder = self.root / ".claude/worktrees"
        return [p.name for p in folder.iterdir()] if folder.exists() else []


@pytest.fixture(scope="module")
def project(tmp_path_factory) -> Project:
    return Project(tmp_path_factory.mktemp("project").resolve() / "repo")


def test_the_tests_fail_at_the_parent_and_pass_at_the_head(project, capfd, monkeypatch):
    # The worktree's own code on PYTHONPATH must not hide the failure.
    monkeypatch.setenv("PYTHONPATH", str(project.root / "flat"))
    code, lines = project.run_at(project.parent)
    assert code == 1 and "3 failed" in capfd.readouterr().out
    other = project.root / ".claude/worktrees" / f"run-at-sha-{project.parent[:10]}"
    assert sorted(lines) == sorted(
        f"{project.root / s} -> {other / s}" for s in ("pkg/src", "ns/src", "flat")
    )
    code, _ = project.run_at(project.head)
    assert code == 0 and "3 passed" in capfd.readouterr().out
    assert project.leftovers() == []


def test_a_package_that_the_commit_does_not_have_is_left_out(project):
    tree = git(project.root, "mktree")
    bare = git(project.root, "commit-tree", tree, "-m", "bare")
    _, lines = project.run_at(bare, "--version")
    assert len(lines) == 3 and all("missing in run-at-sha-" in line for line in lines)


def test_an_unknown_commit_is_refused(project):
    with pytest.raises(SlicesError, match="rev-parse"):
        project.run_at("nosuchcommit")
    assert project.leftovers() == []


def test_a_failing_checkout_hook_leaves_no_worktree(project):
    hook = project.root / ".git/hooks/post-checkout"
    write(hook, "#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    try:
        with pytest.raises(SlicesError, match="worktree add"):
            project.run_at(project.parent)
    finally:
        hook.unlink()
    assert project.leftovers() == []


def test_a_folder_without_an_environment_is_refused(tmp_path):
    with pytest.raises(SlicesError, match="run `uv sync`"):
        UvEnvironment().run_pytest(tmp_path, tmp_path, [], print)
