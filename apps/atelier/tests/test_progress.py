"""The rules of a loop: what may follow what."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from atelier.domain.errors import AtelierError
from atelier.domain.events import (
    Actor,
    AssignmentIssued,
    CommandFinished,
    DecisionMade,
    Draft,
    EventData,
    FollowupOpened,
    ItemClosed,
    LoopFinished,
    LoopStarted,
    NoteAdded,
    PrMerged,
    PrOpened,
    RehearsalFinished,
    ReportRejected,
    ReportSubmitted,
    Result,
    ReviewFinished,
    SliceFinished,
    SliceStopped,
)
from atelier.domain.loop import Loop
from atelier.domain.plan import Plan, parse_plan

NOW = datetime(2026, 12, 25, 10, tzinfo=UTC)
PLAN = parse_plan("""\
### S1-first: One
- **Goal:** One
- **Acceptance:**
  - AC1: `true` -> pass
### S2-second: Two
- **Goal:** Two
- **Depends on:** S1
- **Ends in:** a PR against main
- **Acceptance:**
  - AC1: `true` -> pass
### S3-third: Three
- **Goal:** Three
- **Acceptance:**
  - AC1: `true` -> pass
""")
JUDGED = parse_plan("""\
### S1-first: One
- **Goal:** One
- **Acceptance:**
  - AC1: `true` -> pass
  - AC2: does it look right -> pending user
""")
ANSWER = DecisionMade("go on")


class Story:
    """A loop told step by step; each step is refused when it breaks a rule."""

    def __init__(self, *, started: bool = True, plan: Plan = PLAN) -> None:
        self.loop = Loop(plan)
        if started:
            self.add(LoopStarted("yes"), by=Actor.USER, slice=None)
            for slice in plan.slices.values():
                self.add(RehearsalFinished(slice.fingerprint, {}), slice=slice.id)

    def add(self, data: EventData, by=Actor.MAIN, slice="S1", round=None) -> None:
        events = self.loop.admit([Draft(data, by, slice, round=round)], NOW)
        self.loop = Loop(self.loop.plan, (*self.loop.events, *events))

    def code(self, round=1, slice="S1", tree="/w") -> None:
        self.add(AssignmentIssued(tree, "base"), Actor.CODER, slice, round)

    def report(self, round=1, slice="S1", head="h") -> None:
        checks = self.loop.progress(slice).slice.fingerprint
        data = ReportSubmitted(head, checks, "done", "r.json")
        self.add(data, Actor.CODER, slice, round)

    def review(self, round=1, slice="S1", head="h", tree="/w") -> None:
        data = AssignmentIssued(tree, "base", head=head)
        self.add(data, Actor.REVIEWER, slice, round)

    def verdict(self, verdict="ship", round=1, slice="S1", head="h") -> None:
        data = ReviewFinished(head, verdict, int(verdict == "fix"), 0, "r.json")
        self.add(data, Actor.REVIEWER, slice, round)

    def whole_round(self, verdict="ship", round=1, slice="S1", tree="/w") -> None:
        self.code(round, slice, tree)
        self.report(round, slice)
        self.review(round, slice, tree=tree)
        self.verdict(verdict, round, slice)

    def state(self, slice="S1") -> str:
        return self.loop.progress(slice).state


@pytest.fixture
def story() -> Story:
    return Story()


def refused(message: str):
    return pytest.raises(AtelierError, match=message)


def test_the_state_follows_the_events(story):
    seen = [story.state()]
    story.code()
    seen.append(story.state())
    story.add(ReportRejected("h", "c", ("AC1",)), Actor.CODER, round=1)
    seen.append(story.state())
    story.report()
    seen.append(story.state())
    story.review()
    seen.append(story.state())
    story.verdict("fix")
    seen.append(story.state())
    story.whole_round(round=2)
    seen.append(story.state())
    story.add(SliceFinished("on the branch"))
    seen.append(story.state())
    assert seen == [
        "todo", "coding", "coding", "to review", "reviewing", "to fix", "passed", "done",
    ]  # fmt: skip


def test_no_work_before_the_user_approves():
    story = Story(started=False)
    with refused("only the user approves"):
        story.add(LoopStarted("yes"), slice=None)
    with refused("has not approved the plan"):
        story.code()


def test_no_work_with_checks_that_nobody_rehearsed(story):
    story.add(RehearsalFinished("other", {}))
    with refused("not rehearsed as they are now"):
        story.code()


def test_a_slice_waits_for_the_ones_that_it_depends_on(story):
    with refused("S2-second depends on S1-first, which is todo"):
        story.code(slice="S2")
    story.whole_round()
    story.code(slice="S2")


def test_the_rounds_go_in_order(story):
    with refused("next round of the coder is 1, not 2"):
        story.code(round=2)
    with refused("a review needs a new report"):
        story.review()
    story.code()
    story.code()
    story.report()
    with refused("the next coder waits for the review"):
        story.code(round=2)
    with refused("coder reported h, not other"):
        story.review(head="other")


def test_a_report_needs_an_open_assignment_and_comes_once(story):
    with refused("no open assignment for the coder, round 1"):
        story.report()
    story.code()
    with refused("no open assignment for the reviewer"):
        story.verdict()
    story.report()
    with refused("no open assignment"):
        story.report()


def test_a_review_is_about_the_commit_of_the_report(story):
    story.code()
    story.report()
    story.review()
    with refused("coder reported h, not other"):
        story.verdict(head="other")


def test_after_three_rounds_the_user_decides(story):
    for round in (1, 2, 3):
        story.whole_round("fix", round)
    assert story.state() == "blocked"
    with refused("3 rounds without a pass"):
        story.code(round=4)
    story.add(ANSWER, Actor.USER)
    assert story.state() == "to fix"
    story.whole_round("fix", 4)


def test_a_pass_gives_new_rounds_for_the_comments_of_the_pr(story):
    story.whole_round("fix", 1)
    story.whole_round("fix", 2)
    story.whole_round("ship", 3)
    story.add(PrOpened("o/r#1"))
    story.whole_round("fix", 4)
    assert story.state() == "to fix"
    story.whole_round("ship", 5)
    assert story.state() == "pr"


def test_a_stop_waits_for_the_answer_of_the_user(story):
    story.code()
    story.add(SliceStopped("a dependency", "needed", "r.json"), Actor.CODER, round=1)
    assert story.state() == "stopped"
    story.add(DecisionMade("x", "y", "z", "w"))
    with refused("stopped for the user"):
        story.code()
    story.add(ANSWER, Actor.USER)
    story.code()


def test_two_slices_do_not_share_a_worktree_while_one_is_at_work(story):
    story.code()
    with refused("S1-first is coding in /w"):
        story.code(slice="S3")
    story.code(slice="S3", tree="/other")
    story = Story()
    story.whole_round()
    story.code(slice="S3")


def test_a_change_to_a_choice_of_the_user_waits_for_them(story):
    story.add(ANSWER, Actor.USER, slice=None)
    (choice,) = [e for e in story.loop.events if e.data == ANSWER]
    change = DecisionMade("no", "yes", "why", "back", revises=choice.id)
    story.add(change, slice=None)
    revision = story.loop.events[-1].id
    with refused(f"{revision} changes a choice of the user"):
        story.code()
    vetoed = Story.__new__(Story)
    vetoed.loop = story.loop
    vetoed.add(ItemClosed(revision, Result.VETOED), Actor.USER, slice=None)
    vetoed.code()
    story.add(DecisionMade("fine", revises=revision), Actor.USER, slice=None)
    story.code()


def test_a_pr_follows_a_pass_and_only_its_pr_merges(story):
    with refused("a PR follows a review"):
        story.add(PrOpened("o/r#1"))
    story.whole_round()
    story.add(PrOpened("o/r#1"))
    with refused("o/r#2 is not a PR of S1-first"):
        story.add(PrMerged("o/r#2", "m"))
    story.add(PrMerged("o/r#1", "m"))
    assert story.state() == "merged"
    with refused("S1-first is merged"):
        story.code(round=2)


def test_who_may_end_a_slice_without_a_pr(story):
    with refused("only the user ends it"):
        story.add(SliceFinished("dropped"))
    story.whole_round()
    story.whole_round(slice="S2")
    with refused("ends in a PR"):
        story.add(SliceFinished("done"), slice="S2")
    story.add(SliceFinished("dropped"), Actor.USER, slice="S2")
    assert story.state("S2") == "done"


def test_the_loop_ends_when_nothing_is_open(story):
    end = LoopFinished("nothing to learn")
    story.add(FollowupOpened("a", "b"))
    followup = story.loop.events[-1].id
    with refused(f"S1-first is todo; .*; {followup} is open"):
        story.add(end, slice=None)
    for slice in PLAN.slices:
        story.add(SliceFinished("dropped"), Actor.USER, slice=slice)
    story.add(ItemClosed(followup, Result.FIXED), slice=None)
    story.add(end, slice=None)
    with refused("nothing follows loop.finished"):
        story.add(NoteAdded("late"))
    story.add(CommandFinished("ls", "/", 0, 0), Actor.CODER)


def test_checks_that_passed_count_only_for_their_commit_and_their_commands(story):
    story.code()
    for checks, passed in ((PLAN.slice("S1").fingerprint, "AC1"), ("old", "AC3")):
        data = ReportRejected("h", checks, ("AC2",), (passed,))
        story.add(data, Actor.CODER, round=1)
    assert story.loop.progress("S1").passed_at("h") == {"AC1"}
    assert story.loop.progress("S1").passed_at("other") == set()


def test_a_report_is_about_the_checks_of_the_plan_as_it_is_now(story):
    story.code()
    old = ReportSubmitted("h", "old", "done", "r.json")
    with refused("the checks of S1-first changed while they ran"):
        story.add(old, Actor.CODER, round=1)
    story.add(RehearsalFinished("other", {}))
    with refused("not rehearsed as they are now"):
        story.report()


def test_nobody_brings_back_a_slice_that_has_ended(story):
    story.code()
    story.add(SliceFinished("not needed"), Actor.USER)
    with refused("no open assignment"):
        story.report()
    assert story.state() == "done"


def test_a_slice_does_not_end_before_the_loop_starts():
    with refused("has not approved the plan"):
        Story(started=False).add(SliceFinished("no"), Actor.USER)


def test_what_the_user_must_judge_has_an_answer_before_the_end():
    story = Story(plan=JUDGED)
    story.whole_round()
    with refused("the user has not judged AC2 of S1-first"):
        story.add(SliceFinished("done"))
    story.add(PrOpened("o/r#1"))
    story.add(PrMerged("https://github.com/o/r/pull/1", "m"))
    with refused("the user has not judged AC2 of S1-first"):
        story.add(LoopFinished("none"), slice=None)
    story.add(DecisionMade("it is fine"), Actor.USER)
    story.add(LoopFinished("none"), slice=None)


def test_one_pr_with_two_names_is_one(story):
    story.whole_round()
    story.add(PrOpened("o/r#1"))
    story.add(PrOpened("https://github.com/o/r/pull/1"))
    assert [str(pr) for pr in story.loop.progress("S1").pull_requests] == ["o/r#1"]


def test_a_notice_of_a_slice_with_an_old_name_can_be_closed(story):
    story.add(FollowupOpened("a", "b"))
    followup = story.loop.events[-1]
    story.loop = Loop(
        JUDGED, (*story.loop.events, replace(followup, id="L99", slice="S9-old"))
    )
    story.add(ItemClosed("L99", Result.FIXED), slice=None)


def test_only_the_user_closes_their_decision(story):
    story.add(ANSWER, Actor.USER)
    choice = story.loop.events[-1].id
    with refused("a decision of the user, and only they close it"):
        story.add(ItemClosed(choice, Result.DROPPED, why="no"), slice=None)
    story.add(ItemClosed(choice, Result.DROPPED, why="no"), Actor.USER, slice=None)


def test_the_choices_of_the_user_are_the_ones_that_still_count(story):
    def choices() -> list[tuple[str, str | None]]:
        found = story.loop.user_choices("S1-first")
        return [(mine.chosen, other and other.chosen) for mine, other in found]

    story.add(DecisionMade("blue"), Actor.USER)
    blue = story.loop.events[-1].id
    story.add(DecisionMade("red", "blue", "why", "back", revises=blue))
    red = story.loop.events[-1].id
    before = story.loop
    story.add(ItemClosed(red, Result.VETOED), Actor.USER, slice=None)
    assert choices() == [("blue", None)]
    story.loop = before
    story.add(DecisionMade("grey", revises=blue), Actor.USER, slice="S2")
    assert choices() == [("blue", None)]
    story.add(DecisionMade("fine", revises=red), Actor.USER)
    assert choices() == [("fine", "red")]


def test_a_fact_about_a_slice_names_it(story):
    with refused("pr.opened needs a slice"):
        story.add(PrOpened("o/r#1"), slice=None)
