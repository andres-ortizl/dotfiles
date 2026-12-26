import pytest
from conftest import FAILED, GREEN, HEAD, RUNNING, pull_request, ref

from atelier.domain.errors import AtelierError
from atelier.domain.pull_request import (
    BaseMovement,
    BotReview,
    Mergeable,
    State,
    UnknownMovement,
    assess,
    parse_reference,
)

OLD = "b" * 40


def test_a_pr_with_nothing_against_it_is_ready():
    assessment = assess(pull_request())
    assert assessment.ready and not assessment.blockers and not assessment.notes


@pytest.mark.parametrize(
    ("facts", "kind", "detail"),
    [
        ({"draft": True}, "draft", "the PR is a draft"),
        ({"checks": ()}, "ci_pending", "no CI checks yet"),
        ({"checks": (GREEN, RUNNING)}, "ci_pending", "1 CI check pending"),
        ({"checks": (RUNNING, FAILED, FAILED)}, "ci_failed", "CI failed: lint"),
        ({"review": None}, "bot_missing", "no Greptile score"),
        ({"review": BotReview(3, HEAD)}, "bot_below_threshold", "Greptile score 3/5"),
        ({"open_threads": 2}, "open_threads", "2 Greptile threads open"),
        ({"mergeable": Mergeable.CONFLICTING}, "conflict", "mergeable CONFLICTING"),
        ({"mergeable": Mergeable.UNKNOWN}, "mergeable_unknown", "mergeable UNKNOWN"),
    ],
)
def test_each_fact_that_blocks(facts, kind, detail):
    assessment = assess(pull_request(**facts))
    assert [(b.kind, b.detail) for b in assessment.blockers] == [(kind, detail)]
    assert not assessment.ready


def test_every_blocker_is_listed_in_a_fixed_order():
    pr = pull_request(
        draft=True,
        checks=(FAILED,),
        review=None,
        open_threads=1,
        mergeable=Mergeable.CONFLICTING,
        base_movement=UnknownMovement("no answer"),
    )
    assert [blocker.kind for blocker in assess(pr).blockers] == [
        "draft",
        "ci_failed",
        "bot_missing",
        "open_threads",
        "conflict",
        "base_moved",
    ]


def test_a_good_score_on_an_older_commit_is_a_note():
    assessment = assess(pull_request(review=BotReview(4, OLD)))
    assert assessment.ready
    (note,) = assessment.notes
    assert note.detail == "score reviewed bbbbbbbb, not the head"


def test_the_base_blocks_only_when_it_touched_a_file_of_the_pr():
    moved = BaseMovement(2, frozenset({"a.py", "b.py"}))
    (blocker,) = assess(
        pull_request(base_movement=moved, files=frozenset({"b.py", "z.py"}))
    ).blockers
    assert blocker.kind == "base_moved"
    assert blocker.data == {"commits": 2, "files": ["b.py"]}
    other = pull_request(base_movement=moved, files=frozenset({"z.py"}))
    assert assess(other).ready


def test_a_base_that_nobody_can_compare_blocks():
    (blocker,) = assess(
        pull_request(base_movement=UnknownMovement("too many files", 5))
    ).blockers
    assert blocker.detail == "unknown: too many files"
    assert blocker.data == {"commits": 5, "files": None}


@pytest.mark.parametrize("state", [State.MERGED, State.CLOSED])
def test_a_pr_that_is_not_open_is_neither_ready_nor_blocked(state):
    assessment = assess(pull_request(state=state, draft=True, checks=(FAILED,)))
    assert not assessment.ready and not assessment.blockers


@pytest.mark.parametrize("text", ["o/r#7", "https://github.com/o/r/pull/7/files"])
def test_a_reference_is_a_url_or_a_short_form(text):
    assert parse_reference(text) == ref(7)


def test_any_other_reference_is_refused():
    with pytest.raises(AtelierError, match="not a PR reference: 7"):
        parse_reference("7")
