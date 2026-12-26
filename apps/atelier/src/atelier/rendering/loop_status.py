"""Where a loop is: as JSON, as lines or a table, and as a page."""

from collections.abc import Iterable, Sequence
from html import escape
from importlib.resources import files
from string import Template
from typing import Any

from rich.console import Console
from rich.markup import escape as escape_markup
from rich.table import Table

from atelier.domain.delivery import Delivery
from atelier.rendering.pull_requests import assessment_json, uses_colour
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


def loop_json(status: LoopStatus, delivery: Delivery) -> dict[str, Any]:
    return {
        "delivery": {
            "mode": delivery.mode,
            "max_prs": delivery.max_prs,
            "reason": delivery.reason,
            "bot": delivery.bot,
        },
        "finished": status.finished,
        "blockers": list(status.blockers),
        "followups_open": status.followups,
        "notices_open": status.notices,
        "slices": [slice_json(item) for item in status.slices],
        "prs": [assessment_json(item) for item in status.pull_requests],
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


def print_loop(name: str, status: LoopStatus, delivery: Delivery) -> None:
    if uses_colour():
        Console().print(loop_table(status))
    else:
        print("\n".join(markdown_table(COLUMNS, map(cells, status.slices))))
    print(f"\n{name}: {summary(status)}\ndelivery: {delivery_line(status, delivery)}")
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
    return f"{counts}; {status.followups} follow-ups and {status.notices} notices open"


def delivery_line(status: LoopStatus, delivery: Delivery) -> str:
    if any(item.progress.slice.ends_in_pr for item in status.slices):
        return str(delivery)
    return "no PR, each slice ends as the plan says"


def loop_page(name: str, status: LoopStatus, delivery: Delivery, when: str) -> str:
    """One file without anything from outside, to open or to send."""
    template = files("atelier.rendering").joinpath("status.html").read_text("utf-8")
    prs = [
        (
            link(item.pull_request.ref.url),
            escape(item.pull_request.ci or item.pull_request.state),
            "yes" if item.ready else "no",
            escape("; ".join(blocker.detail for blocker in item.blockers)),
        )
        for item in status.pull_requests
    ]
    slices = []
    for item in status.slices:
        row = [escape(cell) for cell in cells(item)]
        row[2] = f'<b class="{row[2].replace(" ", "-")}">{row[2]}</b>'
        slices.append(row)
    return Template(template).substitute(
        name=escape(name),
        when=escape(when),
        summary=escape(summary(status)),
        delivery=escape(delivery_line(status, delivery)),
        blockers="".join(f"<li>{escape(text)}</li>" for text in status.blockers),
        slices=html_table(COLUMNS, slices),
        prs=html_table(("PR", "CI", "Ready", "Blockers"), prs) if prs else "",
    )


def link(url: str) -> str:
    return f'<a href="{escape(url)}">{escape(url.rpartition("github.com/")[2])}</a>'


def html_table(columns: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    head = "".join(f"<th>{column}</th>" for column in columns)
    body = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f"<table><tr>{head}</tr>{body}</table>"
