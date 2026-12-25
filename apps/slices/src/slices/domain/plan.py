import re
from dataclasses import dataclass

from slices.domain.errors import SlicesError

HEADING = re.compile(
    r"^###\s+([A-Za-z][A-Za-z0-9]*(?:-[a-z0-9]+)*):\s+(.+?)\s*$", re.MULTILINE
)


@dataclass(frozen=True)
class Plan:
    """The slices that the user approved: id and name, in the order of `plan.md`."""

    slices: dict[str, str]

    def slice_id(self, name: str) -> str:
        """The full id of a slice named by its id or its number: `S1` is `S1-first-thing`, never `S12`."""
        if name in self.slices:
            return name
        found = [slice_id for slice_id in self.slices if slice_id.split("-")[0] == name]
        if len(found) == 1:
            return found[0]
        if found:
            raise SlicesError(f"'{name}' matches {', '.join(found)}; use the full id")
        known = ", ".join(self.slices) or "none"
        raise SlicesError(
            f"no slice '{name}' in plan.md; it has {known}. A slice is a heading `### S1-lowercase-name: Title`"
        )


def parse_plan(text: str) -> Plan:
    return Plan(dict(HEADING.findall(text)))
