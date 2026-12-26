"""A loop as a page: the tree of its plan until the user approves it, and then a table."""

from collections.abc import Mapping, Sequence
from html import escape

from atelier.domain.progress import CLOSED, MAX_ROUNDS, State
from atelier.rendering.kit import (
    STATE_NAMES,
    counted,
    document,
    empty,
    folded,
    guide,
    named,
    paragraph,
    section,
    state_mark,
    state_name,
    table,
    with_code,
)
from atelier.usecases.track import LoopStatus, SliceStatus

DEEPEST = 4


def loop_page(name: str, status: LoopStatus, when: str) -> str:
    """The view that fits the moment: the order matters before the approval, and the state after it."""
    if not status.slices:
        body = [guide([escape(when)]), empty("The plan has no slices.")]
    elif status.started:
        body = [guide([*notes(status), escape(when)]), *rows(status)]
    else:
        body = [
            guide([counted(len(status.slices), "slice", "slices"), escape(when)]),
            tree(status.slices),
        ]
    title = "Loop status" if status.started else "Plan"
    blockers = (paragraph(text, "Blocked:") for text in status.blockers)
    return document(name, [section(f"{title} \N{MIDDLE DOT} {name}", *blockers, *body)])


def notes(status: LoopStatus) -> list[str]:
    """What waits for the user, then how many slices are in each state."""
    states = [item.progress.state for item in status.slices]
    counts = [
        (sum(bool(item.question) for item in status.slices), "for you", ""),
        *((states.count(state), STATE_NAMES.get(state, state), "") for state in State),
        (status.followups, "open follow-up", "open follow-ups"),
        (status.notices, "open notice", "open notices"),
    ]
    return [counted(count, one, many) for count, one, many in counts if count]


def rows(status: LoopStatus) -> list[str]:
    """What waits for the user comes first, and a slice that is over is only a name."""
    active = [item for item in status.slices if item.progress.state not in CLOSED]
    active.sort(key=lambda item: not item.question)
    over: dict[str, list[str]] = {}
    for item in status.slices:
        if item.progress.state in CLOSED:
            names = over.setdefault(state_name(item.progress.state), [])
            names.append(closed_name(item))
    columns = (
        f"Open \N{MIDDLE DOT} {len(active)}",
        "Round",
        "Waiting for",
        "State",
    )
    body = [folded(over.items())]
    if active:
        body.insert(0, table("at-rows at-loop", columns, map(row, active)))
    return body


def closed_name(item: SliceStatus) -> str:
    refs = (f" #{ref.number}" for ref in item.progress.pull_requests)
    plan = item.progress.slice
    return f"{short(plan.id)} {escape(plan.name)}{''.join(refs)}"


def row(item: SliceStatus) -> str:
    progress = item.progress
    wait = with_code(item.next)
    if item.question:
        ask = "Judge: " if progress.state in (State.PASSED, State.PR) else ""
        wait = (
            '<strong class="at-action">Your decision</strong> '
            f"{ask}{with_code(item.question)}"
        )
    # A decision of the user can give a slice more rounds.
    rounds = f"{progress.round}/{max(progress.round, MAX_ROUNDS)}"
    round_cell = (
        f'<td role="cell">{named("Round", rounds)}</td>'
        if progress.round
        else '<td role="cell"></td>'
    )
    below = [after(item), *(escape(str(ref)) for ref in progress.pull_requests)]
    return (
        f'<tr role="row"><th role="rowheader" scope="row">{named_slice(item, " \N{MIDDLE DOT} ".join(filter(None, below)))}</th>'
        f'{round_cell}<td role="cell" class="at-wide">{wait}</td>'
        f'<td role="cell" class="at-net">{state_mark(progress.state)}</td></tr>'
    )


def named_slice(item: SliceStatus, below: str) -> str:
    plan = item.progress.slice
    small = f"<small>{below}</small>" if below else ""
    return (
        f'<div class="at-name"><span class="at-id">{short(plan.id)}</span>'
        f"<div>{escape(plan.text('Goal') or plan.name)}{small}</div></div>"
    )


def after(item: SliceStatus) -> str:
    names = " and ".join(map(short, item.after))
    return f"After {names}" if names else ""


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
    return f'<div class="at-branch">{named_slice(item, after(item) or "No dependency")}</div>'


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
