"""The role of an agent and the model that it uses in each harness, from their texts."""

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass

from atelier.domain.errors import AtelierError

Models = Mapping[str, Mapping[str, str]]


@dataclass(frozen=True)
class Role:
    name: str
    description: str
    instructions: str
    read_only: bool = False


def parse_role(name: str, text: str) -> Role:
    start, _, rest = text.partition("---\n")
    header, end, instructions = rest.partition("\n---\n")
    fields = dict(line.partition(": ")[::2] for line in header.splitlines())
    unknown = fields.keys() - {"description", "read_only"}
    if start or not end or unknown or not fields.get("description"):
        raise AtelierError(
            f"the role {name} needs a header with `description`, and `read_only: true` if so"
        )
    read_only = fields.get("read_only") == "true"
    return Role(name, fields["description"], instructions.strip(), read_only)


def parse_models(text: str) -> Models:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise AtelierError(f"models.toml is not TOML: {error}") from None
