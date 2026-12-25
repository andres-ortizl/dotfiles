import json
import sys
from pathlib import Path
from typing import Annotated

import typer
from typer.exceptions import TyperException

from slices.domain.errors import SlicesError
from slices.domain.pull_request import parse_reference
from slices.infrastructure.git import GitRepository
from slices.infrastructure.github import GitHub
from slices.infrastructure.python_environment import UvEnvironment
from slices.rendering import assessment_json, print_assessments
from slices.usecases.check_pull_requests import (
    check_pull_requests,
    wait_for_pull_requests,
)
from slices.usecases.run_tests_at_commit import run_tests_at_commit

EXIT_NOT_READY = 3
STATUS_SCHEMA = 3

app = typer.Typer(
    add_completion=False,
    rich_markup_mode=None,
    pretty_exceptions_enable=False,
    help="Pull request status, and tests against another commit's source.",
)


@app.command(epilog="Example: slices status owner/repo#12 owner/repo#13 --check --wait")
def status(
    targets: Annotated[list[str], typer.Argument(help="PR URLs or owner/repo#N")],
    as_json: Annotated[
        bool, typer.Option("--json", help="Print JSON instead of the table")
    ] = False,
    check: Annotated[
        bool, typer.Option("--check", help="Exit 3 when any open PR is not ready")
    ] = False,
    wait: Annotated[
        bool,
        typer.Option(
            "--wait",
            help="Poll until no PR has ci_pending, bot_missing or mergeable_unknown",
        ),
    ] = False,
    timeout: Annotated[
        int, typer.Option("--timeout", help="Seconds --wait polls before it exits 1")
    ] = 1800,
    interval: Annotated[
        int, typer.Option("--interval", help="Seconds between --wait polls")
    ] = 60,
) -> None:
    """One result per PR: state, CI, review bot, threads, mergeability and every blocker.

    A merged or closed PR has ready false and no blockers. A stale bot score is a note, not a blocker.
    base_moved means commits on the base since the PR's merge base touch a file the PR changes.
    """
    refs = [parse_reference(target) for target in targets]
    host = GitHub()
    if wait:
        assessments = wait_for_pull_requests(
            refs, host, timeout=timeout, interval=interval
        )
    else:
        assessments = check_pull_requests(refs, host)
    if as_json:
        prs = [assessment_json(assessment) for assessment in assessments]
        print(json.dumps({"schema": STATUS_SCHEMA, "prs": prs}, indent=2))
    else:
        print_assessments(assessments)
    if check and any(a.pull_request.is_open and not a.ready for a in assessments):
        raise typer.Exit(EXIT_NOT_READY)


@app.command(
    "run-at-sha",
    epilog="Example: slices run-at-sha ~/code/repo/.claude/worktrees/my-slice 274e756313 -- cli/tests/test_x.py -q",
)
def run_at_sha(
    worktree: Annotated[Path, typer.Argument(help="The worktree whose test files run")],
    sha: Annotated[str, typer.Argument(help="Commit whose source the tests import")],
    pytest_args: Annotated[
        list[str] | None, typer.Argument(help="Arguments for pytest, after --")
    ] = None,
) -> None:
    """Run the worktree's own tests against another commit's source, so a new test fails at the parent commit.

    Adds a detached worktree at SHA and maps each editable install of the worktree's .venv to the same
    path there. It runs the venv's pytest with those paths first and without the venv's own .pth files,
    then removes the detached worktree. Exits with pytest's code.
    """
    code = run_tests_at_commit(
        worktree.expanduser().resolve(),
        sha,
        pytest_args or [],
        repository=GitRepository(),
        python=UvEnvironment(),
        report=lambda line: print(f"run-at-sha: {line}", flush=True),
    )
    raise typer.Exit(code)


def main() -> None:
    """Every failure is one line on stderr, because an agent reads it."""
    try:
        code = app(
            sys.argv[1:] or ["--help"], prog_name="slices", standalone_mode=False
        )
    except TyperException as error:
        message = " ".join(error.format_message().split()).rstrip(".")
        context = getattr(error, "ctx", None)
        command = context.command_path if context else "slices"
        sys.exit(f"slices: {message}; see `{command} --help`")
    except typer.Abort:
        sys.exit("slices: aborted")
    except SlicesError as error:
        sys.exit(f"slices: {error}")
    except Exception as error:  # noqa: BLE001
        sys.exit(f"slices: unexpected {type(error).__name__}: {error}; report this")
    sys.exit(code or 0)
