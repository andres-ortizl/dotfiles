"""The whole command, with a `gh` that is a shell script."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from slices.cli import main
from slices.domain.events import Actor, CommandFinished, Draft
from slices.domain.redaction import Redactor
from slices.infrastructure.loop_folder import LoopFolder
from slices.usecases.record_events import record_events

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


@pytest.fixture
def loop(loop_path, slices) -> str:
    """A loop with a decision, a closed notice and an open follow-up."""
    path = str(loop_path)
    for arguments in (
        ("decision.made", "--slice", "S1", "--by", "user", "chosen=a=b"),
        ("notice.raised", "--slice", "plan", "text=slow", "scope=repo", "fix=cache"),
        ("item.closed", "closes=L2", "result=dropped", "why=rare"),
        ("followup.opened", "--slice", "S2", "finding=a name", "location=a.py:3"),
    ):
        assert slices("record", path, *arguments)[0] == 0
    return path


def test_log_prints_a_line_per_event(loop, slices):
    lines = slices("log", loop)[1].splitlines()
    days = {line.split()[2] for line in lines}
    assert len(days) == 1
    assert [line.replace(days.copy().pop(), "DAY") for line in lines] == [
        "- L1 DAY S1-first decision.made (user): a=b",
        "- L2 DAY plan notice.raised (main): [repo] slow -> cache [dropped by L3]",
        "- L3 DAY plan item.closed (main): closes L2: dropped rare",
        "- L4 DAY S2-second followup.opened (main): a name (a.py:3)",
    ]


@pytest.mark.parametrize(
    ("filters", "ids"),
    [
        (["--type", "decision.made"], ["L1"]),
        (["--slice", "S2"], ["L4"]),
        (["--id", "L3"], ["L3"]),
        (["--open"], ["L4"]),
        (["--since", "2020-01-01"], ["L1", "L2", "L3", "L4"]),
        (["--since", "2999-01-01"], []),
        (["--type", "notice.raised", "--open"], []),
    ],
)
def test_log_filters(loop, slices, filters, ids):
    _, out, _ = slices("log", loop, "--json", *filters)
    assert [json.loads(line)["id"] for line in out.splitlines()] == ids


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["note.added", "text=a"], "--slice is required"),
        (
            ["item.closed", "--slice", "plan", "closes=L4", "result=fixed"],
            "drop --slice",
        ),
        (["note.added", "--slice", "S1", "text"], "'text' is not field=value"),
        (["note.added", "--slice", "S1", "text=a", "text=b"], "text is given twice"),
    ],
)
def test_record_refuses_what_it_cannot_read(loop, slices, arguments, message):
    code, _, err = slices("record", loop, *arguments)
    assert code == 1 and message in err


def test_log_refuses_a_filter_that_can_match_nothing(loop, slices):
    assert "unknown event type" in slices("log", loop, "--type", "signal")[2]
    assert "no event L99" in slices("log", loop, "--id", "L99")[2]


def test_commands_have_their_own_view(loop, slices):
    folder = LoopFolder(Path(loop), Redactor())
    runs = [
        ("make test", 2, Actor.CODER, 12.34),
        ("rg nothing", None, Actor.REVIEWER, None),
    ]
    drafts = [
        Draft(CommandFinished(command, "/r", 3, code, seconds), by, "S1", "a1", 2)
        for command, code, by, seconds in runs
    ]
    drafts.append(Draft(CommandFinished("ls", "/r", 0, 0), Actor.CODER, "S2", "a2", 1))
    record_events(drafts, folder, lambda: datetime(2026, 12, 25, 12, tzinfo=UTC))

    lines = slices("commands", loop, "--slice", "S1")[1].splitlines()
    assert [line.partition("S1-first ")[2] for line in lines] == [
        "coder round 2: exit 2, 12.3 s, 3 lines: make test",
        "reviewer round 2: no exit code, 3 lines: rg nothing",
    ]
    for filters, ids in (
        (["--failed"], ["C1", "C2"]),
        (["--by", "coder"], ["C1", "C3"]),
        (["--text", "ls"], ["C3"]),
    ):
        _, out, _ = slices("commands", loop, "--json", *filters)
        assert [json.loads(line)["id"] for line in out.splitlines()] == ids

    assert "command.finished" not in slices("log", loop)[1]
    assert "- C1 " in slices("log", loop, "--id", "C1")[1]
    assert slices("log", loop, "--type", "command.finished")[1].count("\n") == 3


def test_nobody_records_a_command_by_hand(loop, slices):
    fields = ("command=true", "cwd=/r", "output_lines=0", "exit=0")
    code, _, err = slices("record", loop, "command.finished", "--slice", "S1", *fields)
    assert code == 1 and "by a hook" in err
    assert "command.finished" not in slices("record", "--help")[1]


def test_record_help_lists_the_types_with_their_fields(slices):
    out = slices("record", "--help")[1]
    assert "decision.made: chosen [over] [why] [revert] [revises]" in out
    assert "notice.raised: text scope [fix]" in out


def test_help(slices):
    assert "run-at-sha" in slices()[1]
    for command in ("record", "log", "commands", "status", "run-at-sha"):
        code, out, _ = slices(command, "--help")
        assert code == 0 and out.count("Example:") == 1
