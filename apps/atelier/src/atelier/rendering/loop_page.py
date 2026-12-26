"""A loop as a page: the tree of its plan until the user approves it, and then a table."""

from collections.abc import Mapping, Sequence
from html import escape

from atelier.domain.progress import MAX_ROUNDS
from atelier.rendering.kit import (
    document,
    empty,
    named,
    paragraph,
    section,
    state_mark,
    table,
)
from atelier.rendering.loop_status import summary
from atelier.usecases.track import LoopStatus, SliceStatus

COLUMNS = ("ID", "Goal / dependency", "State", "Round", "Waiting for")
DEEPEST = 4


def loop_page(name: str, status: LoopStatus, when: str) -> str:
    """The view that fits the moment: the order matters before the approval, and the state after it."""
    if not status.slices:
        body = empty("The plan has no slices.")
    elif status.started:
        body = table("at-loop", COLUMNS, map(row, status.slices))
    else:
        body = tree(status.slices)
    title = "Loop status" if status.started else "Plan"
    return document(
        name,
        [
            section(
                f"{title} \N{MIDDLE DOT} {name}",
                *(paragraph(text, "Blocked:") for text in status.blockers),
                paragraph(f"{summary(status)}. {when}."),
                body,
            )
        ],
    )


def row(item: SliceStatus) -> str:
    progress = item.progress
    wait = escape(item.next) or "Nothing"
    if item.question:
        wait = (
            f'<strong class="at-action">Your decision</strong> {escape(item.question)}'
        )
    prs = "".join(
        f"<small>{escape(str(ref))}</small>" for ref in progress.pull_requests
    )
    # A decision of the user can give a slice more rounds.
    rounds = f"{progress.round}/{max(progress.round, MAX_ROUNDS)}"
    cells = (
        f'<span class="at-id">{short(progress.slice.id)}</span>',
        goal(item) + prs,
        state_mark(progress.state),
        f'<span class="at-round">{named("Round", rounds)}</span>',
        named("Waiting for:", wait),
    )
    return "<tr>" + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>"


def goal(item: SliceStatus) -> str:
    text = item.progress.slice.text("Goal") or item.progress.slice.name
    written = escape(item.progress.slice.text("Depends on"))
    after = " and ".join(map(short, item.after)) or written
    return (
        f"{escape(text)}<small>{f'After {after}' if after else 'No dependency'}</small>"
    )


def short(slice_id: str) -> str:
    return escape(slice_id.split("-")[0])


def tree(slices: Sequence[SliceStatus]) -> str:
    """Each slice hangs from the last one that it waits for; its text names all of them."""
    items = {item.progress.slice.id: item for item in slices}
    order = sorted_by_dependency(items)
    parents: dict[str, str | None] = {}
    for name in order:
        before = [other for other in items[name].after if other in parents]
        parents[name] = max(before, key=order.index, default=None)
    if any(depth(name, parents) > DEEPEST for name in order):
        parents = dict.fromkeys(order)

    def branches(parent: str | None) -> str:
        children = [name for name in order if parents[name] == parent]
        if not children:
            return ""
        kind = "" if parent else ' class="at-tree"'
        inside = "\n".join(
            f"<li>{branch(items[name])}{branches(name)}</li>" for name in children
        )
        return f'\n<ol{kind} role="list">\n{inside}\n</ol>'

    return branches(None)


def branch(item: SliceStatus) -> str:
    progress = item.progress
    return (
        f'<div class="at-branch"><span class="at-id">{short(progress.slice.id)}</span>'
        f"<div>{goal(item)}</div>{state_mark(progress.state)}</div>"
    )


def depth(name: str, parents: Mapping[str, str | None]) -> int:
    parent = parents[name]
    return 1 + (depth(parent, parents) if parent else 0)


def sorted_by_dependency(items: Mapping[str, SliceStatus]) -> list[str]:
    """In the order of the plan, but never before what a slice waits for."""
    order: list[str] = []
    while left := [name for name in items if name not in order]:
        ready = (name for name in left if set(items[name].after) <= set(order))
        # In a circle nobody is ready; the text of each one still says what it waits for.
        order.append(next(ready, left[0]))
    return order
