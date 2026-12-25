import fcntl
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from io import FileIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from slices.domain.errors import SlicesError
from slices.domain.events import Event
from slices.domain.loop import Loop
from slices.domain.plan import Plan, parse_plan
from slices.domain.redaction import Redactor
from slices.infrastructure.event_format import decode, encode


class LoopFolder:
    """A loop in `<repository>/loops/<name>/`: the plan in `plan.md`, the facts in `events.jsonl`.

    It is the only writer of a loop, so it is where the secrets are taken out.
    """

    def __init__(self, path: Path, redactor: Redactor) -> None:
        if not (path / "plan.md").is_file():
            raise SlicesError(f"no loop at {path}: it has no plan.md")
        self.path = path.resolve()
        self.redactor = redactor
        self.log = self.path / "events.jsonl"
        self.outputs = self.path / "outputs"
        self.source = f"/{self.path.parents[1].name}/loops/{self.path.name}"

    def load(self) -> Loop:
        if not self.log.is_file():
            return Loop(self.plan())
        with self.locked("r", fcntl.LOCK_SH) as log:
            return Loop(self.plan(), self.parse(log.readall()))

    def extend(self, change: Callable[[Loop], Sequence[Event]]) -> Sequence[Event]:
        with self.locked("a+", fcntl.LOCK_EX) as log:
            log.seek(0)
            before = log.readall()
            loop = Loop(self.plan(), self.parse(before))
            events = [
                replace(event, data=self.redactor.data(event.data))
                for event in change(loop)
            ]
            lines = "".join(f"{encode(event, self.source)}\n" for event in events)
            try:
                write_all(log, lines.encode())
            except OSError:
                # A full disk can stop a write halfway; half a batch is worse than none.
                log.truncate(len(before))
                raise
        return events

    def stage_output(self, output: str) -> Path:
        clean = self.redactor.text(output)
        try:
            self.outputs.mkdir(exist_ok=True)
            with NamedTemporaryFile(
                "w", dir=self.outputs, prefix=".", delete=False, encoding="utf-8"
            ) as file:
                file.write(clean)
        except OSError as error:
            raise SlicesError(f"cannot use {self.outputs}: {error.strerror}") from None
        return Path(file.name)

    def keep_output(self, event_id: str, staged: Path | None) -> None:
        """A run that died here can have left a file with this id."""
        path = self.outputs / f"{event_id}.txt"
        if staged:
            staged.replace(path)
        else:
            path.unlink(missing_ok=True)

    def drop_output(self, staged: Path) -> None:
        staged.unlink(missing_ok=True)

    @contextmanager
    def locked(self, mode: str, lock: int) -> Generator[FileIO]:
        """The log without a buffer, so a failed write is known here and not when the file closes."""
        try:
            with FileIO(self.log, mode) as log:
                fcntl.flock(log, lock)
                yield log
        except OSError as error:
            raise SlicesError(f"cannot use {self.log}: {error.strerror}") from None

    def plan(self) -> Plan:
        path = self.path / "plan.md"
        try:
            return parse_plan(path.read_text(encoding="utf-8"))
        except OSError as error:
            raise SlicesError(f"cannot read {path}: {error.strerror}") from None
        except UnicodeDecodeError:
            raise SlicesError(f"{path} is not UTF-8 text") from None

    def parse(self, content: bytes) -> tuple[Event, ...]:
        if content and not content.endswith(b"\n"):
            raise SlicesError(f"{self.log}: the last line is cut; repair it by hand")
        events: dict[str, Event] = {}
        for number, line in enumerate(content.split(b"\n")[:-1], 1):
            try:
                event = decode(line)
                if event.id in events:
                    raise SlicesError(f"{event.id} is already in the file")
            except SlicesError as error:
                raise SlicesError(f"{self.log}:{number}: {error}") from None
            events[event.id] = event
        return tuple(events.values())


def write_all(log: FileIO, content: bytes) -> None:
    while content:
        content = content[log.write(content) :]
