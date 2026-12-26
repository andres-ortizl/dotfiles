"""Claude Code: https://code.claude.com/docs/en/sub-agents"""

import json
from pathlib import Path

from atelier.domain.role import Role
from atelier.infrastructure.harnesses.role_text import document, option


class Claude:
    home = Path(".claude")
    roles = Path(".claude/agents")

    def role_file(self, role: Role, model: str | None) -> str:
        header = [f"name: {role.name}", f"description: {json.dumps(role.description)}"]
        if model:
            header.append(f"model: {model}")
        if role.read_only:
            header.append("tools: Read, Grep, Glob, Bash")
        return document(header, role)

    def command(self, role: str, model: str | None, prompt: str) -> list[str]:
        options = ["--agent", role, *option("--model", model)]
        return ["claude", "-p", prompt, *options, "--dangerously-skip-permissions"]
