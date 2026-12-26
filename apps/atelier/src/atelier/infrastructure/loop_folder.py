import fcntl
import shutil
import sys
import time
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from io import FileIO
from pathlib import Path
from uuid import uuid4

from atelier.domain.checks import Outcome
from atelier.domain.errors import AtelierError
from atelier.domain.events import Event
from atelier.domain.loop import Loop
from atelier.domain.plan import Check, Plan, parse_plan
from atelier.domain.redaction import Redactor
from atelier.domain.report import CoderReport, Report, ReviewerReport
from atelier.infrastructure.event_format import decode, encode
from atelier.infrastructure.report_format import format_report, parse_report


class LoopFolder:
    """A loop in `<repository>/loops/<name>/`: the plan in `plan.md`, the facts in `events.jsonl`.

    It is the only writer of a loop, so it is where the secrets are taken out.
    """

    def __init__(self, path: Path, redactor: Redactor) -> None:
        if not (path / "plan.md").is_file():
            raise AtelierError(f"no loop at {path}: it has no plan.md")
        self.path = path.resolve()
        self.redactor = redactor
        self.log = self.path / "events.jsonl"
        self.outputs = self.path / "outputs"
        self.source = f"/{self.repository}/loops/{self.path.name}"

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

    @contextmanager
    def one_assignment(self) -> Generator[None]:
        """Not the lock of the log: git and its hooks can take minutes."""
        with (self.scratch("") / ".assignment").open("w") as file:
            try:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print("atelier: waits for another assignment", file=sys.stderr)
                fcntl.flock(file, fcntl.LOCK_EX)
            yield

    @contextmanager
    def one_run(self, slice_id: str) -> Generator[None]:
        with (self.scratch("") / f".run-{slice_id}").open("w") as file:
            try:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise AtelierError("another `atelier run` works on it") from None
            yield

    def stage_output(self, output: str) -> Path:
        clean = self.redactor.text(output)
        staged = self.outputs / f".{uuid4()}"
        try:
            self.outputs.mkdir(exist_ok=True)
            staged.write_text(clean, encoding="utf-8")
        except OSError as error:
            if self.outputs.is_dir():
                staged.unlink(missing_ok=True)
            raise AtelierError(f"cannot use {self.outputs}: {error.strerror}") from None
        return staged

    def keep_output(self, event_id: str, staged: Path | None) -> None:
        """A run that died here can have left a file with this id."""
        path = self.outputs / f"{event_id}.txt"
        if staged:
            staged.replace(path)
        else:
            path.unlink(missing_ok=True)

    def drop_output(self, staged: Path) -> None:
        staged.unlink(missing_ok=True)

    @property
    def name(self) -> str:
        return self.path.name

    def keep_evidence(
        self, kind: str, slice_id: str, check: Check, outcome: Outcome
    ) -> Path:
        path = self.path / "evidence" / kind / slice_id / f"{check.id}.txt"
        ended = "stopped" if outcome.exit is None else f"exit {outcome.exit}"
        text = f"$ {check.text}\n{ended}, {outcome.seconds:.1f} s\n\n{outcome.output}"
        self.write(path, self.redactor.text(text))
        return path

    def keep_report(self, path: str, report: Report) -> None:
        self.write(self.path / path, format_report(self.redactor.data(report)))

    def coder_report(self, path: str) -> CoderReport:
        return parse_report(CoderReport, self.read(self.path / path))

    def reviewer_report(self, path: str) -> ReviewerReport:
        return parse_report(ReviewerReport, self.read(self.path / path))

    def scratch(self, slice_id: str) -> Path:
        path = self.path / "scratch" / slice_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def keep_log(self, slice_id: str, name: str, text: str) -> Path:
        path = self.scratch(slice_id) / name
        self.write(path, self.redactor.text(text))
        return path

    def clean(self, slice_id: str) -> None:
        shutil.rmtree(self.path / "scratch" / slice_id, ignore_errors=True)
        yesterday = time.time() - 24 * 3600
        for staged in self.outputs.glob(".*"):
            if staged.stat().st_mtime < yesterday:
                staged.unlink(missing_ok=True)

    @property
    def repository(self) -> str:
        return self.path.parents[1].name

    def write(self, path: Path, text: str) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        except OSError as error:
            raise AtelierError(f"cannot write {path}: {error.strerror}") from None

    def read(self, path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8")
        except OSError as error:
            raise AtelierError(f"cannot read {path}: {error.strerror}") from None
        except UnicodeDecodeError:
            raise AtelierError(f"{path} is not UTF-8 text") from None

    @contextmanager
    def locked(self, mode: str, lock: int) -> Generator[FileIO]:
        """The log without a buffer, so a failed write is known here and not when the file closes."""
        try:
            with FileIO(self.log, mode) as log:
                fcntl.flock(log, lock)
                yield log
        except OSError as error:
            raise AtelierError(f"cannot use {self.log}: {error.strerror}") from None

    def plan(self) -> Plan:
        return parse_plan(self.read(self.path / "plan.md"))

    def parse(self, content: bytes) -> tuple[Event, ...]:
        if content and not content.endswith(b"\n"):
            raise AtelierError(f"{self.log}: the last line is cut; repair it by hand")
        events: dict[str, Event] = {}
        for number, line in enumerate(content.split(b"\n")[:-1], 1):
            try:
                event = decode(line)
                if event.id in events:
                    raise AtelierError(f"{event.id} is already in the file")
            except AtelierError as error:
                raise AtelierError(f"{self.log}:{number}: {error}") from None
            events[event.id] = event
        return tuple(events.values())


def write_all(log: FileIO, content: bytes) -> None:
    while content:
        content = content[log.write(content) :]
