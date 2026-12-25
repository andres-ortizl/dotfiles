"""Pi: our extension `config/pi/extensions/slices.ts` sends each `tool_result` of bash.

https://pi.dev/docs/extensions
"""

from collections.abc import Sequence
from pathlib import Path

from atelier.harness import CommandRun, Payload
from atelier.text import clean, read_output


class Pi:
    """An agent is a session here, and no command goes on in the background."""

    def read_command(self, payload: Payload) -> CommandRun | None:
        if payload.get("toolName") != "bash":
            return None
        result = payload.get("structuredContent") or {}
        whole = result.get("full_output_path")
        shown = result.get("output", payload.get("text") or "")
        return CommandRun(
            agent=payload["session"],
            command=clean(payload["input"]["command"]),
            cwd=clean(payload["cwd"]),
            exit=result.get("exit_code"),
            seconds=result.get("wall_time_seconds"),
            output=read_output(Path(whole)) if whole else clean(shown),
        )

    def stopped_agent(self, payload: Payload) -> str | None:
        return None

    def finish(
        self, payload: Payload, running: Sequence[CommandRun]
    ) -> list[CommandRun]:
        return []
