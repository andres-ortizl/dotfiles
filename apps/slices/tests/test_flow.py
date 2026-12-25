"""One slice from the plan to its pass, with the real commands, git and shell."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from project import commit, git, write

from slices.domain.report import CoderReport, ReviewerReport
from slices.infrastructure.git import GitRepository
from slices.infrastructure.report_format import parse_report
from slices.infrastructure.shell import Bash

PLAN = """\
**Locked decisions:** plain text

### S1-hello: Say hello
- **Goal:** The file says hello
- **Constraints:** none
- **Touches:** `hello.txt` (new), `tests/test_hello.py` (new)
- **Acceptance:**
  - AC1: `cat hello.txt | tail -1` -> pass: it is there
  - AC2: `grep -r goodbye hello.txt` -> no output
  - AC3: does it read well -> pending user
"""


@pytest.fixture
def repo(tmp_path) -> Path:
    root = tmp_path / "work/repo"
    root.mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    write(root / "README", "hi\n")
    commit(root, "first")
    git(root, "worktree", "add", "-q", "-b", "mine", str(tmp_path / "work/tree"))
    return root


def example(text: str) -> dict:
    (found,) = re.findall(r"```json\n(.*?)```", text, re.DOTALL)
    return json.loads(found)


def test_a_slice_from_the_plan_to_its_pass(repo, tmp_path, slices, monkeypatch):
    tree = repo.parent / "tree"
    monkeypatch.chdir(tree)
    path = tmp_path / "artifacts/loops/greeting"
    write(path / "plan.md", PLAN)
    loop = str(path)

    def run(*arguments: str) -> str:
        code, out, err = slices(*arguments)
        assert code == 0, err
        return out

    assert "AC1 exit 1, AC2 exit 2" in run("rehearse", loop)
    run(
        "record", loop, "loop.started", "--slice", "plan", "--by", "user", "approval=ok"
    )
    text = run("assignment", loop, "S1", "--role", "coder")
    assert text.startswith(f"Assignment: S1-hello, coder, round 1, loop {path}\n")
    assert f"{tree} (you are in it" in text and "$" not in text

    write(tree / "hello.txt", "hello\n")
    write(tree / "tests/test_hello.py", "")
    head = commit(tree, "hello")
    # The example in the text is a report that `submit` takes, but for its facts.
    report: dict[str, Any] = {**example(text), "head": head}
    parse_report(CoderReport, json.dumps(report))
    file = tmp_path / "coder.json"
    write(file, json.dumps(report))
    code, _, err = slices("submit", loop, "S1", str(file))
    assert code == 1 and "tests/test_hello.py is new" in err
    report["tests"][0]["file"] = "tests/test_hello.py"
    write(file, json.dumps(report))
    assert "report.submitted" in run("submit", loop, "S1", str(file))

    text = run("assignment", loop, "S1", "--role", "reviewer")
    assert f"git diff {git(repo, 'rev-parse', 'HEAD')} {head}" in text
    review = {**example(text), "head": head}
    assert parse_report(ReviewerReport, json.dumps(review)).verdict == "fix"
    write(file, json.dumps(review))
    assert "review.finished" in run("submit", loop, "S1", str(file))

    text = run("assignment", loop, "S1", "--role", "coder")
    assert "coder, round 2" in text
    assert "### 1. [P1] A short name for the problem" in text


def test_a_report_with_an_unknown_field_is_refused():
    with pytest.raises(Exception, match="acceptance: Unexpected"):
        parse_report(CoderReport, '{"summary":"a","not_checked":"b","acceptance":[]}')


def test_git_answers_about_a_worktree(repo):
    tree = repo.parent / "tree"
    git_repository = GitRepository()
    base = git(repo, "rev-parse", "HEAD")
    write(tree / "sub/an odd ñame.txt", "x")
    assert git_repository.changes(tree) == ["sub/"]
    head = commit(tree, "second")
    write(tree / "README", "changed\n")
    assert git_repository.changes(tree) == ["README"]
    assert git_repository.is_linked(tree) and not git_repository.is_linked(repo)
    assert git_repository.added_files(tree, base, head) == ["sub/an odd ñame.txt"]
    assert git_repository.contains(tree, base, head)
    assert not git_repository.contains(tree, head, base)
    assert git_repository.top(tree / "sub") == tree.resolve()


def test_the_shell_tells_how_a_command_ended(tmp_path):
    outcome = Bash().run("echo out; echo err >&2; exit 3", tmp_path)
    assert (outcome.exit, outcome.output) == (3, "out\nerr\n")
    assert Bash().run("false | cat", tmp_path).exit == 1


def test_a_command_that_takes_too_long_is_stopped_with_its_children(tmp_path):
    outcome = Bash(0.2).run("echo first; sleep 30 & sleep 30", tmp_path)
    assert (outcome.exit, outcome.output) == (None, "first\n") and outcome.seconds < 5
