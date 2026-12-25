import os
import subprocess
from collections.abc import Sequence
from pathlib import Path

from slices.domain.errors import SlicesError
from slices.ports import EditableInstall


class UvEnvironment:
    """The `.venv` that `uv sync` makes in a worktree."""

    def editable_install(self, worktree: Path) -> EditableInstall:
        sites = sorted((worktree / ".venv" / "lib").glob("python*/site-packages"))
        if not self.python(worktree).is_file() or not sites:
            raise SlicesError(
                f"no Python environment in {worktree}/.venv; run `uv sync` in {worktree} first"
            )
        site = sites[0]
        sources: dict[Path, None] = {}
        for pth in sorted(site.glob("*.pth")):
            for line in pth.read_text().splitlines():
                entry = line.strip()
                if not entry or entry.startswith(("#", "import ")):
                    continue
                path = (site / entry).resolve()
                if path.is_relative_to(worktree) and not path.is_relative_to(
                    worktree / ".venv"
                ):
                    sources[path] = None
        if not sources:
            raise SlicesError(
                f"no editable install of {worktree} in its .pth files; run `uv sync` in {worktree} first"
            )
        return EditableInstall(site, tuple(sources))

    def run_pytest(
        self, worktree: Path, import_from: Sequence[Path], arguments: Sequence[str]
    ) -> int:
        inherited = os.environ.get("PYTHONPATH")
        search = [*map(str, import_from), *([inherited] if inherited else [])]
        # -S and -P keep the worktree's own .pth entries and its cwd off sys.path.
        done = subprocess.run(
            [str(self.python(worktree)), "-S", "-P", "-m", "pytest", *arguments],
            check=False,
            cwd=worktree,
            env={**os.environ, "PYTHONPATH": os.pathsep.join(search)},
        )
        return done.returncode

    def python(self, worktree: Path) -> Path:
        return worktree / ".venv" / "bin" / "python"
