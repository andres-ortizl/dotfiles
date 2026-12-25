"""What the rest of the tools may know about a harness, the program that runs the agents."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

Payload = Mapping[str, Any]


@dataclass(frozen=True)
class CommandRun:
    """A shell command of an agent.

    `agent` is any name that stays the same while it works. `exit` is None when nobody knows how it ended. `task` is the harness's name for a command in
    the background, and `output_file` is where that command writes.
    """

    agent: str
    command: str
    cwd: str
    exit: int | None = None
    seconds: float | None = None
    output: str = ""
    task: str | None = None
    output_file: str | None = None
    running: bool = False


class Harness(Protocol):
    """Reads what a harness tells its hooks."""

    def read_command(self, payload: Payload) -> CommandRun | None:
        """The command of an agent that this payload reports, if it reports one."""
        ...

    def stopped_agent(self, payload: Payload) -> str | None:
        """The agent whose end this payload reports, if it reports one."""
        ...

    def finish(
        self, payload: Payload, running: Sequence[CommandRun]
    ) -> list[CommandRun]:
        """How the background commands of a stopped agent ended, and what they printed."""
        ...
