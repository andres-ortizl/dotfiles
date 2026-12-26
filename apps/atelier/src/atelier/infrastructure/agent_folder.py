import json
import os
import shutil
import time
from collections.abc import Sequence
from dataclasses import asdict, replace
from pathlib import Path
from urllib.parse import quote

from atelier.domain.assignment import Assignment, assignment_line, find_assignment
from atelier.domain.command import CommandRun
from atelier.domain.errors import AtelierError
from atelier.domain.redaction import Redactor

KEPT_DAYS = 14


def state_folder() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(base) / "atelier/agents"


class AgentFolder:
    """What we remember of each agent, in `<root>/<agent>/`: its assignment and its commands in the background.

    Each background command has its own file, because an agent can start several at once.
    """

    def __init__(self, root: Path, redactor: Redactor) -> None:
        self.root = root
        self.redactor = redactor

    def assign(self, agent: str, assignment: Assignment) -> None:
        self.write(self.folder(agent) / "assignment", assignment_line(assignment))

    def assignment_of(self, agent: str) -> Assignment | None:
        path = self.folder(agent) / "assignment"
        try:
            return parse(path, path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None

    def release(self, agent: str) -> None:
        """The folder stays: it says that the agent had an assignment."""
        (self.folder(agent) / "assignment").unlink(missing_ok=True)

    def keep_running(self, run: CommandRun, assignment: Assignment) -> None:
        clean = replace(run, command=self.redactor.text(run.command))
        lines = f"{assignment_line(assignment)}\n{json.dumps(asdict(clean))}"
        self.write(self.running_file(run), lines)

    def running(self, agent: str) -> list[tuple[CommandRun, Assignment]]:
        found = []
        for path in sorted(self.folder(agent).glob("*.running")):
            first, _, rest = path.read_text(encoding="utf-8").partition("\n")
            found.append((CommandRun(**json.loads(rest)), parse(path, first)))
        return found

    def forget_running(self, runs: Sequence[CommandRun]) -> None:
        for run in runs:
            self.running_file(run).unlink(missing_ok=True)

    def forget_old(self) -> None:
        """An agent that stopped long ago does not come back."""
        oldest = time.time() - KEPT_DAYS * 24 * 3600
        for folder in self.root.glob("*"):
            if folder.stat().st_mtime < oldest:
                shutil.rmtree(folder, ignore_errors=True)

    def folder(self, agent: str) -> Path:
        return self.root / file_name(agent)

    def running_file(self, run: CommandRun) -> Path:
        return self.folder(run.agent) / f"{file_name(run.task or '')}.running"

    def write(self, path: Path, text: str) -> None:
        """Whole or not at all: another hook can read the file at the same time."""
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(f"{path.name}.{os.getpid()}")
        partial.write_text(text, encoding="utf-8")
        partial.replace(path)


def parse(path: Path, line: str) -> Assignment:
    if assignment := find_assignment(line):
        return assignment
    raise AtelierError(f"{path} is damaged")


def file_name(name: str) -> str:
    """Any name of a harness as one file name that cannot leave its folder."""
    return quote(name, safe="").replace(".", "%2E")
