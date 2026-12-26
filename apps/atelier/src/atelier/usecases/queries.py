"""Every view of a loop is a filter over its events."""

from dataclasses import dataclass
from datetime import date

from atelier.domain.events import Actor, CommandFinished, Event
from atelier.domain.loop import Loop


@dataclass(frozen=True)
class Entry:
    event: Event
    closed_by: Event | None


def search_events(
    loop: Loop,
    *,
    event_id: str | None = None,
    event_type: str | None = None,
    slice_name: str | None = None,
    since: date | None = None,
    only_open: bool = False,
) -> list[Entry]:
    """The events that match; the commands are too many, so only their type or an id gives them."""
    if event_id:
        loop.find(event_id)
    slice_id = loop.plan.slice_id(slice_name) if slice_name else None
    return [
        Entry(event, loop.closing_of(event))
        for event in loop.events
        if (event_id is None or event.id == event_id)
        and (event_type is None or event.type == event_type)
        and (event_id or event_type or not isinstance(event.data, CommandFinished))
        and (slice_id is None or event.slice == slice_id)
        and (since is None or event.day >= since)
        and (not only_open or loop.is_open(event))
    ]


def search_commands(
    loop: Loop,
    *,
    slice_name: str | None = None,
    by: Actor | None = None,
    text: str | None = None,
    only_failed: bool = False,
) -> list[Event]:
    """The commands of the agents; one that nobody knows how it ended counts as failed."""
    slice_id = loop.plan.slice_id(slice_name) if slice_name else None
    return [
        event
        for event in loop.commands()
        if isinstance(event.data, CommandFinished)
        and (slice_id is None or event.slice == slice_id)
        and (by is None or event.by == by)
        and (text is None or text in event.data.command)
        and (not only_failed or event.data.exit != 0)
    ]
