"""An event as one Markdown line."""

from slices.domain.events import (
    CommandFinished,
    DecisionMade,
    Event,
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
    return single_line(line)


def command_line(event: Event) -> str:
    """A command with the round and the time, which tell two runs of it apart."""
    time = event.time.astimezone().strftime("%Y-%m-%d %H:%M")
    who = f"{event.by} round {event.round}"
    return single_line(
        f"- {event.id} {time} {event.slice} {who}: {describe(event.data)}"
    )


def single_line(text: str) -> str:
    """An agent's text must not be able to look like another event, or to move the cursor."""
    words = " ".join(text.split())
    return "".join(
        char if char.isprintable() else "\N{REPLACEMENT CHARACTER}" for char in words
    )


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
        case CommandFinished():
            ended = "no exit code" if data.exit is None else f"exit {data.exit}"
            took = "" if data.seconds is None else f", {data.seconds:.1f} s"
            place = ", in the background" if data.task else ""
            plural = "" if data.output_lines == 1 else "s"
            lines = f", {data.output_lines} line{plural}" if data.output_lines else ""
            return f"{ended}{took}{place}{lines}: {data.command}"
    raise NotImplementedError(data.type)
