from dataclasses import dataclass

from atelier.domain.errors import AtelierError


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
