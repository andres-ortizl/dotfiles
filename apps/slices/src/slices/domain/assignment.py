"""Which work an agent has. `slices assignment` prints it as the first line of its text."""

import re
from dataclasses import dataclass

from slices.domain.events import Actor

LINE = re.compile(
    r"^Assignment: (?P<slice>\S+), (?P<role>coder|reviewer|explorer), round (?P<round>\d+), loop (?P<loop>/.*)$",
    re.MULTILINE,
)


# Any words may come before it, such as `uv run`, but not a quote: that is a text to look for.
COMMAND = re.compile(
    r"(?:^|[;&|(])[^'\"\n;&|(]*?\bslices[ \t]+(assignment|submit)\s", re.MULTILINE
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
    """True when `slices assignment` is a command there, and not a text that somebody looks for."""
    return "assignment" in COMMAND.findall(command)


def hands_in(command: str) -> bool:
    """True when `slices submit` is a command there."""
    return "submit" in COMMAND.findall(command)


def find_assignment(text: str) -> Assignment | None:
    if found := LINE.search(text):
        return Assignment(
            found["loop"], found["slice"], Actor(found["role"]), int(found["round"])
        )
    return None
