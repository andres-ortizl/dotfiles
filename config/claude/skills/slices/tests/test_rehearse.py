"""`slices rehearse` lints the acceptance commands of a slice and can run them from the repo root."""

import os
import subprocess

import pytest

from conftest import SLICES
from test_log import records


def plan(*acs, immutable="docs/adr", touches=""):
    touches = f"- **Touches:** {touches}\n" if touches else ""
    lines = "\n".join(
        f"  - AC{i}: `{cmd}` -> {expected}" for i, (cmd, expected) in enumerate(acs, 1)
    )
    return f"# e - plan\n\nimmutable_paths: {immutable}\n\n### S1-first-thing: first\n{touches}- **Acceptance:**\n{lines}\n- **Ends in:** a PR\n\n### S2-other-thing: other\n- **Acceptance:**\n  - AC1: `echo hi` -> hi\n"


def loop(tmp_path, *acs, **kw):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "plan.md").write_text(plan(*acs, **kw))
    (tmp_path / "loop.md").write_text(
        "# e - loop\n\n## Slices\n\n| Slice | Status | PR | Run |\n|---|---|---|---|\n| S1-first-thing | todo | | |\n| S2-other-thing | todo | | |\n"
    )
    return tmp_path


def rehearse(loop_dir, *args, cwd=None):
    return subprocess.run(
        [str(SLICES), "rehearse", str(loop_dir), "S1", *args],
        capture_output=True,
        text=True,
        cwd=cwd,
    )


@pytest.mark.parametrize(
    ("command", "expected", "message"),
    [
        ("git grep -n foo origin/dev..HEAD -- src", "no match", "range"),
        ("cd - && make test", "ok", "cd -"),
        ("git grep -n OldName", "no match", "docs/adr"),
        ("git grep -n OldName -- docs", "empty", "docs/adr"),
        ("grep -rn OldName docs/adr", "no output", "docs/adr"),
        ("rg OldName", "0 matches", "docs/adr"),
    ],
)
def test_a_command_that_cannot_work_is_refused_before_anything_is_written(
    tmp_path, command, expected, message
):
    root = loop(tmp_path, (command, expected))
    done = rehearse(root)
    assert done.returncode == 1 and message in done.stderr and "AC1" in done.stderr
    assert not (root / "log.jsonl").exists() and not (root / "evidence").exists()


@pytest.mark.parametrize(
    "command",
    [
        "git grep -n OldName -- src ':!docs/adr'",
        "git grep -n OldName -- src",
        "grep -rn OldName src",
        "git grep -n origin/dev:src OldName",
    ],
)
def test_commands_that_stay_off_immutable_paths_pass(tmp_path, command):
    done = rehearse(loop(tmp_path, (command, "no match")))
    assert done.returncode == 0, done.stderr


def test_a_grep_that_expects_matches_may_cover_the_records(tmp_path):
    assert rehearse(loop(tmp_path, ("git grep -n OldName", "3 lines"))).returncode == 0


def test_a_lint_pass_without_run_writes_no_record(tmp_path):
    root = loop(tmp_path, ("echo hi", "hi"))
    done = rehearse(root)
    assert done.returncode == 0, done.stderr
    assert "no record" in done.stdout and "--run" in done.stdout
    assert not (root / "log.jsonl").exists() and not (root / "evidence").exists()


def test_run_executes_from_the_repo_root_and_writes_the_evidence(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "marker.txt").write_text("here")
    (repo / "sub").mkdir()
    root = loop(
        tmp_path / "loop",
        ("cat marker.txt", "here"),
        ("sh -c 'exit 3'", "fails"),
        ("sleep 5", "slow"),
    )
    done = rehearse(root, "--run", "--timeout", "1", cwd=repo / "sub")
    assert done.returncode == 0, done.stderr
    text = (root / "evidence" / "rehearsal" / "S1-first-thing.txt").read_text()
    assert (
        "$ cat marker.txt\nexit: 0\nhere" in text
        and "$ sh -c 'exit 3'\nexit: 3" in text
        and "exit: timeout" in text
    )
    (rec,) = records(root)
    assert (
        "ran" not in rec and rec["evidence"] == "evidence/rehearsal/S1-first-thing.txt"
    )
    assert rec["exits"] == {"AC1": 0, "AC2": 3, "AC3": None}


def test_the_profile_lists_immutable_paths_too(tmp_path):
    root = loop(
        tmp_path / ".artifacts" / "myrepo" / "loops" / "e",
        ("git grep -n OldName", "no match"),
        immutable="none",
    )
    profile = tmp_path / "profiles" / "myrepo"
    profile.mkdir(parents=True)
    (profile / "main.md").write_text(
        "## Slices\n- immutable_paths: docs/adr, CHANGELOG.md\n"
    )
    env = {**os.environ, "SLICES_PROFILES": str(tmp_path / "profiles")}
    done = subprocess.run(
        [str(SLICES), "rehearse", str(root), "S1"],
        capture_output=True,
        text=True,
        env=env,
    )
    assert done.returncode == 1 and "docs/adr" in done.stderr


@pytest.mark.parametrize(
    ("command", "message"),
    [
        ("no-such-command-here", "exit 127"),
        ("python3 no_such_file.py", "can't open file"),
        ("cat missing.txt", "No such file"),
    ],
)
def test_a_command_that_could_not_run_is_refused_and_recorded_nowhere(
    tmp_path, command, message
):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    root = loop(tmp_path / "loop", ("echo ok", "ok"), (command, "whatever"))
    done = rehearse(root, "--run", cwd=repo)
    assert done.returncode == 1 and "AC2" in done.stderr and message in done.stderr
    assert not (root / "log.jsonl").exists()
    assert "evidence/rehearsal/S1-first-thing.txt" in done.stderr


def test_an_acceptance_line_that_does_not_parse_is_refused(tmp_path):
    root = loop(tmp_path, ("echo hi", "hi"))
    plan_file = root / "plan.md"
    plan_file.write_text(
        plan_file.read_text().replace(
            "- **Ends in:**",
            "  - AC2: `pytest x -q` (new) -> pass\n  - AC3: in `dir`, `make test` -> ok\n- **Ends in:**",
            1,
        )
    )
    done = rehearse(root)
    assert done.returncode == 1 and "AC2" in done.stderr and "AC3" in done.stderr
    assert "does not parse" in done.stderr
    assert not (root / "log.jsonl").exists()


def run_in_repo(tmp_path, files, *acs, touches):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    root = loop(tmp_path / "loop", *acs, touches=touches)
    return root, rehearse(root, "--run", cwd=repo)


@pytest.mark.parametrize(
    "command",
    [
        "python3 scripts/check_new.py",
        "bash scripts/new_gate.sh",
        "cat data/new_fixture.txt",
    ],
)
def test_a_command_that_runs_a_file_the_slice_adds_is_rehearsed(tmp_path, command):
    root, done = run_in_repo(
        tmp_path,
        None,
        ("echo ok", "ok"),
        (command, "exit 0"),
        touches="`src/a.py`, `scripts/check_new.py` (new), `scripts/new_gate.sh` (new), `data/new_fixture.txt` (new)",
    )
    assert done.returncode == 0, done.stderr
    assert records(root)[0]["kind"] == "rehearsal"


def test_a_missing_file_the_slice_does_not_add_is_still_refused(tmp_path):
    root, done = run_in_repo(
        tmp_path,
        None,
        ("python3 scripts/other.py", "exit 0"),
        touches="`scripts/check_new.py` (new)",
    )
    assert done.returncode == 1 and "AC1" in done.stderr
    assert not (root / "log.jsonl").exists()


def test_a_missing_program_is_refused_even_beside_a_new_file(tmp_path):
    root, done = run_in_repo(
        tmp_path,
        None,
        ("cat data/new.txt; nosuchtool-xyz", "exit 0"),
        touches="`data/new.txt` (new)",
    )
    assert done.returncode == 1 and "AC1" in done.stderr
    assert not (root / "log.jsonl").exists()


def test_a_rehearsal_cannot_be_written_by_hand(tmp_path):
    root = loop(tmp_path, ("echo hi", "hi"))
    done = subprocess.run(
        [
            str(SLICES),
            "record",
            str(root),
            "rehearsal",
            "--slice",
            "S1",
            "commands=1",
            "exits={}",
            "evidence=e.txt",
        ],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 1 and "slices rehearse" in done.stderr
    assert not (root / "log.jsonl").exists()


@pytest.mark.parametrize(
    "output",
    [
        "SKILL.md:61:   an exit 126 or 127, `command not found`, or",
        "docs/x.md:3: bash: foo: command not found",
        "tests/test_x.py::test_lookup  key: not found",
    ],
)
def test_data_that_mentions_not_found_is_recorded(tmp_path, output):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    root = loop(tmp_path / "loop", (f"printf '%s\\n' '{output}'", "a line"))
    done = rehearse(root, "--run", cwd=repo)
    assert done.returncode == 0, done.stderr
    assert [r["kind"] for r in records(root)] == ["rehearsal"]


def test_a_criterion_left_to_the_user_is_not_run_and_does_not_refuse(tmp_path):
    root = loop(tmp_path, ("true", "ok"))
    plan_file = root / "plan.md"
    plan_file.write_text(
        plan_file.read_text().replace(
            "- **Ends in:** a PR",
            "  - AC9: the user reads the page -> pending user\n- **Ends in:** a PR",
        )
    )
    done = rehearse(root)
    assert done.returncode == 0, done.stderr
