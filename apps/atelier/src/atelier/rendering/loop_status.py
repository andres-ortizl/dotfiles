"""Where a loop is, as JSON and as lines or a table."""

from collections.abc import Iterable, Sequence
from typing import Any

from rich.console import Console
from rich.markup import escape as escape_markup
from rich.table import Table

from atelier.domain.pull_request import counted
from atelier.rendering.pull_requests import uses_colour
from atelier.usecases.track import LoopStatus, SliceStatus

COLUMNS = ("Slice", "Goal", "State", "Round", "PRs", "Next")
STATE_COLOURS = {
    "blocked": "red",
    "stopped": "red",
    "to fix": "yellow",
    "passed": "green",
    "merged": "green",
    "done": "green",
}


def loop_json(status: LoopStatus) -> dict[str, Any]:
    return {
        "finished": status.finished,
        "blockers": list(status.blockers),
        "followups_open": status.followups,
        "notices_open": status.notices,
        "slices": [slice_json(item) for item in status.slices],
    }


def slice_json(item: SliceStatus) -> dict[str, Any]:
    review = item.review
    return {
        "id": item.progress.slice.id,
        "name": item.progress.slice.name,
        "goal": item.progress.slice.text("Goal"),
        "state": item.progress.state,
        "round": item.progress.round,
        "review": {
            "verdict": review.verdict,
            "head": review.head,
            "report": review.report,
        }
        if review
        else None,
        "prs": [str(ref) for ref in item.progress.pull_requests],
        "followups_open": item.followups,
        "next": item.next,
    }


def cells(item: SliceStatus) -> tuple[str, ...]:
    progress = item.progress
    return (
        progress.slice.id,
        progress.slice.text("Goal"),
        progress.state,
        str(progress.round or ""),
        " ".join(map(str, progress.pull_requests)),
        item.next,
    )


def print_loop(name: str, status: LoopStatus) -> None:
    if uses_colour():
        Console().print(loop_table(status))
    else:
        print("\n".join(markdown_table(COLUMNS, map(cells, status.slices))))
    print(f"\n{name}: {summary(status)}")
    for blocker in status.blockers:
        print(f"blocked: {blocker}")


def loop_table(status: LoopStatus) -> Table:
    table = Table(*COLUMNS)
    for item in status.slices:
        row = [escape_markup(cell) for cell in cells(item)]
        if colour := STATE_COLOURS.get(row[2]):
            row[2] = f"[{colour}]{row[2]}[/{colour}]"
        table.add_row(*row)
    return table


def markdown_table(
    columns: Sequence[str], rows: Iterable[Sequence[str]]
) -> Iterable[str]:
    yield f"| {' | '.join(columns)} |"
    yield "|" + "---|" * len(columns)
    for row in rows:
        one_line = (" ".join(cell.split()).replace("|", "\\|") for cell in row)
        yield f"| {' | '.join(one_line)} |"


def summary(status: LoopStatus) -> str:
    if status.finished:
        return "finished"
    states = [item.progress.state for item in status.slices]
    counts = ", ".join(f"{states.count(s)} {s}" for s in dict.fromkeys(states))
    return f"{counts}; {counted(status.followups, 'follow-up')} and {counted(status.notices, 'notice')} open"
