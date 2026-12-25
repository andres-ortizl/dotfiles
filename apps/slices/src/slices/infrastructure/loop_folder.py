import fcntl
from collections.abc import Callable, Sequence
from pathlib import Path

from slices.domain.errors import SlicesError
from slices.domain.events import Event
from slices.domain.loop import Loop
from slices.domain.plan import Plan, parse_plan
from slices.infrastructure.event_format import decode, encode


class LoopFolder:
    """A loop in `<repository>/loops/<name>/`: the plan in `plan.md`, the facts in `events.jsonl`."""

    def __init__(self, path: Path) -> None:
        if not (path / "plan.md").is_file():
            raise SlicesError(f"no loop at {path}: it has no plan.md")
        self.path = path.resolve()
        self.log = self.path / "events.jsonl"
        self.source = f"/{self.path.parents[1].name}/loops/{self.path.name}"

    def load(self) -> Loop:
        if not self.log.is_file():
            return Loop(self.plan())
        with self.log.open(encoding="utf-8") as log:
            fcntl.flock(log, fcntl.LOCK_SH)
            return Loop(self.plan(), self.parse(log.read()))

    def extend(self, change: Callable[[Loop], Sequence[Event]]) -> Sequence[Event]:
        with self.log.open("a+", encoding="utf-8") as log:
            fcntl.flock(log, fcntl.LOCK_EX)
            log.seek(0)
            events = change(Loop(self.plan(), self.parse(log.read())))
            log.write("".join(f"{encode(event, self.source)}\n" for event in events))
        return events

    def plan(self) -> Plan:
        return parse_plan((self.path / "plan.md").read_text(encoding="utf-8"))

    def parse(self, text: str) -> tuple[Event, ...]:
        if text and not text.endswith("\n"):
            raise SlicesError(f"{self.log}: the last line is cut; repair it by hand")
        events = []
        # Not splitlines(): it also splits at characters that JSON leaves inside a text.
        for number, line in enumerate(text.split("\n")[:-1], 1):
            try:
                events.append(decode(line))
            except SlicesError as error:
                raise SlicesError(f"{self.log}:{number}: {error}") from None
        return tuple(events)
