"""Pi with pi-subagents; a level goes after a colon, as in `openai/gpt:high`.

Our extension `config/pi/extensions/atelier.ts` sends each `tool_result` of bash: https://pi.dev/docs/extensions
"""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import NotRequired, TypedDict

from atelier.domain.command import CommandRun
from atelier.domain.role import Role
from atelier.infrastructure.harnesses.output import clean, read_output
from atelier.infrastructure.harnesses.role_text import document, option


class BashInput(TypedDict):
    command: str


class BashResult(TypedDict, total=False):
    exit_code: int | None
    wall_time_seconds: float
    output: str
    full_output_path: str | None


class ToolResult(TypedDict):
    session: str
    cwd: str
    toolName: str
    input: BashInput
    text: NotRequired[str]
    structuredContent: NotRequired[BashResult | None]


class Pi:
    home = Path(".pi/agent")
    roles = Path(".pi/agent/agents")

    def role_file(self, role: Role, model: str | None) -> str:
        header = [f"name: {role.name}", f"description: {json.dumps(role.description)}"]
        if model:
            header.append(f"model: {model}")
        if role.read_only:
            header.append("excludeTools: edit, write")
        header += ["systemPromptMode: append", "inheritProjectContext: true"]
        header += ["inheritGlobalContext: true"]
        return document(header, role)

    def command(self, role: str, model: str | None, prompt: str) -> list[str]:
        """Pi has no option for a role, so we read what `role_file` wrote."""
        path = Path.home() / self.roles / f"{role}.md"
        header, _, instructions = (
            path.read_text(encoding="utf-8").removeprefix("---\n").partition("\n---\n")
        )
        fields = dict(line.partition(": ")[::2] for line in header.splitlines())
        options = ["--append-system-prompt", instructions.strip()]
        options += option("--model", model or fields.get("model"))
        return ["pi", "-p", *options, prompt]

    def read_command(self, payload: ToolResult) -> CommandRun | None:
        """An agent is a session here."""
        if payload.get("toolName") != "bash":
            return None
        result: BashResult = payload.get("structuredContent") or {}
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

    def stopped_agent(self, payload: ToolResult) -> str | None:
        """No command goes on in the background, so nothing waits for the end of an agent."""
        return None

    def finish(
        self, payload: ToolResult, running: Sequence[CommandRun]
    ) -> list[CommandRun]:
        return []
