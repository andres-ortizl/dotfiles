import json
import os
import signal
import sys
from collections.abc import Iterable
from dataclasses import MISSING, asdict, fields
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from typer.exceptions import TyperException

from atelier.domain.errors import AtelierError
from atelier.domain.events import BY_HAND, Actor, Draft
from atelier.domain.pull_request import parse_reference
from atelier.domain.redaction import Redactor, known_secrets
from atelier.domain.report import CoderReport, ReviewerReport
from atelier.infrastructure.agent_runner import ProgramRunner
from atelier.infrastructure.event_format import data_class, encode, parse_data
from atelier.infrastructure.git import GitRepository
from atelier.infrastructure.github import GitHub
from atelier.infrastructure.loop_folder import LoopFolder
from atelier.infrastructure.page_file import read_page
from atelier.infrastructure.python_environment import UvEnvironment
from atelier.infrastructure.report_format import parse_report
from atelier.infrastructure.repository_rules import load_rules, rules_folder
from atelier.infrastructure.role_files import install_roles
from atelier.infrastructure.shell import Bash
from atelier.rendering.assignment import assignment_text
from atelier.rendering.events import entry_line
from atelier.rendering.loop_page import loop_page
from atelier.rendering.loop_status import loop_json, print_loop
from atelier.rendering.page import EXAMPLES, WORDS, page
from atelier.rendering.pull_requests import (
    assessment_json,
    print_assessments,
    pull_requests_page,
)
from atelier.usecases.assign import assign
from atelier.usecases.check_pull_requests import (
    check_pull_requests,
    wait_for_pull_requests,
)
from atelier.usecases.queries import Entry, search_events
from atelier.usecases.record_events import record_events
from atelier.usecases.rehearse import rehearse, slices_to_rehearse
from atelier.usecases.run import Run, run_slices
from atelier.usecases.run_tests_at_commit import run_tests_at_commit
from atelier.usecases.submit import open_task, submit_coder, submit_reviewer
from atelier.usecases.track import land, loop_status, open_pull_requests

EXIT_NOT_READY = 3
AGENT_TIMEOUT = 4 * 3600
STATUS_SCHEMA = 4

HELP = """Runs coding agents of any harness: their roles, loops of slices, and what their pull requests wait for.

A loop is a job with a plan that the user approves. <loop> is its folder,
~/.artifacts/<repo>/loops/<name>/, with the plan in plan.md. A slice is one piece of that plan,
such as S3.

The usual order: rehearse the plan, record loop.started when the user approves it, run the slices
(or assignment and submit, for each agent by hand), record pr.opened for each PR that you open, and
land the slices when their PRs merged. At any moment, status says what comes next, log what
happened, and pr what blocks the PRs.

Without a loop: pr with the PRs, render, run-at-sha and install.
"""

app = typer.Typer(
    add_completion=False,
    rich_markup_mode=None,
    pretty_exceptions_enable=False,
    help=HELP,
)


LoopArgument = Annotated[
    Path, typer.Argument(help="The loop folder, ~/.artifacts/<repo>/loops/<name>")
]


HtmlOption = Annotated[
    Path | None, typer.Option("--html", help="Also write it as a page to this file")
]


def local_time() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")


def write_page(path: Path, html: str) -> None:
    try:
        path.write_text(html, "utf-8")
    except OSError as error:
        raise AtelierError(f"cannot write {path}: {error.strerror}") from None


def own_redactor() -> Redactor:
    return Redactor(known_secrets(os.environ))


def open_loop(path: Path) -> LoopFolder:
    return LoopFolder(path, own_redactor())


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
            raise AtelierError(f"'{item}' is not field=value")
        if name in found:
            raise AtelierError(f"{name} is given twice")
        found[name] = value
    return found


@app.command("install", epilog="Example: atelier install ~/code/dotfiles/config/agents")
def install_command(
    agents: Annotated[
        Path, typer.Argument(help="The folder with roles/ and models.toml")
    ],
) -> None:
    """Write the roles where each harness looks for them.

    It skips a harness that is not on this machine."""
    try:
        written = install_roles(agents.resolve(), Path.home())
    except OSError as error:
        raise AtelierError(str(error)) from None
    for path in written:
        print(path)


@app.command(
    help=f"Add one event to the loop and print it.\n\nThe types and their fields:\n\n{event_types_help()}",
    epilog="Example: atelier record <loop> decision.made --slice S3 chosen=routes over=types why=simpler revert='git revert'",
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
        raise AtelierError(f"{event_type} is never recorded by hand")
    data = parse_data(event_type, parse_fields(items))
    if event_type == "item.closed" and slice_name:
        raise AtelierError(
            "item.closed takes the slice of what it closes; drop --slice"
        )
    if event_type != "item.closed" and not slice_name:
        raise AtelierError("--slice is required; use `plan` for the whole loop")
    draft = Draft(data, by, None if slice_name == "plan" else slice_name)
    (event,) = record_events([draft], open_loop(loop), clock)
    print(entry_line(Entry(event, None)))


@app.command(
    epilog="Example: atelier log <loop> --type decision.made --slice S3",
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
    """Print the events of a loop, oldest first."""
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


SliceArgument = Annotated[
    str, typer.Argument(metavar="SLICE", help="A slice id or its number, such as S3")
]


def clock() -> datetime:
    return datetime.now(UTC)


@app.command("rehearse", epilog="Example: atelier rehearse <loop>")
def rehearse_command(
    loop: LoopArgument,
    names: Annotated[
        list[str] | None,
        typer.Argument(metavar="[SLICE]...", help="Only these; without any, every one"),
    ] = None,
) -> None:
    """Run the checks of the plan before the work starts.

    It finds now the ones that cannot run. Run it in a checkout of the base. A check may fail here; it may not fail to start. The outputs
    are in <loop>/evidence/rehearsal/. The checks marked (paid) and `pending user` do not run.
    """
    folder = open_loop(loop)
    rules = load_rules(rules_folder(), folder.repository)
    refused = []
    for slice_id in slices_to_rehearse(folder.load().plan, names or []):
        try:
            rehearsal = rehearse(
                slice_id,
                GitRepository().top(Path.cwd()),
                loops=folder,
                shell=Bash(own_redactor()),
                clock=clock,
                immutable=rules.immutable_paths,
            )
            print(entry_line(Entry(rehearsal.event, None)), flush=True)
            if rehearsal.passes_already:
                print(
                    f"  warning: every check of {slice_id} that ran already passes before the work,"
                    " so none of them proves it. Add one that fails today, unless a paid one"
                    " does or the slice keeps behaviour.",
                    flush=True,
                )
        except AtelierError as error:
            refused.append(str(error))
    if refused:
        raise AtelierError("\n".join(refused))


class Role(StrEnum):
    CODER = Actor.CODER
    REVIEWER = Actor.REVIEWER


@app.command("assignment", epilog="Example: atelier assignment <loop> S3 --role coder")
def assignment_command(
    loop: LoopArgument,
    slice_name: SliceArgument,
    role: Annotated[Role, typer.Option("--role", help="Who asks")],
    base: Annotated[
        str | None,
        typer.Option(
            "--base", help="The commit to start from; HEAD when it is left out"
        ),
    ] = None,
    here: Annotated[
        bool,
        typer.Option("--here", help="Work in the main checkout, not in a new worktree"),
    ] = False,
) -> None:
    """Prepare the next round of a slice and print the work.

    The agent that does the work runs this. What it prints has the fields of the report and the
    command that hands it in. In a linked worktree it uses that one, on a new branch when --base is not its HEAD. In the main
    checkout it makes a worktree. Later rounds go on in the same place. Asking again for a round
    without a report prints it again.
    """
    work = assign(
        slice_name,
        Actor(role),
        Path.cwd(),
        loops=open_loop(loop),
        repository=GitRepository(),
        clock=clock,
        base=base,
        here=here,
    )
    print(assignment_text(work))


@app.command("submit", epilog="Example: atelier submit <loop> S3 report.json")
def submit_command(
    loop: LoopArgument,
    slice_name: SliceArgument,
    report: Annotated[
        Path, typer.Argument(help="The report, as JSON; `assignment` prints its fields")
    ],
) -> None:
    """Hand in the report of the open assignment of a slice.

    For a coder it runs the checks on the commit first, and refuses the report when one fails. Their
    outputs are in <loop>/evidence/checks/. Checks that passed on the same commit do not run again.
    """
    folder = open_loop(loop)
    task = open_task(folder.load(), slice_name)
    text = folder.read(report)
    places = {"loops": folder, "repository": GitRepository(), "clock": clock}
    if task.role is Actor.CODER:
        coded = parse_report(CoderReport, text)
        events = submit_coder(task, coded, shell=Bash(own_redactor()), **places)
    else:
        events = submit_reviewer(task, parse_report(ReviewerReport, text), **places)
    print(entry_line(Entry(events[0], None)))


@app.command("run", epilog="Example: atelier run <loop> S3 S4")
def run_command(
    loop: LoopArgument,
    names: Annotated[
        list[str] | None,
        typer.Argument(
            metavar="[SLICE]...", help="Only these; else all that can go on"
        ),
    ] = None,
    base: Annotated[
        str | None,
        typer.Option("--base", help="The commit that a slice without work starts from"),
    ] = None,
) -> None:
    """Start the agents of some slices, coder and reviewer in turn.

    Each slice goes on until it passes or waits for the user. The plan says which harness and model each role has: `**Agents:** coder = pi:openai/gpt:high,
    reviewer = claude:opus`. Without that line, [agents] of ~/.config/atelier/<repo>.toml does, and
    then claude. What each agent printed is in <loop>/scratch/<slice>/. Several slices at once get a
    worktree each. A slice whose agent died goes on when you name it.
    """
    folder = open_loop(loop)
    problems = run_slices(
        names or [],
        Run(
            Path.cwd(),
            folder,
            GitRepository(),
            ProgramRunner(
                Bash(own_redactor(), AGENT_TIMEOUT), os.environ.get("SHELL", "bash")
            ),
            clock,
            lambda line: print(line, flush=True),
            load_rules(rules_folder(), folder.repository).agents,
            base,
        ),
    )
    if problems:
        raise AtelierError("\n".join(problems))


@app.command(epilog="Example: atelier status <loop>")
def status(
    loop: LoopArgument,
    as_json: Annotated[
        bool, typer.Option("--json", help="Print JSON instead of the table")
    ] = False,
    check: Annotated[
        bool, typer.Option("--check", help="Exit 3 when the loop is blocked")
    ] = False,
    html: HtmlOption = None,
) -> None:
    """Where each slice of a loop is and what it waits for.

    It reads the events and does not ask GitHub: `atelier pr` does. The page of a loop that nobody approved yet is the tree
    of its plan.
    """
    folder = open_loop(loop)
    found = loop_status(folder.load())
    if html:
        write_page(html, loop_page(folder.name, found, local_time()))
    if as_json:
        print(json.dumps({"schema": STATUS_SCHEMA, **loop_json(found)}, indent=2))
    else:
        print_loop(folder.name, found)
    if check and found.blockers:
        raise typer.Exit(EXIT_NOT_READY)


@app.command(
    epilog="Example: atelier pr <loop>, or atelier pr owner/repo#12 owner/repo#13 --check --wait"
)
def pr(
    targets: Annotated[
        list[str],
        typer.Argument(help="A loop folder, or PRs as URLs or owner/repo#N"),
    ],
    as_json: Annotated[
        bool, typer.Option("--json", help="Print JSON instead of the table")
    ] = False,
    check: Annotated[
        bool, typer.Option("--check", help="Exit 3 when an open PR is not ready")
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
    html: HtmlOption = None,
) -> None:
    """Everything that blocks each PR, from GitHub. For a loop: its open PRs, and how its repository delivers.

    A merged or closed PR has ready false and no blockers. A stale bot score is a note, not a blocker.
    base_moved means commits on the base since the PR's merge base touch a file the PR changes.
    """
    loops = [target for target in targets if (Path(target) / "plan.md").is_file()]
    if loops and len(targets) > 1:
        raise AtelierError("give one loop folder, or only PRs")
    delivery = None
    if loops:
        folder = open_loop(Path(loops[0]))
        delivery = load_rules(rules_folder(), folder.repository).delivery
        refs = open_pull_requests(folder.load())
    else:
        refs = [parse_reference(target) for target in targets]
    host = GitHub()
    found = (
        wait_for_pull_requests(refs, host, timeout=timeout, interval=interval)
        if wait
        else check_pull_requests(refs, host)
    )
    if html:
        write_page(html, pull_requests_page(found, local_time()))
    if as_json:
        data = {
            "schema": STATUS_SCHEMA,
            "prs": [assessment_json(item) for item in found],
        }
        if delivery:
            data["delivery"] = asdict(delivery)
        print(json.dumps(data, indent=2))
    else:
        if delivery:
            print(f"delivery: {delivery}")
        if found:
            print_assessments(found)
        else:
            print("no open PR")
    if check and any(item.pull_request.is_open and not item.ready for item in found):
        raise typer.Exit(EXIT_NOT_READY)


Language = StrEnum("Language", list(WORDS))


@app.command("render", epilog="Example: atelier render data.json page.html")
def render_command(
    data: Annotated[
        Path | None, typer.Argument(help="A JSON list of components")
    ] = None,
    target: Annotated[Path | None, typer.Argument(help="The page to write")] = None,
    language: Annotated[
        Language, typer.Option("--language", help="Of the words that the page adds")
    ] = Language["en"],
    examples: Annotated[
        bool, typer.Option("--examples", help="Print each component, to copy")
    ] = False,
) -> None:
    """Make a page from data, such as a decision or a comparison.

    Also measures of two runs, states of items, a trend, a history or a closing note; --examples prints the data of each one. Give what you want to show, never how. The data chooses the form, such as columns or rows and
    the direction of the bars. A decision always comes first.
    """
    if examples:
        print(EXAMPLES.read_text("utf-8"), end="")
        return
    if not data or not target:
        raise AtelierError("give the data and the page; --examples prints the data")
    if data.resolve() == target.resolve():
        raise AtelierError(f"the page would replace its own data, {data}")
    write_page(target, page(target.stem, read_page(data), language))
    print(target)


@app.command("land", epilog="Example: atelier land <loop>")
def land_command(
    loop: LoopArgument,
    names: Annotated[
        list[str] | None,
        typer.Argument(metavar="[SLICE]...", help="Only these; else all with a PR"),
    ] = None,
) -> None:
    """Close the slices whose PRs merged.

    It asks GitHub first, and removes their scratch files. It does not remove worktrees: `wx rm <branch>` does.
    """
    events, waiting = land(names or [], open_loop(loop), GitHub(), clock)
    for event in events:
        print(entry_line(Entry(event, None)))
    for line in waiting:
        print(f"waits: {line}")


@app.command(
    "run-at-sha",
    epilog="Example: atelier run-at-sha ~/code/repo/.claude/worktrees/my-slice 274e756313 -- cli/tests/test_x.py -q",
)
def run_at_sha(
    worktree: Annotated[Path, typer.Argument(help="The worktree whose test files run")],
    sha: Annotated[str, typer.Argument(help="Commit whose source the tests import")],
    pytest_args: Annotated[
        list[str] | None, typer.Argument(help="Arguments for pytest, after --")
    ] = None,
) -> None:
    """Show that a new test fails on the code of an older commit.

    It runs the worktree's own tests against the source of that commit. Adds a detached worktree at SHA and maps each editable install of the worktree's .venv to the same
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
    # An exception and not a sudden end, so that the checks that run now stop too.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        code = app(
            sys.argv[1:] or ["--help"], prog_name="atelier", standalone_mode=False
        )
    except TyperException as error:
        message = " ".join(error.format_message().split()).rstrip(".")
        context = getattr(error, "ctx", None)
        command = context.command_path if context else "atelier"
        sys.exit(f"atelier: {message}; see `{command} --help`")
    except typer.Abort:
        sys.exit("atelier: aborted")
    except AtelierError as error:
        sys.exit(f"atelier: {error}")
    except Exception as error:  # noqa: BLE001
        sys.exit(f"atelier: unexpected {type(error).__name__}: {error}; report this")
    sys.exit(code or 0)
