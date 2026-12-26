"""Where a loop is, from its events and a host in memory."""

import json
import os

import pytest
from conftest import MemoryHost, pull_request
from test_progress import ANSWER, PLAN, Story

from atelier.domain.delivery import Delivery, Mode
from atelier.domain.errors import AtelierError
from atelier.domain.events import (
    Actor,
    DecisionMade,
    FollowupOpened,
    PrMerged,
    PrOpened,
    RehearsalFinished,
    SliceStopped,
)
from atelier.domain.loop import Loop
from atelier.domain.plan import parse_plan
from atelier.domain.pull_request import State
from atelier.infrastructure.repository_rules import load_rules
from atelier.rendering.loop_status import loop_json, loop_page, print_loop
from atelier.usecases.check_pull_requests import check_pull_requests
from atelier.usecases.track import LoopStatus, land, loop_status

TWO_PRS = parse_plan("""\
### S1-first: One
- **Goal:** One
- **Ends in:** a PR against main
- **Acceptance:**
  - AC1: `true` -> pass
### S2-second: Two
- **Goal:** Two
- **Ends in:** a PR against main
- **Acceptance:**
  - AC1: `true` -> pass
""")


def status(story: Story, *prs) -> LoopStatus:
    return loop_status(
        story.loop, lambda refs: check_pull_requests(refs, MemoryHost(prs))
    )


def steps(story: Story, *prs) -> list[str]:
    return [item.next for item in status(story, *prs).slices]


@pytest.fixture
def story() -> Story:
    return Story()


def test_each_slice_says_what_it_waits_for(story):
    assert steps(Story(started=False)) == ["waits for the approval of the user"] * 3
    assert steps(story) == [
        "give it to a coder",
        "S2-second depends on S1-first, which is todo",
        "give it to a coder",
    ]
    story.code()
    assert steps(story)[0] == "the coder works on it"
    story.report()
    assert steps(story)[0] == "give it to a reviewer"
    story.review()
    assert steps(story)[0] == "the reviewer works on it"
    story.verdict()
    assert steps(story)[0] == "record slice.finished"
    story.code(slice="S3")
    story.add(SliceStopped("a", "b", "r.json"), Actor.CODER, "S3", 1)
    assert "stopped for the user" in steps(story)[2]


def test_a_slice_with_a_pr_waits_for_what_blocks_it(story):
    story.whole_round()
    story.whole_round(slice="S2")
    assert steps(story)[1] == "open its PR as `delivery` says and record pr.opened"
    story.add(PrOpened("o/r#1"), slice="S2")
    assert steps(story, pull_request(1))[1] == "ready to merge"
    assert (
        steps(story, pull_request(1, open_threads=2))[1] == "#1 2 Greptile threads open"
    )
    merged = pull_request(1, state=State.MERGED, merge_commit="m")
    assert steps(story, merged)[1] == "merged: run `atelier land`"


def test_no_pr_opens_before_every_slice_with_one_has_passed(story):
    story.loop = Loop(TWO_PRS, story.loop.events[:1])
    for slice in ("S1", "S2"):
        fingerprint = story.loop.plan.slice(slice).fingerprint
        story.add(RehearsalFinished(fingerprint, {}), slice=slice)
    story.whole_round()
    assert steps(story)[0] == "its PR waits for S2-second"
    story.whole_round(slice="S2")
    assert steps(story) == ["open its PR as `delivery` says and record pr.opened"] * 2
    story.add(PrOpened("o/r#1"))
    story.whole_round("fix", round=2)
    assert steps(story, pull_request(1))[1].startswith("open its PR")


def test_a_loop_without_prs_does_not_promise_them(story, capsys):
    story.loop = Loop(TWO_PRS, story.loop.events[:1])
    print_loop("epic", status(story), Delivery())
    assert "delivery: one PR per slice" in capsys.readouterr().out
    plan = parse_plan("### S1-first: One\n- **Ends in:** a branch\n")
    print_loop("epic", loop_status(Loop(plan), lambda refs: []), Delivery())
    assert (
        "delivery: no PR, each slice ends as the plan says" in capsys.readouterr().out
    )


def test_a_question_for_the_user_waits_until_they_answer():
    story = Story()
    text = "### S1-first: One\n- **Goal:** One\n- **Acceptance:**\n  - AC1: nice? -> pending user\n"
    story.loop = Loop(parse_plan(text), story.loop.events[:1])
    slice = story.loop.plan.slice("S1")
    story.add(RehearsalFinished(slice.fingerprint, {}))
    story.whole_round()
    assert steps(story) == ["the user judges AC1; record the answer as a decision.made"]
    story.add(ANSWER, Actor.USER)
    assert steps(story) == ["record slice.finished"]


def test_the_loop_counts_what_is_open_and_says_what_blocks_it(story):
    story.add(FollowupOpened("a", "b"))
    story.add(ANSWER, Actor.USER, slice=None)
    choice = story.loop.events[-1].id
    story.add(DecisionMade("a", "b", "c", "d", revises=choice), slice=None)
    found = status(story)
    assert (found.followups, found.notices, found.slices[0].followups) == (1, 0, 1)
    assert "changes a choice of the user" in found.blockers[0]


def test_one_pr_with_the_work_of_two_slices_is_there_once(story):
    for slice in ("S1", "S3"):
        story.whole_round(slice=slice)
        story.add(PrOpened("o/r#1"), slice=slice)
    found = status(story, pull_request(1))
    assert len(found.pull_requests) == 1
    data = loop_json(found, Delivery())
    assert len(data["prs"]) == 1 and data["slices"][2]["prs"] == ["o/r#1"]
    json.dumps(data)


def test_the_views_hold_text_that_looks_like_markup(story, capsys):
    plan = parse_plan("### S1-first: One\n- **Goal:** a | b [red] <script>\n")
    found = loop_status(Loop(plan), lambda refs: [])
    print_loop("epic", found, Delivery())
    assert "| S1-first | a \\| b [red] <script> | todo |" in capsys.readouterr().out
    page = loop_page("epic", found, Delivery(), "now")
    assert "&lt;script&gt;" in page and "<script>" not in page


def test_only_a_merged_pr_lands(story, folder, now):
    (folder.path / "plan.md").write_text(
        "### S1-first: One\n### S2-second: Two\n### S3-third: Three\n"
    )
    for slice in ("S1", "S3"):
        story.whole_round(slice=slice)
        story.add(PrOpened(f"o/r#{slice[1]}"), slice=slice)
    folder.extend(lambda _: story.loop.events)
    scratch = folder.scratch("S1-first")
    stale = folder.stage_output("left by a dead process")
    os.utime(stale, (0, 0))
    host = MemoryHost(
        [pull_request(1, state=State.MERGED, merge_commit="m1"), pull_request(3)]
    )
    events, waiting = land([], folder, host, lambda: now)
    assert [event.data for event in events] == [PrMerged("o/r#1", "m1")]
    assert waiting == ["S3-third: #3 is open"]
    assert folder.load().progress("S1").state == "merged"
    assert not scratch.exists() and not stale.exists()
    assert land(["S1"], folder, host, lambda: now)[1] == [
        "S1-first is merged, so it has no PR to land"
    ]


def test_a_repository_says_how_it_delivers(tmp_path):
    assert load_rules(tmp_path, "r").delivery == Delivery()
    (tmp_path / "r.toml").write_text(
        'immutable_paths = ["docs"]\n[delivery]\nmode = "single"\nreason = "small CI"\n'
    )
    rules = load_rules(tmp_path, "r")
    assert rules.delivery == Delivery(Mode.SINGLE, reason="small CI")
    assert rules.immutable_paths == ("docs",)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("mode = ", "is not TOML"),
        ('[delivery]\nmode = "both"', "delivery.mode: Input should be"),
        ('[delivery]\nmode = "single"', "needs a reason"),
        ("[delivery]\nmax_pr = 3", "delivery.max_pr: Unexpected"),
    ],
)
def test_rules_with_a_mistake_are_refused(tmp_path, text, message):
    (tmp_path / "r.toml").write_text(text)
    with pytest.raises(AtelierError, match=message):
        load_rules(tmp_path, "r")


def test_status_of_a_loop_with_the_command(loop_path, atelier, tmp_path):
    page = tmp_path / "page.html"
    code, out, _ = atelier("status", str(loop_path), "--check", "--html", str(page))
    assert code == 3 and "blocked: the user has not approved the plan" in out
    assert page.read_text().startswith("<!doctype html>")
    data = json.loads(atelier("status", str(loop_path), "--json")[1])
    assert [item["state"] for item in data["slices"]] == ["todo", "todo"]
    assert atelier("land", str(loop_path)) == (0, "", "")


def test_the_plan_of_the_story_has_no_problems():
    assert [slice.problems for slice in PLAN.slices.values()] == [(), (), ()]
