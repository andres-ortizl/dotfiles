"""An event as one Markdown line."""

from slices.domain.events import (
    DecisionMade,
    EventData,
    FollowupOpened,
    ItemClosed,
    NoteAdded,
    NoticeRaised,
)
from slices.usecases.queries import Entry


def entry_line(entry: Entry) -> str:
    event = entry.event
    about = event.slice or "plan"
    line = f"- {event.id} {event.day} {about} {event.type} ({event.by}): {describe(event.data)}"
    if entry.closed_by and isinstance(entry.closed_by.data, ItemClosed):
        closing = entry.closed_by.data
        line += f" [{closing.result} by {entry.closed_by.id}]"
    return line


def describe(data: EventData) -> str:
    match data:
        case DecisionMade():
            parts = (
                (" over ", data.over),
                (" because ", data.why),
                ("; revert: ", data.revert),
                ("; revises ", data.revises),
            )
            return data.chosen + "".join(
                f"{word}{text}" for word, text in parts if text
            )
        case NoticeRaised():
            return f"[{data.scope}] {data.text}" + (
                f" -> {data.fix}" if data.fix else ""
            )
        case FollowupOpened():
            return f"{data.finding} ({data.location})"
        case ItemClosed():
            details = "".join(f" {text}" for text in (data.ref, data.why) if text)
            return f"closes {data.closes}: {data.result}{details}"
        case NoteAdded():
            return data.text + (f" ({data.evidence})" if data.evidence else "")
    raise NotImplementedError(data.type)
