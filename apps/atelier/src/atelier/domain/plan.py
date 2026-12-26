import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from hashlib import sha256

from atelier.domain.agents import Agents, parse_agents
from atelier.domain.errors import AtelierError

HEADING = re.compile(r"^###\s+([A-Za-z][A-Za-z0-9]*(?:-[a-z0-9]+)*):\s+(.+?)\s*$")
MEANT_AS_A_SLICE = re.compile(r"^###\s+S\d")
FIELD = re.compile(r"^- \*\*([^:*]+):\*\*\s*(.*)$")
CHECK = re.compile(r"^\s*[-*]\s+(AC\d+)( \(paid\))?:\s+(.*?)\s*$")
RUNNABLE = re.compile(r"^`(.+)`\s*->\s*(pass|no output)(?::\s*(.+))?$")
FOR_THE_USER = re.compile(r"^(.+?)\s*->\s*pending user$")
LOCKED = re.compile(r"^(?:\*\*|##\s+)Locked decisions(?::\*\*|:)?\s*(.*)$")
AGENTS = re.compile(r"^\*\*Agents:\*\*(.*)$", re.MULTILINE)
NEW_FILE = re.compile(r"`([^`]+)`\s*\(new\)")
GOAL_WORDS = 40


class Expected(StrEnum):
    PASS = "pass"
    NO_OUTPUT = "no output"
    USER = "pending user"


@dataclass(frozen=True)
class Check:
    """One acceptance criterion: a command and what it must do, or something only the user can judge."""

    id: str
    text: str
    expected: Expected
    note: str = ""
    paid: bool = False

    @property
    def runs_alone(self) -> bool:
        return self.expected is not Expected.USER and not self.paid

    def is_met(self, exit: int | None, output: str) -> bool:
        """`grep` exits 1 when it finds nothing, which is what `no output` asks for."""
        if self.expected is Expected.PASS:
            return exit == 0
        return exit in (0, 1) and not output.strip()

    def __str__(self) -> str:
        text = self.text if self.expected is Expected.USER else f"`{self.text}`"
        note = f": {self.note}" if self.note else ""
        paid = " (paid)" if self.paid else ""
        return f"{self.id}{paid}: {text} -> {self.expected}{note}"


@dataclass(frozen=True)
class Slice:
    """The block of a slice in `plan.md`; `problems` says what must change there before anybody works on it."""

    id: str
    name: str
    fields: Mapping[str, str] = field(default_factory=dict)
    checks: tuple[Check, ...] = ()
    problems: tuple[str, ...] = ()

    def text(self, name: str) -> str:
        """A field, empty when it says `none`."""
        value = self.fields.get(name, "").strip()
        return "" if value.lower().rstrip(".") == "none" else value

    @property
    def commands(self) -> dict[str, str]:
        """Every one with its expected result, also the paid ones."""
        return {
            check.id: str(check)
            for check in self.checks
            if check.expected is not Expected.USER
        }

    @property
    def fingerprint(self) -> str:
        """Changes with any command; it is stored in place of them, because a command can hold a secret."""
        text = "\n".join(f"{name} {command}" for name, command in self.commands.items())
        return sha256(text.encode()).hexdigest()[:12]

    @property
    def paid(self) -> list[Check]:
        return [check for check in self.checks if check.paid]

    @property
    def for_the_user(self) -> list[Check]:
        return [check for check in self.checks if check.expected is Expected.USER]

    @property
    def new_files(self) -> list[str]:
        paths = NEW_FILE.findall(self.text("Touches"))
        return [path.removeprefix("./") for path in paths]

    @property
    def ends_in_pr(self) -> bool:
        return bool(re.search(r"\bPR\b", self.text("Ends in")))


@dataclass(frozen=True)
class Plan:
    """The slices that the user approved, in the order of `plan.md`."""

    slices: Mapping[str, Slice]
    locked: str = ""
    agents: Agents = field(default_factory=dict)

    def slice_id(self, name: str) -> str:
        """The full id of a slice named by its id or its number: `S1` is `S1-first-thing`, never `S12`."""
        if name in self.slices:
            return name
        found = [slice_id for slice_id in self.slices if slice_id.split("-")[0] == name]
        if len(found) == 1:
            return found[0]
        if found:
            raise AtelierError(f"'{name}' matches {', '.join(found)}; use the full id")
        known = ", ".join(self.slices) or "none"
        raise AtelierError(
            f"no slice '{name}' in plan.md; it has {known}. A slice is a heading `### S1-lowercase-name: Title`"
        )

    def slice(self, name: str) -> Slice:
        return self.slices[self.slice_id(name)]

    def dependencies(self, slice_id: str) -> list[str]:
        text = self.slices[slice_id].text("Depends on")
        names = re.findall(r"\bS\d+[a-z0-9-]*", text)
        if text and not names:
            raise AtelierError(
                f"{slice_id} depends on `{text}`; write the ids of the slices, or none"
            )
        return list(dict.fromkeys(map(self.slice_id, names)))

    def new_files(self, slice_id: str) -> set[str]:
        """The files that this slice and the ones before it add."""
        seen: set[str] = set()
        waiting = [slice_id]
        while waiting:
            current = waiting.pop()
            if current not in seen:
                seen.add(current)
                waiting += self.dependencies(current)
        return {path for name in seen for path in self.slices[name].new_files}


def parse_plan(text: str) -> Plan:
    slices: dict[str, Slice] = {}
    block: list[str] = []
    heading: re.Match[str] | None = None
    for line in [*text.splitlines(), "## end"]:
        if not line.startswith(("## ", "### ")):
            block.append(line)
            continue
        if heading:
            if heading[1] in slices:
                raise AtelierError(f"plan.md has two slices {heading[1]}")
            slices[heading[1]] = parse_slice(heading[1], heading[2], block)
        heading, block = HEADING.match(line), []
        if not heading and MEANT_AS_A_SLICE.match(line):
            raise AtelierError(
                f"plan.md: write `{line}` as `### S1-lowercase-name: Title`"
            )
    agents = AGENTS.search(text)
    return Plan(
        slices, locked_decisions(text), parse_agents(agents[1] if agents else "")
    )


def parse_slice(slice_id: str, name: str, lines: list[str]) -> Slice:
    found: dict[str, list[str]] = {}
    problems = []
    current: list[str] = []
    for line in lines:
        if start := FIELD.match(line):
            if start[1] in found:
                problems.append(f"the field {start[1]} is there twice; keep one")
            current = found.setdefault(start[1], [])
            current.append(start[2])
        else:
            current.append(line)
    checks = []
    for line in found.get("Acceptance", []):
        if not (start := CHECK.match(line)):
            continue
        if check := parse_check(start[1], bool(start[2]), start[3]):
            checks.append(check)
        else:
            problems.append(
                f"write {start[1]} as `{start[1]}: `command` -> pass` or `-> no output`, with a note"
                " after a colon if you want one, or as `what to judge -> pending user`"
            )
    if len({check.id for check in checks}) < len(checks):
        problems.append("two checks have the same id")
    values = {name: "\n".join(text).strip() for name, text in found.items()}
    words = len(values.get("Goal", "").split())
    if not 0 < words <= GOAL_WORDS:
        problems.append(f"the goal has {words} words; write 1 to {GOAL_WORDS}")
    if not checks and not problems:
        problems.append("it has no checks: `- AC1: ...` lines under Acceptance")
    return Slice(slice_id, name, values, tuple(checks), tuple(problems))


def parse_check(check_id: str, paid: bool, text: str) -> Check | None:
    if found := RUNNABLE.match(text):
        return Check(check_id, found[1], Expected(found[2]), found[3] or "", paid)
    if found := FOR_THE_USER.match(text):
        return Check(check_id, found[1], Expected.USER)
    return None


def locked_decisions(text: str) -> str:
    """The paragraph or the section of that name, down to the next title."""
    lines = text.splitlines()
    for start, line in enumerate(lines):
        if found := LOCKED.match(line):
            stops = ("#",) if line.startswith("#") else ("#", "**")
            rest = lines[start + 1 :]
            ends = (i for i, more in enumerate(rest) if more.startswith(stops))
            return "\n".join([found[1], *rest[: next(ends, None)]]).strip()
    return ""
