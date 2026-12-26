import json
import subprocess
import sys
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from pathlib import Path

from atelier.domain.errors import AtelierError
from atelier.infrastructure.shell import TIMEOUT


def git(*arguments: str, cwd: Path) -> str:
    return run(["git", *arguments], cwd)


def run(command: Sequence[str], cwd: Path, timeout: float = TIMEOUT) -> str:
    """Without an input, so that a program that asks something fails instead of waiting."""
    if not cwd.is_dir():
        raise AtelierError(f"{cwd} is not a folder")
    try:
        done = subprocess.run(
            command,
            check=False,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            cwd=cwd,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise AtelierError(
            f"`{' '.join(command[:3])}` did not end in {timeout:g} s in {cwd}"
        ) from None
    except FileNotFoundError:
        raise AtelierError(f"{command[0]} is not installed") from None
    if done.returncode:
        reason = (done.stderr.strip().splitlines() or ["no error output"])[0]
        raise AtelierError(f"`{' '.join(command[:3])}` failed in {cwd} ({reason})")
    return done.stdout.strip()


class GitRepository:
    def resolve_commit(self, worktree: Path, revision: str) -> str:
        return git(
            "rev-parse",
            "--verify",
            "--end-of-options",
            f"{revision}^{{commit}}",
            cwd=worktree,
        )

    @contextmanager
    def detached_worktree(self, worktree: Path, sha: str) -> Generator[Path]:
        top = Path(git("rev-parse", "--show-toplevel", cwd=worktree))
        common = git(
            "rev-parse", "--path-format=absolute", "--git-common-dir", cwd=worktree
        )
        name = f"run-at-sha-{sha[:10]}"
        path = Path(common).parent / ".claude" / "worktrees" / name
        remove = f"git worktree remove --force {path}"
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            # Making the folder claims it: a parallel run at the same commit stops here.
            path.mkdir()
        except FileExistsError:
            raise AtelierError(
                f"{path} exists; another run may be using it. If none is, remove it with `{remove}`"
            ) from None
        try:
            git("worktree", "add", "--detach", str(path), sha, cwd=worktree)
            yield path / worktree.relative_to(top)
        finally:
            try:
                git("worktree", "remove", "--force", str(path), cwd=worktree)
            except AtelierError:
                self.discard_empty(path, remove)

    def top(self, folder: Path) -> Path:
        return Path(git("rev-parse", "--show-toplevel", cwd=folder))

    def is_linked(self, worktree: Path) -> bool:
        own, common = git(
            "rev-parse",
            "--path-format=absolute",
            "--git-dir",
            "--git-common-dir",
            cwd=worktree,
        ).splitlines()
        return own != common

    def branch(self, worktree: Path) -> str | None:
        return git("branch", "--show-current", cwd=worktree) or None

    def start_branch(self, worktree: Path, branch: str, base: str) -> None:
        make = [] if self.is_unused(worktree, branch, base) else ["--no-track", "-c"]
        git("switch", *make, branch, *([base] if make else []), cwd=worktree)

    def is_unused(self, worktree: Path, branch: str, base: str) -> bool:
        """True for a branch without work, from a process that died before it said that it made it."""
        found = git(
            "for-each-ref",
            "--format=%(objectname)",
            f"refs/heads/{branch}",
            cwd=worktree,
        )
        return found == base

    def add_worktree(self, repository: Path, branch: str, base: str) -> Path:
        """With `wt`, which runs the hooks that prepare a worktree of each repository."""
        if self.is_unused(repository, branch, base):
            return self.open_worktree(repository, branch)
        made = run(
            ["wt", "switch", "--create", branch, "--base", base]
            + ["--no-cd", "-y", "--format", "json"],
            cwd=repository,
        )
        return Path(json.loads(made)["path"])

    def is_on(self, worktree: Path, branch: str | None) -> bool:
        return worktree.is_dir() and self.branch(worktree) == branch

    def open_worktree(self, repository: Path, branch: str) -> Path:
        found = run(
            ["wt", "switch", branch, "--no-cd", "-y", "--format", "json"], repository
        )
        return Path(json.loads(found)["path"])

    def changes(self, worktree: Path) -> list[str]:
        """`-z`, because git quotes an unusual name without it."""
        # The user can have turned the new files off in their configuration.
        shown = ["--no-renames", "--untracked-files=normal"]
        listed = git("status", "--porcelain", "-z", *shown, cwd=worktree)
        return [entry.strip()[2:].strip() for entry in listed.split("\0") if entry]

    def contains(self, worktree: Path, ancestor: str, commit: str) -> bool:
        common = ["merge-base", ancestor, commit]
        return git(*common, cwd=worktree) == ancestor

    def added_files(self, worktree: Path, base: str, head: str) -> list[str]:
        listed = git(
            "diff", "--name-only", "--diff-filter=A", "-z", base, head, cwd=worktree
        )
        return [name for name in listed.split("\0") if name]

    def discard_empty(self, path: Path, remove: str) -> None:
        """Git does not know the folder when `worktree add` failed early; the result of the tests matters more."""
        try:
            path.rmdir()
        except OSError:
            print(f"atelier: could not remove {path}; run `{remove}`", file=sys.stderr)
