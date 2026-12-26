import os
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

from atelier.domain.errors import AtelierError


class UvEnvironment:
    """The `.venv` that `uv sync` makes in a worktree."""

    def run_pytest(
        self,
        worktree: Path,
        source: Path,
        arguments: Sequence[str],
        report: Callable[[str], None],
    ) -> int:
        site = site_packages(worktree)
        search = []
        for package in editable_sources(worktree, site):
            other = source / package.relative_to(worktree)
            if other.is_dir():
                search.append(other)
                report(f"{package} -> {other}")
            else:
                report(f"{package} -> (missing at that commit, left out)")
        # -S and -P keep the worktree's own .pth entries and its cwd off sys.path. An inherited
        # PYTHONPATH could bring the worktree's code back, so it is replaced.
        done = subprocess.run(
            [str(python(worktree)), "-S", "-P", "-m", "pytest", *arguments],
            check=False,
            cwd=worktree,
            env={
                **os.environ,
                "PYTHONPATH": os.pathsep.join(map(str, [*search, site])),
            },
        )
        return done.returncode


def python(worktree: Path) -> Path:
    return worktree / ".venv" / "bin" / "python"


def site_packages(worktree: Path) -> Path:
    sites = sorted((worktree / ".venv" / "lib").glob("python*/site-packages"))
    if not python(worktree).is_file() or not sites:
        raise AtelierError(
            f"no Python environment in {worktree}/.venv; run `uv sync` in {worktree} first"
        )
    return sites[0]


def editable_sources(worktree: Path, site: Path) -> list[Path]:
    """The folders of the worktree that its editable installs point to."""
    found: dict[Path, None] = {}
    for pth in sorted(site.glob("*.pth")):
        for line in pth.read_text().splitlines():
            entry = line.strip()
            if not entry or entry.startswith(("#", "import ")):
                continue
            path = (site / entry).resolve()
            inside = path.is_relative_to(worktree)
            if inside and not path.is_relative_to(worktree / ".venv"):
                found[path] = None
    if not found:
        raise AtelierError(
            f"no editable install of {worktree} in its .pth files; run `uv sync` in {worktree} first"
        )
    return list(found)
