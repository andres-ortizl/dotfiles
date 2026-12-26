"""The pages that a person sees. The look is all in `kit.css`; here is only its HTML."""

from collections.abc import Iterable
from html import escape
from importlib.resources import files

# The small mark of `apps/atelier/logo`, which signs every component.
MARK = (
    '<svg viewBox="0 0 64 64" aria-hidden="true">'
    '<g fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="butt" stroke-linejoin="miter"><path d="M6 60V30A24 24 0 0 1 30 6H60"/><path d="M18 60V30A12 12 0 0 1 30 18H60"/><path d="M30 60V30H60"/></g></svg>'
)
STATE_NAMES = {"pr": "PR open"}


def document(title: str, sections: Iterable[str], language: str = "en") -> str:
    """One file without anything from outside, to open, to send or to show in a thread."""
    style = files("atelier.rendering").joinpath("kit.css").read_text("utf-8")
    return (
        f'<!doctype html>\n<html lang="{language}">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        '<meta name="color-scheme" content="light dark">\n'
        f"<title>{escape(title)}</title>\n<style>\n{style}</style>\n</head>\n"
        f'<body class="at-page">\n{"\n".join(sections)}\n</body>\n</html>\n'
    )


def section(title: str, *body: str) -> str:
    return f'<section class="at-kit">\n<h2>{MARK}{escape(title)}</h2>\n{"\n".join(body)}\n</section>'


def paragraph(text: str, label: str = "") -> str:
    strong = f"<strong>{escape(label)}</strong> " if label else ""
    return f"<p>{strong}{escape(text)}</p>"


def with_code(text: str) -> str:
    """Escaped, with what is between backticks as code."""
    parts = escape(text).split("`")
    if not len(parts) % 2:
        return "`".join(parts)
    return "".join(
        f"<code>{part}</code>" if index % 2 else part
        for index, part in enumerate(parts)
    )


def guide(notes: Iterable[str]) -> str:
    """What to know before the rows; each note is HTML."""
    return f'<div class="at-guide">{"".join(f"<span>{note}</span>" for note in notes)}</div>'


def counted(count: int, name: str, many: str = "") -> str:
    return f"<b>{count}</b> {escape(many if many and count != 1 else name)}"


def folded(groups: Iterable[tuple[str, list[str]]], heading: str = "") -> str:
    """One line for each state, because a row for each item only says the same again. The items are HTML."""
    lines = [
        f"<p><strong>{escape(state)} \N{MIDDLE DOT} {len(items)}:</strong> {', '.join(items)}</p>"
        for state, items in groups
    ]
    if heading:
        lines.insert(0, f"<p>{escape(heading)}</p>")
    return f'<div class="at-steady">\n{"\n".join(lines)}\n</div>' if lines else ""


def empty(text: str) -> str:
    return f'<p class="at-empty">{escape(text)}</p>'


def table(kind: str, columns: Iterable[str], rows: Iterable[str]) -> str:
    # Narrow layouts change table display types. Keep the roles in the accessibility tree.
    head = "".join(
        f'<th role="columnheader" scope="col">{escape(column)}</th>'
        for column in columns
    )
    return (
        f'<table role="table" class="{kind}"><thead role="rowgroup"><tr role="row">{head}</tr></thead>\n'
        f'<tbody role="rowgroup">\n{"\n".join(rows)}\n</tbody></table>'
    )


def named(label: str, html: str) -> str:
    """The visual label on a phone repeats the column header."""
    return f'<span class="at-sr" aria-hidden="true">{escape(label)} </span>{html}'


def state_name(state: str) -> str:
    return STATE_NAMES.get(state, state.capitalize())


def state_mark(state: str) -> str:
    name = state_name(state)
    return f'<span class="at-state at-{name.lower().replace(" ", "-")}">{name}</span>'
