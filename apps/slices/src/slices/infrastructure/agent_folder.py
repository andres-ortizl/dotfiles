import json
import os
import re
from collections.abc import Sequence
from dataclasses import asdict, replace
from pathlib import Path

from atelier.harness import CommandRun

from slices.domain.assignment import Assignment, assignment_line, find_assignment
from slices.domain.errors import SlicesError
from slices.domain.redaction import Redactor

SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def state_folder() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(base) / "slices/agents"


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
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        if assignment := find_assignment(text):
            return assignment
        raise SlicesError(f"{path} is damaged")

    def keep_running(self, run: CommandRun) -> None:
        clean = replace(run, command=self.redactor.text(run.command))
        self.write(self.running_file(run), json.dumps(asdict(clean)))

    def running(self, agent: str) -> list[CommandRun]:
        files = sorted(self.folder(agent).glob("*.running"))
        return [CommandRun(**json.loads(file.read_bytes())) for file in files]

    def forget_running(self, runs: Sequence[CommandRun]) -> None:
        for run in runs:
            self.running_file(run).unlink(missing_ok=True)

    def folder(self, agent: str) -> Path:
        return self.root / safe(agent)

    def running_file(self, run: CommandRun) -> Path:
        return self.folder(run.agent) / f"{safe(run.task or '')}.running"

    def write(self, path: Path, text: str) -> None:
        """Whole or not at all: another hook can read the file at the same time."""
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(f"{path.name}.{os.getpid()}")
        partial.write_text(text, encoding="utf-8")
        partial.replace(path)


def safe(name: str) -> str:
    if not SAFE_NAME.fullmatch(name):
        raise SlicesError(f"'{name}' is not a safe file name")
    return name
