"""OpenCode: https://opencode.ai/docs/agents; a level goes after `#`, as in `openai/gpt#high`"""

import json
from pathlib import Path

from atelier.domain.role import Role
from atelier.infrastructure.harnesses.role_text import document, option


class OpenCode:
    home = Path(".config/opencode")
    roles = Path(".config/opencode/agents")

    def role_file(self, role: Role, model: str | None) -> str:
        header = [f"description: {json.dumps(role.description)}", "mode: all"]
        if model:
            header.append(f"model: {json.dumps(model)}")
        if role.read_only:
            header += ["permissions:", "  - action: edit"]
            header += ['    resource: "*"', "    effect: deny"]
        return document(header, role)

    def command(self, role: str, model: str | None, prompt: str) -> list[str]:
        options = ["--agent", role, *option("--model", model)]
        return ["opencode", "run", "--auto", *options, prompt]
