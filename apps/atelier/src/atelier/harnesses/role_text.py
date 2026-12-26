"""The parts of a role file and of a command that every harness shares."""

from collections.abc import Sequence

from atelier.domain.role import Role


def option(name: str, value: str | None) -> Sequence[str]:
    return [name, value] if value else []


def document(header: Sequence[str], role: Role) -> str:
    return "\n".join(["---", *header, "---", "", role.instructions, ""])
