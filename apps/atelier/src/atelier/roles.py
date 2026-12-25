"""The roles of the agents, `config/agents/roles/<name>.md`, and the model that each one uses."""

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

Models = Mapping[str, Mapping[str, str]]


class AtelierError(Exception):
    """A failure the user can act on; its message says what."""


@dataclass(frozen=True)
class Role:
    name: str
    description: str
    instructions: str
    read_only: bool = False


def read_role(path: Path) -> Role:
    start, _, rest = path.read_text(encoding="utf-8").partition("---\n")
    header, end, instructions = rest.partition("\n---\n")
    fields = dict(line.partition(": ")[::2] for line in header.splitlines())
    unknown = fields.keys() - {"description", "read_only"}
    if start or not end or unknown or not fields.get("description"):
        raise AtelierError(
            f"{path} needs a header with `description`, and `read_only: true` if so"
        )
    read_only = fields.get("read_only") == "true"
    return Role(path.stem, fields["description"], instructions.strip(), read_only)


def read_roles(folder: Path) -> list[Role]:
    return [read_role(path) for path in sorted(folder.glob("*.md"))]


def read_models(path: Path) -> Models:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise AtelierError(f"{path} is not TOML: {error}") from None
