"""How each harness wants its agents: the file that defines a role, and the command that starts one.

A new harness is one class here and one line in PROGRAMS.
"""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from atelier.roles import Role


class Program(Protocol):
    home: Path
    """Its folder, from the home of the user. Without it the harness is not installed."""
    roles: Path

    def role_file(self, role: Role, model: str | None) -> str: ...

    def command(self, role: str, model: str | None, prompt: str) -> list[str]:
        """Starts an agent of that role that works alone until it ends."""
        ...


class ClaudeCode:
    """https://code.claude.com/docs/en/sub-agents"""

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


class OpenCode:
    """https://opencode.ai/docs/agents; a level goes after `#`, as in `openai/gpt#high`"""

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


class PiAgent:
    """pi with pi-subagents; a level goes after a colon, as in `openai/gpt:high`"""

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


PROGRAMS: dict[str, Program] = {
    "claude": ClaudeCode(),
    "opencode": OpenCode(),
    "pi": PiAgent(),
}


def option(name: str, value: str | None) -> Sequence[str]:
    return [name, value] if value else []


def document(header: Sequence[str], role: Role) -> str:
    return "\n".join(["---", *header, "---", "", role.instructions, ""])
