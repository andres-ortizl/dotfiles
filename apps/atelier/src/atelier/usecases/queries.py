"""Every view of a loop is a filter over its events."""

from dataclasses import dataclass
from datetime import date

from atelier.domain.events import Event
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
    if event_id:
        loop.find(event_id)
    slice_id = loop.plan.slice_id(slice_name) if slice_name else None
    return [
        Entry(event, loop.closing_of(event))
        for event in loop.events
        if (event_id is None or event.id == event_id)
        and (event_type is None or event.type == event_type)
        and (slice_id is None or event.slice == slice_id)
        and (since is None or event.day >= since)
        and (not only_open or loop.is_open(event))
    ]
