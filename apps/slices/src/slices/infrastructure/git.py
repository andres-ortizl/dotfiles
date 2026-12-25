import subprocess
import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from slices.domain.errors import SlicesError


def git(*arguments: str, cwd: Path) -> str:
    try:
        done = subprocess.run(
            ["git", "-C", str(cwd), *arguments],
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        raise SlicesError("git is not installed") from None
    if done.returncode:
        reason = (done.stderr.strip().splitlines() or ["no error output"])[0]
        command = " ".join(arguments[:2])
        raise SlicesError(f"`git {command}` failed in {cwd} ({reason})")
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
            raise SlicesError(
                f"{path} exists; another run may be using it. If none is, remove it with `{remove}`"
            ) from None
        try:
            git("worktree", "add", "--detach", str(path), sha, cwd=worktree)
            yield path / worktree.relative_to(top)
        finally:
            try:
                git("worktree", "remove", "--force", str(path), cwd=worktree)
            except SlicesError:
                self.discard_empty(path, remove)

    def discard_empty(self, path: Path, remove: str) -> None:
        """Git does not know the folder when `worktree add` failed early; the result of the tests matters more."""
        try:
            path.rmdir()
        except OSError:
            print(f"slices: could not remove {path}; run `{remove}`", file=sys.stderr)
