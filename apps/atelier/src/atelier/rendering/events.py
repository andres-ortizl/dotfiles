"""An event as one Markdown line."""

from atelier.domain.events import (
    AssignmentIssued,
    DecisionMade,
    Event,
    EventData,
    FollowupOpened,
    ItemClosed,
    LoopFinished,
    LoopStarted,
    NoteAdded,
    NoticeRaised,
    PrMerged,
    PrOpened,
    RehearsalFinished,
    ReportRejected,
    ReportSubmitted,
    ReviewFinished,
    SliceFinished,
    SliceStopped,
)
from atelier.usecases.queries import Entry


def entry_line(entry: Entry) -> str:
    event = entry.event
    about = event.slice or "plan"
    line = f"- {event.id} {event.day} {about} {event.type} ({who(event)}): {describe(event.data)}"
    if entry.closed_by and isinstance(entry.closed_by.data, ItemClosed):
        closing = entry.closed_by.data
        line += f" [{closing.result} by {entry.closed_by.id}]"
    return single_line(line)


def who(event: Event) -> str:
    return f"{event.by} round {event.round}" if event.round else event.by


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
        case LoopStarted():
            return data.approval
        case LoopFinished():
            return data.retro
        case RehearsalFinished():
            exits = ", ".join(
                f"{name} exit {code}" for name, code in data.exits.items()
            )
            return exits or "no command to run"
        case AssignmentIssued():
            at = f" at {data.head[:10]}" if data.head else ""
            return f"in {data.worktree} from {data.base[:10]}{at}"
        case ReportSubmitted():
            return f"{data.head[:10]}: {data.summary} ({data.report})"
        case ReportRejected():
            return f"{data.head[:10]}: {', '.join(data.failed)} failed"
        case ReviewFinished():
            count = f"{data.must_fix} to fix, {data.should_fix} minor"
            return f"{data.verdict} at {data.head[:10]}: {count} ({data.report})"
        case SliceStopped():
            return f"{data.gate}: {data.reason}"
        case SliceFinished():
            return data.result
        case PrOpened():
            return data.pr
        case PrMerged():
            return f"{data.pr} as {data.commit[:10]}"
    raise NotImplementedError(data.type)
