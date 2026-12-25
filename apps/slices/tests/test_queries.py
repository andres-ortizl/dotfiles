import time
from datetime import UTC, date, datetime

import pytest

from slices.domain.events import Actor, Event, NoteAdded
from slices.domain.loop import Loop
from slices.domain.plan import Plan
from slices.rendering.events import entry_line
from slices.usecases.queries import search_events


@pytest.fixture
def madrid(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Madrid")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_a_day_is_the_local_one_and_since_includes_it(madrid):
    late = datetime(2026, 12, 24, 23, 30, tzinfo=UTC)
    loop = Loop(Plan({}), (Event("L1", late, Actor.MAIN, None, NoteAdded("a")),))
    (entry,) = search_events(loop, since=date(2026, 12, 25))
    assert entry_line(entry) == "- L1 2026-12-25 plan note.added (main): a"
    assert search_events(loop, since=date(2026, 12, 26)) == []
