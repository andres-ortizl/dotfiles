from conftest import FAILED, HEAD, RUNNING, pull_request
from rich.console import Console

from atelier.domain.pull_request import BotReview, State, assess
from atelier.rendering.pull_requests import (
    assessment_json,
    assessment_line,
    assessment_table,
    print_assessments,
    pull_requests_page,
)

MERGED = pull_request(3, state=State.MERGED, merge_commit="f" * 40)


def test_the_json_of_a_pr():
    pr = pull_request(checks=(RUNNING, FAILED), review=BotReview(4, "b" * 40))
    assert assessment_json(assess(pr)) == {
        "pr": 1,
        "repo": "o/r",
        "url": "https://github.com/o/r/pull/1",
        "state": "open",
        "base": "main",
        "head": HEAD,
        "head_ref": "branch-1",
        "merge_commit": None,
        "ci": {"state": "failed", "failed": ["lint"], "pending": ["test"]},
        "bot": {"score": 4, "reviewed_sha": "b" * 40, "stale": True},
        "open_threads": 0,
        "mergeable": "MERGEABLE",
        "behind": 0,
        "ready": False,
        "blockers": [{"kind": "ci_failed", "detail": "CI failed: lint"}],
        "notes": [
            {"kind": "bot_stale", "detail": "score reviewed bbbbbbbb, not the head"}
        ],
    }


def test_a_line_per_pr():
    stale = assess(pull_request(review=BotReview(4, "b" * 40)))
    assert assessment_line(stale) == (
        "#1 open ->main aaaaaaaa CI ok Greptile 4/5 stale@bbbbbbbb 0 open MERGEABLE 0 behind "
        "READY yes (score reviewed bbbbbbbb, not the head)"
    )
    blocked = assess(pull_request(2, checks=(FAILED,), review=None, behind=None))
    assert assessment_line(blocked) == (
        "#2 open ->main aaaaaaaa CI failed Greptile - 0 open MERGEABLE ? behind "
        "READY no: CI failed: lint; no Greptile score"
    )
    assert assessment_line(assess(MERGED)) == "#3 merged ffffffff"


def test_the_table_holds_open_and_merged_prs():
    console = Console(width=200)
    with console.capture() as capture:
        console.print(assessment_table([assess(pull_request()), assess(MERGED)]))
    _, _, _, first, second, _ = capture.get().splitlines()
    assert first.split()[1:3] == ["#1", "│"] and " yes " in first
    assert "merged" in second and "ffffffff" in second


def test_the_table_is_only_for_a_terminal_with_colour(monkeypatch, capsys):
    ready = [assess(pull_request())]
    print_assessments(ready)
    assert capsys.readouterr().out == assessment_line(ready[0]) + "\n"
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    print_assessments(ready)
    assert "┃" in capsys.readouterr().out
    monkeypatch.setenv("NO_COLOR", "1")
    print_assessments(ready)
    assert capsys.readouterr().out == assessment_line(ready[0]) + "\n"


def test_the_page_has_what_blocks_each_pr():
    failed = pull_request(checks=(FAILED,), head_branch="<b>", open_threads=2)
    page = pull_requests_page([assess(failed), assess(MERGED)], "now")
    assert "CI failed: lint; 2 Greptile threads open" in page and "Merged" in page
    assert "&lt;b&gt;" in page and "</a> <b>" not in page
    assert (
        "<b>1</b> blocked" in page
        and page.count('<th role="rowheader" scope="row">') == 1
    )
    assert "Merged \N{MIDDLE DOT} 1:" in page
    assert "No open PR." in pull_requests_page([], "now")
