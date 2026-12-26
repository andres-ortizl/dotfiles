"""What `gh` prints becomes the facts of a PR."""

import pytest
from conftest import HEAD, ref

from atelier.domain.pull_request import (
    BaseMovement,
    BotReview,
    CheckOutcome,
    CiState,
    Mergeable,
    State,
    UnknownMovement,
)
from atelier.infrastructure.github import GitHub, read_check, run_gh
from atelier.ports import HostError

BOT = {"login": "greptile-apps[bot]"}
VIEW = {
    "state": "OPEN",
    "isDraft": False,
    "baseRefName": "main",
    "headRefName": "branch-1",
    "headRefOid": HEAD,
    "mergeable": "MERGEABLE",
    "mergeCommit": None,
    "statusCheckRollup": [
        {"name": "test", "status": "COMPLETED", "conclusion": "SUCCESS"}
    ],
}


def comment(body: str, user: dict = BOT) -> dict:
    return {"user": user, "body": body}


def threads(*authors: str, resolved: bool = False, after: str | None = None) -> dict:
    nodes = [
        {"isResolved": resolved, "comments": {"nodes": [{"author": {"login": a}}]}}
        for a in authors
    ]
    page = {"hasNextPage": bool(after), "endCursor": after}
    found = {"reviewThreads": {"pageInfo": page, "nodes": nodes}}
    return {"data": {"repository": {"pullRequest": found}}}


def test_a_gh_that_does_not_answer_is_a_failure(tmp_path, monkeypatch):
    program = tmp_path / "gh"
    program.write_text("#!/bin/sh\nexec sleep 30\n")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    with pytest.raises(HostError, match="gave no answer in 0.2 s"):
        run_gh("pr", "view", timeout=0.2)


class Gh:
    """Answers a command by the first key it contains; an exception is raised."""

    def __init__(self) -> None:
        self.slept: list[float] = []
        self.answers = {
            "--json mergeable": {"mergeable": "MERGEABLE"},
            "pr view": VIEW,
            "issues/1/comments": [[]],
            "after=": threads(),
            "graphql": threads(),
            f"compare/main...{HEAD}": {
                "behind_by": 0,
                "merge_base_commit": {"sha": "m1"},
            },
            "compare/m1...main": {"ahead_by": 0},
            "pulls/1/files": [[{"filename": "a.py"}], [{"filename": "b.py"}]],
        }

    def __call__(self, *arguments: str):
        line = " ".join(arguments)
        if "--json" in arguments and arguments[-1] == "mergeable":
            return self.answers["--json mergeable"]
        answer = next(
            out for key, out in self.answers.items() if key in line and key[0] != "-"
        )
        if isinstance(answer, Exception):
            raise answer
        return answer

    def fetch(self):
        return GitHub(self, self.slept.append).fetch(ref(1))


@pytest.fixture
def gh() -> Gh:
    return Gh()


def test_an_open_pr(gh):
    pr = gh.fetch()
    assert (pr.state, pr.base, pr.head, pr.head_branch) == (
        State.OPEN,
        "main",
        HEAD,
        "branch-1",
    )
    assert pr.ci is CiState.OK and pr.mergeable is Mergeable.YES
    assert pr.review is None and pr.open_threads == 0
    assert pr.behind == 0 and pr.base_movement is None


def test_a_merged_pr_asks_nothing_else(gh):
    merged = {**VIEW, "state": "MERGED", "mergeCommit": {"oid": "f" * 40}}
    gh.answers = {"pr view": merged}
    pr = gh.fetch()
    assert pr.state is State.MERGED and pr.merge_commit == "f" * 40


@pytest.mark.parametrize(
    ("entry", "outcome"),
    [
        ({"status": "COMPLETED", "conclusion": "SUCCESS"}, CheckOutcome.GREEN),
        ({"status": "COMPLETED", "conclusion": "NEUTRAL"}, CheckOutcome.GREEN),
        ({"status": "COMPLETED", "conclusion": "SKIPPED"}, CheckOutcome.GREEN),
        ({"status": "COMPLETED", "conclusion": "STALE"}, CheckOutcome.FAILED),
        ({"status": "COMPLETED", "conclusion": "ACTION_REQUIRED"}, CheckOutcome.FAILED),
        ({"status": "QUEUED", "conclusion": ""}, CheckOutcome.PENDING),
        ({"context": "legacy", "state": "SUCCESS"}, CheckOutcome.GREEN),
        ({"context": "legacy", "state": "FAILURE"}, CheckOutcome.FAILED),
        ({"context": "legacy", "state": "ERROR"}, CheckOutcome.FAILED),
        ({"context": "required", "state": "EXPECTED"}, CheckOutcome.PENDING),
    ],
)
def test_only_a_known_good_check_is_green(entry, outcome):
    assert read_check(entry).outcome is outcome


def test_the_review_is_the_last_comment_of_the_bot(gh):
    commit = f"https://github.com/o/r/commit/{HEAD}"
    gh.answers["issues/1/comments"] = [
        [comment("Confidence Score: 2/5")],
        [
            comment(f"Confidence Score: 4/5\nLast reviewed commit: [x]({commit})"),
            comment("Confidence Score: 1/5", {"login": "a-human"}),
        ],
    ]
    assert gh.fetch().review == BotReview(4, HEAD)


def test_open_threads_are_the_unresolved_ones_of_the_bot_on_every_page(gh):
    gh.answers["graphql"] = threads("greptile-apps", "a-human", after="c1")
    gh.answers["after=c1"] = threads("greptile-apps")
    # The key of the second page has to match before the one of the first.
    gh.answers = {"after=c1": gh.answers.pop("after=c1"), **gh.answers}
    assert gh.fetch().open_threads == 2
    gh.answers["after=c1"] = threads("greptile-apps", resolved=True)
    assert gh.fetch().open_threads == 1


def test_what_the_base_changed_since_the_pr_left_it(gh):
    gh.answers[f"compare/main...{HEAD}"]["behind_by"] = 2
    gh.answers["compare/m1...main"] = {"ahead_by": 2, "files": [{"filename": "b.py"}]}
    pr = gh.fetch()
    assert pr.behind == 2
    assert pr.base_movement == BaseMovement(2, frozenset({"b.py"}))
    assert pr.files == {"a.py", "b.py"}


def test_a_file_list_that_github_cut_is_unknown(gh):
    files = [{"filename": f"{i}.py"} for i in range(300)]
    gh.answers["compare/m1...main"] = {"ahead_by": 5, "files": files}
    moved = gh.fetch().base_movement
    assert isinstance(moved, UnknownMovement) and moved.commits == 5


@pytest.mark.parametrize(
    "call", [f"compare/main...{HEAD}", "compare/m1...main", "pulls/1/files"]
)
def test_a_comparison_that_fails_is_unknown(gh, call):
    gh.answers["compare/m1...main"] = {"ahead_by": 1, "files": [{"filename": "a.py"}]}
    gh.answers[call] = HostError("gh failed", "HTTP 502")
    assert gh.fetch().base_movement == UnknownMovement("HTTP 502")


@pytest.mark.parametrize("second", ["MERGEABLE", "UNKNOWN"])
def test_mergeable_unknown_is_asked_once_more(gh, second):
    gh.answers["pr view"] = {**VIEW, "mergeable": "UNKNOWN"}
    gh.answers["--json mergeable"] = {"mergeable": second}
    assert gh.fetch().mergeable == second
    assert len(gh.slept) == 1


def test_a_long_lived_branch_is_the_default_one_or_a_protected_one(gh):
    gh.answers = {
        "repo view": {"defaultBranchRef": {"name": "main"}},
        "branches/release": {"protected": True},
        "branches/feature": {"protected": False},
        "branches/gone": HostError("gh failed", "HTTP 404"),
    }
    host = GitHub(gh)
    branches = ("main", "release", "feature", "gone")
    found = [host.is_long_lived("o/r", branch) for branch in branches]
    assert found == [True, True, False, False]


def test_the_parent_is_an_open_pr_before_a_closed_one(gh):
    closed, still_open = (
        {"number": 1, "state": "CLOSED"},
        {"number": 2, "state": "OPEN"},
    )
    host = GitHub(gh)
    gh.answers = {"pr list --repo o/r --head b --state all ": [closed, still_open]}
    parent = host.parent_from("o/r", "b")
    assert parent and (parent.ref, parent.state) == (ref(2), State.OPEN)
    gh.answers = {"pr list": [closed]}
    parent = host.parent_from("o/r", "b")
    assert parent and parent.state is State.CLOSED
    gh.answers = {"pr list": []}
    assert host.parent_from("o/r", "b") is None
