"""Which work an agent has. `atelier assignment` prints it as the first line of its text."""

from dataclasses import dataclass

from atelier.domain.events import Actor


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
