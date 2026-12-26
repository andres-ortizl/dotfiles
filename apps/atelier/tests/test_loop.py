from datetime import UTC, datetime

import pytest

from atelier.domain.errors import AtelierError
from atelier.domain.events import (
    Actor,
    DecisionMade,
    Draft,
    EventData,
    FollowupOpened,
    ItemClosed,
    NoteAdded,
    NoticeRaised,
    Result,
    Scope,
)
from atelier.domain.loop import Loop
from atelier.domain.plan import parse_plan

NOW = datetime(2026, 12, 25, 10, tzinfo=UTC)
PLAN = parse_plan("### S1-first: One\n### S2-second: Two\n")
DECISION = DecisionMade("a table", over="a list", why="shorter", revert="git revert")
NOTICE = NoticeRaised("the suite is slow", Scope.REPO)
FOLLOWUP = FollowupOpened("a name is unclear", "a.py:3")


def loop_with(*data: EventData) -> Loop:
    """A loop where the main agent stated each fact about S1."""
    loop = Loop(PLAN)
    drafts = [Draft(item, Actor.MAIN, "S1") for item in data]
    return Loop(PLAN, tuple(loop.admit(drafts, NOW)))


def admit(loop: Loop, data: EventData, by=Actor.MAIN, slice_name="S1"):
    (event,) = loop.admit([Draft(data, by, slice_name)], NOW)
    return event


def test_an_event_gets_the_next_id_the_time_and_the_full_slice_id():
    event = admit(loop_with(NOTICE, FOLLOWUP), DECISION, slice_name="S2")
    assert (event.id, event.time, event.slice) == ("L3", NOW, "S2-second")


def test_a_batch_may_refer_to_itself_and_is_refused_as_a_whole():
    closing = ItemClosed("L1", Result.FIXED)
    loop = Loop(PLAN)
    batch = [Draft(NOTICE, Actor.MAIN), Draft(closing, Actor.MAIN)]
    assert [event.id for event in loop.admit(batch, NOW)] == ["L1", "L2"]
    with pytest.raises(AtelierError, match="already closed by L2"):
        loop.admit([*batch, Draft(closing, Actor.MAIN)], NOW)


def test_a_slice_that_is_not_in_the_plan_is_refused():
    with pytest.raises(AtelierError, match="no slice 'S9'"):
        admit(loop_with(), NOTICE, slice_name="S9")


def test_only_the_user_decides_without_saying_what_else_there_was():
    bare = DecisionMade("a table")
    assert admit(loop_with(), bare, by=Actor.USER).data == bare
    with pytest.raises(AtelierError, match="needs over, why, revert"):
        admit(loop_with(), bare)


def test_a_decision_revises_only_a_decision():
    loop = loop_with(DECISION, NOTICE)
    assert admit(loop, DecisionMade("a list", revises="L1"), by=Actor.USER)
    for target, message in (("L2", "not a decision"), ("L7", "no event L7")):
        with pytest.raises(AtelierError, match=message):
            admit(loop, DecisionMade("a list", revises=target), by=Actor.USER)


@pytest.mark.parametrize("item", [NOTICE, FOLLOWUP])
def test_a_notice_and_a_followup_are_open_until_somebody_closes_them(item):
    loop = loop_with(item)
    assert loop.is_open(loop.events[0])
    closing = admit(loop, ItemClosed("L1", Result.FIXED), slice_name=None)
    assert closing.slice == "S1-first"
    closed = Loop(PLAN, (*loop.events, closing))
    assert not closed.is_open(closed.events[0])
    assert closed.closing_of(closed.events[0]) == closing


@pytest.mark.parametrize(
    ("closing", "message"),
    [
        (ItemClosed("L9", Result.FIXED), "no event L9"),
        (ItemClosed("L3", Result.FIXED), "a note.added, which nobody closes"),
        (ItemClosed("L1", Result.VETOED), "only a decision is vetoed"),
        (ItemClosed("L2", Result.FIXED), "a decision is vetoed or dropped, not fixed"),
        (ItemClosed("L1", Result.USED), "used needs ref"),
        (ItemClosed("L1", Result.DUPLICATE), "dup needs ref"),
        (ItemClosed("L1", Result.ISSUE), "issue needs ref"),
        (ItemClosed("L1", Result.DROPPED), "dropped needs why"),
    ],
)
def test_a_closing_that_makes_no_sense_is_refused(closing, message):
    loop = loop_with(NOTICE, DECISION, NoteAdded("hello"))
    with pytest.raises(AtelierError, match=message):
        admit(loop, closing, slice_name=None)


def test_only_the_user_vetoes_a_decision():
    with pytest.raises(AtelierError, match="only the user vetoes"):
        admit(loop_with(DECISION), ItemClosed("L1", Result.VETOED))
    assert admit(loop_with(DECISION), ItemClosed("L1", Result.VETOED), by=Actor.USER)


@pytest.mark.parametrize(
    ("text", "message"),
    [("  ", "text is empty"), ("\udcff", "text is not valid UTF-8")],
)
def test_a_field_without_readable_text_is_refused(text, message):
    with pytest.raises(AtelierError, match=message):
        NoteAdded(text)
