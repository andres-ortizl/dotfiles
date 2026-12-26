import json
import resource
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from atelier.domain.errors import AtelierError
from atelier.domain.events import (
    EVENT_TYPES,
    Actor,
    AssignmentIssued,
    CommandFinished,
    DecisionMade,
    Draft,
    Event,
    FollowupOpened,
    ItemClosed,
    LoopFinished,
    LoopStarted,
    NoteAdded,
    NoticeRaised,
    PrMerged,
    PrOpened,
    RehearsalFinished,
    ReportRejected,
    ReportSubmitted,
    Result,
    ReviewFinished,
    Scope,
    SliceFinished,
    SliceStopped,
)
from atelier.domain.redaction import Redactor
from atelier.infrastructure.event_format import decode, encode, parse_data
from atelier.infrastructure.loop_folder import LoopFolder
from atelier.usecases.record_events import record_events

NOW = datetime(2026, 12, 25, 10, 30, tzinfo=UTC)
STORED = [
    (
        DecisionMade("a", over="b", why="c", revert="d", revises="L2"),
        {"chosen": "a", "over": "b", "why": "c", "revert": "d", "revises": "L2"},
    ),
    (
        NoticeRaised("a", Scope.TOOLING, fix="b"),
        {"text": "a", "scope": "tooling", "fix": "b"},
    ),
    (FollowupOpened("a", "b.py:1"), {"finding": "a", "location": "b.py:1"}),
    (
        ItemClosed("L1", Result.DUPLICATE, ref="L2", why="c"),
        {"closes": "L1", "result": "dup", "ref": "L2", "why": "c"},
    ),
    (NoteAdded("a", evidence="b"), {"text": "a", "evidence": "b"}),
    (
        CommandFinished("a", "/b", 2, exit=1, seconds=0.5, task="t1"),
        {
            "command": "a",
            "cwd": "/b",
            "output_lines": 2,
            "exit": 1,
            "seconds": 0.5,
            "task": "t1",
        },
    ),
    (LoopStarted("a"), {"approval": "a"}),
    (LoopFinished("a"), {"retro": "a"}),
    (RehearsalFinished("a", {"AC1": 1}), {"checks": "a", "exits": {"AC1": 1}}),
    (
        AssignmentIssued("/a", "b", branch="c", head="d"),
        {"worktree": "/a", "base": "b", "branch": "c", "head": "d"},
    ),
    (
        ReportSubmitted("a", "f", "b", "c", ("AC1",)),
        {"head": "a", "checks": "f", "summary": "b", "report": "c", "passed": ["AC1"]},
    ),
    (
        ReportRejected("a", "f", ("AC1",), ("AC2",)),
        {"head": "a", "checks": "f", "failed": ["AC1"], "passed": ["AC2"]},
    ),
    (
        ReviewFinished("a", "fix", 1, 2, "b"),
        {"head": "a", "verdict": "fix", "must_fix": 1, "should_fix": 2, "report": "b"},
    ),
    (SliceStopped("a", "b", "c"), {"gate": "a", "reason": "b", "report": "c"}),
    (SliceFinished("a"), {"result": "a"}),
    (PrOpened("a"), {"pr": "a"}),
    (PrMerged("a", "b"), {"pr": "a", "commit": "b"}),
]

SAME_ID = (
    encode(Event("L1", NOW, Actor.MAIN, None, NoteAdded("copy")), "/repo/loops/epic")
    + "\n"
)


def note(folder: LoopFolder, text: str):
    draft = Draft(NoteAdded(text), Actor.MAIN, "S1")
    return record_events([draft], folder, lambda: NOW)


@pytest.mark.parametrize(("data", "stored"), STORED)
def test_the_stored_form_of_each_type(data, stored):
    event = Event(f"{data.id_prefix}3", NOW, Actor.CODER, "S1-first", data, "agent1", 2)
    line = encode(event, "/repo/loops/epic")
    assert json.loads(line) == {
        "specversion": "1.0",
        "id": f"{data.id_prefix}3",
        "type": f"dev.atelier.{data.type}",
        "source": "/repo/loops/epic",
        "subject": "S1-first",
        "time": "2026-12-25T10:30:00Z",
        "by": "coder",
        "agent": "agent1",
        "round": 2,
        "data": stored,
    }
    assert decode(line.encode()) == event


def test_every_type_has_its_stored_form_pinned():
    assert {data.type for data, _ in STORED} == set(EVENT_TYPES)


def test_what_is_absent_is_not_stored():
    line = encode(Event("L1", NOW, Actor.USER, None, NoteAdded("a")), "/r/loops/e")
    stored = json.loads(line)
    assert "subject" not in stored and stored["data"] == {"text": "a"}


@pytest.mark.parametrize(
    ("event_type", "values", "message"),
    [
        ("nope", {}, "unknown event type 'nope'; the types are decision.made"),
        ("note.added", {"txt": "a"}, "no field txt; it takes text, evidence"),
        ("note.added", {}, "text: Field required"),
        ("notice.raised", {"text": "a", "scope": "x"}, "scope: Input should be"),
    ],
)
def test_data_that_does_not_fit_its_type_is_refused(event_type, values, message):
    with pytest.raises(AtelierError, match=message):
        parse_data(event_type, values)


def test_events_are_read_back_as_they_were_written(folder):
    # These characters end a line for Python, but not for JSON.
    texts = ["one", "two\nlines", "a\u2028b\x85c", "ñ"]
    written = [event for text in texts for event in note(folder, text)]
    assert list(folder.load().events) == written
    assert folder.source == "/repo/loops/epic"


def test_a_refused_event_leaves_the_file_as_it_was(folder):
    note(folder, "one")
    before = folder.log.read_text()
    drafts = [
        Draft(NoteAdded("two"), Actor.MAIN, "S1"),
        Draft(ItemClosed("L9", Result.FIXED), Actor.MAIN),
    ]
    with pytest.raises(AtelierError, match="no event L9"):
        record_events(drafts, folder, lambda: NOW)
    assert folder.log.read_text() == before


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        ('{"a": 1}\n', r"events.jsonl:2: .*Field required"),
        ("not json\n", r"events.jsonl:2: Invalid JSON"),
        ('{"specversion": "1.0"', "the last line is cut"),
        (SAME_ID, "events.jsonl:2: L1 is already in the file"),
        ("\udcff\n", "events.jsonl:2: Invalid JSON"),
    ],
)
def test_a_damaged_file_is_reported_and_never_extended(folder, damage, message):
    note(folder, "one")
    with folder.log.open("a", errors="surrogateescape") as log:
        log.write(damage)
    before = folder.log.read_bytes()
    for action in (folder.load, lambda: note(folder, "two")):
        with pytest.raises(AtelierError, match=message):
            action()
    assert folder.log.read_bytes() == before


def test_a_write_that_fails_halfway_leaves_nothing(folder):
    note(folder, "one")
    before = folder.log.read_bytes()
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    drafts = [Draft(NoteAdded(text), Actor.MAIN) for text in ("two", "three")]
    # Room for the first event of the batch and a piece of the second.
    resource.setrlimit(resource.RLIMIT_FSIZE, (len(before) * 5 // 2, hard))
    try:
        with pytest.raises(AtelierError, match="cannot use .*events.jsonl: File too"):
            record_events(drafts, folder, lambda: NOW)
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))
    assert folder.log.read_bytes() == before


def test_a_file_that_cannot_be_opened_is_named(folder):
    note(folder, "one")
    folder.log.chmod(0o400)
    with pytest.raises(AtelierError, match="cannot use .*events.jsonl: Permission"):
        note(folder, "two")


def test_a_folder_without_a_plan_is_not_a_loop(tmp_path):
    with pytest.raises(AtelierError, match="has no plan.md"):
        LoopFolder(tmp_path, Redactor())


def test_a_plan_that_cannot_be_read_is_named(folder):
    note(folder, "one")
    plan = folder.path / "plan.md"
    plan.write_bytes(b"\xff")
    with pytest.raises(AtelierError, match="plan.md is not UTF-8"):
        folder.load()
    plan.chmod(0)
    with pytest.raises(AtelierError, match="cannot read .*plan.md: Permission"):
        folder.load()


def test_twenty_processes_write_at_once(folder):
    command = [str(Path(sys.executable).parent / "atelier"), "record", str(folder.path)]
    writers = [
        subprocess.Popen(
            [*command, "note.added", "--slice", "S1", f"text=writer {number}"],
            stdout=subprocess.DEVNULL,
        )
        for number in range(20)
    ]
    assert [writer.wait() for writer in writers] == [0] * 20
    events = folder.load().events
    assert [event.id for event in events] == [f"L{n}" for n in range(1, 21)]
    texts = {event.data.text for event in events if isinstance(event.data, NoteAdded)}
    assert texts == {f"writer {number}" for number in range(20)}


def test_an_id_of_another_kind_is_refused():
    line = encode(Event("C1", NOW, Actor.MAIN, None, NoteAdded("a")), "/r/loops/e")
    with pytest.raises(AtelierError, match="C1 is not an id for note.added"):
        decode(line.encode())
