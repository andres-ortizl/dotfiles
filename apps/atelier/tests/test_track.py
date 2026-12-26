"""Where a loop is, from its events and a host in memory."""

import json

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
from atelier.domain.pull_request import State, parse_reference
from atelier.infrastructure.repository_rules import load_rules
from atelier.rendering.loop_page import loop_page
from atelier.rendering.loop_status import loop_json, print_loop
from atelier.usecases.track import land, loop_status, open_pull_requests

OPEN_THE_PR = "open its PR and record pr.opened: `atelier pr` says how"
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


def steps(story: Story) -> list[str]:
    return [item.next for item in loop_status(story.loop).slices]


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


def test_a_slice_with_a_pr_points_at_the_command_for_prs(story):
    story.whole_round()
    story.whole_round(slice="S2")
    assert steps(story)[1] == OPEN_THE_PR
    story.add(PrOpened("o/r#1"), slice="S2")
    assert steps(story)[1] == "its PR is open: `atelier pr` says what blocks it"


def test_no_pr_opens_before_every_slice_with_one_has_passed(story):
    story.loop = Loop(TWO_PRS, story.loop.events[:1])
    for slice in ("S1", "S2"):
        fingerprint = story.loop.plan.slice(slice).fingerprint
        story.add(RehearsalFinished(fingerprint, {}), slice=slice)
    story.whole_round()
    assert steps(story)[0] == "its PR waits for S2-second"
    story.whole_round(slice="S2")
    assert steps(story) == [OPEN_THE_PR] * 2
    story.add(PrOpened("o/r#1"))
    story.whole_round("fix", round=2)
    assert steps(story)[1] == OPEN_THE_PR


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
    found = loop_status(story.loop)
    assert (found.followups, found.notices, found.slices[0].followups) == (1, 0, 1)
    assert "changes a choice of the user" in found.blockers[0]


def test_one_pr_with_the_work_of_two_slices_is_there_once(story):
    for slice in ("S1", "S3"):
        story.whole_round(slice=slice)
        story.add(PrOpened("o/r#1"), slice=slice)
    assert open_pull_requests(story.loop) == [parse_reference("o/r#1")]
    data = json.loads(json.dumps(loop_json(loop_status(story.loop))))
    assert data["slices"][2]["prs"] == ["o/r#1"]
    story.add(PrMerged("o/r#1", "m"))
    story.add(PrMerged("o/r#1", "m"), slice="S3")
    assert open_pull_requests(story.loop) == []


def test_the_views_hold_text_that_looks_like_markup(story, capsys):
    plan = parse_plan("### S1-first: One\n- **Goal:** a | b [red] <script>\n")
    found = loop_status(Loop(plan))
    print_loop("epic", found)
    assert "| S1-first | a \\| b [red] <script> | todo |" in capsys.readouterr().out
    page = loop_page("epic", found, "now")
    assert "&lt;script&gt;" in page and "<script>" not in page


def test_a_page_asks_the_user_what_only_they_can_answer(story):
    def page() -> str:
        return loop_page("epic", loop_status(story.loop), "now")

    story.code()
    story.add(SliceStopped("Keep the old name?", "b", "c"), Actor.CODER, round=1)
    assert page().count("Your decision") == 1 and "Keep the old name?" in page()
    story.add(ANSWER, Actor.USER)
    assert "Your decision" not in page() and "at-loop" in page()


def test_a_page_folds_what_is_over_and_starts_with_what_the_user_must_do(story):
    story.whole_round(slice="S1")
    story.add(PrOpened("o/r#1"), slice="S1")
    story.add(PrMerged("o/r#1", "m1"), slice="S1")
    story.code(slice="S3")
    story.add(SliceStopped("Use `x`?", "b", "c"), Actor.CODER, slice="S3", round=1)
    page = loop_page("epic", loop_status(story.loop), "now")
    assert "<b>1</b> for you" in page and "Use <code>x</code>?" in page
    order = [page.index(f'"at-id">{name}<') for name in ("S3", "S2")]
    assert order == sorted(order) and '"at-id">S1<' not in page
    assert "Merged \N{MIDDLE DOT} 1:</strong> S1 " in page and "#1</p>" in page


def test_only_a_merged_pr_lands(story, folder, now):
    (folder.path / "plan.md").write_text(
        "### S1-first: One\n### S2-second: Two\n### S3-third: Three\n"
    )
    for slice in ("S1", "S3"):
        story.whole_round(slice=slice)
        story.add(PrOpened(f"o/r#{slice[1]}"), slice=slice)
    folder.extend(lambda _: story.loop.events)
    scratch = folder.scratch("S1-first")
    host = MemoryHost(
        [pull_request(1, state=State.MERGED, merge_commit="m1"), pull_request(3)]
    )
    events, waiting = land([], folder, host, lambda: now)
    assert [event.data for event in events] == [PrMerged("o/r#1", "m1")]
    assert waiting == ["S3-third: #3 is open"]
    assert folder.load().progress("S1").state == "merged"
    assert not scratch.exists()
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
    code, out, _ = atelier("pr", str(loop_path))
    assert (code, out) == (
        0,
        "delivery: one PR per slice, at most 10 open\nno open PR\n",
    )
    data = json.loads(atelier("pr", str(loop_path), "--json")[1])
    assert data["prs"] == [] and data["delivery"]["mode"] == "stack"
    assert atelier("land", str(loop_path)) == (0, "", "")


def test_the_plan_of_the_story_has_no_problems():
    assert [slice.problems for slice in PLAN.slices.values()] == [(), (), ()]
