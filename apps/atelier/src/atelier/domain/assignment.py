"""Which work an agent has. `atelier assignment` prints it as the first line of its text."""

import re
from dataclasses import dataclass

from atelier.domain.events import Actor

LINE = re.compile(
    r"^Assignment: (?P<slice>\S+), (?P<role>coder|reviewer|explorer), round (?P<round>\d+), loop (?P<loop>/.*)$",
    re.MULTILINE,
)


# Any words may come before it, such as `uv run`, but not a quote: that is a text to look for.
COMMAND = re.compile(
    r"(?:^|[;&|(])[^'\"\n;&|(]*?\batelier[ \t]+(assignment|submit)\s", re.MULTILINE
)


@dataclass(frozen=True)
class Assignment:
    loop: str
    slice: str
    role: Actor
    round: int


def assignment_line(assignment: Assignment) -> str:
    return (
        f"Assignment: {assignment.slice}, {assignment.role}, "
        f"round {assignment.round}, loop {assignment.loop}"
    )


def asks_for_assignment(command: str) -> bool:
    """True when `atelier assignment` is a command there, and not a text that somebody looks for."""
    return "assignment" in COMMAND.findall(command)


def hands_in(assignment: Assignment, command: str, output: str) -> bool:
    """True when `atelier submit` took the report of this assignment; the exit code can be the one of `| tail`."""
    if "submit" not in COMMAND.findall(command):
        return False
    done = f"({assignment.role} round {assignment.round})"
    return any(
        f" {assignment.slice} {kind} {done}" in output
        for kind in ("report.submitted", "review.finished", "slice.stopped")
    )


def find_assignment(text: str) -> Assignment | None:
    if found := LINE.search(text):
        return Assignment(
            found["loop"], found["slice"], Actor(found["role"]), int(found["round"])
        )
    return None
