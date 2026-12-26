"""The program that a harness calls after each command of any agent, in a loop or not.

It starts thousands of times, so it loads the loop's code only when the agent has an assignment.
"""

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from atelier.harnesses import HOOK_READERS
from atelier.ports import HookReader

from slices.domain.redaction import Redactor, known_secrets
from slices.infrastructure.agent_folder import AgentFolder, state_folder
from slices.ports import LoopStore
from slices.usecases.record_commands import record_background_commands, record_command


def handle(reader: HookReader, payload: Any, state: Path, redactor: Redactor) -> None:
    def open_loop(path: str) -> LoopStore:
        from slices.infrastructure.loop_folder import LoopFolder

        return LoopFolder(Path(path), redactor)

    def clock() -> datetime:
        return datetime.now(UTC)

    agents = AgentFolder(state, redactor)
    if run := reader.read_command(payload):
        record_command(run, agents, open_loop, clock)
    elif agent := reader.stopped_agent(payload):
        record_background_commands(
            agent,
            lambda running: reader.finish(payload, running),
            agents,
            open_loop,
            clock,
        )


def main() -> None:
    """Never stops an agent: exit 1 shows the reason to the person, and only exit 2 would block."""
    try:
        (name,) = sys.argv[1:]
        redactor = Redactor(known_secrets(os.environ))
        handle(
            HOOK_READERS[name], json.load(sys.stdin.buffer), state_folder(), redactor
        )
    except Exception as error:  # noqa: BLE001
        sys.exit(f"slices-hook: {type(error).__name__}: {error}")
