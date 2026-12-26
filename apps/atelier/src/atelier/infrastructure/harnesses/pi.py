"""Pi with pi-subagents; a level goes after a colon, as in `openai/gpt:high`."""

import json
from pathlib import Path

from atelier.domain.role import Role
from atelier.infrastructure.harnesses.role_text import document, option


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
