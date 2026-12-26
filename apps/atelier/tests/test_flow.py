"""One slice from the plan to its pass, with the real commands, git and shell."""

import json
import os
import re
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from project import commit, git, write

from atelier.domain.errors import AtelierError
from atelier.domain.events import (
    Actor,
    AssignmentIssued,
    Draft,
    LoopStarted,
    RehearsalFinished,
)
from atelier.domain.redaction import Redactor
from atelier.domain.report import CoderReport, ReviewerReport
from atelier.infrastructure.git import GitRepository, run
from atelier.infrastructure.loop_folder import LoopFolder
from atelier.infrastructure.report_format import parse_report
from atelier.infrastructure.shell import Bash
from atelier.usecases.assign import assign
from atelier.usecases.record_events import record_events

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
TWO = """\
### S1-a: A
- **Goal:** a
- **Acceptance:**
  - AC1: `true` -> pass
### S2-b: B
- **Goal:** b
- **Acceptance:**
  - AC1: `true` -> pass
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


def test_a_rehearsal_warns_when_every_check_passes_already(
    repo, tmp_path, atelier, monkeypatch
):
    monkeypatch.chdir(repo)
    path = tmp_path / "loops/greeting"
    write(
        path / "plan.md",
        "### S1-a: A\n- **Goal:** A\n- **Acceptance:**\n  - AC1: `true` -> pass\n",
    )
    code, out, _ = atelier("rehearse", str(path))
    assert code == 0 and "every check of S1-a that ran already passes" in out


def test_a_slice_from_the_plan_to_its_pass(repo, tmp_path, atelier, monkeypatch):
    tree = repo.parent / "tree"
    monkeypatch.chdir(tree)
    path = tmp_path / "artifacts/loops/greeting"
    write(path / "plan.md", PLAN)
    loop = str(path)

    def run(*arguments: str) -> str:
        code, out, err = atelier(*arguments)
        assert code == 0, err
        return out

    rehearsed = run("rehearse", loop)
    assert "AC1 exit 1, AC2 exit 2" in rehearsed and "already passes" not in rehearsed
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
    code, _, err = atelier("submit", loop, "S1", str(file))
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
    outcome = Bash(Redactor()).run("echo out; echo err >&2; exit 3", tmp_path)
    assert (outcome.exit, outcome.output) == (3, "out\nerr\n")
    assert Bash(Redactor()).run("false | cat", tmp_path).exit == 1


def test_a_command_that_takes_too_long_is_stopped_with_its_children(tmp_path):
    outcome = Bash(Redactor(), 0.2).run("echo first; sleep 30 & sleep 30", tmp_path)
    assert (outcome.exit, outcome.output) == (None, "first\n") and outcome.seconds < 5


def test_a_program_that_hangs_or_asks_does_not_hold_the_agent(tmp_path):
    with pytest.raises(AtelierError, match="did not end in 0.2 s"):
        run(["sleep", "30"], tmp_path, timeout=0.2)
    assert run(["cat"], tmp_path, timeout=5) == ""


def test_who_waits_for_another_assignment_is_told(tmp_path, capfd):
    loops = new_loop(tmp_path)
    with ThreadPoolExecutor() as pool:
        with loops.one_assignment():
            second = pool.submit(lambda: loops.one_assignment().__enter__())
            deadline = time.monotonic() + 5
            said = ""
            while "waits" not in said and time.monotonic() < deadline:
                said += capfd.readouterr().err
                time.sleep(0.01)
        second.result(timeout=5)
    assert "waits for another assignment" in said


def test_a_check_leaves_nothing_behind(tmp_path):
    Bash(Redactor()).run("sleep 30 >/dev/null 2>&1 & echo $! >| pid", tmp_path)
    pid = int((tmp_path / "pid").read_text())
    for _ in range(100):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.01)
    pytest.fail("the child still runs")


def test_the_output_of_a_check_has_no_secrets(tmp_path):
    secret = "ghp_" + "a1" * 15
    assert secret not in Bash(Redactor()).run(f"echo {secret}", tmp_path).output


def new_loop(tmp_path: Path) -> LoopFolder:
    path = tmp_path / "artifacts/loops/epic"
    write(path / "plan.md", TWO)
    loops = LoopFolder(path, Redactor())
    drafts = [Draft(LoopStarted("yes"), Actor.USER)]
    drafts += [
        Draft(RehearsalFinished(slice.fingerprint, {}), Actor.MAIN, slice.id)
        for slice in loops.load().plan.slices.values()
    ]
    record_events(drafts, loops, lambda: datetime.now(UTC))
    return loops


def ask(slice: str, folder: Path, loops: LoopFolder, **options) -> AssignmentIssued:
    work = assign(
        slice,
        Actor.CODER,
        folder,
        loops=loops,
        repository=GitRepository(),
        clock=lambda: datetime.now(UTC),
        **options,
    )
    return work.issued


def test_another_base_starts_a_branch_in_a_linked_worktree(repo, tmp_path):
    tree, loops = repo.parent / "tree", new_loop(tmp_path)
    write(repo / "README", "more\n")
    head = commit(repo, "second")
    issued = ask("S1", tree, loops, base=head)
    assert issued == AssignmentIssued(str(tree.resolve()), head, "atelier/epic-S1-a")
    assert git(tree, "rev-parse", "HEAD") == head
    assert git(tree, "branch", "--show-current") == issued.branch


def test_a_branch_that_is_there_already_does_not_move(repo, tmp_path):
    """One without work is of a process that died, so it is taken."""
    git(repo, "branch", "atelier/epic-S1-a")
    write(repo / "README", "more\n")
    base = commit(repo, "second")
    with pytest.raises(AtelierError, match="already exists"):
        ask("S1", repo.parent / "tree", new_loop(tmp_path), base=base)
    git(repo, "branch", "-f", "atelier/epic-S1-a", base)
    issued = ask("S1", repo.parent / "tree", new_loop(tmp_path / "2"), base=base)
    assert issued.branch == "atelier/epic-S1-a"


@pytest.mark.skipif(not shutil.which("wt"), reason="needs wt")
def test_from_the_main_checkout_a_slice_gets_its_worktree_and_gets_it_back(
    repo, tmp_path
):
    loops = new_loop(tmp_path)
    first = ask("S1", repo, loops)
    assert first.branch == "atelier/epic-S1-a" and Path(first.worktree) != repo
    assert git(Path(first.worktree), "branch", "--show-current") == first.branch
    git(repo, "worktree", "remove", first.worktree)
    assert ask("S1", repo, loops) == first
    assert Path(first.worktree).is_dir()
