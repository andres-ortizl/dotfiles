"""What we ask of a harness, the program that runs the agents; `harnesses` has one module for each."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

from atelier.domain.command import CommandRun
from atelier.domain.role import Role


class Harness(Protocol):
    """Knows how the harness wants its roles, and how to start an agent in it."""

    home: Path
    """Its folder, from the home of the user. Without it the harness is not installed."""
    roles: Path

    def role_file(self, role: Role, model: str | None) -> str: ...

    def command(self, role: str, model: str | None, prompt: str) -> list[str]:
        """Starts an agent of that role that works alone until it ends."""
        ...


class HookReader(Protocol):
    """Reads what a harness tells its hooks. Each reader declares the shape of its own payload."""

    def read_command(self, payload: Any) -> CommandRun | None:
        """The command of an agent that this payload reports, if it reports one."""
        ...

    def stopped_agent(self, payload: Any) -> str | None:
        """The agent whose end this payload reports, if it reports one."""
        ...

    def finish(self, payload: Any, running: Sequence[CommandRun]) -> list[CommandRun]:
        """How the background commands of a stopped agent ended, and what they printed."""
        ...
