import json
import os
import sys
from collections.abc import Iterable
from dataclasses import MISSING, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
from typer.exceptions import TyperException

from slices.domain.errors import SlicesError
from slices.domain.events import BY_HAND, Actor, Draft
from slices.domain.pull_request import parse_reference
from slices.domain.redaction import Redactor, known_secrets
from slices.infrastructure.event_format import data_class, encode, parse_data
from slices.infrastructure.git import GitRepository
from slices.infrastructure.github import GitHub
from slices.infrastructure.loop_folder import LoopFolder
from slices.infrastructure.python_environment import UvEnvironment
from slices.rendering.events import command_line, entry_line
from slices.rendering.pull_requests import assessment_json, print_assessments
from slices.usecases.check_pull_requests import (
    check_pull_requests,
    wait_for_pull_requests,
)
from slices.usecases.queries import Entry, search_commands, search_events
from slices.usecases.record_events import record_events
from slices.usecases.run_tests_at_commit import run_tests_at_commit

EXIT_NOT_READY = 3
STATUS_SCHEMA = 3

app = typer.Typer(
    add_completion=False,
    rich_markup_mode=None,
    pretty_exceptions_enable=False,
    help="The facts of a loop, pull request status, and tests against another commit's source.",
)


LoopArgument = Annotated[Path, typer.Argument(help="The loop folder")]


def open_loop(path: Path) -> LoopFolder:
    return LoopFolder(path, Redactor(known_secrets(os.environ)))


def event_types_help() -> str:
    """The types and fields that `record` takes; brackets mark what may be left out."""
    lines = []
    for name, shape in BY_HAND.items():
        words = [
            field.name if field.default is MISSING else f"[{field.name}]"
            for field in fields(shape)
        ]
        lines.append(f"{name}: {' '.join(words)}")
    return "\n\n".join(lines)


def parse_fields(items: Iterable[str]) -> dict[str, str]:
    found = {}
    for item in items:
        name, separator, value = item.partition("=")
        if not separator:
            raise SlicesError(f"'{item}' is not field=value")
        if name in found:
            raise SlicesError(f"{name} is given twice")
        found[name] = value
    return found


@app.command(
    help=f"Add one event to the loop and print it.\n\nThe types and their fields:\n\n{event_types_help()}",
    epilog="Example: slices record <loop> decision.made --slice S3 chosen=routes over=types why=simpler revert='git revert'",
)
def record(
    loop: LoopArgument,
    event_type: Annotated[str, typer.Argument(metavar="TYPE", help="An event type")],
    items: Annotated[
        list[str], typer.Argument(metavar="FIELD=VALUE...", help="The event's data")
    ],
    slice_name: Annotated[
        str | None,
        typer.Option(
            "--slice",
            help="A slice id, its number (S3), or `plan` for the whole loop; not for item.closed",
        ),
    ] = None,
    by: Annotated[Actor, typer.Option("--by", help="Who states the fact")] = Actor.MAIN,
) -> None:
    if data_class(event_type).type not in BY_HAND:
        raise SlicesError(f"{event_type} is recorded by a hook, never by hand")
    data = parse_data(event_type, parse_fields(items))
    if event_type == "item.closed" and slice_name:
        raise SlicesError("item.closed takes the slice of what it closes; drop --slice")
    if event_type != "item.closed" and not slice_name:
        raise SlicesError("--slice is required; use `plan` for the whole loop")
    draft = Draft(data, by, None if slice_name == "plan" else slice_name)
    (event,) = record_events([draft], open_loop(loop), lambda: datetime.now(UTC))
    print(entry_line(Entry(event, None)))


@app.command(
    epilog="Example: slices log <loop> --type decision.made --slice S3",
)
def log(
    loop: LoopArgument,
    event_type: Annotated[
        str | None, typer.Option("--type", help="Only this event type")
    ] = None,
    slice_name: Annotated[
        str | None, typer.Option("--slice", help="Only this slice (id or number)")
    ] = None,
    event_id: Annotated[
        str | None, typer.Option("--id", help="Only this event, such as L12")
    ] = None,
    since: Annotated[
        datetime | None,
        typer.Option("--since", formats=["%Y-%m-%d"], help="Only from this day on"),
    ] = None,
    only_open: Annotated[
        bool, typer.Option("--open", help="Only notices and follow-ups nobody closed")
    ] = False,
    as_json: Annotated[
        bool, typer.Option("--json", help="Print the events as JSON, one per line")
    ] = False,
) -> None:
    """Print the events of a loop, oldest first, without the commands: `slices commands` has them."""
    if event_type:
        data_class(event_type)
    folder = open_loop(loop)
    entries = search_events(
        folder.load(),
        event_id=event_id,
        event_type=event_type,
        slice_name=slice_name,
        since=since.date() if since else None,
        only_open=only_open,
    )
    for entry in entries:
        print(encode(entry.event, folder.source) if as_json else entry_line(entry))


@app.command(epilog="Example: slices commands <loop> --slice S3 --failed")
def commands(
    loop: LoopArgument,
    slice_name: Annotated[
        str | None, typer.Option("--slice", help="Only this slice (id or number)")
    ] = None,
    by: Annotated[
        Actor | None, typer.Option("--by", help="Only the agents with this role")
    ] = None,
    text: Annotated[
        str | None, typer.Option("--text", help="Only commands that contain this text")
    ] = None,
    failed: Annotated[
        bool, typer.Option("--failed", help="Only an exit code that is not 0, or none")
    ] = False,
    as_json: Annotated[
        bool, typer.Option("--json", help="Print the events as JSON, one per line")
    ] = False,
) -> None:
    """Print the shell commands that the agents ran, oldest first.

    The output of C12 is in <loop>/outputs/C12.txt. --failed also gives a `grep` that found nothing,
    because its exit code is 1.
    """
    folder = open_loop(loop)
    found = search_commands(
        folder.load(), slice_name=slice_name, by=by, text=text, only_failed=failed
    )
    for event in found:
        print(encode(event, folder.source) if as_json else command_line(event))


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
