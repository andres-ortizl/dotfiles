"""Which program and model does the work of a role, when a loop does not run in one harness."""

import re
from collections.abc import Mapping
from dataclasses import dataclass

from atelier.domain.errors import AtelierError
from atelier.domain.events import Actor

ROLES = {Actor.CODER, Actor.REVIEWER}
DEFAULT = "claude"
ENTRY = re.compile(r"^(\w+)\s*=\s*(\S+)$")


@dataclass(frozen=True)
class AgentChoice:
    """`harness` or `harness:model`; without a model, the one that the role has there."""

    harness: str
    model: str | None = None

    def __str__(self) -> str:
        return f"{self.harness}:{self.model}" if self.model else self.harness


Agents = Mapping[Actor, str]


def parse_agents(text: str) -> Agents:
    """`coder = pi:openai/gpt:high, reviewer = claude:opus`"""
    found = {}
    for item in filter(None, (part.strip() for part in text.split(","))):
        entry = ENTRY.match(item.replace("`", ""))
        if not entry or entry[1] not in ROLES:
            raise AtelierError(
                f"'{item}' is not an agent; write `coder = harness:model` or `reviewer = harness`"
            )
        found[Actor(entry[1])] = entry[2]
    return found


def choose_agent(role: Actor, *sources: Agents) -> AgentChoice:
    """The first source that names the role wins."""
    named = next((source[role] for source in sources if role in source), DEFAULT)
    harness, _, model = named.partition(":")
    return AgentChoice(harness, model or None)
