"""The whole command, with a `gh` that is a shell script."""

import json
from pathlib import Path

import pytest

from slices.cli import main

HEAD = "a" * 40


@pytest.fixture
def gh(tmp_path: Path, monkeypatch):
    """Installs a `gh` that runs the given shell lines."""

    def install(script: str) -> None:
        path = tmp_path / "gh"
        path.write_text(f"#!/bin/sh\n{script}\n")
        path.chmod(0o755)
        monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")

    return install


@pytest.fixture
def slices(monkeypatch, capfd):
    def run(*arguments: str) -> tuple[int, str, str]:
        monkeypatch.setattr("sys.argv", ["slices", *arguments])
        with pytest.raises(SystemExit) as stop:
            main()
        out, err = capfd.readouterr()
        # Python prints a text code on stderr and exits 1; pytest catches it before that.
        code = stop.value.code
        return (1, out, err + code) if isinstance(code, str) else (code or 0, out, err)

    return run


def view(state: str) -> str:
    facts = {
        "state": state,
        "isDraft": False,
        "baseRefName": "main",
        "headRefName": "b",
        "headRefOid": HEAD,
        "mergeable": "MERGEABLE",
        "mergeCommit": None,
        "statusCheckRollup": [],
    }
    return f"echo '{json.dumps(facts)}'"


OPEN = f"""case "$*" in
  "pr view"*) {view("OPEN")} ;;
  *graphql*) echo '{{"data":{{"repository":{{"pullRequest":{{"reviewThreads":{{"pageInfo":{{"hasNextPage":false}},"nodes":[]}}}}}}}}}}' ;;
  *comments*) echo '[[]]' ;;
  "repo view"*) echo '{{"defaultBranchRef":{{"name":"main"}}}}' ;;
  *compare/main*) echo '{{"behind_by":0,"merge_base_commit":{{"sha":"m1"}}}}' ;;
  *compare/m1*) echo '{{"ahead_by":0}}' ;;
esac"""


def test_status_prints_json(gh, slices):
    gh(OPEN)
    code, out, _ = slices("status", "--json", "o/r#1")
    data = json.loads(out)
    assert code == 0 and set(data) == {"schema", "prs"} and data["schema"] == 3
    (pr,) = data["prs"]
    assert [b["kind"] for b in pr["blockers"]] == ["ci_pending", "bot_missing"]


def test_check_exits_3_only_for_an_open_pr_that_is_not_ready(gh, slices):
    gh(OPEN)
    assert slices("status", "o/r#1")[0] == 0
    assert slices("status", "--check", "o/r#1")[0] == 3
    gh(view("MERGED"))
    assert slices("status", "--check", "o/r#1")[0] == 0


@pytest.mark.parametrize(
    ("script", "message"),
    [
        ("echo 'HTTP 401' >&2; exit 1", "`gh pr view 1` failed (HTTP 401)"),
        ("echo 'not json'", "unexpected JSONDecodeError"),
    ],
)
def test_a_failure_is_one_line(gh, slices, script, message):
    gh(script)
    code, out, err = slices("status", "o/r#1")
    assert code == 1 and not out
    assert err.startswith("slices: ") and message in err and "\n" not in err


@pytest.mark.parametrize(
    ("arguments", "hint"),
    [
        (["status"], "slices status --help"),
        (["nope"], "slices --help"),
        (["status", "o/r#1", "--nope"], "slices status --help"),
    ],
)
def test_a_usage_error_is_one_line_that_names_the_command(slices, arguments, hint):
    code, _, err = slices(*arguments)
    assert code == 1 and err.startswith("slices: ")
    assert err.endswith(f"see `{hint}`") and "\n" not in err


def test_wait_gives_up_at_the_timeout(gh, slices):
    gh(OPEN)
    code, _, err = slices("status", "--wait", "--timeout", "0", "o/r#1")
    assert code == 1 and "timed out after 0s" in err


def test_run_at_sha_exits_with_the_code_of_pytest(project, slices):
    arguments = ("--", "-q", "-p", "no:cacheprovider")
    code, out, _ = slices("run-at-sha", str(project.root), project.parent, *arguments)
    assert code == 1 and "3 failed" in out
    assert f"run-at-sha: {project.root}/flat -> " in out
    code, out, _ = slices("run-at-sha", str(project.root), project.head, *arguments)
    assert code == 0 and "3 passed" in out


def test_run_at_sha_runs_the_tests_of_the_worktree_that_it_is_told_to(project, slices):
    # The file is not committed, so only the worktree has it.
    new = project.root / "tests/test_new.py"
    new.write_text("def test_new():\n    import mypkg\n\n    assert mypkg.V == 2\n")
    try:
        chosen = ("--", "-q", "-p", "no:cacheprovider", "tests/test_new.py")
        code, out, _ = slices("run-at-sha", str(project.root), project.parent, *chosen)
    finally:
        new.unlink()
    assert code == 1 and "1 failed" in out


def test_help(slices):
    assert "run-at-sha" in slices()[1]
    for command in ("status", "run-at-sha"):
        code, out, _ = slices(command, "--help")
        assert code == 0 and out.count("Example:") == 1
